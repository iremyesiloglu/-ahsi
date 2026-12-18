const colors = {
  curb_ramp: "#278267",
  missing_ramp: "#bd4d3e",
  obstacle: "#b67524",
  surface_problem: "#7354a5",
};

const classLabels = {
  curb_ramp: "Erişilebilir rampa",
  missing_ramp: "Rampa eksikliği",
  obstacle: "Geçiş engeli",
  surface_problem: "Bozuk yüzey",
};

const impactLabels = {
  high: "Yüksek etki",
  medium: "Orta etki",
  info: "Bilgi / olumlu",
};

const statusLabels = {
  approved: "Onaylandı",
  false_positive: "Hatalı tespit",
  pending: "İncelenecek",
};

let meta = null;
let images = [];
let imageIndex = 0;
let selectedDetectionId = null;
let approvedReports = [];
let routeMap = null;
let locationMarker = null;
let geoPoints = [];
let geoMarkers = [];
let selectedRegionBounds = null;
let selectedRegionRectangle = null;
let draftRegionRectangle = null;
let draftRegionStart = null;
let regionSelectionActive = false;
let currentUser = null;

const classFilter = document.querySelector("#classFilter");
const impactFilter = document.querySelector("#impactFilter");
const statusFilter = document.querySelector("#statusFilter");
const confidence = document.querySelector("#confidence");
const confidenceValue = document.querySelector("#confidenceValue");
const streetImage = document.querySelector("#streetImage");
const boxCanvas = document.querySelector("#boxCanvas");
const reviewButtons = [...document.querySelectorAll(".status-button")];
const appNotice = document.querySelector("#appNotice");
const falsePositiveReason = document.querySelector("#falsePositiveReason");
const inferenceModel = document.querySelector("#inferenceModel");
const runInferenceButton = document.querySelector("#runInference");
const resetInferenceButton = document.querySelector("#resetInference");
const explainButton = document.querySelector("#explainButton");
const explainOverlay = document.querySelector("#explainOverlay");
let explainObjectUrl = null;
let explanationDetectionId = null;

function showNotice(message) {
  appNotice.textContent = message;
  appNotice.hidden = false;
}

function hideNotice() {
  appNotice.textContent = "";
  appNotice.hidden = true;
}

async function fetchJson(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) {
    if (response.status === 401 && currentUser) {
      showLogin("Oturum süreniz doldu; yeniden giriş yapın.");
    }
    throw new Error(`Sunucu isteği başarısız (${response.status}).`);
  }
  return response.json();
}

function showLogin(message = "") {
  currentUser = null;
  document.querySelector("#appHeader").hidden = true;
  document.querySelector("#appMain").hidden = true;
  document.querySelector("#loginScreen").hidden = false;
  document.querySelector("#loginError").textContent = message;
}

async function startSession(user) {
  currentUser = user;
  document.querySelector("#loginScreen").hidden = true;
  document.querySelector("#appHeader").hidden = false;
  document.querySelector("#appMain").hidden = false;
  document.querySelector("#currentUser").textContent =
    `${user.username} · ${user.role === "admin" ? "Yönetici" : user.role === "reviewer" ? "İncelemeci" : "Salt okunur"}`;
  document.querySelector("#userAdmin").hidden = user.role !== "admin";
  runInferenceButton.disabled = user.role === "viewer";
  resetInferenceButton.disabled = user.role === "viewer" || !images[imageIndex]?.detection_source;
  await Promise.all([
    loadMeta(),
    loadImages(),
    loadApprovedReports(),
    loadReviewSummary(),
    loadModelMetrics(),
    initializeGeoMap(),
    user.role === "admin" ? loadUsers() : Promise.resolve(),
  ]);
}

async function loadMeta() {
  const params = addRegionBounds(new URLSearchParams());
  meta = await fetchJson(`/api/meta?${params}`);
  document.querySelector("#modelName").textContent = `Model: ${meta.active_model}`;
  document.querySelector("#totalImages").textContent = meta.images;
  document.querySelector("#totalDetections").textContent = meta.detections;
  document.querySelector("#cityCounts").textContent =
    `Düzce ${meta.city_counts?.Düzce ?? 0} · Sakarya ${meta.city_counts?.Sakarya ?? 0}`;
  document.querySelector("#rampSummary").textContent = meta.accessible_ramps ?? 0;
  document.querySelector("#barrierSummary").textContent = meta.access_barriers ?? 0;
  document.querySelector("#distribution").innerHTML = Object.entries(meta.distribution)
    .map(([name, count]) => `
      <div class="distribution-row">
        <span>${escapeHtml(classLabels[name] ?? name)}</span><strong>${count}</strong>
      </div>
    `)
    .join("");
  inferenceModel.querySelector('option[value="fine_tuned"]').disabled =
    !meta.available_models?.fine_tuned;
  inferenceModel.querySelector('option[value="baseline"]').disabled =
    !meta.available_models?.baseline;
  if (!meta.available_models?.fine_tuned && meta.available_models?.baseline) {
    inferenceModel.value = "baseline";
  }
}

