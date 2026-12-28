const reportForm = document.querySelector("#citizenReportForm");
const locationStatus = document.querySelector("#reportLocationStatus");
const reportMessage = document.querySelector("#citizenReportMessage");
const latitudeInput = document.querySelector("#reportLatitude");
const longitudeInput = document.querySelector("#reportLongitude");
const submitButton = document.querySelector("#submitCitizenReport");
const nearbyWarning = document.querySelector("#reportNearbyWarning");
const trackingForm = document.querySelector("#trackingForm");
const trackingInput = document.querySelector("#trackingCodeInput");
const trackingButton = document.querySelector("#trackingButton");
const trackingMessage = document.querySelector("#trackingMessage");
const trackingResult = document.querySelector("#trackingResult");
const DUZCE_MAP_BOUNDS = [[40.621751, 30.7781768], [41.1127282, 31.849856]];
const categoryLabels = {
  missing_ramp: "Rampa eksikliği",
  obstacle: "Kaldırımda geçiş engeli",
  surface_problem: "Bozuk kaldırım yüzeyi",
  inaccessible_facility: "Erişilemeyen tesis veya durak",
  other: "Diğer erişilebilirlik sorunu",
};
let reportMap = null;
let reportMarker = null;
let nearbyRequestId = 0;

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  }[char]));
}

function formatDistance(meters) {
  const value = Number(meters) || 0;
  return value < 1000 ? `${Math.round(value)} m` : `${(value / 1000).toFixed(1)} km`;
}

function normalizeTrackingCode(value) {
  return String(value ?? "").replace(/[^A-Za-z0-9]/g, "").toUpperCase();
}

function formatTrackingCode(value) {
  const clean = normalizeTrackingCode(value);
  return clean.length === 8 ? `${clean.slice(0, 4)}-${clean.slice(4)}` : clean;
}

function formatDate(seconds) {
  if (!seconds) return "";
  const date = new Date(Number(seconds) * 1000);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString("tr-TR", { year: "numeric", month: "long", day: "numeric" });
}

function publicStatusLabel(status, workOrderStatus) {
  if (status === "rejected") return "Uygun bulunmadı";
  if (status === "work_order_created") {
    if (workOrderStatus === "completed") return "Tamamlandı";
    if (workOrderStatus === "in_progress") return "İş emri oluşturuldu · Çalışma sürüyor";
    return "İş emri oluşturuldu";
  }
  return "İncelemede";
}

function hideNearbyWarning() {
  if (!nearbyWarning) return;
  nearbyWarning.hidden = true;
  nearbyWarning.textContent = "";
  nearbyWarning.className = "nearby-warning";
}

function renderNearbyWarning(nearby) {
  if (!nearbyWarning) return;
  const reports = nearby.reports ?? [];
  const frames = nearby.frames ?? { count: 0, nearest_m: null };
  const reportTotal = nearby.report_count ?? reports.length;
  const hasReports = reports.length > 0;
  const hasFrames = (frames.count ?? 0) > 0;
  if (!hasReports && !hasFrames) {
    hideNearbyWarning();
    return;
  }
  const parts = [];
  if (hasReports) {
    const extra = reportTotal > reports.length ? ` (en yakın ${reports.length} tanesi aşağıda)` : "";
    parts.push(`<p class="nearby-warning-title">Bu noktanın yakınında zaten ${reportTotal} bildirim var${extra}:</p>`);
    parts.push(`<ul class="nearby-warning-list">${reports.map((report) =>
      `<li>${escapeHtml(categoryLabels[report.category] ?? report.category)} · ${escapeHtml(formatDistance(report.distance_m))} uzakta · ${escapeHtml(publicStatusLabel(report.status, report.work_order_status))}</li>`
    ).join("")}</ul>`);
  }
  if (hasFrames) {
    parts.push(`<p class="nearby-warning-frames">Belediyenin sokak fotoğrafı arşivinde bu noktaya yakın kareler var: en yakın ${escapeHtml(formatDistance(frames.nearest_m))} uzakta, toplam ${frames.count} kare.</p>`);
  }
  if (hasReports) {
    parts.push('<p class="nearby-warning-note">Aynı sorunu tekrar bildirmek yerine mevcut bildirimin takibini yapabilirsiniz. Yine de yeni bilgi eklemek istiyorsanız bildiriminizi gönderebilirsiniz.</p>');
  }
  nearbyWarning.className = "nearby-warning";
  nearbyWarning.innerHTML = parts.join("");
  nearbyWarning.hidden = false;
}

