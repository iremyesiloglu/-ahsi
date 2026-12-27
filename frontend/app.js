const CONFIDENCE = "0.10";
const DUZCE_MAP_BOUNDS = [[40.621751, 30.7781768], [41.1127282, 31.849856]];
const GALLERY_PAGE_SIZE = 24;
const POINT_RADIUS_METERS = 300;
const POINT_MIN_ZOOM = 14;
const galleryFilterLabels = {
  all: "Tümü",
  findings: "Bulgu içerenler",
  analyzed: "Analiz edilenler",
  pending: "Bekleyenler",
};

const classLabels = {
  curb_ramp: "Erişilebilir rampa",
  missing_ramp: "Rampa eksikliği",
  obstacle: "Geçiş engeli",
  surface_problem: "Bozuk yüzey",
};

const colors = {
  curb_ramp: "#278267",
  missing_ramp: "#bd4d3e",
  obstacle: "#b67524",
  surface_problem: "#7354a5",
};

const impactLabels = {
  high: "Yüksek etki",
  medium: "Orta etki",
  info: "Bilgi / olumlu",
};

const findingStateLabels = {
  pending: "İnceleme bekliyor",
  approved: "Onaylandı · iş emri bekliyor",
  ordered: "İş emrinde",
  eliminated: "Elendi",
};

const reasonLabels = {
  wrong_class: "Yanlış sınıf",
  misaligned_box: "Kutu konumu hatalı",
  background_shadow: "Arka plan / gölge",
  other: "Diğer",
};

const workOrderStatusLabels = {
  assigned: "Atandı",
  in_progress: "Çalışma sürüyor",
  completed: "Tamamlandı",
};

const workOrderPriorityLabels = {
  normal: "Normal",
  urgent: "Acil",
};

const workOrderDepartments = ["Fen İşleri", "Ulaşım", "Park ve Bahçeler"];

const suggestedDepartmentByCategory = {
  missing_ramp: "Fen İşleri",
  obstacle: "Ulaşım",
  surface_problem: "Fen İşleri",
  inaccessible_facility: "Park ve Bahçeler",
  other: "Fen İşleri",
};

const citizenCategoryLabels = {
  missing_ramp: "Rampa eksikliği",
  obstacle: "Kaldırımda geçiş engeli",
  surface_problem: "Bozuk kaldırım yüzeyi",
  inaccessible_facility: "Erişilemeyen tesis veya durak",
  other: "Diğer erişilebilirlik sorunu",
};

const citizenReportStatusLabels = {
  new: "Yeni",
  under_review: "İncelemede",
  work_order_created: "İş emri oluşturuldu",
  rejected: "Uygun bulunmadı",
};

const verificationVerdictLabels = {
  resolved: "Sorun giderildi",
  ongoing: "Sorun devam ediyor",
};

const samplingCategoryLabels = {
  health: "Sağlık tesisi yakını",
  transit: "Toplu taşıma durağı yakını",
  public_services: "Kamu hizmeti yakını",
  parks: "Park yakını",
  social: "Sosyal tesis / dernek yakını",
  schools: "Okul / anaokulu yakını",
  worship: "İbadet yeri yakını",
  shopping: "Pazar / alışveriş yakını",
  sport: "Spor / oyun alanı yakını",
  accessible_facilities: "Erişilebilir tesis yakını",
  crossings: "Yaya geçidi yakını",
  report_hotspots: "Vatandaş bildirimi yoğun bölge",
};

const state = {
  user: null,
  map: null,
  geoPoints: [],
  overview: null,
  districts: [],
  markers: [],
  selectedDistrict: "",
  selectedCategory: "",
  districtLayers: new Map(),
  regionBounds: null,
  regionPoint: null,
  regionRect: null,
  draftRect: null,
  draftStart: null,
  drawing: false,
  records: [],
  openRecord: null,
  findings: [],
  queueFilter: "queue",
  selectedImage: null,
  selectedFindingId: null,
  reviewFeedback: "",
  reviewBusy: false,
  workOrders: [],
  orderFilter: "all",
  citizenReports: [],
  reportFilter: "all",
  analyzing: false,
  frameAnalyzing: null,
  ignoreMarkerUntil: 0,
  galleryFilter: "all",
  gallerySort: "recommended",
  gallerySearch: "",
  galleryVisible: GALLERY_PAGE_SIZE,
  galleryItems: [],
  revealedImages: new Set(),
  reviewOrigin: "map",
  boxesVisible: true,
  placeResults: [],
  placeSearchBusy: false,
  placeQuery: null,
  placePin: null,
  placeRequestId: 0,
  verifyOrderId: null,
  verificationErrors: {},
  verificationBusy: false,
};

const $ = (selector) => document.querySelector(selector);
const $$ = (selector) => [...document.querySelectorAll(selector)];

let noticeTimer = null;

function showNotice(message) {
  const notice = $("#appNotice");
  notice.textContent = message;
  // Açık pencerelerin de üstünde görünsün diye her seferinde en üst katmana alınır.
  notice.hidePopover();
  notice.showPopover();
  window.clearTimeout(noticeTimer);
  noticeTimer = window.setTimeout(() => notice.hidePopover(), 5500);
}

function hideNotice() {
  window.clearTimeout(noticeTimer);
  $("#appNotice").hidePopover();
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
  })[character]);
}

function canManage() {
  return state.user?.role === "admin" || state.user?.role === "reviewer";
}

async function fetchJson(url, options) {
  const response = await fetch(url, options);
  if (!response.ok) {
    if (response.status === 401 && state.user) {
      showLogin("Oturum süreniz doldu; yeniden giriş yapın.");
    }
    const result = await response.json().catch(() => null);
    throw new Error(result?.detail ?? `Sunucu isteği başarısız (${response.status}).`);
  }
  return response.json();
}

function boundsParam(bounds) {
  const southWest = bounds.getSouthWest();
  const northEast = bounds.getNorthEast();
  return [southWest.lng, southWest.lat, northEast.lng, northEast.lat].join(",");
}

function hasSelection() {
  return Boolean(state.selectedDistrict || state.selectedCategory || state.regionBounds);
}

function pointInSelection(point) {
  if (state.selectedDistrict && point.district !== state.selectedDistrict) return false;
  if (state.selectedCategory && point.sampling_category !== state.selectedCategory) return false;
  if (state.regionBounds && !state.regionBounds.contains([point.latitude, point.longitude])) return false;
  return true;
}

function appendSelectionParams(params) {
  if (state.selectedDistrict) params.set("district", state.selectedDistrict);
  if (state.selectedCategory) params.set("category", state.selectedCategory);
  if (state.regionBounds) params.set("bbox", boundsParam(state.regionBounds));
  return params;
}

function selectionLabel() {
  let label = state.selectedDistrict || "Tüm Düzce";
  if (state.regionPoint) label = "Seçilen noktanın çevresi";
  else if (state.regionBounds) label = "Çizilen alan";
  if (state.selectedCategory) {
    label += ` · ${samplingCategoryLabels[state.selectedCategory] ?? state.selectedCategory}`;
  }
  return label;
}

/* Görünümler: harita, bulgular, iş emirleri */

function openScreen() {
  const screen = $("#placeScreen");
  if (!screen.open) screen.showModal();
  screen.scrollTop = 0;
}

function closeScreen() {
  if (!$("#placeScreen").open) return;
  $("#placeScreen").close();
  resetScreen();
}

function resetScreen() {
  state.reviewOrigin = "map";
  $("#closeScreen").textContent = "✕ Haritaya dön";
  closeReview();
  renderGallery();
}

function showView(name) {
  closeScreen();
  $("#appMain").dataset.view = name;
  for (const button of $$("[data-view-tab]")) {
    if (button.dataset.viewTab === name) button.setAttribute("aria-current", "page");
    else button.removeAttribute("aria-current");
  }
  if (name === "map") state.map?.invalidateSize();
}

function closeReview() {
  state.selectedImage = null;
  state.selectedFindingId = null;
  state.openRecord = null;
  state.reviewFeedback = "";
  $("#reviewSection").hidden = true;
  syncGalleryActive();
}

function formatDueDate(value) {
  if (!value) return "Belirtilmedi";
  const [year, month, day] = String(value).split("-");
  return year && month && day ? `${day}.${month}.${year}` : String(value);
}

/* Oturum */

function showLogin(message = "") {
  closeViewer();
  state.user = null;
  state.selectedDistrict = "";
  state.selectedCategory = "";
  removeDistrictLayers();
  state.regionBounds = null;
  state.regionPoint = null;
  state.regionRect?.remove();
  state.regionRect = null;
  showView("map");
  $("#districtSelect").value = "";
  $("#categorySelect").value = "";
  state.draftRect?.remove();
  state.draftRect = null;
  state.draftStart = null;
  state.drawing = false;
  state.records = [];
  state.openRecord = null;
  state.findings = [];
  state.selectedImage = null;
  state.selectedFindingId = null;
  state.reviewFeedback = "";
  state.reviewBusy = false;
  state.workOrders = [];
  state.citizenReports = [];
  state.reportFilter = "all";
  state.queueFilter = "queue";
  state.orderFilter = "all";
  state.analyzing = false;
  state.frameAnalyzing = null;
  state.galleryFilter = "all";
  state.gallerySort = "recommended";
  state.gallerySearch = "";
  state.galleryVisible = GALLERY_PAGE_SIZE;
  state.galleryItems = [];
  state.revealedImages.clear();
  state.reviewOrigin = "map";
  state.boxesVisible = true;
  resetPlaceSearch();
  clearMarkers();
  $("#gallerySearch").value = "";
  $("#gallerySort").value = "recommended";
  $("#galleryGrid").innerHTML = "";
  $("#gallerySummary").textContent = "";
  $("#gallerySection").hidden = true;
  $("#galleryMore").hidden = true;
  if (state.map) setDrawing(false);
  hideNotice();
  $("#reviewSection").hidden = true;
  $("#analyzeRegion").hidden = true;
  $("#clearMapRegion").hidden = true;
  $("#mapResult").textContent = "";
  $("#priorityFindingList").innerHTML = "";
  $("#workOrderList").innerHTML = "";
  $("#citizenReportList").innerHTML = "";
  $("#mapStatus").textContent = "Harita yükleniyor…";
  $("#appHeader").hidden = true;
  $("#appMain").hidden = true;
  $("#loginScreen").hidden = false;
  $("#loginError").textContent = message;
}

function photoButton(src, title, imageHtml, image = "") {
  const label = title ? `${title}: fotoğrafı büyüt` : "Fotoğrafı büyüt";
  return `<button type="button" class="photo-button" data-viewer-src="${escapeHtml(src)}" data-viewer-title="${escapeHtml(title)}" data-viewer-image="${escapeHtml(image)}" aria-label="${escapeHtml(label)}">${imageHtml}</button>`;
}

/* Durum özeti */

async function loadOverview() {
  try {
    state.overview = await fetchJson("/api/overview");
  } catch {
    return;
  }
  renderOverview();
}

function renderOverview() {
  const overview = state.overview;
  if (!overview) return;
  const { findings, work_orders: orders, citizen_reports: reports } = overview;
  const setBadge = (selector, count, title) => {
    const badge = $(selector);
    badge.hidden = !count;
    badge.textContent = count;
    badge.title = title;
  };
  setBadge(
    "#findingsBadge",
    findings.pending + findings.approved_waiting,
    `${findings.pending} inceleme bekliyor · ${findings.approved_waiting} iş emri bekliyor`,
  );
  setBadge(
    "#ordersBadge",
    orders.open,
    `${orders.open} açık iş emri${orders.overdue ? ` (${orders.overdue} gecikmiş)` : ""}`,
  );
  setBadge("#reportsBadge", reports.new, `${reports.new} yeni vatandaş bildirimi`);
}

async function startSession(user) {
  state.user = user;
  $("#loginScreen").hidden = true;
  $("#appHeader").hidden = false;
  $("#appMain").hidden = false;
  const roleLabels = { admin: "Yönetici", reviewer: "İncelemeci", viewer: "Salt okunur" };
  $("#currentUser").textContent = `${user.username} · ${roleLabels[user.role] ?? user.role}`;
  initMap();
  try {
    await loadDistricts();
    await loadWorkOrders();
    await loadCitizenReports();
    await loadGeoPoints();
    await loadRecords();
    await loadOverview();
    renderMapStatus();
  } catch (error) {
    showNotice(`Veriler yüklenemedi. ${error.message}`);
  }
  updateAnalyzeButton();
  window.setTimeout(() => state.map?.invalidateSize(), 0);
}

/* Harita ve alan seçimi */

function initMap() {
  if (!window.L) return;
  if (state.map) {
    state.map.invalidateSize();
    return;
  }
  state.map = window.L.map("routeMap", {
    maxBounds: DUZCE_MAP_BOUNDS,
    maxBoundsViscosity: 1,
  }).fitBounds(DUZCE_MAP_BOUNDS);
  window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    attribution: "&copy; OpenStreetMap contributors",
  }).addTo(state.map);
  state.map.on("click", (event) => selectMapPoint(event.latlng));
  const container = state.map.getContainer();
  container.addEventListener("pointerdown", beginDraw);
  window.addEventListener("pointermove", updateDraw);
  window.addEventListener("pointerup", finishDraw);
  window.addEventListener("pointercancel", cancelDraw);
}

async function loadDistricts() {
  const select = $("#districtSelect");
  try {
    state.districts = await fetchJson("/api/districts");
  } catch {
    state.districts = [];
  }
  const options = state.districts.map((item) =>
    `<option value="${escapeHtml(item.district)}">${escapeHtml(item.district)} (${item.image_count} kare)</option>`
  );
  select.innerHTML = `<option value="">Tüm Düzce</option>${options.join("")}`;
  select.value = state.selectedDistrict;
  drawDistricts();
}

function removeDistrictLayers() {
  for (const layer of state.districtLayers.values()) layer.remove();
  state.districtLayers.clear();
}

function drawDistricts() {
  removeDistrictLayers();
  if (!state.map || !window.L) return;
  for (const district of state.districts) {
    if (!district.geometry) continue;
    const layer = window.L.geoJSON(district.geometry, { bubblingMouseEvents: false })
      .bindTooltip(
        `${escapeHtml(district.district)} · ${district.image_count} görsel`,
        { sticky: true, className: "district-tooltip" },
      )
      .on("click", (event) => {
        if (district.district === state.selectedDistrict) {
          selectMapPoint(event.latlng);
        } else if (mapClickAllowed()) {
          $("#districtSelect").value = district.district;
          applyDistrictSelection(district.district);
          openScreen();
        }
      })
      .addTo(state.map);
    state.districtLayers.set(district.district, layer);
  }
  styleDistricts();
}

function styleDistricts() {
  for (const [name, layer] of state.districtLayers) {
    const selected = name === state.selectedDistrict;
    layer.setStyle({
      color: "#176b67",
      weight: selected ? 3 : 1.5,
      dashArray: selected ? null : "5 4",
      fillColor: "#176b67",
      fillOpacity: selected ? 0.05 : 0.12,
    });
    layer.bringToBack();
  }
}