function imageParams() {
  return addRegionBounds(new URLSearchParams({
    class_name: classFilter.value,
    confidence: confidence.value,
    review_status: statusFilter.value,
    accessibility_impact: impactFilter.value,
  }));
}

function addRegionBounds(params) {
  if (selectedRegionBounds) {
    const southWest = selectedRegionBounds.getSouthWest();
    const northEast = selectedRegionBounds.getNorthEast();
    params.set("bbox", [
      southWest.lng,
      southWest.lat,
      northEast.lng,
      northEast.lat,
    ].join(","));
  }
  return params;
}

async function loadImages() {
  images = await fetchJson(`/api/images?${imageParams()}`);
  if (!images.length) {
    selectedDetectionId = null;
    streetImage.hidden = true;
    boxCanvas.hidden = true;
    document.querySelector(".image-stage").hidden = true;
    document.querySelector("#emptyCanvas").hidden = false;
    document.querySelector("#emptyCanvas").textContent = "Bu filtrelerle eşleşen görsel bulunamadı.";
    document.querySelector("#imageName").textContent = "Görsel bulunamadı";
    document.querySelector("#imageCounter").textContent = "Görsel 0 / 0";
    document.querySelector("#frameDetectionCount").textContent = "0 bulgu";
    document.querySelector("#frameAccessibilitySummary").textContent = "Gösterilecek kare yok.";
    document.querySelector("#detectionCount").textContent = "0";
    document.querySelector("#detectionList").innerHTML = "";
    document.querySelector("#fieldNote").value = "";
    falsePositiveReason.value = "";
    updateReviewControls(null);
    clearExplanation();
    resetInferenceButton.disabled = true;
    updateExportLinks();
    return;
  }

  imageIndex = Math.min(imageIndex, images.length - 1);
  if (imageIndex === 0 && !images[imageIndex].detections.length) {
    const firstWithDetections = images.findIndex((item) => item.detections.length > 0);
    if (firstWithDetections >= 0) imageIndex = firstWithDetections;
  }
  const current = images[imageIndex];
  if (!current.detections.some((item) => item.id === selectedDetectionId)) {
    selectedDetectionId = null;
  }
  await renderImage();
}

async function renderImage() {
  const record = images[imageIndex];
  if (!record) return;

  const detections = record.detections;
  const rampCount = detections.filter((item) => item.class_id === 0).length;
  const barrierCount = detections.length - rampCount;
  document.querySelector("#frameAccessibilitySummary").textContent =
    `${rampCount} erişilebilir rampa · ${barrierCount} geçişi zorlaştıran bulgu`;
  document.querySelector("#imageCounter").textContent = `Görsel ${imageIndex + 1} / ${images.length}`;
  document.querySelector("#imageName").textContent = record.image.split("/").pop();
  document.querySelector("#frameDetectionCount").textContent =
    `${detections.length} ${detections.length === 1 ? "bulgu" : "bulgu"}`;
  document.querySelector("#detectionCount").textContent = detections.length;
  document.querySelector("#emptyCanvas").hidden = detections.length > 0;
  document.querySelector("#emptyCanvas").textContent =
    detections.length ? "" : "Bu karede seçili filtrelere uyan tespit yok.";
  document.querySelector(".image-stage").hidden = false;
  streetImage.hidden = false;
  boxCanvas.hidden = false;

  const selected = detections.find((item) => item.id === selectedDetectionId);
  if (explanationDetectionId !== selectedDetectionId) clearExplanation();
  document.querySelector("#fieldNote").value = selected?.field_note ?? "";
  falsePositiveReason.value = selected?.reason_code ?? "";
  updateReviewControls(selected);
  resetInferenceButton.disabled = record.detection_source !== "model_inference";
  if (record.inference_model === "yolov8n.pt") inferenceModel.value = "baseline";
  if (record.detection_source === "model_inference" && record.inference_model !== "yolov8n.pt") {
    inferenceModel.value = "fine_tuned";
  }
  renderDetectionList(detections);

  streetImage.onload = () => drawBoxes(detections);
  streetImage.onerror = () => {
    showNotice(`Görsel yüklenemedi: ${record.image.split("/").pop()}`);
    boxCanvas.getContext("2d").clearRect(0, 0, boxCanvas.width, boxCanvas.height);
  };
  const imageUrl = `/${record.image}`;
  if (streetImage.getAttribute("src") === imageUrl && streetImage.complete) {
    drawBoxes(detections);
  } else {
    streetImage.src = imageUrl;
  }
  updateExportLinks();
}