async function checkNearby(latitude, longitude) {
  if (!nearbyWarning) return;
  const requestId = ++nearbyRequestId;
  nearbyWarning.className = "nearby-warning checking";
  nearbyWarning.textContent = "Yakın çevre kontrol ediliyor…";
  nearbyWarning.hidden = false;
  try {
    const params = new URLSearchParams({
      latitude: String(latitude),
      longitude: String(longitude),
    });
    const response = await fetch(`/api/citizen-reports/nearby?${params}`);
    if (!response.ok) throw new Error(`Yakın çevre kontrol edilemedi (${response.status}).`);
    const nearby = await response.json();
    if (requestId !== nearbyRequestId) return;
    renderNearbyWarning(nearby);
  } catch (error) {
    if (requestId !== nearbyRequestId) return;
    hideNearbyWarning();
  }
}

function setReportLocation(latitude, longitude) {
  latitudeInput.value = latitude.toFixed(7);
  longitudeInput.value = longitude.toFixed(7);
  const position = [latitude, longitude];
  if (reportMarker) reportMarker.setLatLng(position);
  else {
    reportMarker = window.L.marker(position, { draggable: true }).addTo(reportMap);
    reportMarker.on("dragend", () => {
      const selected = reportMarker.getLatLng();
      setReportLocation(selected.lat, selected.lng);
    });
  }
  reportMap.setView(position, Math.max(reportMap.getZoom(), 16));
  locationStatus.textContent = `Konum seçildi: ${latitude.toFixed(5)}, ${longitude.toFixed(5)}. İşaretçiyi sürükleyerek düzeltebilirsiniz.`;
  void checkNearby(latitude, longitude);
}

if (window.L) {
  reportMap = window.L.map("reportMap", {
    maxBounds: DUZCE_MAP_BOUNDS,
    maxBoundsViscosity: 1,
  }).fitBounds(DUZCE_MAP_BOUNDS);
  window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "&copy; OpenStreetMap contributors",
  }).addTo(reportMap);
  reportMap.on("click", (event) => {
    setReportLocation(event.latlng.lat, event.latlng.lng);
  });
} else {
  locationStatus.textContent = "Harita yüklenemedi. Sayfayı yenileyip tekrar deneyin.";
}

document.querySelector("#useReportLocation").addEventListener("click", () => {
  if (!reportMap) {
    locationStatus.textContent = "Harita kullanılamıyor. Sayfayı yenileyip tekrar deneyin.";
    return;
  }
  if (!navigator.geolocation) {
    locationStatus.textContent = "Bu tarayıcı konum almayı desteklemiyor. Haritada noktaya tıklayabilirsiniz.";
    return;
  }
  locationStatus.textContent = "Konum izni bekleniyor…";
  navigator.geolocation.getCurrentPosition(
    ({ coords }) => setReportLocation(coords.latitude, coords.longitude),
    (error) => {
      locationStatus.textContent = `Konum alınamadı: ${error.message}. Haritada noktaya tıklayabilirsiniz.`;
    },
    { enableHighAccuracy: true, timeout: 10000, maximumAge: 30000 },
  );
});

function readPhoto(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = () => reject(new Error("Fotoğraf okunamadı."));
    reader.readAsDataURL(file);
  });
}

reportForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  reportMessage.textContent = "";
  const photo = document.querySelector("#reportPhoto").files[0];
  if (!latitudeInput.value || !longitudeInput.value) {
    reportMessage.textContent = "Lütfen haritadan sorun konumunu seçin.";
    return;
  }
  if (!photo || photo.size > 5 * 1024 * 1024) {
    reportMessage.textContent = "En fazla 5 MB boyutunda bir fotoğraf seçin.";
    return;
  }
  if (!["image/jpeg", "image/png", "image/webp"].includes(photo.type)) {
    reportMessage.textContent = "Fotoğraf JPEG, PNG veya WebP biçiminde olmalıdır.";
    return;
  }

  submitButton.disabled = true;
  submitButton.textContent = "Bildirim gönderiliyor…";
  try {
    const response = await fetch("/api/citizen-reports", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        category: document.querySelector("#reportCategory").value,
        description: document.querySelector("#reportDescription").value,
        latitude: Number(latitudeInput.value),
        longitude: Number(longitudeInput.value),
        photo_data: await readPhoto(photo),
      }),
    });
    const result = await response.json();
    if (!response.ok) {
      throw new Error(result.detail ?? `Bildirim gönderilemedi (${response.status}).`);
    }
    reportForm.reset();
    latitudeInput.value = "";
    longitudeInput.value = "";
    reportMarker?.remove();
    reportMarker = null;
    locationStatus.textContent = "Haritada sorunun olduğu noktaya tıklayın veya konum izni verin.";
    nearbyRequestId += 1;
    hideNearbyWarning();
    const reference = result.id.slice(0, 8).toUpperCase();
    if (result.tracking_code) {
      const trackingCode = formatTrackingCode(result.tracking_code);
      reportMessage.textContent = `Bildiriminiz belediye ekibine iletildi. Referans numarası: ${reference}. Takip kodunuz: ${trackingCode} — “Bildirim takibi” bölümünden bu kodla durumu sorgulayabilirsiniz.`;
      trackingInput.value = trackingCode;
      await lookupTracking(result.tracking_code);
      trackingMessage.textContent = `Bildiriminiz iletildi. Takip kodunuzu not edin: ${trackingCode}`;
      location.hash = "takip";
    } else {
      reportMessage.textContent = `Bildiriminiz belediye ekibine iletildi. Referans numarası: ${reference}`;
    }
  } catch (error) {
    reportMessage.textContent = error.message;
  } finally {
    submitButton.disabled = false;
    submitButton.textContent = "Bildirimi gönder";
  }
});

function trackingView(tracked) {
  const status = tracked.status;
  const workOrderStatus = tracked.work_order_status;
  if (status === "rejected") {
    return {
      stage: -1,
      headline: "Uygun bulunmadı",
      detail: "Belediye incelemesi sonucunda bu bildirim için işlem başlatılmadı.",
      note: "",
    };
  }
  if (status === "work_order_created" && workOrderStatus === "completed") {
    return {
      stage: 2,
      headline: "Tamamlandı",
      detail: "Saha ekibi çalışmayı tamamladı.",
      note: "",
    };
  }
  if (status === "work_order_created") {
    return {
      stage: 1,
      headline: "İş emri oluşturuldu",
      detail: workOrderStatus === "in_progress"
        ? "Saha ekibi çalışmaya başladı."
        : "Bildiriminiz için saha ekibine iş emri oluşturuldu.",
      note: workOrderStatus === "in_progress" ? "Çalışma sürüyor" : "",
    };
  }
  return {
    stage: 0,
    headline: "İncelemede",
    detail: "Bildiriminiz belediye inceleme ekibinde; henüz iş emri oluşturulmadı.",
    note: "",
  };
}

