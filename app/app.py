import csv
import io
import json
from pathlib import Path

import streamlit as st
from PIL import Image, ImageDraw


PROJECT_ROOT = Path(__file__).resolve().parent.parent
DETECTIONS_PATH = PROJECT_ROOT / "results" / "detections.json"

CLASS_NAMES = {
    0: "curb_ramp",
    1: "missing_ramp",
    2: "obstacle",
    3: "surface_problem",
}
CLASS_COLORS = {
    0: "#2563eb",
    1: "#dc2626",
    2: "#f59e0b",
    3: "#7c3aed",
}


@st.cache_data
def load_records():
    if not DETECTIONS_PATH.exists():
        return []
    return json.loads(DETECTIONS_PATH.read_text(encoding="utf-8"))


def draw_detections(image_path, detections):
    image = Image.open(PROJECT_ROOT / image_path).convert("RGB")
    canvas = image.copy()
    draw = ImageDraw.Draw(canvas)
    for detection in detections:
        if not detection.get("_visible", True):
            continue
        x1, y1, x2, y2 = detection["bbox"]
        color = CLASS_COLORS[detection["class_id"]]
        draw.rectangle((x1, y1, x2, y2), outline=color, width=5)
        label = f'{detection["class_name"]} {detection["confidence"]:.2f}'
        text_box = draw.textbbox((x1, y1), label)
        draw.rectangle((text_box[0] - 2, text_box[1] - 2, text_box[2] + 2, text_box[3] + 2), fill=color)
        draw.text((x1, y1), label, fill="white")
    return canvas


def export_csv(records):
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["gorsel", "tespit_id", "sinif_id", "sinif", "guven", "x1", "y1", "x2", "y2", "durum"])
    for record in records:
        for detection in record["detections"]:
            if not detection.get("_visible", True):
                continue
            writer.writerow([
                record["image"],
                detection["id"],
                detection["class_id"],
                detection["class_name"],
                f'{detection["confidence"]:.4f}',
                *[round(value, 2) for value in detection["bbox"]],
                record["status"],
            ])
    return buffer.getvalue()


st.set_page_config(
    page_title="Düzce Erişilebilirlik İnceleme",
    page_icon=":wheelchair:",
    layout="wide",
)
st.markdown("# Düzce Erişilebilirlik İnceleme")

records = load_records()
if not records:
    st.error("Tespit verisi bulunamadı. Önce `python scripts/export_detections.py` çalıştırın.")
    st.stop()

for record in records:
    record.setdefault("status", "Beklemede")
    for detection in record["detections"]:
        detection.setdefault("_visible", True)

if "record_index" not in st.session_state:
    st.session_state.record_index = 0

left, center, right = st.columns([1, 3, 1.45], gap="large")

with left:
    st.subheader("Filtreler")
    class_filter = st.selectbox("Sınıf", ["Tümü"] + list(CLASS_NAMES.values()))
    confidence = st.slider("Minimum güven", 0.25, 0.90, 0.25, 0.05)

    base_record = records[st.session_state.record_index]
    filtered_for_summary = [
        detection for detection in base_record["detections"]
        if detection["confidence"] >= confidence
        and (class_filter == "Tümü" or detection["class_name"] == class_filter)
    ]
    st.metric("Toplam tespit", len(filtered_for_summary))

    distribution = {name: 0 for name in CLASS_NAMES.values()}
    for detection in filtered_for_summary:
        distribution[detection["class_name"]] += 1
    st.write("Sınıf dağılımı")
    for name, count in distribution.items():
        st.caption(f"{name}: **{count}**")

    st.divider()
    status = st.radio(
        "İnceleme durumu",
        ["Beklemede", "İncelendi", "Onaylandı", "Hatalı Tespit"],
        index=["Beklemede", "İncelendi", "Onaylandı", "Hatalı Tespit"].index(base_record["status"]),
        horizontal=False,
    )
    base_record["status"] = status

    col_prev, col_next = st.columns(2)
    if col_prev.button("Önceki", use_container_width=True):
        st.session_state.record_index = (st.session_state.record_index - 1) % len(records)
    if col_next.button("Sonraki", use_container_width=True):
        st.session_state.record_index = (st.session_state.record_index + 1) % len(records)

with center:
    record = records[st.session_state.record_index]
    visible_detections = [
        detection for detection in record["detections"]
        if detection["confidence"] >= confidence
        and (class_filter == "Tümü" or detection["class_name"] == class_filter)
    ]
    st.subheader(f"Görsel {st.session_state.record_index + 1}/{len(records)}")
    st.caption(record["image"])
    st.image(draw_detections(record["image"], visible_detections), use_container_width=True)

with right:
    st.subheader("Tespitler")
    if not visible_detections:
        st.info("Bu filtreyle tespit bulunamadı.")
    else:
        for detection in visible_detections:
            if st.button(
                f'{detection["class_name"]} · %{detection["confidence"] * 100:.0f}',
                key=detection["id"],
                use_container_width=True,
            ):
                st.session_state.selected_detection = detection["id"]

    st.divider()
    st.subheader("Dışa Aktarım")
    if st.download_button(
        "CSV indir",
        data=export_csv(records),
        file_name="duzce_erisebilirlik_tespitleri.csv",
        mime="text/csv",
        use_container_width=True,
    ):
        st.toast("CSV oluşturuldu")

    filtered_records = []
    for record in records:
        filtered_detections = [
            {key: value for key, value in detection.items() if key != "_visible"}
            for detection in record["detections"]
            if detection["confidence"] >= confidence
            and (class_filter == "Tümü" or detection["class_name"] == class_filter)
        ]
        filtered_records.append({
            "image": record["image"],
            "status": record["status"],
            "detections": filtered_detections,
        })
    if st.download_button(
        "JSON indir",
        data=json.dumps(filtered_records, ensure_ascii=False, indent=2),
        file_name="duzce_erisebilirlik_tespitleri.json",
        mime="application/json",
        use_container_width=True,
    ):
        st.toast("JSON oluşturuldu")