function updateReviewControls(detection) {
  const canReview = currentUser?.role === "admin" || currentUser?.role === "reviewer";
  for (const button of reviewButtons) {
    button.disabled = !detection || !canReview;
  }
  document.querySelector("#fieldNote").disabled = !detection || !canReview;
  falsePositiveReason.disabled = !detection || !canReview;
  explainButton.disabled = !detection || !canReview;
}

function clearExplanation() {
  if (explainObjectUrl) URL.revokeObjectURL(explainObjectUrl);
  explainObjectUrl = null;
  explanationDetectionId = null;
  explainOverlay.removeAttribute("src");
  explainOverlay.hidden = true;
  explainButton.textContent = "Seçili tespit için Grad-CAM";
}

function drawBoxes(detections) {
  if (!streetImage.naturalWidth || streetImage.hidden) return;
  const rect = streetImage.getBoundingClientRect();
  const ratio = window.devicePixelRatio || 1;
  boxCanvas.style.width = `${rect.width}px`;
  boxCanvas.style.height = `${rect.height}px`;
  boxCanvas.width = Math.round(rect.width * ratio);
  boxCanvas.height = Math.round(rect.height * ratio);
  const context = boxCanvas.getContext("2d");
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  context.clearRect(0, 0, rect.width, rect.height);
  const scaleX = rect.width / streetImage.naturalWidth;
  const scaleY = rect.height / streetImage.naturalHeight;

  for (const detection of detections) {
    const [x1, y1, x2, y2] = detection.bbox;
    const sx1 = x1 * scaleX;
    const sy1 = y1 * scaleY;
    const sx2 = x2 * scaleX;
    const sy2 = y2 * scaleY;
    const color = colors[detection.class_name] ?? "#344852";
    context.strokeStyle = color;
    context.lineWidth = detection.id === selectedDetectionId ? 4 : 2;
    context.strokeRect(sx1, sy1, sx2 - sx1, sy2 - sy1);
    context.font = "12px Segoe UI";
    const label = `${classLabels[detection.class_name] ?? detection.class_name} · ${impactLabels[detection.accessibility_impact] ?? detection.accessibility_impact} · %${Math.round(detection.confidence * 100)}`;
    const labelWidth = context.measureText(label).width + 10;
    const labelY = Math.max(0, sy1 - 22);
    context.fillStyle = color;
    context.fillRect(sx1, labelY, labelWidth, 22);
    context.fillStyle = "#ffffff";
    context.fillText(label, sx1 + 5, labelY + 15);
  }
}

function renderDetectionList(detections) {
  const list = document.querySelector("#detectionList");
  list.innerHTML = detections.length
    ? detections.map((detection) => `
      <button class="detection-card ${detection.id === selectedDetectionId ? "active" : ""}" data-id="${escapeHtml(detection.id)}" type="button">
        <strong>${escapeHtml(classLabels[detection.class_name] ?? detection.class_name)}</strong>
        <span class="impact-${escapeHtml(detection.accessibility_impact)}">${escapeHtml(impactLabels[detection.accessibility_impact] ?? detection.accessibility_impact)} · %${Math.round(detection.confidence * 100)} güven</span>
        <span>${escapeHtml(statusLabels[detection.review_status] ?? detection.review_status ?? "İncelenecek")}</span>
      </button>
    `).join("")
    : "<p class=\"empty-report\">Bu karede filtrelere uyan tespit yok.</p>";
}

function updateExportLinks() {
  const params = addRegionBounds(new URLSearchParams({
    class_name: classFilter.value,
    confidence: confidence.value,
    accessibility_impact: impactFilter.value,
    review_status: "approved",
  }));
  document.querySelector("#csvExport").href = `/api/export/csv?${params}`;
  document.querySelector("#jsonExport").href = `/api/export/json?${params}`;
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (character) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[character]);
}

async function loadApprovedReports() {
  const params = addRegionBounds(new URLSearchParams({
    class_name: classFilter.value,
    confidence: confidence.value,
    accessibility_impact: impactFilter.value,
  }));
  approvedReports = await fetchJson(`/api/report/approved?${params}`);
  const container = document.querySelector("#approvedReport");
  document.querySelector("#approvedCount").textContent = approvedReports.length;
  container.innerHTML = approvedReports.length
    ? approvedReports.map((item) => `
      <article class="detection-card report-row impact-${escapeHtml(item.accessibility_impact)}">
        <strong>${escapeHtml(classLabels[item.class_name] ?? item.class_name)} · ${escapeHtml(impactLabels[item.accessibility_impact] ?? item.accessibility_impact)}</strong>
        <span>${escapeHtml(item.city)} · ${escapeHtml(item.image_name)} · %${Math.round(item.confidence * 100)}</span>
        ${item.field_note ? `<span>${escapeHtml(item.field_note)}</span>` : ""}
      </article>
    `).join("")
    : "<p class=\"empty-report\">Henüz filtrelerle eşleşen onaylı bulgu yok.</p>";
}

function formatMetric(value) {
  return value == null ? "—" : `${(Number(value) * 100).toFixed(2)}%`;
}