function renderTrackingResult(tracked) {
  const view = trackingView(tracked);
  const steps = ["İncelemede", "İş emri oluşturuldu", "Tamamlandı"];
  const stepsHtml = view.stage < 0
    ? ""
    : `<ol class="tracking-steps" aria-label="Bildirim süreci">${steps.map((label, index) => {
      const stateClass = index < view.stage ? "done" : index === view.stage ? "current" : "todo";
      return `<li class="tracking-step ${stateClass}"><span class="tracking-step-dot" aria-hidden="true">${index + 1}</span><span>${escapeHtml(label)}</span></li>`;
    }).join("")}</ol>`;
  const noteLine = view.note ? `<p class="tracking-note">${escapeHtml(view.note)}</p>` : "";
  const categoryLabel = categoryLabels[tracked.category] ?? tracked.category ?? "";
  trackingResult.innerHTML = `
    <p class="tracking-code-line">Takip kodu: <strong>${escapeHtml(tracked.tracking_code_display)}</strong></p>
    <h3 class="tracking-headline tracking-${view.stage >= 0 ? `stage-${view.stage}` : "rejected"}">${escapeHtml(view.headline)}</h3>
    <p class="tracking-detail">${escapeHtml(view.detail)}</p>
    ${stepsHtml}
    ${noteLine}
    <p class="tracking-meta">${escapeHtml(categoryLabel)} · Bildirim tarihi: ${escapeHtml(formatDate(tracked.created_at))}${tracked.updated_at && tracked.updated_at !== tracked.created_at ? ` · Son güncelleme: ${escapeHtml(formatDate(tracked.updated_at))}` : ""}</p>`;
  trackingResult.hidden = false;
}

async function lookupTracking(rawCode) {
  const code = normalizeTrackingCode(rawCode);
  trackingMessage.textContent = "";
  trackingResult.hidden = true;
  trackingResult.innerHTML = "";
  if (code.length !== 8) {
    trackingMessage.textContent = "Takip kodu 8 karakter olmalıdır (ör. ABCD-EFGH).";
    return;
  }
  trackingButton.disabled = true;
  trackingButton.textContent = "Sorgulanıyor…";
  try {
    const response = await fetch(`/api/citizen-reports/track/${encodeURIComponent(code)}`);
    const result = await response.json().catch(() => null);
    if (!response.ok) {
      throw new Error(result?.detail ?? `Durum sorgulanamadı (${response.status}).`);
    }
    renderTrackingResult(result);
  } catch (error) {
    trackingMessage.textContent = error.message;
  } finally {
    trackingButton.disabled = false;
    trackingButton.textContent = "Durumu sorgula";
  }
}

trackingForm.addEventListener("submit", (event) => {
  event.preventDefault();
  void lookupTracking(trackingInput.value);
});

/* Bölümler: bildir, takip, yakınımda */

const problemStatusLabels = {
  confirmed: "Onaylandı, iş emri bekliyor",
  assigned: "İş emri açıldı",
  in_progress: "Çalışma sürüyor",
  completed: "Giderildi",
};
let nearbyMap = null;
let nearbyMarkers = null;
let nearbyProblems = [];
let nearbyPosition = null;

function showCitizenSection(name, focus = false) {
  const known = [...document.querySelectorAll("[data-citizen-section]")].map((item) => item.dataset.citizenSection);
  const current = known.includes(name) ? name : "bildir";
  for (const section of document.querySelectorAll("[data-citizen-section]")) {
    section.hidden = section.dataset.citizenSection !== current;
  }
  for (const link of document.querySelectorAll("[data-citizen-tab]")) {
    if (link.dataset.citizenTab === current) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  if (current === "bildir") reportMap?.invalidateSize();
  if (current === "yakinimda") void loadNearbyProblems();
  if (focus) {
    const heading = document.querySelector(`[data-citizen-section="${current}"] :is(h1, h2)`);
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: "auto" });
  }
}

function metersBetween(a, b) {
  const rad = Math.PI / 180;
  const x = (b.longitude - a.longitude) * rad * Math.cos(((a.latitude + b.latitude) / 2) * rad);
  const y = (b.latitude - a.latitude) * rad;
  return Math.hypot(x, y) * 6371000;
}