function mapClickAllowed() {
  return !state.drawing && Date.now() >= state.ignoreMarkerUntil;
}

function clearRegionShape() {
  removeDraft();
  state.regionRect?.remove();
  state.regionRect = null;
  state.regionBounds = null;
  state.regionPoint = null;
}

function selectMapPoint(latlng, district = state.selectedDistrict, { open = true } = {}) {
  if (!mapClickAllowed()) return;
  clearRegionShape();
  state.selectedDistrict = district;
  $("#districtSelect").value = district;
  state.regionPoint = latlng;
  state.regionBounds = window.L.latLng(latlng).toBounds(POINT_RADIUS_METERS * 2);
  state.regionRect = window.L.rectangle(state.regionBounds, {
    interactive: false,
    color: "#d9480f",
    weight: 2,
    fillOpacity: 0.08,
  }).addTo(state.map);
  if (state.map.getZoom() < POINT_MIN_ZOOM) state.map.setView(latlng, POINT_MIN_ZOOM + 1);
  void applySelectionChange();
  if (open) openScreen();
}

function resetAreaView() {
  state.queueFilter = "queue";
  state.galleryVisible = GALLERY_PAGE_SIZE;
  $("#mapResult").textContent = "";
  closeReview();
}

function renderMapStatus() {
  const status = $("#mapStatus");
  if (!state.map) {
    status.textContent = "Harita yüklenemedi. Listeden ilçe seçerek devam edebilirsiniz.";
    return;
  }
  if (!hasSelection()) {
    status.textContent = "Haritada bir ilçeye tıklayın; görselleri ayrı bir ekranda açılır.";
    return;
  }
  const count = state.geoPoints.filter((point) => point.kind !== "citizen_report" && pointInSelection(point)).length;
  let hint = "";
  if (state.regionPoint) hint = ` Yaklaşık ${POINT_RADIUS_METERS} m çevresi gösteriliyor; başka bir nokta da seçebilirsiniz.`;
  else if (state.selectedDistrict && !state.regionBounds) hint = " Yalnızca bir yerin görselleri için haritada o noktaya tıklayın.";
  status.textContent = `${selectionLabel()}: ${count} görsel.${hint}`;
}

async function applySelectionChange() {
  resetAreaView();
  styleDistricts();
  renderGeoPoints();
  renderGallery();
  renderMapStatus();
  updateAnalyzeButton();
  renderWorkOrders();
  try {
    await loadRecords();
  } catch (error) {
    showNotice(`Seçimin verileri yüklenemedi. ${error.message}`);
  }
}

function applyDistrictSelection(districtName) {
  clearRegionShape();
  state.selectedDistrict = districtName;
  const district = state.districts.find((item) => item.district === districtName);
  if (district) {
    const [west, south, east, north] = district.bounds;
    state.map?.fitBounds([[south, west], [north, east]], { padding: [12, 12] });
  } else {
    state.map?.fitBounds(DUZCE_MAP_BOUNDS);
  }
  void applySelectionChange();
}

function applyCategorySelection(categoryName) {
  state.selectedCategory = categoryName;
  void applySelectionChange();
}

function clearMarkers() {
  for (const marker of state.markers) marker.remove();
  state.markers = [];
}

function pointColor(point) {
  if (point.kind === "citizen_report") return "#176bdb";
  if (point.analysis_status === "not_analyzed") return "#536273";
  if (point.approved_problem_count) return "#bd4d3e";
  if (point.pending_problem_count) return "#b67524";
  return "#278267";
}

function renderGeoPoints() {
  if (!state.map) return;
  clearMarkers();
  // Seçilen noktanın dışındakiler de görünür kalır ki yeni bir nokta seçilebilsin.
  const points = state.geoPoints.filter((point) =>
    (!state.selectedDistrict || point.district === state.selectedDistrict)
    && (!state.selectedCategory || point.sampling_category === state.selectedCategory));
  state.markers = points.map((point) => {
    const color = pointColor(point);
    const inside = pointInSelection(point);
    const marker = window.L.circleMarker([point.latitude, point.longitude], {
      radius: 6,
      color: "#ffffff",
      fillColor: color,
      fillOpacity: inside ? 0.95 : 0.35,
      opacity: inside ? 1 : 0.5,
      weight: 1.5,
      bubblingMouseEvents: false,
    }).addTo(state.map);
    if (point.kind === "citizen_report") {
      marker.bindPopup(
        `Vatandaş bildirimi · ${escapeHtml(citizenCategoryLabels[point.category] ?? point.category)}<br>` +
        `${escapeHtml(citizenReportStatusLabels[point.analysis_status] ?? point.analysis_status)}<br>` +
        "İncelemek için tıklayın",
      );
    } else {
      const thumbUrl = `/api/thumbnail?image=${encodeURIComponent(point.image)}&w=320`;
      marker.bindTooltip(
        `<div class="map-tooltip">` +
          `<img src="${thumbUrl}" alt="">` +
          `<span>Çevresindeki görseller için tıklayın</span>` +
        `</div>`,
        {
          direction: "auto",
          offset: [14, 0],
          opacity: 1,
          className: "map-photo-tooltip",
          sticky: true,
        },
      );
    }
    marker.on("click", () => {
      marker.closeTooltip();
      if (!mapClickAllowed()) return;
      if (point.kind === "citizen_report") void openCitizenReport(point.report_id);
      else selectMapPoint(window.L.latLng(point.latitude, point.longitude), point.district || "");
    });
    return marker;
  });
}

function updateAnalyzeButton() {
  const button = $("#analyzeRegion");
  $("#clearMapRegion").hidden = !hasSelection();
  $("#openScreen").hidden = !hasSelection();
  const pending = hasSelection()
    ? state.geoPoints.filter((point) =>
        point.kind !== "citizen_report"
        && point.analysis_status === "not_analyzed"
        && pointInSelection(point)
      ).length
    : 0;
  button.hidden = !state.analyzing && (!pending || !canManage());
  button.disabled = state.analyzing || Boolean(state.frameAnalyzing);
  button.textContent = state.analyzing ? "Analiz ediliyor…" : `Bekleyen ${pending} görseli analiz et`;
}

function setDrawing(enabled) {
  state.drawing = enabled;
  const button = $("#selectMapRegion");
  button.setAttribute("aria-pressed", String(enabled));
  button.textContent = enabled ? "Çizimi iptal et" : "Alan çiz";
  if (state.map) {
    state.map.getContainer().classList.toggle("region-selection-active", enabled);
    if (enabled) state.map.dragging.disable();
    else state.map.dragging.enable();
  }
  if (enabled) {
    $("#mapStatus").textContent =
      "Haritada sol tuşla sürükleyerek dikdörtgen bir alan çizin. İptal için Esc tuşuna basın.";
  }
}

function beginDraw(event) {
  if (!state.drawing || !state.map || !event.isPrimary || event.button !== 0) return;
  if (event.target.closest?.(".leaflet-control")) return;
  event.preventDefault();
  const container = state.map.getContainer();
  try {
    container.setPointerCapture(event.pointerId);
  } catch {
    // Pointer capture is optional; window-level listeners still track the drag.
  }
  state.map.dragging.disable();
  state.draftStart = state.map.mouseEventToLatLng(event);
  state.draftRect?.remove();
  state.draftRect = window.L.rectangle([state.draftStart, state.draftStart], {
    interactive: false,
    color: "#d9480f",
    weight: 2,
    fillOpacity: 0.08,
  }).addTo(state.map);
}

function updateDraw(event) {
  if (!state.drawing || !state.draftRect) return;
  const end = state.map.mouseEventToLatLng(event);
  state.draftRect.setBounds(window.L.latLngBounds(state.draftStart, end));
}

function removeDraft() {
  state.draftRect?.remove();
  state.draftRect = null;
  state.draftStart = null;
  if (state.drawing) setDrawing(false);
}

function cancelDraw() {
  if (!state.draftRect) {
    if (state.drawing) {
      setDrawing(false);
      renderMapStatus();
    }
    return;
  }
  removeDraft();
  renderMapStatus();
}

function finishDraw(event) {
  if (!state.drawing || !state.draftRect) return;
  updateDraw(event);
  const rect = state.draftRect;
  state.draftRect = null;
  state.draftStart = null;
  setDrawing(false);
  const bounds = rect.getBounds();
  if (bounds.getNorth() - bounds.getSouth() < 0.00005
      || bounds.getEast() - bounds.getWest() < 0.00005) {
    rect.remove();
    $("#mapStatus").textContent = "Alan çok küçük kaldı. Haritada daha geniş bir dikdörtgen çizin.";
    return;
  }
  state.regionRect?.remove();
  state.regionBounds = bounds;
  state.regionPoint = null;
  state.regionRect = rect;
  // Çizimi bitiren tıklama ayrıca nokta seçimi sayılmasın.
  state.ignoreMarkerUntil = Date.now() + 350;
  void applySelectionChange();
  openScreen();
}

function clearRegion() {
  resetPlaceSearch();
  state.selectedCategory = "";
  $("#districtSelect").value = "";
  $("#categorySelect").value = "";
  state.galleryFilter = "all";
  state.gallerySort = "recommended";
  state.gallerySearch = "";
  $("#gallerySearch").value = "";
  $("#gallerySort").value = "recommended";
  applyDistrictSelection("");
}

/* Veri yükleme */

async function loadGeoPoints() {
  state.geoPoints = await fetchJson("/api/geo-images");
  renderGeoPoints();
  renderGallery();
  renderMapStatus();
  updateAnalyzeButton();
  void loadOverview();
}

async function loadRecords() {
  const params = new URLSearchParams({
    class_name: "Tümü",
    confidence: CONFIDENCE,
    review_status: "all",
    accessibility_impact: "all",
  });
  appendSelectionParams(params);
  state.records = await fetchJson(`/api/images?${params}`);

  if (state.selectedImage) {
    const inRegion = state.records.find((record) => record.image === state.selectedImage);
    state.openRecord = inRegion ?? await fetchRecordOutsideRegion(state.selectedImage);
    if (!state.openRecord) {
      state.selectedImage = null;
      state.selectedFindingId = null;
      $("#reviewSection").hidden = true;
    }
  } else {
    state.openRecord = null;
  }

  refreshFindings();
  renderFindings();
}

async function fetchRecordOutsideRegion(image) {
  try {
    const params = new URLSearchParams({
      class_name: "Tümü",
      confidence: CONFIDENCE,
      review_status: "all",
      accessibility_impact: "all",
    });
    const records = await fetchJson(`/api/images?${params}`);
    return records.find((record) => record.image === image) ?? null;
  } catch {
    return null;
  }
}

function getReviewRecord() {
  return state.records.find((record) => record.image === state.selectedImage)
    ?? (state.openRecord?.image === state.selectedImage ? state.openRecord : null);
}

/* Görsel seçici (galeri) */

function normalizeSearch(value) {
  return String(value ?? "").toLocaleLowerCase("tr-TR");
}

function buildGalleryItems() {
  const base = state.geoPoints
    .filter((point) => point.kind !== "citizen_report" && pointInSelection(point))
    .map((point, index) => {
      const pending = Number(point.pending_problem_count ?? 0);
      const approved = Number(point.approved_problem_count ?? 0);
      const notAnalyzed = point.analysis_status === "not_analyzed";
      return {
        ...point,
        index,
        imageName: (point.image || "").split("/").pop(),
        pendingCount: pending,
        approvedCount: approved,
        findingCount: pending + approved,
        notAnalyzed,
        analyzed: !notAnalyzed,
      };
    });

  const counts = {
    all: base.length,
    findings: base.filter((item) => item.findingCount > 0).length,
    analyzed: base.filter((item) => item.analyzed).length,
    pending: base.filter((item) => item.notAnalyzed).length,
  };

  const filter = galleryFilterLabels[state.galleryFilter] ? state.galleryFilter : "all";
  state.galleryFilter = filter;
  const search = normalizeSearch(state.gallerySearch.trim());
  const filtered = base
    .filter((item) => {
      if (filter === "findings") return item.findingCount > 0;
      if (filter === "analyzed") return item.analyzed;
      if (filter === "pending") return item.notAnalyzed;
      return true;
    })
    .filter((item) => {
      if (!search) return true;
      const haystack = normalizeSearch([
        item.imageName,
        item.district || "",
        samplingCategoryLabels[item.sampling_category] ?? item.sampling_category ?? "",
      ].join(" "));
      return haystack.includes(search);
    });

  if (state.gallerySort === "findings") {
    filtered.sort((a, b) =>
      b.findingCount - a.findingCount
      || b.approvedCount - a.approvedCount
      || a.index - b.index);
  } else if (state.gallerySort === "captured") {
    filtered.sort((a, b) =>
      Number(b.captured_at ?? 0) - Number(a.captured_at ?? 0)
      || a.index - b.index);
  } else {
    if (state.regionPoint) {
      const { lat, lng } = state.regionPoint;
      const distance = (item) => distanceMeters(lat, lng, item.latitude, item.longitude);
      filtered.sort((a, b) => distance(a) - distance(b));
      return { items: filtered, counts, total: base.length };
    }
    const rank = (item) => (item.findingCount > 0 ? 0 : item.analyzed ? 1 : 2);
    filtered.sort((a, b) =>
      rank(a) - rank(b)
      || b.findingCount - a.findingCount
      || a.index - b.index);
  }

  return { items: filtered, counts, total: base.length };
}

function galleryBadge(item) {
  if (item.notAnalyzed) return { cls: "waiting", label: "Analiz bekliyor", title: "" };
  if (item.findingCount) {
    const detail = [];
    if (item.pendingCount) detail.push(`${item.pendingCount} incelenecek`);
    if (item.approvedCount) detail.push(`${item.approvedCount} onaylı`);
    return {
      cls: item.approvedCount ? "approved" : "pending",
      label: `${item.findingCount} bulgu`,
      title: detail.join(" · "),
    };
  }
  return { cls: "clear", label: "Bulgu yok", title: "" };
}

function renderGalleryCard(item) {
  const badge = galleryBadge(item);
  const active = item.image === state.selectedImage;
  const district = item.district || "Düzce";
  const category = item.sampling_category
    ? (samplingCategoryLabels[item.sampling_category] ?? item.sampling_category)
    : "";
  const thumbUrl = `/api/thumbnail?image=${encodeURIComponent(item.image)}&w=480`;
  const title = badge.title ? ` title="${escapeHtml(badge.title)}"` : "";
  return `
    <button type="button" class="gallery-card${active ? " active" : ""}" data-gallery-image="${escapeHtml(item.image)}" aria-pressed="${active}">
      <span class="gallery-thumb">
        <img src="${thumbUrl}" alt="${escapeHtml(`${district} ${category} sokak görseli`)}" loading="lazy" decoding="async">
        ${badge.cls === "clear" ? "" : `<span class="gallery-badge badge-${badge.cls}"${title}>${escapeHtml(badge.label)}</span>`}
      </span>
      <span class="gallery-card-body">
        <strong>${escapeHtml(category || district)}</strong>
      </span>
    </button>`;
}