async function loadModelMetrics() {
  const metrics = await fetchJson("/api/model-metrics");
  const rows = [
    ["Precision", "precision"],
    ["Recall", "recall"],
    ["mAP@0.5", "mAP@0.5"],
    ["mAP@0.5:0.95", "mAP@0.5:0.95"],
  ];
  document.querySelector("#modelComparison").innerHTML = ["baseline", "fine_tuned"]
    .map((modelName) => {
      const label = modelName === "baseline" ? "Baseline" : "İnce ayarlı";
      const modelMetrics = metrics[modelName];
      return `
        <div class="model-metric-card">
          <strong>${label}</strong>
          ${rows.map(([title, key]) => `
            <span>${title}<b>${formatMetric(modelMetrics?.[key])}</b></span>
          `).join("")}
        </div>
      `;
    })
    .join("");
}

async function loadReviewSummary() {
  const params = addRegionBounds(new URLSearchParams({ confidence: confidence.value }));
  const summary = await fetchJson(`/api/review/summary?${params}`);
  document.querySelector("#thresholdSummary").textContent =
    `Eşik ${Number(confidence.value).toFixed(2)} · ${summary.total} tespit · ${summary.approved} onaylı · ${summary.false_positive} hatalı · ${summary.pending} beklemede`;
  document.querySelector("#reviewProgress").innerHTML = Object.entries(summary.by_class)
    .map(([className, counts]) => `
      <article class="progress-card">
        <strong>${escapeHtml(classLabels[className] ?? className)}</strong>
        <span>${counts.approved} onaylı / ${counts.total} toplam</span>
        <span class="progress-rejected">${counts.false_positive} hatalı</span>
      </article>
    `)
    .join("");
  const reasons = Object.entries(summary.false_positive_reasons)
    .filter(([, count]) => count > 0);
  document.querySelector("#falsePositiveSummary").innerHTML = reasons.length
    ? `<strong>Hata nedenleri:</strong> ${reasons.map(([code, count]) => `${escapeHtml(reasonLabels[code] ?? code)} ${count}`).join(" · ")}`
    : "Henüz hatalı tespit nedeni kaydedilmedi.";

  const areaAnalysis = document.querySelector("#areaAnalysis");
  areaAnalysis.hidden = !selectedRegionBounds;
  if (selectedRegionBounds) {
    document.querySelector("#areaAnalysisSummary").textContent =
      `Güven eşiği ${Number(confidence.value).toFixed(2)} · ${summary.total} tespit · ${summary.approved} onaylı · ${summary.pending} inceleme bekliyor · ${summary.false_positive} hatalı`;
    document.querySelector("#areaClassRows").innerHTML = Object.entries(summary.by_class)
      .map(([className, counts]) => `
        <tr>
          <th scope="row">${escapeHtml(classLabels[className] ?? className)}</th>
          <td>${counts.total}</td>
          <td>${counts.approved}</td>
          <td>${counts.pending}</td>
          <td>${counts.false_positive}</td>
        </tr>
      `)
      .join("");
  }
}

function regionContains(point, bounds) {
  return bounds.contains([point.latitude, point.longitude]);
}

function renderGeoPoints() {
  for (const marker of geoMarkers) marker.remove();
  geoMarkers = geoPoints
    .filter((point) => !selectedRegionBounds || regionContains(point, selectedRegionBounds))
    .map((point) => {
      const position = [point.latitude, point.longitude];
      const color = point.approved_problem_count
        ? "#bd4d3e"
        : point.pending_problem_count ? "#b67524" : "#278267";
      const marker = window.L.circleMarker(position, {
        radius: 6,
        color,
        fillColor: color,
        fillOpacity: 0.8,
      }).addTo(routeMap);
      marker.bindPopup(
        `${escapeHtml(point.city)} · ${escapeHtml(point.image.split("/").pop())}<br>` +
        `${point.approved_problem_count} onaylı sorun · ${point.pending_problem_count} incelenecek bulgu`,
      );
      marker.on("click", () => { void openMapImage(point.image); });
      return marker;
    });
}

function updateRegionSummary() {
  const summary = document.querySelector("#selectedAreaSummary");
  if (!selectedRegionBounds) {
    summary.textContent = "Henüz alan seçilmedi. Haritada bir dikdörtgen çizerek o bölgedeki kareleri filtreleyin.";
    return;
  }
  const points = geoPoints.filter((point) => regionContains(point, selectedRegionBounds));
  const approved = points.reduce((total, point) => total + point.approved_problem_count, 0);
  const pending = points.reduce((total, point) => total + point.pending_problem_count, 0);
  summary.textContent = points.length
    ? `Seçilen alan: ${points.length} GPS kare · ${approved} onaylı sorun · ${pending} incelenmeyi bekleyen bulgu. Görseller, özetler ve raporlar bu alana göre filtrelendi.`
    : "Seçilen alanda GPS konumlu görsel bulunamadı. Daha geniş bir alan seçin.";
}