async function loadNearbyProblems() {
  const status = document.querySelector("#nearbyStatus");
  if (!nearbyMap && window.L) {
    nearbyMap = window.L.map("nearbyMap", { maxBounds: DUZCE_MAP_BOUNDS, maxBoundsViscosity: 1 }).fitBounds(DUZCE_MAP_BOUNDS);
    window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: "&copy; OpenStreetMap contributors",
    }).addTo(nearbyMap);
    nearbyMarkers = window.L.layerGroup().addTo(nearbyMap);
  }
  nearbyMap?.invalidateSize();
  try {
    const response = await fetch("/api/public/problems");
    if (!response.ok) throw new Error(`Liste yüklenemedi (${response.status}).`);
    nearbyProblems = await response.json();
    renderNearbyProblems();
    if (nearbyMap && nearbyProblems.length && !nearbyPosition) {
      nearbyMap.fitBounds(nearbyProblems.map((item) => [item.latitude, item.longitude]), { maxZoom: 15, padding: [30, 30] });
    }
  } catch (error) {
    status.textContent = error.message;
  }
}

function renderNearbyProblems() {
  const items = nearbyProblems.map((item) => ({
    ...item,
    distance: nearbyPosition ? metersBetween(nearbyPosition, item) : null,
  }));
  // Açık sorunlar önce; konum varsa en yakından başla.
  items.sort((a, b) => (a.status === "completed") - (b.status === "completed")
    || (a.distance ?? 0) - (b.distance ?? 0));
  const open = items.filter((item) => item.status !== "completed").length;
  document.querySelector("#nearbyStatus").textContent = items.length
    ? `${open} açık, ${items.length - open} giderilmiş sorun var.`
    : "Şu an onaylanmış bir sorun yok. Gördüğünüz bir sorunu “Sorun bildir” bölümünden gönderebilirsiniz.";
  nearbyMarkers?.clearLayers();
  for (const item of items) {
    if (!nearbyMarkers) break;
    window.L.circleMarker([item.latitude, item.longitude], {
      radius: 8,
      color: "#ffffff",
      weight: 2,
      fillColor: item.status === "completed" ? "#278267" : "#bd4d3e",
      fillOpacity: 0.95,
    }).bindPopup(`${escapeHtml(categoryLabels[item.category] ?? item.category)}<br>${escapeHtml(problemStatusLabels[item.status] ?? "")}`)
      .addTo(nearbyMarkers);
  }
  document.querySelector("#nearbyList").innerHTML = items.slice(0, 30).map((item) => {
    const facts = [
      item.district,
      item.distance === null ? "" : `${formatDistance(item.distance)} uzakta`,
      item.due_date ? `hedef ${item.due_date.split("-").reverse().join(".")}` : "",
    ].filter(Boolean).join(" · ");
    return `<li>
      <div><strong>${escapeHtml(categoryLabels[item.category] ?? item.category)}</strong><small>${escapeHtml(facts)}</small></div>
      <span class="status-pill status-${item.status === "completed" ? "completed" : "assigned"}">${escapeHtml(problemStatusLabels[item.status] ?? "")}</span>
      <a href="https://www.openstreetmap.org/?mlat=${item.latitude}&mlon=${item.longitude}#map=18/${item.latitude}/${item.longitude}" target="_blank" rel="noopener">Haritada aç</a>
    </li>`;
  }).join("");
}

document.querySelector("#nearbyLocate").addEventListener("click", () => {
  const status = document.querySelector("#nearbyStatus");
  if (!navigator.geolocation) {
    status.textContent = "Bu tarayıcı konum almayı desteklemiyor.";
    return;
  }
  status.textContent = "Konum izni bekleniyor…";
  navigator.geolocation.getCurrentPosition(({ coords }) => {
    nearbyPosition = { latitude: coords.latitude, longitude: coords.longitude };
    renderNearbyProblems();
    nearbyMap?.setView([coords.latitude, coords.longitude], 15);
  }, () => {
    renderNearbyProblems();
    status.textContent = `Konum alınamadı. ${status.textContent}`;
  }, { enableHighAccuracy: true, timeout: 10000, maximumAge: 30000 });
});

window.addEventListener("hashchange", () => showCitizenSection(location.hash.slice(1), true));
showCitizenSection(location.hash.slice(1));