function syncGalleryActive() {
  for (const card of $$("#galleryGrid [data-gallery-image]")) {
    const active = card.dataset.galleryImage === state.selectedImage;
    card.classList.toggle("active", active);
    card.setAttribute("aria-pressed", String(active));
  }
}

function nearestImagePoint() {
  if (!state.regionPoint) return null;
  const { lat, lng } = state.regionPoint;
  return state.geoPoints
    .filter((point) => point.kind !== "citizen_report"
      && (!state.selectedCategory || point.sampling_category === state.selectedCategory))
    .map((point) => ({ ...point, distance: distanceMeters(lat, lng, point.latitude, point.longitude) }))
    .sort((a, b) => a.distance - b.distance)[0] ?? null;
}

function renderGallery() {
  $("#gallerySection").hidden = !hasSelection();
  if (!hasSelection()) {
    $("#galleryGrid").innerHTML = "";
    state.galleryItems = [];
    return;
  }
  const { items, counts, total } = buildGalleryItems();
  state.galleryItems = items;
  const filterLabels = { all: "Tümü", findings: "Bulgu içerenler", analyzed: "Analiz edilenler", pending: "Bekleyenler" };
  for (const button of $$("#galleryFilterTabs [data-gallery-filter]")) {
    const key = button.dataset.galleryFilter;
    button.textContent = `${filterLabels[key]} (${counts[key] ?? 0})`;
    const active = key === state.galleryFilter;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  }
  if ($("#gallerySort").value !== state.gallerySort) $("#gallerySort").value = state.gallerySort;

  const shown = Math.min(state.galleryVisible, items.length);
  if ($("#reviewSection").hidden) $("#galleryTitle").textContent = selectionLabel();
  $("#gallerySummary").textContent = items.length === total
    ? `${total} görsel`
    : `${total} görselden filtreye uyan ${items.length} tanesi`;
  $("#downloadAreaSummary").hidden = !total;

  const grid = $("#galleryGrid");
  if (!items.length) {
    const message = total
      ? "Bu filtreye veya aramaya uygun kare yok. Farklı bir filtre seçin ya da aramayı temizleyin."
      : "Burada sokak görseli yok. Haritada başka bir ilçe veya nokta seçin.";
    const nearest = total ? null : nearestImagePoint();
    const nearestHtml = nearest
      ? `<button class="button-secondary" type="button" data-goto-nearest>En yakın görsellere git (${formatDistance(nearest.distance)})</button>`
      : "";
    grid.innerHTML = `<div class="empty-state"><p>${escapeHtml(message)}</p>${nearestHtml}</div>`;
  } else {
    grid.innerHTML = items.slice(0, shown).map(renderGalleryCard).join("");
  }
  const moreButton = $("#galleryMore");
  moreButton.hidden = shown >= items.length;
  moreButton.textContent = `Daha fazla göster (${shown} / ${items.length})`;
}

/* Bulgu kuyruğu */

function orderForFinding(detectionId) {
  return state.workOrders.find((order) => order.detection_id === detectionId);
}

function findingState(detection) {
  if (orderForFinding(detection.id)) return "ordered";
  if (detection.review_status === "false_positive") return "eliminated";
  if (detection.review_status === "approved") return "approved";
  return "pending";
}

function buildFindings() {
  const impactRank = { high: 0, medium: 1, info: 2 };
  const stateRank = { pending: 0, approved: 1, ordered: 2, eliminated: 3 };
  return state.records
    .flatMap((record) => record.detections
      .filter((detection) => detection.class_id !== 0)
      .map((detection) => ({
        ...detection,
        image: record.image,
        imageName: (record.image || "").split("/").pop(),
        reasonCode: detection.reason_code ?? "",
        queueState: findingState(detection),
      })))
    .sort((a, b) =>
      (impactRank[a.accessibility_impact] ?? 9) - (impactRank[b.accessibility_impact] ?? 9)
      || (stateRank[a.queueState] ?? 9) - (stateRank[b.queueState] ?? 9)
      || Number(b.confidence) - Number(a.confidence));
}

function refreshFindings() {
  state.findings = buildFindings();
  if (state.selectedFindingId && !state.findings.some((item) => item.id === state.selectedFindingId)) {
    const openDetections = state.openRecord?.image === state.selectedImage
      ? state.openRecord.detections
      : [];
    const stillOpen = openDetections.some(
      (item) => item.id === state.selectedFindingId && item.class_id !== 0
    );
    if (!stillOpen) state.selectedFindingId = null;
  }
  renderFindings();
  if (state.selectedImage) renderReview();
}

function renderFindingCard(item) {
  const order = item.queueState === "ordered" ? orderForFinding(item.id) : null;
  const notes = [];
  if (item.queueState === "eliminated") {
    notes.push(`<p class="finding-note">Eleme nedeni: ${escapeHtml(reasonLabels[item.reasonCode] ?? item.reasonCode ?? "Belirtilmedi")}</p>`);
  }
  if (order) {
    notes.push(`<p class="finding-note">İş emri: ${escapeHtml(order.title)} · ${escapeHtml(order.department)} · ${escapeHtml(workOrderStatusLabels[order.status] ?? order.status)}</p>`);
  }
  const active = item.id === state.selectedFindingId ? " active" : "";
  return `
    <article class="finding-card state-${item.queueState}${active}" data-finding-card="${escapeHtml(item.id)}">
      ${photoButton(`/${item.image}`, classLabels[item.class_name] ?? item.class_name, `<img src="/${escapeHtml(item.image)}" alt="" loading="lazy">`, item.image)}
      <div>
        <div class="card-heading">
          <strong>${escapeHtml(classLabels[item.class_name] ?? item.class_name)}</strong>
          <span class="status-pill state-${item.queueState}">${escapeHtml(findingStateLabels[item.queueState])}</span>
        </div>
        <p>${escapeHtml(item.imageName)} · %${Math.round(Number(item.confidence) * 100)} güven · <span class="impact-${escapeHtml(item.accessibility_impact)}">${escapeHtml(impactLabels[item.accessibility_impact] ?? item.accessibility_impact)}</span></p>
        ${notes.join("")}
      </div>
      <button class="button-secondary" type="button" data-open-finding="${escapeHtml(item.id)}">İncele</button>
    </article>`;
}

function renderFindings() {
  const items = state.findings;
  const counts = {
    pending: items.filter((item) => item.queueState === "pending").length,
    approved: items.filter((item) => item.queueState === "approved").length,
    ordered: items.filter((item) => item.queueState === "ordered").length,
    eliminated: items.filter((item) => item.queueState === "eliminated").length,
    total: items.length,
  };
  counts.queue = counts.pending + counts.approved;

  const filter = ["queue", "eliminated", "ordered", "all"].includes(state.queueFilter)
    ? state.queueFilter
    : "queue";
  state.queueFilter = filter;
  const visible = items.filter((item) => {
    if (filter === "queue") return item.queueState === "pending" || item.queueState === "approved";
    if (filter === "eliminated") return item.queueState === "eliminated";
    if (filter === "ordered") return item.queueState === "ordered";
    return true;
  });
  $("#findingsScope").textContent = `${selectionLabel()} · ${visible.length} bulgu`;

  const filterLabels = { queue: "Bekleyen", eliminated: "Elendi", ordered: "İş emrinde", all: "Tümü" };
  const filterCounts = { ...counts, all: counts.total };
  for (const button of $$("#priorityQueueTabs [data-finding-filter]")) {
    const key = button.dataset.findingFilter;
    button.textContent = `${filterLabels[key]} (${filterCounts[key] ?? 0})`;
    const active = key === filter;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  }

  const list = $("#priorityFindingList");
  if (!visible.length) {
    const emptyMessages = {
      queue: "Kuyrukta bekleyen bulgu yok. Tüm bulgular elendi veya iş emrine dönüştü.",
      eliminated: "Bu seçimde elenen bulgu yok. Hatalı tespitleri inceleme panelinden “Ele” ile buraya taşıyabilirsiniz.",
      ordered: "Bu seçimde iş emrine dönüştürülen bulgu yok.",
      all: "Bu seçimde değerlendirilecek sorun bulgusu yok.",
    };
    list.innerHTML = `<p class="empty-report">${escapeHtml(emptyMessages[filter])}</p>`;
    return;
  }
  list.innerHTML = visible.map(renderFindingCard).join("");
}

/* İnceleme paneli */

function isRevealed(record) {
  return state.revealedImages.has(record.image);
}

function shownDetections(record) {
  return isRevealed(record) ? record.detections : [];
}

function firstProblemId(record) {
  return record?.detections.find((item) => item.class_id !== 0)?.id ?? null;
}

function showReview(origin) {
  state.reviewOrigin = origin;
  state.reviewFeedback = "";
  $("#reviewSection").hidden = false;
  openScreen();
  renderFindings();
  renderReview();
}

async function openFrame(image, preferredDetectionId = null, origin = "map") {
  let record = state.records.find((item) => item.image === image)
    ?? (state.openRecord?.image === image ? state.openRecord : null);
  if (!record) {
    try {
      if (hasSelection()) await loadRecords();
      record = state.records.find((item) => item.image === image);
      if (!record) record = await fetchRecordOutsideRegion(image);
      if (record) state.openRecord = record;
    } catch (error) {
      showNotice(`Kare açılamadı. ${error.message}`);
      return;
    }
  } else {
    state.openRecord = record;
  }
  if (!record) {
    showNotice("Kare bulunamadı.");
    return;
  }
  state.selectedImage = image;
  if (preferredDetectionId) state.revealedImages.add(image);
  const preferred = record.detections.find((item) => item.id === preferredDetectionId && item.class_id !== 0);
  state.selectedFindingId = preferred?.id ?? (isRevealed(record) ? firstProblemId(record) : null);
  showReview(origin);
}

function openFinding(id, origin = "findings") {
  const item = state.findings.find((finding) => finding.id === id);
  if (!item) return;
  state.selectedFindingId = item.id;
  state.selectedImage = item.image;
  state.revealedImages.add(item.image);
  state.openRecord = getReviewRecord() ?? state.openRecord;
  showReview(origin);
}

function stepReview(step) {
  const next = (items, index) => items[(index + step + items.length) % items.length];
  if (state.reviewOrigin === "findings") {
    const index = state.findings.findIndex((item) => item.id === state.selectedFindingId);
    if (index >= 0) openFinding(next(state.findings, index).id);
    return;
  }
  const index = state.galleryItems.findIndex((item) => item.image === state.selectedImage);
  if (state.reviewOrigin === "map" && index >= 0) void openFrame(next(state.galleryItems, index).image);
}

async function analyzeFrame() {
  const record = getReviewRecord();
  if (!record || isRevealed(record) || state.reviewBusy || state.frameAnalyzing) return;
  const image = record.image;
  // Daha önce analiz edilen karede kayıtlı sonuç açılır; yeniden analiz
  // bulgu kimliklerini değiştirip verilmiş kararları koparırdı.
  if (record.analysis_status !== "not_analyzed") {
    state.revealedImages.add(image);
    state.selectedFindingId = firstProblemId(record);
    renderFindings();
    renderReview();
    return;
  }
  if (state.analyzing || !canManage()) return;
  state.frameAnalyzing = image;
  state.reviewFeedback = "";
  updateAnalyzeButton();
  renderReview();
  try {
    const params = new URLSearchParams({ image, confidence: CONFIDENCE });
    await fetchJson(`/api/infer?${params}`, { method: "POST" });
    state.revealedImages.add(image);
    await loadRecords();
    await loadGeoPoints();
    if (state.selectedImage === image) state.selectedFindingId = firstProblemId(getReviewRecord());
    renderFindings();
  } catch (error) {
    showNotice(`Görsel analiz edilemedi. ${error.message}`);
  } finally {
    state.frameAnalyzing = null;
    updateAnalyzeButton();
    renderReview();
    if (state.placeQuery) renderPlaceQueryPanel();
  }
}

function drawBoxes(detections) {
  const canvas = $("#boxCanvas");
  const image = $("#streetImage");
  if (!image.naturalWidth || !canvas) return;
  const rect = image.getBoundingClientRect();
  if (!rect.width || !rect.height) return;
  const ratio = window.devicePixelRatio || 1;
  canvas.style.width = `${rect.width}px`;
  canvas.style.height = `${rect.height}px`;
  canvas.width = Math.round(rect.width * ratio);
  canvas.height = Math.round(rect.height * ratio);
  const context = canvas.getContext("2d");
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  context.clearRect(0, 0, rect.width, rect.height);
  paintBoxes(context, detections, {
    x: 0,
    y: 0,
    scaleX: rect.width / image.naturalWidth,
    scaleY: rect.height / image.naturalHeight,
  });
}

function paintBoxes(context, detections, view) {
  for (const detection of detections) {
    const [x1, y1, x2, y2] = detection.bbox;
    const sx1 = view.x + x1 * view.scaleX;
    const sy1 = view.y + y1 * view.scaleY;
    const sx2 = view.x + x2 * view.scaleX;
    const sy2 = view.y + y2 * view.scaleY;
    const color = colors[detection.class_name] ?? "#344852";
    context.strokeStyle = color;
    context.lineWidth = detection.id === state.selectedFindingId ? 4 : 2;
    context.strokeRect(sx1, sy1, sx2 - sx1, sy2 - sy1);
    context.font = "12px Segoe UI";
    const label = `${classLabels[detection.class_name] ?? detection.class_name} · ${impactLabels[detection.accessibility_impact] ?? detection.accessibility_impact} · %${Math.round(Number(detection.confidence) * 100)}`;
    const labelWidth = context.measureText(label).width + 10;
    const labelY = Math.max(view.y, sy1 - 22);
    context.fillStyle = color;
    context.fillRect(sx1, labelY, labelWidth, 22);
    context.fillStyle = "#ffffff";
    context.fillText(label, sx1 + 5, labelY + 15);
  }
}

/* Tam ekran görsel görüntüleyici */

const VIEWER_MAX_ZOOM = 8;
const VIEWER_DOUBLE_ZOOM = 2.5;
const VIEWER_PAN_STEP = 80;
const viewer = {
  zoom: 1,
  x: 0,
  y: 0,
  fit: 1,
  detections: [],
  review: false,
  pointers: new Map(),
};

function viewerIsOpen() {
  return $("#imageViewer").open;
}