function setRegionSelectionMode(enabled) {
  regionSelectionActive = enabled;
  const button = document.querySelector("#selectMapRegion");
  button.setAttribute("aria-pressed", String(enabled));
  button.textContent = enabled ? "Haritada sürükleyerek alanı çiz…" : "Haritadan alan seç";
  if (routeMap) {
    const container = routeMap.getContainer();
    container.style.cursor = enabled ? "crosshair" : "";
    container.style.touchAction = enabled ? "none" : "";
    if (enabled) routeMap.dragging.disable();
    else routeMap.dragging.enable();
  }
  if (enabled) {
    document.querySelector("#mapStatus").textContent =
      "Haritada sol tuşla sürükleyerek dikdörtgen bir bölge çizin.";
  }
}

function beginRegionDraw(event) {
  if (!regionSelectionActive || !event.isPrimary || event.button !== 0) return;
  if (event.target.closest?.(".leaflet-control, .leaflet-interactive")) return;
  event.preventDefault();
  const container = routeMap.getContainer();
  container.setPointerCapture(event.pointerId);
  routeMap.dragging.disable();
  draftRegionStart = routeMap.mouseEventToLatLng(event);
  draftRegionRectangle?.remove();
  draftRegionRectangle = window.L.rectangle([draftRegionStart, draftRegionStart], {
    color: "#176b67",
    weight: 2,
    fillOpacity: 0.12,
  }).addTo(routeMap);
}

function updateRegionDraw(event) {
  if (!regionSelectionActive || !draftRegionRectangle) return;
  const end = routeMap.mouseEventToLatLng(event);
  draftRegionRectangle.setBounds(window.L.latLngBounds(draftRegionStart, end));
}

function cancelRegionDraw() {
  if (!draftRegionRectangle) return;
  draftRegionRectangle.remove();
  draftRegionRectangle = null;
  draftRegionStart = null;
  setRegionSelectionMode(false);
  document.querySelector("#mapStatus").textContent = "Alan seçimi iptal edildi.";
}

async function finishRegionDraw(event) {
  if (!regionSelectionActive || !draftRegionRectangle) return;
  updateRegionDraw(event);
  const bounds = draftRegionRectangle.getBounds();
  setRegionSelectionMode(false);

  if (bounds.getNorth() - bounds.getSouth() < 0.00005
      || bounds.getEast() - bounds.getWest() < 0.00005) {
    draftRegionRectangle.remove();
    draftRegionRectangle = null;
    draftRegionStart = null;
    document.querySelector("#mapStatus").textContent =
      "Alan çok küçük kaldı. Haritada daha geniş bir dikdörtgen çizin.";
    return;
  }

  selectedRegionRectangle?.remove();
  selectedRegionBounds = bounds;
  selectedRegionRectangle = draftRegionRectangle;
  draftRegionRectangle = null;
  draftRegionStart = null;
  document.querySelector("#clearMapRegion").hidden = false;
  renderGeoPoints();
  updateRegionSummary();
  const selectedPoints = geoPoints.filter((point) => regionContains(point, selectedRegionBounds));
  document.querySelector("#mapStatus").textContent = selectedPoints.length
    ? `${selectedPoints.length} GPS kare seçilen alanda gösteriliyor.`
    : "Seçilen alanda GPS konumlu görsel bulunamadı.";
  await refreshMapRegionData();
}

async function reloadGeoPoints() {
  geoPoints = await fetchJson("/api/geo-images");
  renderGeoPoints();
  updateRegionSummary();
}

async function initializeGeoMap() {
  const mapStatus = document.querySelector("#mapStatus");
  if (routeMap) {
    routeMap.invalidateSize();
    return;
  }
  if (!window.L) {
    mapStatus.textContent = "Harita kütüphanesi yüklenemedi; konum işaretleri gösterilemiyor.";
    return;
  }
  try {
    routeMap = window.L.map("routeMap").setView([40.8, 31.2], 12);
    window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: "&copy; OpenStreetMap contributors",
    }).addTo(routeMap);
    const container = routeMap.getContainer();
    container.addEventListener("pointerdown", beginRegionDraw);
    container.addEventListener("pointermove", updateRegionDraw);
    container.addEventListener("pointerup", (event) => { void finishRegionDraw(event); });
    container.addEventListener("pointercancel", cancelRegionDraw);
    await reloadGeoPoints();
    if (geoPoints.length) {
      const cityFocusPoints = geoPoints.filter((point) => point.city === "Düzce");
      const initialPoints = cityFocusPoints.length ? cityFocusPoints : geoPoints;
      routeMap.fitBounds(
        initialPoints.map((point) => [point.latitude, point.longitude]),
        { padding: [18, 18], maxZoom: 15 },
      );
      mapStatus.textContent =
        `${geoPoints.length} GPS kare yüklendi. Harita Düzce odaklı; alan seçin veya haritayı kaydırın.`;
    } else {
      mapStatus.textContent = "Görseller için kullanılabilir GPS noktası bulunamadı.";
    }
  } catch (error) {
    mapStatus.textContent = `Harita noktaları yüklenemedi. ${error.message}`;
  }
}

async function openMapImage(imagePath) {
  classFilter.value = "Tümü";
  impactFilter.value = "all";
  statusFilter.value = "all";
  imageIndex = 0;
  selectedDetectionId = null;
  try {
    await Promise.all([loadImages(), loadApprovedReports(), loadReviewSummary()]);
    const index = images.findIndex((item) => item.image === imagePath);
    if (index < 0) {
      showNotice("Bu görsel mevcut filtrelerle açılamadı.");
      return;
    }
    imageIndex = index;
    await renderImage();
    document.querySelector(".canvas-panel").scrollIntoView({ behavior: "smooth", block: "center" });
  } catch (error) {
    showNotice(`Harita görseli açılamadı. ${error.message}`);
  }
}

function renderUsers(users) {
  const roleOptions = [
    ["admin", "Yönetici"],
    ["reviewer", "İncelemeci"],
    ["viewer", "Salt okunur"],
  ];
  document.querySelector("#userList").innerHTML = users.map((user) => `
    <div class="user-row">
      <strong>${escapeHtml(user.username)}${user.id === currentUser.id ? " (siz)" : ""}</strong>
      <select data-user-role="${user.id}" aria-label="${escapeHtml(user.username)} rolü" ${user.id === currentUser.id ? "disabled" : ""}>
        ${roleOptions.map(([role, label]) => `
          <option value="${role}" ${user.role === role ? "selected" : ""}>${label}</option>
        `).join("")}
      </select>
      <button class="button-secondary" data-user-active="${user.id}" data-next-active="${user.active ? "false" : "true"}" type="button" ${user.id === currentUser.id ? "disabled" : ""}>
        ${user.active ? "Devre dışı bırak" : "Etkinleştir"}
      </button>
      <small>${user.active ? "Etkin" : "Devre dışı"} · ${new Date(user.created_at * 1000).toLocaleDateString("tr-TR")}</small>
    </div>
  `).join("");
}

async function loadUsers() {
  const users = await fetchJson("/api/users");
  renderUsers(users);
}

document.querySelector("#loginForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const errorLabel = document.querySelector("#loginError");
  errorLabel.textContent = "";
  const payload = {
    username: document.querySelector("#loginUsername").value,
    password: document.querySelector("#loginPassword").value,
  };
  try {
    const response = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail ?? `Giriş başarısız (${response.status}).`);
    document.querySelector("#loginPassword").value = "";
    await startSession(result.user);
  } catch (error) {
    errorLabel.textContent = error.message;
  }
});

document.querySelector("#logoutButton").addEventListener("click", async () => {
  try {
    await fetchJson("/api/auth/logout", { method: "POST" });
    showLogin();
  } catch (error) {
    showNotice(`Çıkış yapılamadı. ${error.message}`);
  }
});

document.querySelector("#userCreateForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const message = document.querySelector("#userAdminMessage");
  message.textContent = "";
  const payload = {
    username: document.querySelector("#newUsername").value,
    password: document.querySelector("#newPassword").value,
    role: document.querySelector("#newRole").value,
  };
  try {
    await fetchJson("/api/users", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    event.target.reset();
    message.textContent = "Kullanıcı oluşturuldu.";
    await loadUsers();
  } catch (error) {
    message.textContent = `Kullanıcı oluşturulamadı. ${error.message}`;
  }
});

document.querySelector("#userList").addEventListener("change", async (event) => {
  const roleSelect = event.target.closest("[data-user-role]");
  if (!roleSelect) return;
  try {
    await fetchJson(`/api/users/${roleSelect.dataset.userRole}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ role: roleSelect.value }),
    });
    await loadUsers();
  } catch (error) {
    document.querySelector("#userAdminMessage").textContent =
      `Rol güncellenemedi. ${error.message}`;
    await loadUsers();
  }
});

document.querySelector("#userList").addEventListener("click", async (event) => {
  const button = event.target.closest("[data-user-active]");
  if (!button) return;
  try {
    await fetchJson(`/api/users/${button.dataset.userActive}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ active: button.dataset.nextActive === "true" }),
    });
    await loadUsers();
  } catch (error) {
    document.querySelector("#userAdminMessage").textContent =
      `Hesap durumu güncellenemedi. ${error.message}`;
  }
});