function openViewer(src, { title = "", detections = [], review = false } = {}) {
  const image = $("#viewerImage");
  viewer.detections = detections;
  viewer.review = review;
  viewer.pointers.clear();
  $("#viewerTitle").textContent = title;
  image.alt = title || "Büyütülmüş fotoğraf";
  image.style.visibility = "hidden";
  $("#viewerStatus").textContent = "Görsel yükleniyor…";
  $("#viewerBoxes").hidden = !detections.length;
  syncAnalyzeButton($("#viewerAnalyze"), review ? getReviewRecord() : null);
  image.onload = () => {
    $("#viewerStatus").textContent = "";
    image.style.visibility = "visible";
    fitViewer();
  };
  image.onerror = () => { $("#viewerStatus").textContent = "Görsel yüklenemedi."; };
  if (!viewerIsOpen()) $("#imageViewer").showModal();
  image.src = src;
  fitViewer();
}

function closeViewer() {
  if (viewerIsOpen()) $("#imageViewer").close();
}

function fitViewer() {
  viewer.zoom = 1;
  viewer.x = 0;
  viewer.y = 0;
  updateViewer();
}

function updateViewer() {
  const stage = $("#viewerStage");
  const image = $("#viewerImage");
  const width = stage.clientWidth;
  const height = stage.clientHeight;
  const canvas = $("#viewerCanvas");
  const ratio = window.devicePixelRatio || 1;
  canvas.width = Math.round(width * ratio);
  canvas.height = Math.round(height * ratio);
  const ready = image.complete && image.naturalWidth > 0;
  if (ready && width && height) {
    viewer.fit = Math.min(width / image.naturalWidth, height / image.naturalHeight);
    const scale = viewer.fit * viewer.zoom;
    const imageWidth = image.naturalWidth * scale;
    const imageHeight = image.naturalHeight * scale;
    // Görsel alandan büyükse kenarları aşmasın, küçükse ortada kalsın.
    const clamp = (value, size, area) => (
      size <= area ? (area - size) / 2 : Math.min(0, Math.max(area - size, value))
    );
    viewer.x = clamp(viewer.x, imageWidth, width);
    viewer.y = clamp(viewer.y, imageHeight, height);
    image.style.width = `${image.naturalWidth}px`;
    image.style.height = `${image.naturalHeight}px`;
    image.style.transform = `translate(${viewer.x}px, ${viewer.y}px) scale(${scale})`;
    if (state.boxesVisible && viewer.detections.length) {
      const context = canvas.getContext("2d");
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
      paintBoxes(context, viewer.detections, { x: viewer.x, y: viewer.y, scaleX: scale, scaleY: scale });
    }
  }
  stage.classList.toggle("can-pan", viewer.zoom > 1);
  $("#viewerZoomLabel").textContent = `%${Math.round(viewer.zoom * 100)}`;
  $("#viewerZoomOut").disabled = !ready || viewer.zoom <= 1;
  $("#viewerZoomIn").disabled = !ready || viewer.zoom >= VIEWER_MAX_ZOOM;
  $("#viewerBoxes").textContent = state.boxesVisible ? "Kutuları gizle" : "Kutuları göster";
}

function viewerPoint(event) {
  const rect = $("#viewerStage").getBoundingClientRect();
  return { x: event.clientX - rect.left, y: event.clientY - rect.top };
}

function zoomViewer(factor, point = null) {
  const stage = $("#viewerStage");
  const anchor = point ?? { x: stage.clientWidth / 2, y: stage.clientHeight / 2 };
  const next = Math.min(VIEWER_MAX_ZOOM, Math.max(1, viewer.zoom * factor));
  const applied = next / viewer.zoom;
  viewer.x = anchor.x - (anchor.x - viewer.x) * applied;
  viewer.y = anchor.y - (anchor.y - viewer.y) * applied;
  viewer.zoom = next;
  updateViewer();
}

function panViewer(deltaX, deltaY) {
  viewer.x += deltaX;
  viewer.y += deltaY;
  updateViewer();
}

function openReviewViewer() {
  const record = getReviewRecord();
  if (!record) return;
  openViewer(`/${record.image}`, {
    title: $("#imageName").textContent,
    detections: shownDetections(record),
    review: true,
  });
}

function syncAnalyzeButton(button, record) {
  const pending = record?.analysis_status === "not_analyzed";
  const busy = Boolean(record) && state.frameAnalyzing === record.image;
  button.hidden = !record || isRevealed(record) || (pending && !canManage());
  button.disabled = Boolean(state.frameAnalyzing || (pending && state.analyzing));
  button.textContent = busy ? "Analiz ediliyor…" : "Analiz et";
}

function syncReviewViewer(record) {
  if (!viewerIsOpen() || !viewer.review) return;
  viewer.detections = shownDetections(record);
  $("#viewerBoxes").hidden = !viewer.detections.length;
  syncAnalyzeButton($("#viewerAnalyze"), record);
  $("#viewerStatus").textContent =
    isRevealed(record) && !viewer.detections.length ? "Model bu görselde bulgu üretmedi." : "";
  updateViewer();
}

function handleViewerKey(event) {
  const actions = {
    "+": () => zoomViewer(1.4),
    "=": () => zoomViewer(1.4),
    "-": () => zoomViewer(1 / 1.4),
    "0": fitViewer,
    ArrowLeft: () => panViewer(VIEWER_PAN_STEP, 0),
    ArrowRight: () => panViewer(-VIEWER_PAN_STEP, 0),
    ArrowUp: () => panViewer(0, VIEWER_PAN_STEP),
    ArrowDown: () => panViewer(0, -VIEWER_PAN_STEP),
  };
  const action = actions[event.key];
  if (!action) return;
  event.preventDefault();
  action();
}

function renderFrameMeta(record) {
  const container = $("#frameMeta");
  const point = state.geoPoints.find((item) => item.image === record.image);
  const entries = [["İlçe", point?.district || "Düzce"]];
  if (point?.sampling_category) {
    entries.push(["Konum türü", samplingCategoryLabels[point.sampling_category] ?? point.sampling_category]);
  }
  if (point?.latitude != null && point?.longitude != null) {
    entries.push(["Koordinat", `${Number(point.latitude).toFixed(5)}, ${Number(point.longitude).toFixed(5)}`]);
  }
  if (point?.captured_at) {
    const captured = new Date(Number(point.captured_at));
    if (!Number.isNaN(captured.getTime())) {
      entries.push(["Çekim tarihi", captured.toLocaleDateString("tr-TR", { year: "numeric", month: "long", day: "numeric" })]);
    }
  }
  entries.push(["Kaynak", point?.source || (String(record.image).includes("ground_truth") ? "Referans kümesi" : "Mapillary")]);
  entries.push(["Dosya", (record.image || "").split("/").pop()]);
  entries.push(["Durum", record.analysis_status === "not_analyzed" ? "Analiz bekliyor" : "Analiz edildi"]);
  container.innerHTML = entries
    .map(([label, value]) => `<div><dt>${escapeHtml(label)}</dt><dd>${escapeHtml(value)}</dd></div>`)
    .join("");
}

function renderReview() {
  const section = $("#reviewSection");
  const record = getReviewRecord();
  if (!record) {
    section.hidden = true;
    syncGalleryActive();
    return;
  }
  section.hidden = false;
  const detections = shownDetections(record);
  const imageName = (record.image || "").split("/").pop();
  const point = state.geoPoints.find((item) => item.image === record.image);
  const categoryLabel = point?.sampling_category
    ? (samplingCategoryLabels[point.sampling_category] ?? point.sampling_category)
    : "";
  $("#imageName").textContent = [point?.district || "Düzce", categoryLabel].filter(Boolean).join(" · ");
  syncAnalyzeButton($("#analyzeFrame"), record);
  const closeLabels = { map: "✕ Haritaya dön", findings: "✕ Bulgulara dön", orders: "✕ İş emirlerine dön" };
  const fromPlace = state.reviewOrigin === "map" && hasSelection();
  $("#closeScreen").textContent = closeLabels[state.reviewOrigin];
  $("#backToGallery").hidden = !fromPlace;
  $("#galleryTitle").textContent = fromPlace ? selectionLabel() : "Görsel inceleme";

  const toggleBoxes = $("#toggleBoxes");
  toggleBoxes.hidden = detections.length === 0;
  toggleBoxes.setAttribute("aria-pressed", String(state.boxesVisible));
  toggleBoxes.textContent = state.boxesVisible ? "Kutuları gizle" : "Kutuları göster";
  renderFrameMeta(record);

  const streetImage = $("#streetImage");
  const loading = $("#imageLoading");
  const imageUrl = `/${record.image}`;
  streetImage.onload = () => {
    loading.hidden = true;
    drawBoxes(state.boxesVisible ? detections : []);
  };
  streetImage.onerror = () => {
    loading.hidden = true;
    showNotice(`Görsel yüklenemedi: ${imageName}`);
    const canvas = $("#boxCanvas");
    canvas.getContext("2d").clearRect(0, 0, canvas.width, canvas.height);
  };
  if (streetImage.getAttribute("src") === imageUrl && streetImage.complete && streetImage.naturalWidth) {
    loading.hidden = true;
    drawBoxes(state.boxesVisible ? detections : []);
  } else {
    loading.hidden = false;
    streetImage.src = imageUrl;
  }

  renderFindingPanel(record);
  syncGalleryActive();
  syncReviewViewer(record);
  const steppable = state.reviewOrigin === "findings"
    ? state.findings.length > 1
    : state.reviewOrigin === "map" && state.galleryItems.length > 1 && state.galleryItems.some((item) => item.image === record.image);
  for (const button of [$("#previousFinding"), $("#nextFinding")]) {
    button.hidden = !steppable;
    button.disabled = state.reviewBusy;
  }
}

function renderFindingPanel(record) {
  const panel = $("#findingPanel");
  const empty = $("#noFindingMessage");
  const detections = shownDetections(record);
  const detection = detections.find(
    (item) => item.id === state.selectedFindingId && item.class_id !== 0
  ) ?? null;

  if (!detection) {
    panel.hidden = true;
    empty.hidden = false;
    let text = "Bu görselde model bir sorun bulmadı. Bu, sorun olmadığı anlamına gelmez.";
    if (state.frameAnalyzing === record.image) text = "Görsel analiz ediliyor…";
    else if (record.analysis_status === "not_analyzed" && !canManage()) {
      text = "Bu görsel henüz analiz edilmedi. Analiz için yönetici veya incelemeci yetkisi gerekir.";
    } else if (!isRevealed(record)) text = "Sorunları görmek için “Analiz et” düğmesine basın.";
    else if (detections.length) text = "Bu görselde yalnızca erişilebilir rampa bulundu; sorun yok.";
    $("#noFindingText").textContent = text;
    return;
  }

  panel.hidden = false;
  empty.hidden = true;
  const readonly = !canManage();
  const queueState = findingState(detection);
  const order = orderForFinding(detection.id);
  const imageName = (record.image || "").split("/").pop();

  $("#findingTitle").textContent = classLabels[detection.class_name] ?? detection.class_name;
  const badge = $("#findingStateBadge");
  badge.className = `status-pill state-${queueState}`;
  badge.textContent = findingStateLabels[queueState];
  $("#findingMeta").innerHTML =
    `${escapeHtml(imageName)} · %${Math.round(Number(detection.confidence) * 100)} güven · ` +
    `<span class="impact-${escapeHtml(detection.accessibility_impact)}">${escapeHtml(impactLabels[detection.accessibility_impact] ?? detection.accessibility_impact)}</span>`;

  const reasonNote = $("#findingReasonNote");
  if (queueState === "eliminated") {
    reasonNote.hidden = false;
    reasonNote.textContent =
      `Eleme nedeni: ${reasonLabels[detection.reason_code] ?? detection.reason_code ?? "Belirtilmedi"}`;
  } else {
    reasonNote.hidden = true;
    reasonNote.textContent = "";
  }

  const frameFindings = record.detections.filter((item) => item.class_id !== 0);
  const frameContainer = $("#frameFindings");
  if (frameFindings.length > 1) {
    frameContainer.hidden = false;
    frameContainer.innerHTML =
      '<span class="frame-findings-label">Bu karedeki sorun bulguları</span>' +
      frameFindings.map((item) =>
        `<button type="button" class="finding-chip${item.id === detection.id ? " active" : ""}" data-select-finding="${escapeHtml(item.id)}">` +
        `${escapeHtml(classLabels[item.class_name] ?? item.class_name)} · %${Math.round(Number(item.confidence) * 100)}</button>`
      ).join("");
  } else {
    frameContainer.hidden = true;
    frameContainer.innerHTML = "";
  }

  const note = $("#fieldNote");
  const noteBox = $("#reviewNoteBox");
  if (note.dataset.detectionId !== detection.id) {
    note.dataset.detectionId = detection.id;
    note.value = detection.field_note ?? "";
  }
  const noteLocked = readonly || queueState === "eliminated" || queueState === "ordered";
  note.disabled = noteLocked;
  noteBox.hidden = noteLocked && !note.value;

  $("#reviewActions").hidden = readonly || queueState === "ordered";
  $("#approveFinding").hidden = queueState !== "pending";
  $("#eliminateFinding").hidden = !(queueState === "pending" || queueState === "approved");
  $("#pendingFinding").hidden = queueState !== "approved";
  $("#reopenFinding").hidden = queueState !== "eliminated";
  for (const button of [$("#approveFinding"), $("#eliminateFinding"), $("#pendingFinding"), $("#reopenFinding")]) {
    button.disabled = state.reviewBusy;
  }
  $("#eliminateBox").hidden = true;

  const orderBox = $("#findingOrderBox");
  const existingBox = $("#existingOrderBox");
  orderBox.hidden = true;
  existingBox.hidden = true;
  if (queueState === "ordered" && order) {
    existingBox.hidden = false;
    const priority = order.priority ?? "normal";
    $("#existingOrderText").textContent =
      `${order.title} · ${order.department} · ${workOrderPriorityLabels[priority] ?? priority} öncelik · ` +
      `${workOrderStatusLabels[order.status] ?? order.status} · Hedef: ${formatDueDate(order.due_date)}`;
    $("#goToOrder").dataset.orderId = order.id;
  } else if (queueState === "approved" && canManage()) {
    orderBox.hidden = false;
    const form = $("#findingOrderForm");
    if (form.dataset.detectionId !== detection.id) {
      form.dataset.detectionId = detection.id;
      $("#findingDepartment").value = suggestedDepartmentByCategory[detection.class_name] ?? "Fen İşleri";
      $("#findingPriority").value = "normal";
      $("#findingDueDate").value = "";
    }
    form.querySelector('button[type="submit"]').disabled = state.reviewBusy;
  }

  $("#reviewFeedback").textContent = readonly
    ? "Salt okunur rol: bulguları inceleyebilirsiniz ancak karar veremez veya iş emri oluşturamazsınız."
    : state.reviewFeedback;
}