document.querySelector("#showMyLocation").addEventListener("click", () => {
  const mapStatus = document.querySelector("#mapStatus");
  if (!routeMap || !navigator.geolocation) {
    mapStatus.textContent = "Bu tarayıcıda konum hizmeti kullanılamıyor.";
    return;
  }
  mapStatus.textContent = "Konum izni bekleniyor…";
  navigator.geolocation.getCurrentPosition(
    ({ coords }) => {
      const position = [coords.latitude, coords.longitude];
      if (locationMarker) locationMarker.setLatLng(position);
      else {
        locationMarker = window.L.circleMarker(position, {
          radius: 8,
          color: "#176bdb",
          fillColor: "#176bdb",
          fillOpacity: 0.9,
        }).addTo(routeMap).bindPopup("Mevcut konumunuz (yalnızca bu tarayıcı oturumu)");
      }
      routeMap.setView(position, 16);
      mapStatus.textContent =
        "Mevcut konum yalnızca bu tarayıcıda gösterildi; sunucuya gönderilmedi ve rota hesaplanmıyor.";
    },
    (error) => {
      mapStatus.textContent = `Konum alınamadı: ${error.message}`;
    },
    { enableHighAccuracy: true, timeout: 10000, maximumAge: 30000 },
  );
});

document.querySelector("#selectMapRegion").addEventListener("click", () => {
  if (!routeMap) {
    document.querySelector("#mapStatus").textContent = "Harita henüz kullanıma hazır değil.";
    return;
  }
  setRegionSelectionMode(!regionSelectionActive);
});

document.querySelector("#clearMapRegion").addEventListener("click", async () => {
  setRegionSelectionMode(false);
  draftRegionRectangle?.remove();
  draftRegionRectangle = null;
  draftRegionStart = null;
  selectedRegionRectangle?.remove();
  selectedRegionRectangle = null;
  selectedRegionBounds = null;
  document.querySelector("#clearMapRegion").hidden = true;
  renderGeoPoints();
  updateRegionSummary();
  document.querySelector("#mapStatus").textContent =
    `${geoPoints.length} GPS kare gösteriliyor. Noktaya tıklayarak kareyi açın veya alan seçin.`;
  await refreshMapRegionData();
});

const reasonLabels = {
  wrong_class: "Yanlış sınıf",
  misaligned_box: "Kutu konumu hatalı",
  background_shadow: "Arka plan / gölge",
  other: "Diğer",
};

async function refreshFilteredData() {
  hideNotice();
  selectedDetectionId = null;
  imageIndex = 0;
  try {
    await Promise.all([
      loadImages(),
      loadApprovedReports(),
      loadReviewSummary(),
    ]);
  } catch (error) {
    showNotice(`Veriler yüklenemedi. ${error.message}`);
  }
}

async function refreshMapRegionData() {
  hideNotice();
  selectedDetectionId = null;
  imageIndex = 0;
  try {
    await Promise.all([
      loadMeta(),
      loadImages(),
      loadApprovedReports(),
      loadReviewSummary(),
    ]);
  } catch (error) {
    showNotice(`Seçilen alanın verileri yüklenemedi. ${error.message}`);
  }
}

classFilter.addEventListener("change", refreshFilteredData);
impactFilter.addEventListener("change", refreshFilteredData);
statusFilter.addEventListener("change", refreshFilteredData);
confidence.addEventListener("input", () => {
  confidenceValue.textContent = Number(confidence.value).toFixed(2);
  refreshFilteredData();
});

document.querySelector("#previous").addEventListener("click", async () => {
  if (!images.length) return;
  selectedDetectionId = null;
  imageIndex = (imageIndex - 1 + images.length) % images.length;
  await renderImage();
});

document.querySelector("#next").addEventListener("click", async () => {
  if (!images.length) return;
  selectedDetectionId = null;
  imageIndex = (imageIndex + 1) % images.length;
  await renderImage();
});

document.querySelector("#detectionList").addEventListener("click", (event) => {
  const card = event.target.closest(".detection-card[data-id]");
  if (!card || !images[imageIndex]) return;
  selectedDetectionId = card.dataset.id;
  clearExplanation();
  const detections = images[imageIndex].detections;
  renderDetectionList(detections);
  updateReviewControls(detections.find((item) => item.id === selectedDetectionId));
  document.querySelector("#fieldNote").value =
    detections.find((item) => item.id === selectedDetectionId)?.field_note ?? "";
  drawBoxes(detections);
});

document.querySelector(".review-actions").addEventListener("click", async (event) => {
  const button = event.target.closest("[data-status]");
  if (!selectedDetectionId || !button) return;
  await saveReviewStatus(button.dataset.status);
});

async function saveReviewStatus(status) {
  if (!selectedDetectionId) return;
  if (!["admin", "reviewer"].includes(currentUser?.role)) return;
  if (status === "false_positive" && !falsePositiveReason.value) {
    showNotice("Hatalı tespit için önce hata nedeni seçin.");
    falsePositiveReason.focus();
    return;
  }
  reviewButtons.forEach((button) => { button.disabled = true; });
  try {
    const response = await fetch(`/api/review/${encodeURIComponent(selectedDetectionId)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        status,
        field_note: document.querySelector("#fieldNote").value,
        reason_code: status === "false_positive" ? falsePositiveReason.value : "",
      }),
    });
    if (!response.ok) throw new Error(`Sunucu isteği başarısız (${response.status}).`);
    hideNotice();
    await Promise.all([loadImages(), loadApprovedReports(), loadReviewSummary()]);
    await reloadGeoPoints();
  } catch (error) {
    showNotice(`İnceleme durumu kaydedilemedi. ${error.message}`);
    updateReviewControls(images[imageIndex]?.detections.find((item) => item.id === selectedDetectionId));
  }
}

explainButton.addEventListener("click", async () => {
  if (!selectedDetectionId) return;
  if (explanationDetectionId === selectedDetectionId && !explainOverlay.hidden) {
    explainOverlay.hidden = true;
    explainButton.textContent = "Grad-CAM'ı göster";
    return;
  }
  explainButton.disabled = true;
  showNotice("Grad-CAM ısı haritası hesaplanıyor…");
  try {
    const response = await fetch(`/api/explain/${encodeURIComponent(selectedDetectionId)}`);
    if (!response.ok) throw new Error(`Sunucu isteği başarısız (${response.status}).`);
    const blob = await response.blob();
    clearExplanation();
    explainObjectUrl = URL.createObjectURL(blob);
    explanationDetectionId = selectedDetectionId;
    explainOverlay.src = explainObjectUrl;
    explainOverlay.hidden = false;
    explainButton.textContent = "Grad-CAM'ı gizle";
    hideNotice();
  } catch (error) {
    showNotice(`Grad-CAM üretilemedi. ${error.message}`);
  } finally {
    explainButton.disabled = false;
  }
});

runInferenceButton.addEventListener("click", async () => {
  const record = images[imageIndex];
  if (!record) return;
  const currentImage = record.image;
  const params = new URLSearchParams({
    image: currentImage,
    confidence: confidence.value,
    model: inferenceModel.value,
  });
  runInferenceButton.disabled = true;
  showNotice("Seçili kare için model çıkarımı çalışıyor…");
  try {
    await fetchJson(`/api/infer?${params}`, { method: "POST" });
    hideNotice();
    selectedDetectionId = null;
    await Promise.all([loadMeta(), loadImages(), loadApprovedReports(), loadReviewSummary()]);
    await reloadGeoPoints();
    const updatedIndex = images.findIndex((item) => item.image === currentImage);
    if (updatedIndex >= 0) {
      imageIndex = updatedIndex;
      await renderImage();
    }
  } catch (error) {
    showNotice(`Çıkarım tamamlanamadı. ${error.message}`);
  } finally {
    runInferenceButton.disabled = false;
  }
});

resetInferenceButton.addEventListener("click", async () => {
  const record = images[imageIndex];
  if (!record || record.detection_source !== "model_inference") return;
  const currentImage = record.image;
  const params = new URLSearchParams({ image: currentImage });
  resetInferenceButton.disabled = true;
  try {
    await fetchJson(`/api/infer/reset?${params}`, { method: "POST" });
    selectedDetectionId = null;
    await Promise.all([loadMeta(), loadImages(), loadApprovedReports(), loadReviewSummary()]);
    await reloadGeoPoints();
    const restoredIndex = images.findIndex((item) => item.image === currentImage);
    if (restoredIndex >= 0) {
      imageIndex = restoredIndex;
      await renderImage();
    }
  } catch (error) {
    showNotice(`Kaydedilmiş sonuçlar yüklenemedi. ${error.message}`);
    resetInferenceButton.disabled = false;
  }
});

document.addEventListener("keydown", (event) => {
  if (event.altKey || event.ctrlKey || event.metaKey) return;
  if (["INPUT", "SELECT", "TEXTAREA"].includes(event.target?.tagName)) return;
  if (event.key === "Escape" && regionSelectionActive) {
    cancelRegionDraw();
  } else if (event.key === "ArrowLeft") {
    event.preventDefault();
    document.querySelector("#previous").click();
  } else if (event.key === "ArrowRight") {
    event.preventDefault();
    document.querySelector("#next").click();
  } else if (event.key.toLowerCase() === "a") {
    void saveReviewStatus("approved");
  } else if (event.key.toLowerCase() === "f") {
    void saveReviewStatus("false_positive");
  } else if (event.key.toLowerCase() === "p") {
    void saveReviewStatus("pending");
  }
});

window.addEventListener("resize", () => {
  if (images[imageIndex]) drawBoxes(images[imageIndex].detections);
});

async function initialize() {
  try {
    const auth = await fetchJson("/api/auth/me");
    if (!auth.authenticated) {
      showLogin();
      return;
    }
    confidenceValue.textContent = Number(confidence.value).toFixed(2);
    await startSession(auth.user);
  } catch (error) {
    showLogin(`Uygulama başlatılamadı. ${error.message}`);
  }
}

initialize();