async function submitReview(body, message) {
  if (!canManage() || state.reviewBusy || !state.selectedFindingId) return;
  const detectionId = state.selectedFindingId;
  state.reviewBusy = true;
  state.reviewFeedback = "";
  renderReview();
  try {
    await fetchJson(`/api/review/${encodeURIComponent(detectionId)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        status: body.status,
        field_note: body.field_note ?? "",
        reason_code: body.reason_code ?? "",
      }),
    });
    state.reviewFeedback = message;
    await loadRecords();
    await loadGeoPoints();
    showNotice(message);
  } catch (error) {
    state.reviewFeedback = `Kaydedilemedi: ${error.message}`;
    showNotice(`Bulgu güncellenemedi. ${error.message}`);
  } finally {
    state.reviewBusy = false;
    renderReview();
  }
}

async function createFindingOrder() {
  if (!canManage() || state.reviewBusy || !state.selectedFindingId) return;
  const detectionId = state.selectedFindingId;
  state.reviewBusy = true;
  state.reviewFeedback = "";
  renderReview();
  try {
    const order = await fetchJson(`/api/detections/${encodeURIComponent(detectionId)}/work-orders`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        department: $("#findingDepartment").value,
        priority: $("#findingPriority").value || "normal",
        due_date: $("#findingDueDate").value || "",
      }),
    });
    const message = `İş emri oluşturuldu: ${order.title} · ${order.department}.`;
    state.reviewFeedback = message;
    await loadWorkOrders();
    await loadRecords();
    await loadCitizenReports();
    await loadGeoPoints();
    showNotice(message);
  } catch (error) {
    state.reviewFeedback = `İş emri oluşturulamadı: ${error.message}`;
    showNotice(`İş emri oluşturulamadı. ${error.message}`);
  } finally {
    state.reviewBusy = false;
    renderReview();
  }
}

/* İş emirleri */

async function loadWorkOrders() {
  state.workOrders = await fetchJson("/api/work-orders");
  refreshFindings();
  renderWorkOrders();
}

function formatTrackingCode(code) {
  const clean = String(code ?? "").replace(/[^A-Za-z0-9]/g, "").toUpperCase();
  return clean.length === 8 ? `${clean.slice(0, 4)}-${clean.slice(4)}` : clean;
}

function formatEpochSeconds(seconds) {
  if (!seconds) return "";
  const date = new Date(Number(seconds) * 1000);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString("tr-TR", { year: "numeric", month: "long", day: "numeric" });
}

function renderVerificationCompare(order, verification) {
  const before = verification.before ?? {};
  const beforeIsReport = before.kind === "citizen_photo";
  const beforeCaption = beforeIsReport ? "Önce · Vatandaş fotoğrafı" : "Önce · İş emri karesi";
  const beforeDate = formatCaptureDate(before.captured_at);
  const beforeMedia = beforeIsReport
    ? (before.photo_available && before.report_id
        ? photoButton(
            `/api/citizen-reports/${encodeURIComponent(before.report_id)}/photo`,
            beforeCaption,
            `<img src="/api/citizen-reports/${encodeURIComponent(before.report_id)}/photo" alt="Önce: vatandaşın gönderdiği sorun fotoğrafı">`,
          )
        : '<div class="expired-report-photo">Vatandaş fotoğrafının saklama süresi dolmuş.</div>')
    : photoButton(
        `/${before.image || ""}`,
        beforeCaption,
        `<img src="/api/thumbnail?image=${encodeURIComponent(before.image || "")}&w=640" alt="Önce: iş emrinin ilk karesi">`,
        before.image || "",
      );
  const afterDate = formatCaptureDate(verification.captured_at);
  const completedDate = formatEpochSeconds(order.completed_at);
  const targetYear = Number(verification.target_capture_year) || 2026;
  const captureYearOk = typeof verification.capture_year_ok === "boolean"
    ? verification.capture_year_ok
    : captureYearIsCurrent(verification.captured_at, targetYear);
  const recencyNote = captureYearOk === false
    ? `<p class="verification-note warn">Mapillary’de bu noktanın ${targetYear} tarihli karesi yok; bulunabilen en güncel doğrulama karesi ${escapeHtml(afterDate || "tarihi bilinmiyor")} tarihli.</p>`
    : "";
  const timingNote = verification.captured_after_work
    ? `<p class="verification-note ok">Bu doğrulama karesi ${escapeHtml(afterDate || "güncel")} tarihli ve iş emrinin tamamlandığı ${escapeHtml(completedDate || "tarih")} tarihinden sonra çekilmiş. Çalışma sonrası durumu gösteriyor.</p>`
    : `<p class="verification-note warn">Bu doğrulama karesi ${escapeHtml(afterDate || "tarihi bilinmiyor")} tarihli; iş emrinin tamamlandığı ${escapeHtml(completedDate || "tarih")} tarihinden önce çekilmiş. Mapillary’de bu noktada daha yeni sokak fotoğrafı yok — kare çalışma sonrasını göstermez; bu nedenle “Sorun giderildi” seçilemez.</p>`;
  return `
    <div class="verification-compare">
      <figure class="verification-figure">
        ${beforeMedia}
        <figcaption>${beforeCaption}${beforeDate ? ` · ${escapeHtml(beforeDate)}` : ""}</figcaption>
      </figure>
      <figure class="verification-figure">
        ${photoButton(`/${verification.image}`, "Sonra · Doğrulama karesi", `<img src="/api/thumbnail?image=${encodeURIComponent(verification.image)}&w=640" alt="Sonra: doğrulama için getirilen Mapillary karesi">`, verification.image)}
        <figcaption>Sonra · Doğrulama karesi${afterDate ? ` · ${escapeHtml(afterDate)}` : ""}</figcaption>
      </figure>
    </div>
    <p class="verification-meta">Doğrulama karesi iş emri konumuna ${escapeHtml(formatDistance(verification.distance_m))} uzakta · Mapillary No: ${escapeHtml(verification.mapillary_id || "—")}</p>
    ${recencyNote}
    ${timingNote}`;
}

function renderOrderVerification(order) {
  const latest = order.verification;
  if (order.status !== "completed") {
    if (!latest || !latest.verdict) return "";
    return `
      <div class="verification-panel verification-history">
        <p class="verification-history-line">Son çözüm doğrulaması: <strong>${escapeHtml(verificationVerdictLabels[latest.verdict] ?? latest.verdict)}</strong>${latest.decided_at ? ` · ${escapeHtml(formatEpochSeconds(latest.decided_at))}` : ""}</p>
      </div>`;
  }
  const id = escapeHtml(order.id);
  const canAct = canManage();
  if (state.verifyOrderId === order.id) {
    return `
      <section class="verification-panel">
        <div class="verification-head"><h4>Çözüm doğrulaması</h4></div>
        <p class="verification-hint">Mapillary’den aynı noktanın güncel sokak fotoğrafı getiriliyor… Bu birkaç saniye sürebilir.</p>
      </section>`;
  }
  const error = state.verificationErrors[order.id];
  const errorHtml = error ? `<p class="verification-error" role="alert">${escapeHtml(error)}</p>` : "";
  const verifyButton = canAct
    ? `<button class="primary-button" type="button" data-order-verify="${id}" ${state.verificationBusy ? "disabled" : ""}>Yeni fotoğrafla doğrula</button>`
    : '<p class="verification-hint">Doğrulama için yönetici veya incelemeci yetkisi gerekir.</p>';
  if (!latest) {
    return `
      <section class="verification-panel">
        <div class="verification-head"><h4>Çözüm doğrulaması</h4></div>
        <p class="verification-hint">İş emri tamamlandı olarak işaretlendi. “Yeni fotoğrafla doğrula” düğmesi aynı noktanın Mapillary’deki güncel sokak fotoğrafını getirir ve iş emrinin ilk karesiyle yan yana gösterir. Kareye bakıp sorunun gerçekten giderilip giderilmediğine karar verin.</p>
        ${errorHtml}
        ${verifyButton}
      </section>`;
  }
  const compare = renderVerificationCompare(order, latest);
  if (latest.verdict) {
    const verdictLabel = verificationVerdictLabels[latest.verdict] ?? latest.verdict;
    const decidedDate = formatEpochSeconds(latest.decided_at);
    const reverifyButton = canAct
      ? `<button class="button-secondary" type="button" data-order-verify="${id}" ${state.verificationBusy ? "disabled" : ""}>Yeniden fotoğrafla doğrula</button>`
      : "";
    return `
      <section class="verification-panel">
        <div class="verification-head">
          <h4>Çözüm doğrulaması</h4>
          <span class="verification-pill verdict-${escapeHtml(latest.verdict)}">${escapeHtml(verdictLabel)}</span>
        </div>
        ${errorHtml}
        ${compare}
        <p class="verification-result verdict-${escapeHtml(latest.verdict)}">
          <strong>${escapeHtml(verdictLabel)}</strong>${decidedDate ? ` · ${escapeHtml(decidedDate)}` : ""}${latest.note ? ` — ${escapeHtml(latest.note)}` : ""}
        </p>
        ${reverifyButton}
      </section>`;
  }
  const disabled = state.verificationBusy ? "disabled" : "";
  const capturedAfterWork = Boolean(latest.captured_after_work);
  const resolvedDisabled = !capturedAfterWork || state.verificationBusy ? "disabled" : "";
  const resolvedTitle = capturedAfterWork
    ? ""
    : ' title="Doğrulama karesi iş bitiminden önce çekildiği için “Sorun giderildi” seçilemez"';
  const verdictHint = capturedAfterWork
    ? "“Sorun devam ediyor” seçilirse iş emri yeniden “Çalışma sürüyor” durumuna alınır."
    : "Bu doğrulama karesi iş emrinin tamamlanmasından önce çekildiği için “Sorun giderildi” seçilemez; Mapillary’de iş bitiminden sonra çekilmiş yeni bir kare yok.";
  const verdictActions = canAct
    ? `
      <label for="verification-note-${id}">Doğrulama notu (isteğe bağlı)</label>
      <textarea id="verification-note-${id}" name="verification_note" rows="2" maxlength="1000" placeholder="Karede gözlemlediğiniz durumu kısaca yazın" ${disabled}></textarea>
      <div class="inline-actions">
        <button class="primary-button verification-resolved" type="button" data-verification-verdict="resolved" data-order-id="${id}" ${resolvedDisabled}${resolvedTitle}>Sorun giderildi</button>
        <button class="button-secondary verification-ongoing" type="button" data-verification-verdict="ongoing" data-order-id="${id}" ${disabled}>Sorun devam ediyor</button>
      </div>
      <p class="verification-hint">${escapeHtml(verdictHint)}</p>`
    : '<p class="verification-hint">Değerlendirme için yönetici veya incelemeci yetkisi gerekir.</p>';
  return `
    <section class="verification-panel">
      <div class="verification-head">
        <h4>Çözüm doğrulaması</h4>
        <span class="verification-pill pending">Değerlendirme bekliyor</span>
      </div>
      ${errorHtml}
      ${compare}
      ${verdictActions}
    </section>`;
}

function renderWorkOrderCard(order) {
  const editable = canManage();
  const disabled = editable ? "" : "disabled";
  const isFinding = order.source_type === "finding";
  const priority = order.priority ?? "normal";
  const source = isFinding
    ? `Model bulgusu · ${escapeHtml(classLabels[order.class_name] ?? order.class_name ?? "")} · ${escapeHtml((order.image || "").split("/").pop())}`
    : `Vatandaş bildirimi · ${escapeHtml(citizenCategoryLabels[order.report_category] ?? order.report_category ?? "")}`;
  const description = isFinding ? "" : `<p>${escapeHtml(order.report_description ?? "")}</p>`;
  const location = order.latitude != null && order.longitude != null
    ? `<a href="https://www.openstreetmap.org/?mlat=${order.latitude}&mlon=${order.longitude}#map=18/${order.latitude}/${order.longitude}" target="_blank" rel="noopener">Konumu haritada aç</a>`
    : "";
  const openFrameButton = isFinding && order.image
    ? `<button class="button-secondary" type="button" data-open-order-frame="${escapeHtml(order.image)}" data-detection-id="${escapeHtml(order.detection_id ?? "")}">Kareyi incele</button>`
    : "";
  const id = escapeHtml(order.id);

  return `
    <article class="order-card priority-${escapeHtml(priority)}" id="work-order-${id}">
      <div class="card-heading">
        <h3>${escapeHtml(order.title ?? "İş emri")}</h3>
        <span class="status-pill status-${escapeHtml(order.status)}">${escapeHtml(workOrderStatusLabels[order.status] ?? order.status)}</span>
      </div>
      <div class="meta-row">
        <span>No: <strong>${escapeHtml(order.id.slice(0, 8).toUpperCase())}</strong></span>
        <span class="priority-pill priority-${escapeHtml(priority)}">${escapeHtml(workOrderPriorityLabels[priority] ?? priority)} öncelik</span>
        <span>Hedef: ${escapeHtml(formatDueDate(order.due_date))}</span>
      </div>
      <p class="order-source">${source}</p>
      ${description}
      ${location || openFrameButton ? `<div class="meta-row">${location}${openFrameButton}</div>` : ""}
      <form class="order-form" data-order-id="${id}">
        <div class="form-row">
          <div>
            <label for="order-department-${id}">Sorumlu birim</label>
            <select id="order-department-${id}" name="department" ${disabled}>
              ${workOrderDepartments.map((department) =>
                `<option value="${escapeHtml(department)}" ${order.department === department ? "selected" : ""}>${escapeHtml(department)}</option>`
              ).join("")}
            </select>
          </div>
          <div>
            <label for="order-priority-${id}">Öncelik</label>
            <select id="order-priority-${id}" name="priority" ${disabled}>
              ${Object.entries(workOrderPriorityLabels).map(([value, label]) =>
                `<option value="${escapeHtml(value)}" ${priority === value ? "selected" : ""}>${escapeHtml(label)}</option>`
              ).join("")}
            </select>
          </div>
        </div>
        <div class="form-row">
          <div>
            <label for="order-status-${id}">Durum</label>
            <select id="order-status-${id}" name="status" ${disabled}>
              ${Object.entries(workOrderStatusLabels).map(([value, label]) =>
                `<option value="${escapeHtml(value)}" ${order.status === value ? "selected" : ""}>${escapeHtml(label)}</option>`
              ).join("")}
            </select>
          </div>
          <div>
            <label for="order-due-${id}">Hedef tarih</label>
            <input id="order-due-${id}" name="due_date" type="date" value="${escapeHtml(order.due_date || "")}" ${disabled}>
          </div>
        </div>
        <label for="order-note-${id}">Çözüm / saha notu</label>
        <textarea id="order-note-${id}" name="resolution_note" rows="2" maxlength="2000" placeholder="Tamamlandı seçiliyorsa zorunlu" ${disabled}>${escapeHtml(order.resolution_note || "")}</textarea>
        ${editable ? '<button class="primary-button" type="submit">İş emrini güncelle</button>' : ""}
        <small>Son güncelleme: ${new Date(Number(order.updated_at) * 1000).toLocaleString("tr-TR")}</small>
      </form>
      ${renderOrderVerification(order)}
    </article>`;
}

function renderWorkOrders() {
  const orders = state.workOrders;
  const counts = {
    all: orders.length,
    assigned: orders.filter((order) => order.status === "assigned").length,
    in_progress: orders.filter((order) => order.status === "in_progress").length,
    completed: orders.filter((order) => order.status === "completed").length,
  };
  const filter = ["all", "assigned", "in_progress", "completed"].includes(state.orderFilter)
    ? state.orderFilter
    : "all";
  state.orderFilter = filter;

  const tabLabels = { all: "Tümü", assigned: "Atandı", in_progress: "Çalışma sürüyor", completed: "Tamamlandı" };
  for (const button of $$("#workOrderStatusTabs [data-order-status]")) {
    const key = button.dataset.orderStatus;
    button.textContent = `${tabLabels[key]} (${counts[key] ?? 0})`;
    const active = key === filter;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  }

  const exportParams = new URLSearchParams({ status: filter });
  if (state.selectedDistrict) exportParams.set("district", state.selectedDistrict);
  if (state.regionBounds) exportParams.set("bbox", boundsParam(state.regionBounds));
  $("#workOrderCsvExport").href = `/api/work-orders/export.csv?${exportParams}`;

  const list = $("#workOrderList");
  const visible = orders.filter((order) => filter === "all" || order.status === filter);
  if (!visible.length) {
    const message = orders.length
      ? "Seçilen duruma uygun iş emri yok."
      : "Henüz iş emri yok. Bir bulguyu onayladığınızda iş emri oluşturabilirsiniz.";
    list.innerHTML = `
      <div class="empty-state">
        <p>${escapeHtml(message)}</p>
        ${orders.length ? "" : '<button class="button-secondary" type="button" data-goto-map>Haritaya git</button>'}
      </div>`;
    return;
  }
  list.innerHTML = visible.map(renderWorkOrderCard).join("");
}

function focusOrder(orderId) {
  let card = document.getElementById(`work-order-${orderId}`);
  if (!card) {
    state.orderFilter = "all";
    renderWorkOrders();
    card = document.getElementById(`work-order-${orderId}`);
  }
  if (!card) return;
  showView("orders");
  card.scrollIntoView({ behavior: "auto", block: "center" });
  card.classList.add("highlight");
  window.setTimeout(() => card.classList.remove("highlight"), 2200);
}

async function captureVerificationPhoto(orderId) {
  if (!canManage() || state.verifyOrderId) return;
  state.verifyOrderId = orderId;
  delete state.verificationErrors[orderId];
  renderWorkOrders();
  try {
    await fetchJson(`/api/work-orders/${encodeURIComponent(orderId)}/verification`, { method: "POST" });
    state.verifyOrderId = null;
    await loadWorkOrders();
    await refreshAfterPlaceCapture();
    showNotice("Doğrulama fotoğrafı getirildi. Şimdi “Sorun giderildi” veya “Sorun devam ediyor” seçin.");
  } catch (error) {
    state.verificationErrors[orderId] = `Doğrulama fotoğrafı getirilemedi. ${error.message}`;
    showNotice(`Doğrulama fotoğrafı getirilemedi. ${error.message}`);
  } finally {
    state.verifyOrderId = null;
    renderWorkOrders();
  }
}

async function submitVerificationVerdict(orderId, verdict, note) {
  if (!canManage() || state.verificationBusy) return;
  if (
    verdict === "ongoing"
    && !window.confirm("Sorun devam ediyor olarak işaretlenirse iş emri yeniden “Çalışma sürüyor” durumuna alınır. Devam edilsin mi?")
  ) {
    return;
  }
  state.verificationBusy = true;
  delete state.verificationErrors[orderId];
  renderWorkOrders();
  try {
    const result = await fetchJson(`/api/work-orders/${encodeURIComponent(orderId)}/verification`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ verdict, note: String(note ?? "") }),
    });
    if (result.status === "in_progress" && state.orderFilter === "completed") {
      state.orderFilter = "in_progress";
    }
    await loadWorkOrders();
    await loadCitizenReports();
    void loadOverview();
    focusOrder(orderId);
    showNotice(
      result.status === "in_progress"
        ? "Doğrulama kaydedildi: sorun devam ediyor. İş emri yeniden “Çalışma sürüyor” durumuna alındı."
        : "Doğrulama kaydedildi: sorun giderildi. İş emri tamamlanmış olarak kaldı."
    );
  } catch (error) {
    state.verificationErrors[orderId] = `Doğrulama kaydedilemedi. ${error.message}`;
    showNotice(`Doğrulama kaydedilemedi. ${error.message}`);
  } finally {
    state.verificationBusy = false;
    renderWorkOrders();
  }
}

/* Vatandaş bildirimleri */

async function loadCitizenReports() {
  state.citizenReports = await fetchJson("/api/citizen-reports");
  renderCitizenReports();
}

function renderCitizenReports() {
  const filter = state.reportFilter;
  for (const button of $$("#citizenReportTabs [data-report-filter]")) {
    const value = button.dataset.reportFilter;
    const count = value === "all"
      ? state.citizenReports.length
      : state.citizenReports.filter((report) => report.status === value).length;
    const label = value === "all" ? "Tümü" : citizenReportStatusLabels[value];
    button.textContent = `${label} (${count})`;
    button.classList.toggle("active", value === filter);
    button.setAttribute("aria-pressed", String(value === filter));
  }
  const reports = filter === "all"
    ? state.citizenReports
    : state.citizenReports.filter((report) => report.status === filter);
  const list = $("#citizenReportList");
  if (state.citizenReports.length && !reports.length) {
    list.innerHTML = `<p class="empty-report">“${escapeHtml(citizenReportStatusLabels[filter])}” durumunda bildirim yok.</p>`;
    return;
  }
  if (!reports.length) {
    list.innerHTML =
      '<p class="empty-report">Henüz vatandaş bildirimi yok. Vatandaşların gönderdiği bildirimler burada incelemeye hazır bekler.</p>';
    return;
  }
  const editable = canManage();
  list.innerHTML = reports.map((report) => {
    const status = report.status;
    const id = escapeHtml(report.id);
    let actions = "";
    if (editable) {
      const buttons = [];
      if (status === "new") {
        buttons.push(`<button class="primary-button" type="button" data-report-action="review" data-report-id="${id}">İncelemeye al</button>`);
      }
      if (status === "new" || status === "under_review") {
        buttons.push(`<button class="button-secondary" type="button" data-report-action="reject" data-report-id="${id}">Uygun değil</button>`);
      }
      if (status === "rejected") {
        buttons.push(`<button class="button-secondary" type="button" data-report-action="review" data-report-id="${id}">Yeniden incelemeye al</button>`);
      }
      if (status === "under_review") {
        const suggested = suggestedDepartmentByCategory[report.category] ?? "Fen İşleri";
        actions += `
          <form class="order-form citizen-order-form" data-report-id="${id}">
            <div class="form-row">
              <div>
                <label for="report-department-${id}">Sorumlu birim</label>
                <select id="report-department-${id}" name="department">
                  ${workOrderDepartments.map((department) =>
                    `<option value="${escapeHtml(department)}" ${department === suggested ? "selected" : ""}>${escapeHtml(department)}</option>`
                  ).join("")}
                </select>
              </div>
              <div>
                <label for="report-priority-${id}">Öncelik</label>
                <select id="report-priority-${id}" name="priority">
                  ${Object.entries(workOrderPriorityLabels).map(([value, label]) =>
                    `<option value="${escapeHtml(value)}">${escapeHtml(label)}</option>`
                  ).join("")}
                </select>
              </div>
            </div>
            <label for="report-due-${id}">Hedef tarih</label>
            <input id="report-due-${id}" name="due_date" type="date">
            <button class="primary-button" type="submit">İş emri oluştur</button>
          </form>`;
      }
      if (buttons.length) actions += `<div class="inline-actions">${buttons.join("")}</div>`;
    }

    const orderSummary = report.work_order_id
      ? `<p class="order-source">İş emri: ${escapeHtml(report.work_order_title ?? "")} · ${escapeHtml(report.work_order_department ?? "")} · ${escapeHtml(workOrderStatusLabels[report.work_order_status] ?? report.work_order_status ?? "")}</p>`
      : "";
    const photo = report.photo_available
      ? photoButton(
          `/api/citizen-reports/${encodeURIComponent(report.id)}/photo`,
          `Vatandaş bildirimi · ${citizenCategoryLabels[report.category] ?? report.category}`,
          `<img src="/api/citizen-reports/${encodeURIComponent(report.id)}/photo" alt="Vatandaşın eklediği sorun fotoğrafı">`,
        )
      : '<div class="expired-report-photo">Fotoğrafın saklama süresi dolmuş.</div>';
    const trackingLine = report.tracking_code
      ? `<p class="tracking-line">Takip kodu: <strong>${escapeHtml(formatTrackingCode(report.tracking_code))}</strong></p>`
      : "";
    const createdAt = new Date(Number(report.created_at) * 1000).toLocaleString("tr-TR");

    return `
      <article class="order-card citizen-report-card" id="citizen-report-${id}">
        <div class="card-heading">
          <h3>${escapeHtml(citizenCategoryLabels[report.category] ?? report.category)}</h3>
          <span class="status-pill status-${escapeHtml(status)}">${escapeHtml(citizenReportStatusLabels[status] ?? status)}</span>
        </div>
        <div class="citizen-report-content">
          ${photo}
          <div>
            <p>${escapeHtml(report.description ?? "")}</p>
            ${trackingLine}
            <a href="https://www.openstreetmap.org/?mlat=${report.latitude}&mlon=${report.longitude}#map=18/${report.latitude}/${report.longitude}" target="_blank" rel="noopener">Konumu haritada aç</a>
            <small>${escapeHtml(createdAt)} · ${Number(report.latitude).toFixed(5)}, ${Number(report.longitude).toFixed(5)}</small>
          </div>
        </div>
        ${orderSummary}
        ${actions}
      </article>`;
  }).join("");
}

async function updateCitizenReport(reportId, status) {
  if (status === "rejected" && !window.confirm("Bu bildirimi uygun bulunmadı olarak işaretlemek istiyor musunuz?")) {
    return;
  }
  try {
    await fetchJson(`/api/citizen-reports/${encodeURIComponent(reportId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    // Süzgeç açıksa kart gözden kaybolmasın: bildirimin yeni durumuna geç.
    if (state.reportFilter !== "all") state.reportFilter = status;
    await loadCitizenReports();
    await loadGeoPoints();
    void loadOverview();
    showNotice(status === "rejected" ? "Bildirim uygun bulunmadı olarak işaretlendi." : "Bildirim incelemeye alındı.");
  } catch (error) {
    showNotice(`Bildirim güncellenemedi. ${error.message}`);
  }
}

async function openCitizenReport(reportId) {
  let card = document.getElementById(`citizen-report-${reportId}`);
  if (!card) {
    state.reportFilter = "all";
    try {
      await loadCitizenReports();
    } catch (error) {
      showNotice(`Vatandaş bildirimleri yüklenemedi. ${error.message}`);
      return;
    }
    card = document.getElementById(`citizen-report-${reportId}`);
  }
  if (!card) {
    showNotice("Vatandaş bildirimi bulunamadı.");
    return;
  }
  showView("reports");
  card.scrollIntoView({ behavior: "auto", block: "center" });
  card.classList.add("highlight");
  window.setTimeout(() => card.classList.remove("highlight"), 2200);
}

/* Bölge analizi */

async function analyzeRegion() {
  if (!hasSelection() || state.analyzing || state.frameAnalyzing || !canManage()) return;
  const pendingAtStart = state.geoPoints.filter((point) =>
    point.kind !== "citizen_report"
    && point.analysis_status === "not_analyzed"
    && pointInSelection(point)
  ).length;
  state.analyzing = true;
  updateAnalyzeButton();
  if (state.selectedImage) renderReview();
  const resultLine = $("#mapResult");
  let analyzedTotal = 0;
  let detectionsTotal = 0;
  try {
    while (true) {
      const params = new URLSearchParams({
        confidence: CONFIDENCE,
        limit: "25",
      });
      appendSelectionParams(params);
      const result = await fetchJson(`/api/infer/region?${params}`, { method: "POST" });
      analyzedTotal += result.analyzed_count;
      detectionsTotal += result.detections_count;
      const progress =
        `Bölge analizi (${selectionLabel()}): ${Math.min(analyzedTotal, pendingAtStart)} / ${pendingAtStart} kare işlendi · ` +
        `${result.remaining} kare kaldı · ${detectionsTotal} model bulgusu`;
      resultLine.textContent = `${progress}.`;
      showNotice(`${progress}…`);
      await loadGeoPoints();
      if (result.analyzed_count === 0 || result.remaining <= 0) break;
    }
    state.queueFilter = "queue";
    closeReview();
    await loadRecords();
    const doneText = analyzedTotal
      ? `${analyzedTotal} kare analiz edildi, ${detectionsTotal} model bulgusu üretildi.` +
        (state.findings.length ? " Bulgular sekmesinden inceleyebilirsiniz." : "")
      : "Seçimde analiz edilecek yeni kare kalmadı.";
    resultLine.textContent = doneText;
    showNotice(doneText);
  } catch (error) {
    const errorText = `Bölge analizi tamamlanamadı: ${error.message}`;
    resultLine.textContent = errorText;
    showNotice(errorText);
    await loadGeoPoints().catch(() => {});
  } finally {
    state.analyzing = false;
    updateAnalyzeButton();
    if (state.selectedImage) renderReview();
  }
}

/* Bölge özeti CSV */

async function downloadAreaSummary() {
  try {
    const params = new URLSearchParams({ confidence: CONFIDENCE });
    appendSelectionParams(params);
    const summary = await fetchJson(`/api/review/summary?${params}`);
    const rows = [["Kapsam", "Güven eşiği", "Bulgu sınıfı", "Toplam", "Onaylı", "Bekleyen", "Hatalı"]];
    for (const [className, counts] of Object.entries(summary.by_class)) {
      if (!counts.total) continue;
      rows.push([
        selectionLabel(),
        Number(CONFIDENCE).toFixed(2),
        classLabels[className] ?? className,
        counts.total,
        counts.approved,
        counts.pending,
        counts.false_positive,
      ]);
    }
    rows.push([
      "TOPLAM",
      Number(CONFIDENCE).toFixed(2),
      "Tüm sınıflar",
      summary.total,
      summary.approved,
      summary.pending,
      summary.false_positive,
    ]);
    const csv = rows.map((row) => row.map((cell) => {
      const text = String(cell ?? "");
      return /[",\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
    }).join(",")).join("\r\n");
    const url = URL.createObjectURL(new Blob(["\ufeff" + csv], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = "duzce_bolge_tarama_ozeti.csv";
    document.body.append(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(url);
  } catch (error) {
    showNotice(`Tarama özeti indirilemedi. ${error.message}`);
  }
}

/* Konum arama ve canlı fotoğraf */

function distanceMeters(latA, lonA, latB, lonB) {
  const toRadians = (value) => (Number(value) * Math.PI) / 180;
  const earthRadius = 6371000;
  const phiA = toRadians(latA);
  const phiB = toRadians(latB);
  const deltaPhi = phiB - phiA;
  const deltaLambda = toRadians(Number(lonB) - Number(lonA));
  const value = Math.sin(deltaPhi / 2) ** 2
    + Math.cos(phiA) * Math.cos(phiB) * Math.sin(deltaLambda / 2) ** 2;
  return 2 * earthRadius * Math.asin(Math.min(1, Math.sqrt(value)));
}

function formatDistance(meters) {
  const value = Number(meters) || 0;
  return value < 1000 ? `${Math.round(value)} m` : `${(value / 1000).toFixed(1)} km`;
}

function formatCaptureDate(value) {
  if (!value) return "";
  const captured = new Date(Number(value));
  if (Number.isNaN(captured.getTime())) return "";
  return captured.toLocaleDateString("tr-TR", { year: "numeric", month: "long", day: "numeric" });
}

function captureYearIsCurrent(value, targetYear) {
  if (!value) return null;
  const captured = new Date(Number(value));
  if (Number.isNaN(captured.getTime())) return null;
  return captured.getFullYear() >= (Number(targetYear) || 2026);
}

function removePlacePin() {
  state.placePin?.remove();
  state.placePin = null;
}

function resetPlaceSearch() {
  state.placeRequestId += 1;
  state.placeSearchBusy = false;
  state.placeResults = [];
  state.placeQuery = null;
  removePlacePin();
  const input = $("#placeSearchInput");
  if (input) input.value = "";
  const status = $("#placeSearchStatus");
  if (status) status.textContent = "";
  const results = $("#placeResults");
  if (results) {
    results.innerHTML = "";
    results.hidden = true;
  }
  const panel = $("#placeQueryPanel");
  if (panel) {
    panel.innerHTML = "";
    panel.hidden = true;
  }
  const button = $("#placeSearchButton");
  if (button) {
    button.disabled = false;
    button.textContent = "Konum bul";
  }
}

function setPlacePin(latitude, longitude, label) {
  removePlacePin();
  if (!state.map || !window.L) return;
  state.placePin = window.L.marker([latitude, longitude], {
    icon: window.L.divIcon({
      className: "place-pin-icon",
      html: '<span class="place-pin-dot"></span>',
      iconSize: [26, 26],
      iconAnchor: [13, 13],
    }),
    interactive: false,
    zIndexOffset: 1000,
  }).addTo(state.map);
  state.placePin.bindTooltip(escapeHtml(label), {
    permanent: true,
    direction: "top",
    offset: [0, -14],
    className: "place-pin-tooltip",
  });
}

async function searchPlaces() {
  if (state.placeSearchBusy) return;
  const input = $("#placeSearchInput");
  const query = input.value.trim().replace(/\s+/g, " ");
  const status = $("#placeSearchStatus");
  const resultsBox = $("#placeResults");
  if (query.length < 2) {
    status.textContent = "Aramak için en az 2 karakter yazın.";
    resultsBox.hidden = true;
    resultsBox.innerHTML = "";
    input.focus();
    return;
  }
  state.placeSearchBusy = true;
  const button = $("#placeSearchButton");
  button.disabled = true;
  button.textContent = "Aranıyor…";
  status.textContent = `“${query}” Düzce içinde aranıyor…`;
  resultsBox.hidden = true;
  resultsBox.innerHTML = "";
  state.placeResults = [];
  try {
    const params = new URLSearchParams({ q: query });
    const data = await fetchJson(`/api/places/search?${params}`);
    state.placeResults = data.results ?? [];
    status.textContent = state.placeResults.length
      ? `${query} için ${state.placeResults.length} sonuç bulundu. Fotoğrafın getirileceği konumu seçin.`
      : `${query} için Düzce içinde sonuç bulunamadı. Mahalle, cadde veya kurum adıyla tekrar deneyin.`;
    renderPlaceResults();
  } catch (error) {
    state.placeResults = [];
    status.textContent = `Konum aranamadı: ${error.message}`;
  } finally {
    state.placeSearchBusy = false;
    if (button.isConnected) {
      button.disabled = false;
      button.textContent = "Konum bul";
    }
  }
}

function renderPlaceResults() {
  const resultsBox = $("#placeResults");
  if (!state.placeResults.length) {
    resultsBox.hidden = true;
    resultsBox.innerHTML = "";
    return;
  }
  resultsBox.innerHTML = state.placeResults
    .map((result, index) => `
      <button type="button" class="place-result" data-place-index="${index}">
        <span class="place-result-name">${escapeHtml(result.name)}</span>
        <span class="place-result-meta">${escapeHtml(result.district || "Düzce")}${result.display_name ? ` · ${escapeHtml(result.display_name)}` : ""}</span>
      </button>`)
    .join("");
  resultsBox.hidden = false;
}

function renderPlaceQueryPanel() {
  const panel = $("#placeQueryPanel");
  const query = state.placeQuery;
  if (!query) {
    panel.hidden = true;
    panel.innerHTML = "";
    return;
  }
  const photo = query.photo;
  let photoHtml = "";
  if (query.status === "loading") {
    photoHtml = `
      <div class="place-photo-state">
        <span class="place-spinner" aria-hidden="true"></span>
        <p>Sistem ${escapeHtml(query.name)} noktasına en yakın sokak fotoğrafını Mapillary’den çekiyor…</p>
      </div>`;
  } else if (query.status === "restricted") {
    photoHtml = `
      <div class="place-photo-state">
        <p>Canlı fotoğraf çekmek için yönetici veya incelemeci yetkisi gerekir. Yakındaki veri kümesi karelerini inceleyebilirsiniz.</p>
      </div>`;
  } else if (query.status === "error") {
    photoHtml = `
      <div class="place-photo-state place-photo-error">
        <p>Fotoğraf getirilemedi: ${escapeHtml(query.error || "Bilinmeyen hata")}</p>
        <button type="button" class="button-secondary" data-place-retry="1">Tekrar dene</button>
      </div>`;
  } else if (photo) {
    const added = Boolean(photo.added);
    const capturedPoint = state.geoPoints.find((item) => item.image === photo.image);
    const analyzed = Boolean(capturedPoint) && capturedPoint.analysis_status !== "not_analyzed";
    const badgeLabel = added
      ? `Veri kümesine eklendi · ${analyzed ? "analiz edildi" : "analiz bekliyor"}`
      : "Veri kümesinde zaten var";
    const date = formatCaptureDate(photo.captured_at);
    const metaParts = [
      escapeHtml(photo.district || query.district || "Düzce"),
      `aranan noktaya ${formatDistance(photo.distance_m)}`,
      date ? `çekim ${escapeHtml(date)}` : "",
      photo.on_foot ? "yaya çekimi" : "",
    ].filter(Boolean);
    const fallbackNote = photo.fallback
      ? `<span class="place-photo-note">Aranan noktanın hemen çevresinde Mapillary çekimi yok; en yakın sokak fotoğrafı gösteriliyor.</span>`
      : "";
    const targetYear = Number(photo.target_capture_year) || 2026;
    const captureYearOk = typeof photo.capture_year_ok === "boolean"
      ? photo.capture_year_ok
      : captureYearIsCurrent(photo.captured_at, targetYear);
    const recencyNote = captureYearOk === false
      ? `<span class="place-photo-note warn">Mapillary’de bu noktanın ${targetYear} tarihli karesi yok; gösterilen en güncel kare ${escapeHtml(date || "tarihi bilinmiyor")} tarihli.</span>`
      : "";
    photoHtml = `
      <article class="place-photo-card">
        <div class="place-photo-media">
          ${photoButton(`/${photo.image}`, query.name, `<img src="/api/thumbnail?image=${encodeURIComponent(photo.image)}&w=720" alt="${escapeHtml(query.name)} yakınında Mapillary sokak fotoğrafı" loading="lazy" decoding="async">`, photo.image)}
        </div>
        <div class="place-photo-info">
          <span class="place-photo-badge ${added ? "added" : "existing"}">${escapeHtml(badgeLabel)}</span>
          <strong>${escapeHtml(query.name)}</strong>
          <span class="place-photo-meta">${metaParts.join(" · ")}</span>
          ${recencyNote}
          ${fallbackNote}
          <span class="place-photo-file">${escapeHtml((photo.image || "").split("/").pop())}</span>
          <div class="place-photo-actions">
            <button type="button" class="primary-button" data-place-open-frame="${escapeHtml(photo.image)}">Kareyi incele</button>
            ${added && capturedPoint?.analysis_status === "not_analyzed" && canManage()
              ? `<button type="button" class="button-secondary" data-place-open-frame="${escapeHtml(photo.image)}" data-place-analyze="1">Analiz et</button>`
              : ""}
          </div>
        </div>
      </article>`;
  }

  panel.innerHTML = `
    <div class="place-query-head">
      <div>
        <span class="section-kicker">KONUM SORGUSU</span>
        <h3>${escapeHtml(query.name)}</h3>
        <p class="place-query-address">${escapeHtml(query.display_name || "")}</p>
        <span class="place-query-coords">${escapeHtml(query.district || "Düzce")} · ${Number(query.latitude).toFixed(5)}, ${Number(query.longitude).toFixed(5)}</span>
      </div>
      <button type="button" class="button-secondary place-close" data-place-close="1" aria-label="Konum sorgusunu kapat">Kapat</button>
    </div>
    ${photoHtml}`;
  panel.hidden = false;
}

async function refreshAfterPlaceCapture() {
  try {
    await loadGeoPoints();
    await loadRecords();
    await loadDistricts();
  } catch (error) {
    showNotice(`Veri kümesi yenilenemedi. ${error.message}`);
  }
}

async function capturePlacePhoto(requestId) {
  const query = state.placeQuery;
  if (!query || requestId !== state.placeRequestId) return;
  query.status = "loading";
  query.error = "";
  $("#placeSearchStatus").textContent =
    `${query.name} için sistem Mapillary’den sokak fotoğrafı getiriyor…`;
  renderPlaceQueryPanel();
  try {
    const params = new URLSearchParams({
      latitude: String(query.latitude),
      longitude: String(query.longitude),
    });
    const photo = await fetchJson(`/api/places/photo?${params}`, { method: "POST" });
    if (requestId !== state.placeRequestId || state.placeQuery !== query) return;
    query.photo = photo;
    query.status = "done";
    query.district = photo.district || query.district;
    if (photo.added) {
      $("#placeSearchStatus").textContent =
        `${query.name} için fotoğraf çekildi ve veri kümesine eklendi (${formatDistance(photo.distance_m)} uzakta).`;
      await refreshAfterPlaceCapture();
    } else {
      $("#placeSearchStatus").textContent =
        `${query.name} yakınındaki kare veri kümesinde zaten vardı; yeni kopya eklenmedi (${formatDistance(photo.distance_m)} uzakta).`;
    }
    if (requestId !== state.placeRequestId || state.placeQuery !== query) return;
    renderPlaceQueryPanel();
  } catch (error) {
    if (requestId !== state.placeRequestId || state.placeQuery !== query) return;
    query.status = "error";
    query.error = error.message;
    $("#placeSearchStatus").textContent = `Fotoğraf getirilemedi: ${error.message}`;
    renderPlaceQueryPanel();
  }
}

async function selectPlaceResult(index) {
  const place = state.placeResults[index];
  if (!place) return;
  const requestId = ++state.placeRequestId;
  state.placeQuery = {
    name: place.name,
    display_name: place.display_name,
    district: place.district || "Düzce",
    latitude: place.latitude,
    longitude: place.longitude,
    status: canManage() ? "loading" : "restricted",
    photo: null,
    error: "",
  };
  $("#placeResults").hidden = true;
  $("#placeSearchStatus").textContent = `${place.name} seçildi. Harita konuma taşınıyor…`;
  if (state.map) {
    const district = state.districts.some((item) => item.district === place.district) ? place.district : "";
    selectMapPoint(window.L.latLng(place.latitude, place.longitude), district, { open: false });
  }
  setPlacePin(place.latitude, place.longitude, `${place.name} (aranan konum)`);
  renderPlaceQueryPanel();
  if (!canManage()) {
    $("#placeSearchStatus").textContent =
      `${place.name} seçildi. Canlı fotoğraf çekmek için yönetici veya incelemeci yetkisi gerekir; yakındaki görseller için “Görselleri aç” düğmesine basın.`;
    return;
  }
  await capturePlacePhoto(requestId);
}

async function openPlaceFrame(image, analyze = false) {
  await openFrame(image);
  if (analyze && state.selectedImage === image) {
    await analyzeFrame();
  }
}

/* Olay dinleyicileri */

$("#loginForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  $("#loginError").textContent = "";
  try {
    const response = await fetch("/api/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        username: $("#loginUsername").value,
        password: $("#loginPassword").value,
      }),
    });
    const result = await response.json().catch(() => null);
    if (!response.ok) throw new Error(result?.detail ?? `Giriş başarısız (${response.status}).`);
    $("#loginPassword").value = "";
    await startSession(result.user);
  } catch (error) {
    $("#loginError").textContent = error.message;
  }
});

$("#logoutButton").addEventListener("click", async () => {
  try {
    await fetchJson("/api/auth/logout", { method: "POST" });
    showLogin();
  } catch (error) {
    showNotice(`Çıkış yapılamadı. ${error.message}`);
  }
});

$("#selectMapRegion").addEventListener("click", () => {
  if (!state.map) {
    $("#mapStatus").textContent = "Harita henüz kullanıma hazır değil.";
    return;
  }
  if (state.drawing) {
    cancelDraw();
    return;
  }
  setDrawing(true);
});

$("#districtSelect").addEventListener("change", (event) => {
  applyDistrictSelection(event.target.value);
});

$("#categorySelect").addEventListener("change", (event) => {
  applyCategorySelection(event.target.value);
});

$("#clearMapRegion").addEventListener("click", () => { clearRegion(); });
$("#analyzeRegion").addEventListener("click", () => { void analyzeRegion(); });
$("#downloadAreaSummary").addEventListener("click", () => { void downloadAreaSummary(); });

$("#placeSearchButton").addEventListener("click", () => { void searchPlaces(); });
$("#placeSearchInput").addEventListener("keydown", (event) => {
  if (event.key !== "Enter") return;
  event.preventDefault();
  void searchPlaces();
});
$("#placeSearchInput").addEventListener("input", () => {
  const resultsBox = $("#placeResults");
  if (resultsBox && !resultsBox.hidden) resultsBox.hidden = true;
});
$("#placeResults").addEventListener("click", (event) => {
  const button = event.target.closest("[data-place-index]");
  if (!button) return;
  void selectPlaceResult(Number(button.dataset.placeIndex));
});
$("#placeQueryPanel").addEventListener("click", (event) => {
  if (event.target.closest("[data-place-close]")) {
    resetPlaceSearch();
    return;
  }
  if (event.target.closest("[data-place-retry]")) {
    if (state.placeQuery && canManage()) {
      const requestId = ++state.placeRequestId;
      void capturePlacePhoto(requestId);
    }
    return;
  }
  const frameButton = event.target.closest("[data-place-open-frame]");
  if (frameButton) {
    void openPlaceFrame(
      frameButton.dataset.placeOpenFrame,
      frameButton.dataset.placeAnalyze === "1",
    );
  }
});

$("#galleryFilterTabs").addEventListener("click", (event) => {
  const button = event.target.closest("[data-gallery-filter]");
  if (!button) return;
  state.galleryFilter = button.dataset.galleryFilter;
  state.galleryVisible = GALLERY_PAGE_SIZE;
  renderGallery();
});

$("#gallerySort").addEventListener("change", (event) => {
  state.gallerySort = event.target.value;
  state.galleryVisible = GALLERY_PAGE_SIZE;
  renderGallery();
});

let gallerySearchTimer = null;
$("#gallerySearch").addEventListener("input", (event) => {
  const value = event.target.value;
  window.clearTimeout(gallerySearchTimer);
  gallerySearchTimer = window.setTimeout(() => {
    state.gallerySearch = value;
    state.galleryVisible = GALLERY_PAGE_SIZE;
    renderGallery();
  }, 160);
});

$("#galleryGrid").addEventListener("click", (event) => {
  if (event.target.closest("[data-goto-nearest]")) {
    const nearest = nearestImagePoint();
    if (!nearest) return;
    const latlng = window.L.latLng(nearest.latitude, nearest.longitude);
    state.map.panTo(latlng);
    selectMapPoint(latlng, nearest.district || "");
    return;
  }
  const card = event.target.closest("[data-gallery-image]");
  if (!card) return;
  void openFrame(card.dataset.galleryImage);
});

$("#galleryMore").addEventListener("click", () => {
  state.galleryVisible += GALLERY_PAGE_SIZE;
  renderGallery();
});

function returnToGallery() {
  const image = state.selectedImage;
  closeReview();
  renderGallery();
  $$("#galleryGrid [data-gallery-image]").find((card) => card.dataset.galleryImage === image)?.focus();
}

$("#backToGallery").addEventListener("click", returnToGallery);
$("#openScreen").addEventListener("click", openScreen);
$("#closeScreen").addEventListener("click", closeScreen);
$("#placeScreen").addEventListener("cancel", (event) => {
  // Esc: açık görselden önce görsel listesine, oradan haritaya döner.
  if (event.target !== event.currentTarget || $("#backToGallery").hidden || $("#reviewSection").hidden) return;
  event.preventDefault();
  returnToGallery();
});
$("#placeScreen").addEventListener("close", (event) => {
  // Olay gecikmeli gelir; ekran bu arada yeniden açıldıysa dokunma.
  if (event.target === event.currentTarget && !event.currentTarget.open) resetScreen();
});
document.querySelector(".view-tabs").addEventListener("click", (event) => {
  const button = event.target.closest("[data-view-tab]");
  if (!button) return;
  showView(button.dataset.viewTab);
  window.scrollTo({ top: 0, behavior: "auto" });
  // Sayfa açıkken gelen yeni bildirimler de görünsün.
  if (button.dataset.viewTab === "reports") {
    loadCitizenReports()
      .then(loadOverview)
      .catch((error) => showNotice(`Vatandaş bildirimleri yüklenemedi. ${error.message}`));
  }
});

$("#toggleBoxes").addEventListener("click", () => {
  state.boxesVisible = !state.boxesVisible;
  renderReview();
});

$("#openViewer").addEventListener("click", openReviewViewer);
$("#streetImage").addEventListener("click", openReviewViewer);
document.addEventListener("click", (event) => {
  const button = event.target.closest?.("[data-viewer-src]");
  if (!button) return;
  const image = button.dataset.viewerImage;
  const record = image
    ? state.records.find((item) => item.image === image)
      ?? (state.openRecord?.image === image ? state.openRecord : null)
    : null;
  openViewer(button.dataset.viewerSrc, {
    title: button.dataset.viewerTitle,
    detections: record?.detections ?? [],
  });
});
$("#viewerClose").addEventListener("click", closeViewer);
$("#viewerZoomIn").addEventListener("click", () => zoomViewer(1.4));
$("#viewerZoomOut").addEventListener("click", () => zoomViewer(1 / 1.4));
$("#viewerFit").addEventListener("click", fitViewer);
$("#viewerBoxes").addEventListener("click", () => {
  state.boxesVisible = !state.boxesVisible;
  updateViewer();
  renderReview();
});
$("#imageViewer").addEventListener("close", () => {
  viewer.pointers.clear();
  $("#viewerStage").classList.remove("dragging");
});
$("#viewerStage").addEventListener("wheel", (event) => {
  event.preventDefault();
  const pixels = event.deltaMode === 1 ? event.deltaY * 33 : event.deltaY;
  const limited = Math.min(150, Math.max(-150, pixels));
  zoomViewer(Math.exp(-limited * (event.ctrlKey ? 0.01 : 0.002)), viewerPoint(event));
}, { passive: false });
$("#viewerStage").addEventListener("dblclick", (event) => {
  if (viewer.zoom > 1) fitViewer();
  else zoomViewer(VIEWER_DOUBLE_ZOOM, viewerPoint(event));
});
$("#viewerStage").addEventListener("pointerdown", (event) => {
  if (event.pointerType === "mouse" && event.button !== 0) return;
  event.currentTarget.setPointerCapture(event.pointerId);
  viewer.pointers.set(event.pointerId, viewerPoint(event));
  event.currentTarget.classList.add("dragging");
});
$("#viewerStage").addEventListener("pointermove", (event) => {
  const previous = viewer.pointers.get(event.pointerId);
  if (!previous) return;
  const current = viewerPoint(event);
  const other = [...viewer.pointers].find(([id]) => id !== event.pointerId)?.[1];
  viewer.pointers.set(event.pointerId, current);
  if (!other) {
    panViewer(current.x - previous.x, current.y - previous.y);
    return;
  }
  // İki parmak: orta nokta kaydırır, parmak arası mesafe yakınlaştırır.
  const distance = (a, b) => Math.hypot(a.x - b.x, a.y - b.y);
  viewer.x += (current.x - previous.x) / 2;
  viewer.y += (current.y - previous.y) / 2;
  zoomViewer(
    distance(current, other) / Math.max(1, distance(previous, other)),
    { x: (current.x + other.x) / 2, y: (current.y + other.y) / 2 },
  );
});
for (const type of ["pointerup", "pointercancel"]) {
  $("#viewerStage").addEventListener(type, (event) => {
    viewer.pointers.delete(event.pointerId);
    if (!viewer.pointers.size) event.currentTarget.classList.remove("dragging");
  });
}

$("#priorityQueueTabs").addEventListener("click", (event) => {
  const button = event.target.closest("[data-finding-filter]");
  if (!button) return;
  state.queueFilter = button.dataset.findingFilter;
  renderFindings();
});

$("#priorityFindingList").addEventListener("click", (event) => {
  const button = event.target.closest("[data-open-finding]");
  if (!button) return;
  openFinding(button.dataset.openFinding);
});

$("#previousFinding").addEventListener("click", () => stepReview(-1));
$("#nextFinding").addEventListener("click", () => stepReview(1));
$("#analyzeFrame").addEventListener("click", () => { void analyzeFrame(); });
$("#viewerAnalyze").addEventListener("click", () => { void analyzeFrame(); });

$("#frameFindings").addEventListener("click", (event) => {
  const button = event.target.closest("[data-select-finding]");
  if (!button) return;
  const detectionId = button.dataset.selectFinding;
  const record = getReviewRecord();
  if (!record?.detections.some((item) => item.id === detectionId)) return;
  state.selectedFindingId = detectionId;
  state.reviewFeedback = "";
  renderFindings();
  renderReview();
});

$("#approveFinding").addEventListener("click", () => {
  void submitReview(
    { status: "approved", field_note: $("#fieldNote").value },
    "Bulgu onaylandı. Şimdi iş emrini oluşturabilirsiniz.",
  );
});

$("#pendingFinding").addEventListener("click", () => {
  void submitReview(
    { status: "pending", field_note: $("#fieldNote").value },
    "Bulgu inceleme kuyruğuna bekletildi.",
  );
});

$("#reopenFinding").addEventListener("click", () => {
  void submitReview(
    { status: "pending", field_note: $("#fieldNote").value },
    "Bulgu inceleme kuyruğuna geri alındı.",
  );
});

$("#eliminateFinding").addEventListener("click", () => {
  $("#eliminateBox").hidden = false;
  $("#eliminateReason").value = "";
  $("#eliminateReason").focus();
});

$("#cancelEliminate").addEventListener("click", () => {
  $("#eliminateBox").hidden = true;
});

$("#confirmEliminate").addEventListener("click", () => {
  const reason = $("#eliminateReason").value;
  if (!reason) {
    state.reviewFeedback = "Elemek için bir neden seçin.";
    $("#reviewFeedback").textContent = state.reviewFeedback;
    $("#eliminateReason").focus();
    return;
  }
  void submitReview(
    { status: "false_positive", field_note: $("#fieldNote").value, reason_code: reason },
    `Bulgu elendi (${reasonLabels[reason] ?? reason}). “Elendi” sekmesinden görebilirsiniz.`,
  );
});

$("#findingOrderForm").addEventListener("submit", (event) => {
  event.preventDefault();
  void createFindingOrder();
});

$("#goToOrder").addEventListener("click", () => {
  const orderId = $("#goToOrder").dataset.orderId;
  if (orderId) focusOrder(orderId);
});

$("#workOrderStatusTabs").addEventListener("click", (event) => {
  const button = event.target.closest("[data-order-status]");
  if (!button) return;
  state.orderFilter = button.dataset.orderStatus;
  renderWorkOrders();
});

$("#workOrderList").addEventListener("click", (event) => {
  const gotoButton = event.target.closest("[data-goto-map]");
  if (gotoButton) {
    showView("map");
    return;
  }
  const verifyButton = event.target.closest("[data-order-verify]");
  if (verifyButton) {
    void captureVerificationPhoto(verifyButton.dataset.orderVerify);
    return;
  }
  const verdictButton = event.target.closest("[data-verification-verdict]");
  if (verdictButton) {
    const panel = verdictButton.closest(".verification-panel");
    const note = panel?.querySelector('textarea[name="verification_note"]')?.value ?? "";
    void submitVerificationVerdict(
      verdictButton.dataset.orderId,
      verdictButton.dataset.verificationVerdict,
      note
    );
    return;
  }
  const frameButton = event.target.closest("[data-open-order-frame]");
  if (!frameButton) return;
  void openFrame(frameButton.dataset.openOrderFrame, frameButton.dataset.detectionId || null, "orders");
});

$("#workOrderList").addEventListener("submit", async (event) => {
  const form = event.target.closest(".order-form");
  if (!form) return;
  event.preventDefault();
  if (!canManage()) return;
  const values = new FormData(form);
  const status = values.get("status");
  const resolutionNote = String(values.get("resolution_note") ?? "");
  if (status === "completed" && !resolutionNote.trim()) {
    showNotice("İş emri “Tamamlandı” yapılırken çözüm / saha notu girilmelidir.");
    form.querySelector('textarea[name="resolution_note"]')?.focus();
    return;
  }
  const submitButton = form.querySelector('button[type="submit"]');
  if (submitButton) submitButton.disabled = true;
  try {
    await fetchJson(`/api/work-orders/${encodeURIComponent(form.dataset.orderId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        department: values.get("department"),
        status,
        resolution_note: resolutionNote,
        priority: values.get("priority") || "normal",
        due_date: values.get("due_date") || "",
      }),
    });
    await loadWorkOrders();
    await loadCitizenReports();
    void loadOverview();
    showNotice("İş emri güncellendi.");
  } catch (error) {
    if (submitButton?.isConnected) submitButton.disabled = false;
    showNotice(`İş emri güncellenemedi. ${error.message}`);
  }
});

$("#citizenReportTabs").addEventListener("click", (event) => {
  const button = event.target.closest("[data-report-filter]");
  if (!button) return;
  state.reportFilter = button.dataset.reportFilter;
  renderCitizenReports();
});

$("#citizenReportList").addEventListener("click", (event) => {
  const button = event.target.closest("[data-report-action]");
  if (!button || !canManage()) return;
  const status = button.dataset.reportAction === "review" ? "under_review" : "rejected";
  void updateCitizenReport(button.dataset.reportId, status);
});

$("#citizenReportList").addEventListener("submit", async (event) => {
  const form = event.target.closest(".citizen-order-form");
  if (!form) return;
  event.preventDefault();
  if (!canManage()) return;
  const submitButton = form.querySelector('button[type="submit"]');
  if (submitButton) submitButton.disabled = true;
  try {
    const values = new FormData(form);
    const order = await fetchJson(`/api/citizen-reports/${encodeURIComponent(form.dataset.reportId)}/work-orders`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        department: values.get("department"),
        priority: values.get("priority") || "normal",
        due_date: values.get("due_date") || "",
      }),
    });
    await loadWorkOrders();
    await loadCitizenReports();
    await loadGeoPoints();
    void loadOverview();
    const created = state.workOrders.find((item) => item.id === order.id);
    showNotice(`İş emri oluşturuldu: ${created?.title ?? "Vatandaş bildirimi"} · ${created?.department ?? ""}.`);
    focusOrder(order.id);
  } catch (error) {
    if (submitButton?.isConnected) submitButton.disabled = false;
    showNotice(`İş emri oluşturulamadı. ${error.message}`);
  }
});

document.addEventListener("keydown", (event) => {
  if (event.altKey || event.ctrlKey || event.metaKey) return;
  if (viewerIsOpen()) {
    handleViewerKey(event);
    return;
  }
  if (["INPUT", "SELECT", "TEXTAREA"].includes(event.target?.tagName)) return;
  if (event.key === "Escape" && state.drawing) {
    cancelDraw();
  } else if (event.key === "ArrowLeft" && state.selectedImage) {
    event.preventDefault();
    stepReview(-1);
  } else if (event.key === "ArrowRight" && state.selectedImage) {
    event.preventDefault();
    stepReview(1);
  }
});

window.addEventListener("resize", () => {
  if (viewerIsOpen()) updateViewer();
  const record = getReviewRecord();
  if (record) drawBoxes(state.boxesVisible ? shownDetections(record) : []);
});

async function initialize() {
  try {
    const auth = await fetchJson("/api/auth/me");
    if (!auth.authenticated) {
      showLogin();
      return;
    }
    await startSession(auth.user);
  } catch (error) {
    showLogin(`Uygulama başlatılamadı. ${error.message}`);
  }
}

initialize();
