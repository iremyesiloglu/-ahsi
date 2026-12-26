const colors = {
  curb_ramp: "#278267",
  missing_ramp: "#bd4d3e",
  obstacle: "#b67524",
  surface_problem: "#7354a5",
};

const DUZCE_MAP_BOUNDS = [[40.621751, 30.7781768], [41.1127282, 31.849856]];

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

const samplingCategoryLabels = {
  health: "Sağlık tesisi yakını",
  transit: "Toplu taşıma durağı yakını",
  public_services: "Kamu hizmeti yakını",
  parks: "Park yakını",
  report_hotspots: "Vatandaş bildirimi yoğun bölge",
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

const workOrderStatusLabels = {
  assigned: "Atandı",
  in_progress: "Çalışma sürüyor",
  completed: "Tamamlandı",
};

const workOrderDepartments = ["Fen İşleri", "Ulaşım", "Park ve Bahçeler"];
const workOrderPriorityLabels = {
  normal: "Normal",
  urgent: "Acil",
};
const suggestedDepartmentByCategory = {
  missing_ramp: "Fen İşleri",
  obstacle: "Ulaşım",
  surface_problem: "Fen İşleri",
  inaccessible_facility: "Park ve Bahçeler",
  other: "Fen İşleri",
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
let citizenReports = [];
let workOrders = [];
let pendingWorkOrderFindings = [];
let regionFindings = [];
let priorityQueueFilter = "queue";
let workOrderStatusFilter = "all";
let workOrderSourceFilter = "all";
let inferenceRunning = false;
let regionInferenceRunning = false;

const classFilter = document.querySelector("#classFilter");
const impactFilter = document.querySelector("#impactFilter");
const statusFilter = document.querySelector("#statusFilter");
const confidence = document.querySelector("#confidence");
const confidenceValue = document.querySelector("#confidenceValue");
const streetImage = document.querySelector("#streetImage");
const boxCanvas = document.querySelector("#boxCanvas");
const reviewButtons = [...document.querySelectorAll(".status-button")];
const appNotice = document.querySelector("#appNotice");
const reviewActionResult = document.querySelector("#reviewActionResult");
const falsePositiveReason = document.querySelector("#falsePositiveReason");
const runInferenceButton = document.querySelector("#runInference");
const resetInferenceButton = document.querySelector("#resetInference");
const analyzeRegionButton = document.querySelector("#analyzeRegion");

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
    const result = await response.json().catch(() => null);
    throw new Error(result?.detail ?? `Sunucu isteği başarısız (${response.status}).`);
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
    loadWorkflowData(),
    user.role === "admin" ? loadUsers() : Promise.resolve(),
  ]);
  updateAnalyzeRegionButton();
}

async function loadMeta() {
  const params = addRegionBounds(new URLSearchParams());
  meta = await fetchJson(`/api/meta?${params}`);
  document.querySelector("#modelName").textContent = `Model: ${meta.active_model}`;
  document.querySelector("#totalImages").textContent = meta.images;
  document.querySelector("#totalDetections").textContent = meta.detections;
  document.querySelector("#cityCounts").textContent =
    `Düzce ili`;
  document.querySelector("#rampSummary").textContent = meta.accessible_ramps ?? 0;
  document.querySelector("#barrierSummary").textContent = meta.access_barriers ?? 0;
  document.querySelector("#distribution").innerHTML = Object.entries(meta.distribution)
    .map(([name, count]) => `
      <div class="distribution-row">
        <span>${escapeHtml(classLabels[name] ?? name)}</span><strong>${count}</strong>
      </div>
    `)
    .join("");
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
    reviewActionResult.textContent = "";
    updateReviewControls(null);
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
  document.querySelector("#emptyCanvas").textContent = detections.length
    ? ""
    : record.analysis_status === "not_analyzed"
    ? inferenceRunning
      ? "Model analizi sürüyor; tamamlanınca tekrar deneyin."
      : "Bu kare henüz analiz edilmedi. Sol paneldeki “Bu kareyi analiz et” düğmesine basın."
    : `Model bu karede ${Number(confidence.value).toFixed(2)} güven eşiğinde bulgu üretmedi. Bu, erişilebilirlik sorunu olmadığı anlamına gelmez.`;
  document.querySelector(".image-stage").hidden = false;
  streetImage.hidden = false;
  boxCanvas.hidden = false;

  const selected = detections.find((item) => item.id === selectedDetectionId);
  document.querySelector("#fieldNote").value = selected?.field_note ?? "";
  falsePositiveReason.value = selected?.reason_code ?? "";
  reviewActionResult.textContent = "";
  document.querySelector("#findingWorkOrderResult").textContent = "";
  updateReviewControls(selected);
  resetInferenceButton.disabled =
    currentUser?.role === "viewer" || record.detection_source !== "model_inference";
  runInferenceButton.disabled =
    !["admin", "reviewer"].includes(currentUser?.role) || inferenceRunning;
  runInferenceButton.textContent = inferenceRunning
    ? "Analiz ediliyor…"
    : record.analysis_status === "not_analyzed"
    ? "Bu kareyi analiz et"
    : "Bu karede çıkarım yap";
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
  const record = images[imageIndex];
  const hasDetections = Boolean(record?.detections?.length);
  for (const button of reviewButtons) {
    button.disabled = !detection || !canReview;
  }
  document.querySelector("#fieldNote").disabled = !detection || !canReview;
  falsePositiveReason.disabled = !detection || !canReview;
  document.querySelector("#reviewControlHint").textContent = !canReview
    ? "Bu işlem için yönetici veya incelemeci yetkisi gerekir."
    : detection
    ? "Bulgu seçildi. Sağdaki İş emri bölümünden sorumlu birimi seçip doğrudan iş emri oluşturabilirsiniz; iş emri oluşturulunca bulgu onaylanır. Hatalıysa neden seçip Hatalı tespit düğmesine basın."
    : !hasDetections && record?.analysis_status === "not_analyzed"
    ? "Bu karede henüz kayıtlı bulgu yok. Önce model çıkarımını çalıştırın; sonuç çıkmazsa sorunu vatandaş bildirimiyle kaydedebilirsiniz."
    : !hasDetections
    ? "Bu kare için model bulgusu yok. Çıkarımı yeniden deneyin; modelin bulgu bulmaması sorun olmadığı anlamına gelmez."
    : "Yönetici oturumu açık. İşlem düğmelerini etkinleştirmek için sağdaki tespit kartlarından birine tıklayın.";
  updateFindingWorkOrderControls(detection);
}

function updateFindingWorkOrderControls(detection) {
  const container = document.querySelector("#findingWorkOrder");
  const hint = document.querySelector("#findingWorkOrderHint");
  const form = document.querySelector("#findingWorkOrderForm");
  const result = document.querySelector("#findingWorkOrderResult");
  const canManage = ["admin", "reviewer"].includes(currentUser?.role);
  if (!detection) {
    container.hidden = true;
    form.hidden = true;
    hint.textContent = "";
    return;
  }
  container.hidden = false;
  if (detection.class_id === 0) {
    hint.textContent = "Erişilebilir rampa bilgi sınıfıdır; bu bulgu için iş emri oluşturulmaz.";
    form.hidden = true;
    return;
  }
  const existingOrder = workOrders.find((order) => order.detection_id === detection.id);
  if (existingOrder) {
    hint.innerHTML =
      `Bu bulgu için iş emri oluşturuldu: ${escapeHtml(existingOrder.title)} · ${escapeHtml(existingOrder.department)} · ` +
      `${escapeHtml(workOrderStatusLabels[existingOrder.status] ?? existingOrder.status)}. ` +
      workOrderInlineLink(existingOrder);
    form.hidden = true;
    return;
  }
  if (!canManage) {
    hint.textContent = "İş emri oluşturmak için yönetici veya incelemeci yetkisi gerekir.";
    form.hidden = true;
    return;
  }
  if ((detection.review_status ?? "pending") === "false_positive") {
    hint.textContent = "Bu bulgu hatalı tespit olarak işaretlendi. İş emri oluşturmak için önce Onayla düğmesine basın.";
    form.hidden = true;
    return;
  }
  hint.textContent =
    (detection.review_status ?? "pending") === "approved"
      ? "Onaylanan bulgu için sorumlu birimi seçip iş emri oluşturun."
      : "Sorumlu birimi seçip doğrudan iş emri oluşturabilirsiniz; iş emri oluşturulunca bulgu onaylanır.";
  form.hidden = false;
  result.textContent = "";
  const departmentSelect = document.querySelector("#findingDepartment");
  const suggested = suggestedDepartmentByCategory[detection.class_name] ?? "Fen İşleri";
  if (departmentSelect.dataset.detectionId !== detection.id) {
    departmentSelect.value = suggested;
    departmentSelect.dataset.detectionId = detection.id;
    document.querySelector("#findingPriority").value = "normal";
    document.querySelector("#findingDueDate").value = "";
  }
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
  const metrics = (await fetchJson("/api/model-metrics")).fine_tuned;
  const rows = [
    ["Precision", "precision"],
    ["Recall", "recall"],
    ["mAP@0.5", "mAP@0.5"],
    ["mAP@0.5:0.95", "mAP@0.5:0.95"],
  ];
  document.querySelector("#modelComparison").innerHTML = `
    <div class="model-metric-card">
      <strong>İnce ayarlı model (best.pt)</strong>
      ${rows.map(([title, key]) => `
        <span>${title}<b>${formatMetric(metrics?.[key])}</b></span>
      `).join("")}
    </div>
  `;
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
  await loadRegionFindings();
}

const findingQueueStateLabels = {
  pending: "İnceleme bekliyor",
  approved: "Onaylandı",
  eliminated: "Elendi",
  ordered: "İş emrinde",
};

function findingQueueState(detection) {
  if (workOrders.some((order) => order.detection_id === detection.id)) return "ordered";
  if (detection.review_status === "false_positive") return "eliminated";
  if (detection.review_status === "approved") return "approved";
  return "pending";
}

async function loadRegionFindings() {
  const section = document.querySelector("#priorityFindings");
  const list = document.querySelector("#priorityFindingList");
  const count = document.querySelector("#priorityFindingCount");
  if (!selectedRegionBounds) {
    regionFindings = [];
    section.hidden = true;
    list.innerHTML = "";
    count.textContent = "0";
    document.querySelector("#prioritySummary").innerHTML = "";
    document.querySelector("#priorityNextStep").textContent = "";
    return;
  }
  section.hidden = false;
  const params = addRegionBounds(new URLSearchParams({
    class_name: "Tümü",
    confidence: confidence.value,
    review_status: "all",
    accessibility_impact: "all",
  }));
  try {
    const records = await fetchJson(`/api/images?${params}`);
    const impactRank = { high: 0, medium: 1, info: 2 };
    const stateRank = { pending: 0, approved: 1, ordered: 2, eliminated: 3 };
    regionFindings = records
      .flatMap((record) => record.detections
        .filter((detection) => detection.class_id !== 0)
        .map((detection) => ({
          ...detection,
          image: record.image,
          imageName: (record.image || "").split("/").pop(),
          reasonCode: detection.reason_code ?? "",
          fieldNote: detection.field_note ?? "",
        })))
      .sort((a, b) =>
        (impactRank[a.accessibility_impact] ?? 9) - (impactRank[b.accessibility_impact] ?? 9)
        || (stateRank[findingQueueState(a)] ?? 9) - (stateRank[findingQueueState(b)] ?? 9)
        || Number(b.confidence) - Number(a.confidence));
    renderPriorityFindings();
  } catch (error) {
    section.hidden = false;
    list.innerHTML = `<p class="empty-report">Bölge bulguları yüklenemedi: ${escapeHtml(error.message)}</p>`;
  }
}

function renderPriorityFindingCard(item, canReview) {
  const state = item.queueState;
  const order = state === "ordered"
    ? workOrders.find((entry) => entry.detection_id === item.id)
    : null;
  const actions = [];
  if (canReview && state === "pending") {
    actions.push(`<button class="button-secondary" type="button" data-approve-finding="${escapeHtml(item.id)}">Onayla</button>`);
  }
  if (canReview && state === "approved") {
    actions.push(`<button class="primary-button" type="button" data-order-finding="${escapeHtml(item.id)}">İş emrine gönder</button>`);
  }
  if (canReview && (state === "pending" || state === "approved")) {
    actions.push(`<button class="button-secondary" type="button" data-eliminate-finding="${escapeHtml(item.id)}">Ele</button>`);
  }
  if (canReview && state === "eliminated") {
    actions.push(`<button class="button-secondary" type="button" data-restore-finding="${escapeHtml(item.id)}">Geri al</button>`);
  }
  actions.push(`<button class="button-secondary" type="button" data-open-finding-image="${escapeHtml(item.image)}" data-finding-id="${escapeHtml(item.id)}">İncele</button>`);

  const notes = [];
  if (state === "eliminated") {
    notes.push(`<span class="priority-finding-note">Eleme nedeni: ${escapeHtml(reasonLabels[item.reasonCode] ?? item.reasonCode ?? "Belirtilmedi")}</span>`);
  }
  if (order) {
    notes.push(`<span class="priority-finding-note">İş emri: ${escapeHtml(order.title)} · ${escapeHtml(order.department)} · ${escapeHtml(workOrderStatusLabels[order.status] ?? order.status)}</span>`);
  }
  if (!canReview) {
    notes.push('<span class="priority-finding-note">Durumu değiştirmek için yönetici veya incelemeci yetkisi gerekir.</span>');
  }

  const eliminatePanel = canReview && (state === "pending" || state === "approved") ? `
    <div class="eliminate-panel" hidden>
      <label for="eliminate-reason-${escapeHtml(item.id)}">Eleme nedeni</label>
      <select id="eliminate-reason-${escapeHtml(item.id)}" class="eliminate-reason">
        ${Object.entries(reasonLabels).map(([code, label]) => `<option value="${escapeHtml(code)}">${escapeHtml(label)}</option>`).join("")}
      </select>
      <button class="primary-button" type="button" data-confirm-eliminate="${escapeHtml(item.id)}">Ele</button>
      <button class="button-secondary" type="button" data-cancel-eliminate>Vazgeç</button>
    </div>` : "";

  return `
    <article class="priority-finding-card state-${state}" data-finding-card="${escapeHtml(item.id)}">
      <img src="/${escapeHtml(item.image)}" alt="" loading="lazy">
      <div>
        <div class="workflow-card-heading">
          <strong>${escapeHtml(classLabels[item.class_name] ?? item.class_name)}</strong>
          <span class="workflow-status status-${state}">${escapeHtml(findingQueueStateLabels[state])}</span>
        </div>
        <p>${escapeHtml(item.imageName)} · %${Math.round(Number(item.confidence) * 100)} güven · <span class="impact-${escapeHtml(item.accessibility_impact)}">${escapeHtml(impactLabels[item.accessibility_impact] ?? item.accessibility_impact)}</span></p>
        ${notes.join("")}
      </div>
      <div class="priority-finding-actions">${actions.join("")}</div>
      ${eliminatePanel}
    </article>`;
}

function renderPriorityFindings() {
  const section = document.querySelector("#priorityFindings");
  const list = document.querySelector("#priorityFindingList");
  const count = document.querySelector("#priorityFindingCount");
  const summary = document.querySelector("#prioritySummary");
  const nextStep = document.querySelector("#priorityNextStep");
  const tabs = document.querySelector("#priorityQueueTabs");
  if (!selectedRegionBounds || section.hidden) return;

  const items = regionFindings.map((item) => ({
    ...item,
    queueState: findingQueueState(item),
  }));
  const counts = {
    pending: items.filter((item) => item.queueState === "pending").length,
    approved: items.filter((item) => item.queueState === "approved").length,
    eliminated: items.filter((item) => item.queueState === "eliminated").length,
    ordered: items.filter((item) => item.queueState === "ordered").length,
    total: items.length,
  };
  counts.queue = counts.pending + counts.approved;
  const activeFilter = ["queue", "eliminated", "ordered", "all"].includes(priorityQueueFilter)
    ? priorityQueueFilter
    : "queue";
  priorityQueueFilter = activeFilter;
  const visible = items.filter((item) => {
    if (activeFilter === "queue") return item.queueState === "pending" || item.queueState === "approved";
    if (activeFilter === "eliminated") return item.queueState === "eliminated";
    if (activeFilter === "ordered") return item.queueState === "ordered";
    return true;
  });
  count.textContent = visible.length;

  summary.innerHTML = [
    ["pending", "İnceleme bekleyen", counts.pending],
    ["approved", "Onaylı · iş emri bekliyor", counts.approved],
    ["ordered", "İş emrinde", counts.ordered],
    ["eliminated", "Elendi", counts.eliminated],
  ].map(([state, label, value]) =>
    `<span class="priority-summary-item ${state}">${escapeHtml(label)} <strong>${value}</strong></span>`
  ).join("");

  if (!counts.total) {
    nextStep.textContent = "Bu alanda değerlendirilecek sorun bulgusu yok.";
  } else if (!counts.queue) {
    nextStep.textContent =
      `Tarama sonuçları tamamlandı: ${counts.ordered} bulgu iş emrine dönüştü, ${counts.eliminated} bulgu elendi.`;
  } else {
    const steps = [];
    if (counts.pending) steps.push(`${counts.pending} bulguyu inceleyip onaylayın veya eleyin`);
    if (counts.approved) steps.push(`${counts.approved} onaylı bulguyu iş emrine gönderin`);
    nextStep.textContent = `Sonraki adım: ${steps.join("; ")}.`;
  }

  const filterLabels = { queue: "Kuyruk", eliminated: "Elendi", ordered: "İş emrinde", all: "Tümü" };
  const filterCounts = { ...counts, all: counts.total };
  for (const button of tabs.querySelectorAll("[data-finding-filter]")) {
    const filter = button.dataset.findingFilter;
    button.textContent = `${filterLabels[filter]} (${filterCounts[filter] ?? 0})`;
    const active = filter === activeFilter;
    button.classList.toggle("active", active);
    button.setAttribute("aria-pressed", String(active));
  }

  if (!visible.length) {
    const emptyMessages = {
      queue: "Kuyrukta inceleme bekleyen bulgu yok. Tüm bulgular elendi veya iş emrine dönüştü.",
      eliminated: "Bu alanda elenen bulgu yok. Hatalı tespitleri “Ele” ile buraya taşıyabilirsiniz.",
      ordered: "Bu alanda iş emrine dönüştürülen bulgu yok.",
      all: "Bu alanda değerlendirilecek sorun bulgusu yok.",
    };
    list.innerHTML = `<p class="empty-report">${escapeHtml(emptyMessages[activeFilter])}</p>`;
    return;
  }
  const canReview = ["admin", "reviewer"].includes(currentUser?.role);
  list.innerHTML = visible.map((item) => renderPriorityFindingCard(item, canReview)).join("");
}

async function submitFindingDecision(detectionId, body, successMessage) {
  if (!["admin", "reviewer"].includes(currentUser?.role)) return;
  const card = document.querySelector(`[data-finding-card="${detectionId}"]`);
  const buttons = card ? [...card.querySelectorAll("button")] : [];
  buttons.forEach((button) => { button.disabled = true; });
  try {
    await fetchJson(`/api/review/${encodeURIComponent(detectionId)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    hideNotice();
    await Promise.all([
      loadImages(),
      loadApprovedReports(),
      loadReviewSummary(),
      loadWorkflowData(),
    ]);
    await reloadGeoPoints();
    renderPriorityFindings();
    if (successMessage) showNotice(successMessage);
  } catch (error) {
    buttons.forEach((button) => { button.disabled = false; });
    showNotice(`Bulgu durumu güncellenemedi. ${error.message}`);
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
      const notAnalyzed = point.analysis_status === "not_analyzed";
      const isCitizenReport = point.kind === "citizen_report";
      const color = isCitizenReport
        ? "#176bdb"
        : notAnalyzed
        ? "#536273"
        : point.approved_problem_count
        ? "#bd4d3e"
        : point.pending_problem_count ? "#b67524" : "#278267";
      const marker = window.L.circleMarker(position, {
        radius: 6,
        color,
        fillColor: color,
        fillOpacity: 0.8,
      }).addTo(routeMap);
      if (isCitizenReport) {
        marker.bindPopup(
          `Vatandaş bildirimi · ${escapeHtml(citizenCategoryLabels[point.category] ?? point.category)}<br>` +
          `${escapeHtml(citizenReportStatusLabels[point.analysis_status] ?? point.analysis_status)}`,
        );
        marker.on("click", () => { void openCitizenReport(point.report_id); });
        return marker;
      }
      const district = point.district ? ` · ${escapeHtml(point.district)}` : "";
      const sampling = point.sampling_category
        ? ` · ${escapeHtml(samplingCategoryLabels[point.sampling_category] ?? point.sampling_category)}`
        : "";
      const status = notAnalyzed
        ? "Henüz analiz edilmedi · kareyi açıp “Bu kareyi analiz et” düğmesine basın."
        : `${point.approved_problem_count} onaylı sorun · ${point.pending_problem_count} incelenecek bulgu`;
      marker.bindPopup(
        `${escapeHtml(point.city)}${district}${sampling} · ${escapeHtml(point.image.split("/").pop())}<br>${status}`,
      );
      marker.on("click", () => { void openMapImage(point.image); });
      return marker;
    });
}

function updateRegionSummary() {
  const summary = document.querySelector("#selectedAreaSummary");
  if (!selectedRegionBounds) {
    const reportCount = geoPoints.filter((point) => point.kind === "citizen_report").length;
    summary.textContent =
      `Henüz alan seçilmedi. Haritada bir dikdörtgen çizerek GPS karelerini filtreleyin; ${reportCount} vatandaş bildirimi mavi noktalarla gösteriliyor.`;
    return;
  }
  const points = geoPoints.filter((point) => regionContains(point, selectedRegionBounds));
  const imagePoints = points.filter((point) => point.kind !== "citizen_report");
  const reports = points.filter((point) => point.kind === "citizen_report");
  const approved = imagePoints.reduce((total, point) => total + point.approved_problem_count, 0);
  const pending = imagePoints.reduce((total, point) => total + point.pending_problem_count, 0);
  const notAnalyzed = imagePoints.filter((point) => point.analysis_status === "not_analyzed").length;
  summary.textContent = imagePoints.length || reports.length
    ? `Seçilen alan: ${imagePoints.length} GPS kare · ${approved} onaylı sorun · ${pending} incelenecek model bulgusu · ${notAnalyzed} analiz edilmemiş kare · ${reports.length} vatandaş bildirimi. ` +
      (notAnalyzed
        ? "Analiz edilmemiş kareler için “Seçili bölgeyi analiz et” düğmesine basın; görseller, özetler ve raporlar GPS alanına göre filtrelendi."
        : "Görseller, özetler ve raporlar GPS alanına göre filtrelendi.")
    : "Alan seçimi kaydedildi. Bu bölgede henüz kayıtlı GPS'li görsel veya vatandaş bildirimi yok; alanı seçmek için mevcut görsel noktalarının bulunması gerekmez.";
}

function boundsToParam(bounds) {
  const southWest = bounds.getSouthWest();
  const northEast = bounds.getNorthEast();
  return [southWest.lng, southWest.lat, northEast.lng, northEast.lat].join(",");
}

function updateAnalyzeRegionButton() {
  if (!selectedRegionBounds) {
    analyzeRegionButton.hidden = true;
    analyzeRegionButton.disabled = true;
    return;
  }
  const pending = geoPoints.filter(
    (point) => point.kind !== "citizen_report"
      && point.analysis_status === "not_analyzed"
      && regionContains(point, selectedRegionBounds)
  ).length;
  const canAnalyze = ["admin", "reviewer"].includes(currentUser?.role);
  analyzeRegionButton.hidden = false;
  analyzeRegionButton.disabled = !canAnalyze || inferenceRunning || pending === 0;
  analyzeRegionButton.textContent = regionInferenceRunning
    ? "Bölge analiz ediliyor…"
    : pending
    ? `Seçili bölgeyi analiz et (${pending} kare)`
    : "Seçili bölgede analiz edilecek kare yok";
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
    container.classList.toggle("region-selection-active", enabled);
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
  if (event.target.closest?.(".leaflet-control")) return;
  event.preventDefault();
  const container = routeMap.getContainer();
  try {
    container.setPointerCapture(event.pointerId);
  } catch {
    // Pointer capture is optional; window-level listeners still track the drag.
  }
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
  priorityQueueFilter = "queue";
  selectedRegionRectangle = draftRegionRectangle;
  draftRegionRectangle = null;
  draftRegionStart = null;
  document.querySelector("#clearMapRegion").hidden = false;
  renderGeoPoints();
  updateRegionSummary();
  updateAnalyzeRegionButton();
  const selectedPoints = geoPoints.filter((point) => regionContains(point, selectedRegionBounds));
  const selectedImagePoints = selectedPoints.filter((point) => point.kind !== "citizen_report");
  const selectedReportPoints = selectedPoints.filter((point) => point.kind === "citizen_report");
  document.querySelector("#mapStatus").textContent =
    `${selectedImagePoints.length} GPS kare ve ${selectedReportPoints.length} vatandaş bildirimi seçilen alanda. ` +
    (selectedImagePoints.length || selectedReportPoints.length
      ? "Alan seçimi kaydedildi."
      : "Alan seçimi kaydedildi; bu bölgede henüz kayıtlı nokta yok.");
  await refreshMapRegionData();
}

async function reloadGeoPoints() {
  geoPoints = await fetchJson("/api/geo-images");
  renderGeoPoints();
  updateRegionSummary();
  updateAnalyzeRegionButton();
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
    routeMap = window.L.map("routeMap", {
      maxBounds: DUZCE_MAP_BOUNDS,
      maxBoundsViscosity: 1,
    }).fitBounds(DUZCE_MAP_BOUNDS);
    window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: "&copy; OpenStreetMap contributors",
    }).addTo(routeMap);
    const container = routeMap.getContainer();
    container.addEventListener("pointerdown", beginRegionDraw);
    window.addEventListener("pointermove", updateRegionDraw);
    window.addEventListener("pointerup", (event) => { void finishRegionDraw(event); });
    window.addEventListener("pointercancel", cancelRegionDraw);
    await reloadGeoPoints();
    mapStatus.textContent =
      `${geoPoints.length} Düzce GPS noktası yüklendi. Haritanın tüm Düzce görünümünde, nokta olmayan yerler dahil alan seçebilirsiniz.`;
  } catch (error) {
    mapStatus.textContent = `Harita noktaları yüklenemedi. ${error.message}`;
  }
}

async function openMapImage(imagePath, detectionId = null) {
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
    selectedDetectionId = detectionId && images[index].detections.some((item) => item.id === detectionId)
      ? detectionId
      : null;
    await renderImage();
    document.querySelector(".canvas-panel").scrollIntoView({ behavior: "auto", block: "start" });
  } catch (error) {
    showNotice(`Harita görseli açılamadı. ${error.message}`);
  }
}

function workOrderInlineLink(order) {
  return `<button class="inline-link-button" type="button" data-focus-work-order="${escapeHtml(order.id)}">Listede gör</button>`;
}

function focusWorkOrder(orderId) {
  const card = document.getElementById(`work-order-${orderId}`);
  if (!card) return;
  card.scrollIntoView({ behavior: "auto", block: "center" });
  card.classList.add("workflow-card-highlight");
  window.setTimeout(() => card.classList.remove("workflow-card-highlight"), 1800);
}

function workOrderPriorityOptionsHtml(selected = "normal") {
  return Object.entries(workOrderPriorityLabels)
    .map(([value, label]) => `<option value="${value}" ${value === selected ? "selected" : ""}>${escapeHtml(label)}</option>`)
    .join("");
}

function formatDueDate(value) {
  if (!value) return "Belirtilmedi";
  const [year, month, day] = value.split("-");
  return year && month && day ? `${day}.${month}.${year}` : value;
}

async function openCitizenReport(reportId) {
  let card = document.getElementById(`citizen-report-${reportId}`);
  if (!card) {
    await loadWorkflowData();
    card = document.getElementById(`citizen-report-${reportId}`);
  }
  if (card) {
    card.scrollIntoView({ behavior: "smooth", block: "center" });
    card.classList.add("workflow-card-highlight");
    window.setTimeout(() => card.classList.remove("workflow-card-highlight"), 1800);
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

function renderCitizenReports() {
  const canManage = currentUser?.role === "admin" || currentUser?.role === "reviewer";
  document.querySelector("#citizenReportList").innerHTML = citizenReports.length
    ? citizenReports.map((report) => {
      let actions = "";
      if (canManage && ["new", "under_review"].includes(report.status)) {
        const suggestedDepartment =
          suggestedDepartmentByCategory[report.category] ?? "Fen İşleri";
        actions = `
          <form class="work-order-create-form" data-report-id="${escapeHtml(report.id)}">
            <label for="department-${escapeHtml(report.id)}">Önerilen sorumlu birim</label>
            <select id="department-${escapeHtml(report.id)}" name="department" required>
              ${workOrderDepartments.map((department) => `<option value="${escapeHtml(department)}" ${department === suggestedDepartment ? "selected" : ""}>${escapeHtml(department)}</option>`).join("")}
            </select>
            <div class="work-order-form-row">
              <div>
                <label for="priority-${escapeHtml(report.id)}">Öncelik</label>
                <select id="priority-${escapeHtml(report.id)}" name="priority">${workOrderPriorityOptionsHtml()}</select>
              </div>
              <div>
                <label for="due-${escapeHtml(report.id)}">Hedef tarih</label>
                <input id="due-${escapeHtml(report.id)}" name="due_date" type="date">
              </div>
            </div>
            <button class="primary-button" type="submit">İş emri oluştur</button>
          </form>
          ${report.status === "new" ? `
            <div class="workflow-actions">
              <button class="button-secondary" data-report-action="reject" data-report-id="${escapeHtml(report.id)}" type="button">Uygun değil</button>
            </div>` : ""}`;
      } else if (canManage && report.status === "rejected") {
        actions = `<button class="button-secondary" data-report-action="review" data-report-id="${escapeHtml(report.id)}" type="button">Yeniden incelemeye al</button>`;
      }

      const workOrderSummary = report.work_order_id
        ? `<p class="report-description">İş emri: ${escapeHtml(report.work_order_title)} · ${escapeHtml(report.work_order_department)} · ${escapeHtml(workOrderStatusLabels[report.work_order_status] ?? report.work_order_status)}</p>`
        : "";
      return `
        <article class="workflow-card" id="citizen-report-${escapeHtml(report.id)}">
          <div class="workflow-card-heading">
            <strong>${escapeHtml(citizenCategoryLabels[report.category] ?? report.category)}</strong>
            <span class="workflow-status">${escapeHtml(citizenReportStatusLabels[report.status] ?? report.status)}</span>
          </div>
          <div class="workflow-report-content">
              ${report.photo_available
                ? `<img src="/api/citizen-reports/${encodeURIComponent(report.id)}/photo" alt="Vatandaşın eklediği sorun fotoğrafı" loading="lazy">`
                : '<div class="expired-report-photo">Fotoğrafın saklama süresi dolmuş.</div>'}
            <div>
              <p>${escapeHtml(report.description)}</p>
              <a href="https://www.openstreetmap.org/?mlat=${report.latitude}&mlon=${report.longitude}#map=18/${report.latitude}/${report.longitude}" target="_blank" rel="noopener">Konumu haritada aç</a>
              <small>${new Date(report.created_at * 1000).toLocaleString("tr-TR")} · ${report.latitude.toFixed(5)}, ${report.longitude.toFixed(5)}</small>
            </div>
          </div>
          ${workOrderSummary}
          ${actions}
        </article>`;
    }).join("")
    : `
      <div class="empty-workflow">
        <p class="report-description">Henüz vatandaş bildirimi bulunmuyor. Vatandaşlar sorunu fotoğraf ve konumla iletebilir; gelen bildirim bu listede incelemeye düşer.</p>
        <a class="button-secondary" href="/citizen-report.html" target="_blank" rel="noopener">Vatandaş bildirim formunu aç</a>
      </div>`;
}

function renderWorkOrders() {
  const canManage = currentUser?.role === "admin" || currentUser?.role === "reviewer";
  const filteredOrders = workOrders.filter((order) =>
    (workOrderStatusFilter === "all" || order.status === workOrderStatusFilter)
    && (workOrderSourceFilter === "all" || order.source_type === workOrderSourceFilter)
  );
  document.querySelector("#workOrderCount").textContent = filteredOrders.length;
  document.querySelector("#workOrderSourceFilter").value = workOrderSourceFilter;
  const exportParams = addRegionBounds(new URLSearchParams({
    status: workOrderStatusFilter,
    source_type: workOrderSourceFilter,
  }));
  document.querySelector("#workOrderCsvExport").href = `/api/work-orders/export.csv?${exportParams}`;
  for (const chip of document.querySelectorAll("#workOrderStatusTabs [data-order-status]")) {
    const active = chip.dataset.orderStatus === workOrderStatusFilter;
    chip.classList.toggle("active", active);
    chip.setAttribute("aria-pressed", String(active));
  }
  document.querySelector("#workOrderList").innerHTML = filteredOrders.length
    ? filteredOrders.map((order) => {
      const isFinding = order.source_type === "finding";
      const priority = order.priority ?? "normal";
      const imageName = isFinding ? (order.image || "").split("/").pop() : "";
      const description = isFinding
        ? `${escapeHtml(classLabels[order.class_name] ?? order.class_name)} · ${escapeHtml(imageName)}`
        : escapeHtml(order.report_description ?? "");
      const source = isFinding
        ? `Model bulgusu · ${escapeHtml(classLabels[order.class_name] ?? order.class_name)}`
        : `${escapeHtml(citizenCategoryLabels[order.report_category] ?? order.report_category)} · Bildirim ${escapeHtml((order.report_id ?? "").slice(0, 8).toUpperCase())}`;
      const location = order.latitude != null && order.longitude != null
        ? `<a href="https://www.openstreetmap.org/?mlat=${order.latitude}&mlon=${order.longitude}#map=18/${order.latitude}/${order.longitude}" target="_blank" rel="noopener">Konumu haritada aç</a>`
        : '<span class="report-description">Konum bilgisi yok</span>';
      const openFrame = isFinding && order.image
        ? `<button class="button-secondary" type="button" data-open-order-image="${escapeHtml(order.image)}">Kareyi incele</button>`
        : "";
      return `
      <article class="workflow-card priority-${escapeHtml(priority)}" id="work-order-${escapeHtml(order.id)}">
        <div class="workflow-card-heading">
          <strong>${escapeHtml(order.title)}</strong>
          <span class="workflow-status">${escapeHtml(workOrderStatusLabels[order.status] ?? order.status)}</span>
        </div>
        <div class="work-order-meta">
          <span>No: <strong>${escapeHtml(order.id.slice(0, 8).toUpperCase())}</strong></span>
          <span class="priority-badge priority-${escapeHtml(priority)}">${escapeHtml(workOrderPriorityLabels[priority] ?? "Normal")} öncelik</span>
          <span>Hedef: ${escapeHtml(formatDueDate(order.due_date))}</span>
        </div>
        <p>${description}</p>
        <p class="report-description">${source}</p>
        ${location}
        ${openFrame}
        <form class="work-order-update-form" data-work-order-id="${escapeHtml(order.id)}">
          <label for="order-department-${escapeHtml(order.id)}">Sorumlu birim</label>
          <select id="order-department-${escapeHtml(order.id)}" name="department" ${canManage ? "" : "disabled"}>
            ${workOrderDepartments.map((department) => `<option value="${escapeHtml(department)}" ${order.department === department ? "selected" : ""}>${escapeHtml(department)}</option>`).join("")}
          </select>
          <div class="work-order-form-row">
            <div>
              <label for="order-priority-${escapeHtml(order.id)}">Öncelik</label>
              <select id="order-priority-${escapeHtml(order.id)}" name="priority" ${canManage ? "" : "disabled"}>
                ${workOrderPriorityOptionsHtml(priority)}
              </select>
            </div>
            <div>
              <label for="order-due-${escapeHtml(order.id)}">Hedef tarih</label>
              <input id="order-due-${escapeHtml(order.id)}" name="due_date" type="date" value="${escapeHtml(order.due_date || "")}" ${canManage ? "" : "disabled"}>
            </div>
          </div>
          <label for="order-status-${escapeHtml(order.id)}">Çözüm durumu</label>
          <select id="order-status-${escapeHtml(order.id)}" name="status" ${canManage ? "" : "disabled"}>
            ${Object.entries(workOrderStatusLabels).map(([status, label]) => `<option value="${status}" ${order.status === status ? "selected" : ""}>${escapeHtml(label)}</option>`).join("")}
          </select>
          <label for="order-note-${escapeHtml(order.id)}">Çözüm / saha notu</label>
          <textarea id="order-note-${escapeHtml(order.id)}" name="resolution_note" rows="2" maxlength="2000" ${canManage ? "" : "disabled"}>${escapeHtml(order.resolution_note)}</textarea>
          ${canManage ? '<button class="primary-button" type="submit">İş emrini güncelle</button>' : ""}
          <small>Son güncelleme: ${new Date(order.updated_at * 1000).toLocaleString("tr-TR")}</small>
        </form>
      </article>
    `;
    }).join("")
    : workOrders.length
    ? '<p class="empty-report">Seçilen durum veya kaynağa uygun iş emri yok.</p>'
    : `
      <div class="empty-workflow">
        <p class="report-description">Henüz iş emri oluşturulmadı. Haritadan alan seçip analiz ettikten sonra ilk sorun bulgusunun iş emrini doğrudan oluşturabilir veya onaylı bulgular kuyruğundan iş emri açabilirsiniz.</p>
        <button class="button-secondary" type="button" data-go-to-finding-review>Haritadan alan seç ve analiz et</button>
      </div>`;
}

function renderPendingWorkOrders() {
  const container = document.querySelector("#pendingWorkOrderList");
  document.querySelector("#pendingWorkOrderCount").textContent = pendingWorkOrderFindings.length;
  const canManage = ["admin", "reviewer"].includes(currentUser?.role);
  if (!pendingWorkOrderFindings.length) {
    container.innerHTML =
      '<p class="empty-report">İş emri bekleyen onaylı bulgu yok. Kare incelemesinde bir sorun bulgusunu onayladığınızda burada görünür.</p>';
    return;
  }
  container.innerHTML = pendingWorkOrderFindings.map((item) => {
    const suggested = suggestedDepartmentByCategory[item.className] ?? "Fen İşleri";
    const label = classLabels[item.className] ?? item.className;
    return `
      <article class="pending-work-order-card">
        <div class="workflow-card-heading">
          <strong>${escapeHtml(label)}</strong>
          <span class="workflow-status">Onaylandı</span>
        </div>
        <p>${escapeHtml(item.imageName)} · %${Math.round(item.confidence * 100)} güven</p>
        ${item.fieldNote ? `<p class="report-description">${escapeHtml(item.fieldNote)}</p>` : ""}
        <button class="button-secondary" type="button" data-open-pending-image="${escapeHtml(item.image)}">Kareyi incele</button>
        ${canManage ? `
          <form class="pending-work-order-form" data-detection-id="${escapeHtml(item.id)}">
            <label for="pending-department-${escapeHtml(item.id)}">Sorumlu birim</label>
            <select id="pending-department-${escapeHtml(item.id)}" name="department" required>
              ${workOrderDepartments.map((department) => `<option value="${escapeHtml(department)}" ${department === suggested ? "selected" : ""}>${escapeHtml(department)}</option>`).join("")}
            </select>
            <div class="work-order-form-row">
              <div>
                <label for="pending-priority-${escapeHtml(item.id)}">Öncelik</label>
                <select id="pending-priority-${escapeHtml(item.id)}" name="priority">${workOrderPriorityOptionsHtml()}</select>
              </div>
              <div>
                <label for="pending-due-${escapeHtml(item.id)}">Hedef tarih</label>
                <input id="pending-due-${escapeHtml(item.id)}" name="due_date" type="date">
              </div>
            </div>
            <button class="primary-button" type="submit">İş emri oluştur</button>
          </form>` : '<span class="report-description">İş emri oluşturmak için yönetici veya incelemeci yetkisi gerekir.</span>'}
      </article>
    `;
  }).join("");
}

async function loadWorkflowData() {
  try {
    const pendingParams = addRegionBounds(new URLSearchParams({
      class_name: "Tümü",
      confidence: "0",
      review_status: "approved",
      accessibility_impact: "all",
    }));
    const [reports, orders, approvedImages] = await Promise.all([
      fetchJson("/api/citizen-reports"),
      fetchJson("/api/work-orders"),
      fetchJson(`/api/images?${pendingParams}`),
    ]);
    citizenReports = reports;
    workOrders = orders;
    const orderedDetectionIds = new Set(
      workOrders.map((order) => order.detection_id).filter(Boolean)
    );
    pendingWorkOrderFindings = approvedImages.flatMap((record) =>
      record.detections
        .filter((detection) => detection.class_id !== 0 && !orderedDetectionIds.has(detection.id))
        .map((detection) => ({
          id: detection.id,
          image: record.image,
          imageName: (record.image || "").split("/").pop(),
          className: detection.class_name,
          confidence: detection.confidence,
          fieldNote: detection.field_note ?? "",
        }))
    );
    renderCitizenReports();
    renderWorkOrders();
    renderPendingWorkOrders();
    renderPriorityFindings();
    updateReviewControls(images[imageIndex]?.detections.find((item) => item.id === selectedDetectionId));
  } catch (error) {
    showNotice(`Bildirimler ve iş emirleri yüklenemedi. ${error.message}`);
  }
}

async function updateCitizenReport(reportId, status) {
  if (status === "rejected" && !window.confirm("Bu bildirimi uygun bulunmayan olarak işaretle?")) return;
  try {
    await fetchJson(`/api/citizen-reports/${encodeURIComponent(reportId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    await Promise.all([loadWorkflowData(), reloadGeoPoints()]);
  } catch (error) {
    showNotice(`Bildirim durumu güncellenemedi. ${error.message}`);
  }
}

document.querySelector("#citizenReportList").addEventListener("click", (event) => {
  const button = event.target.closest("[data-report-action]");
  if (!button) return;
  const status = button.dataset.reportAction === "review" ? "under_review" : "rejected";
  void updateCitizenReport(button.dataset.reportId, status);
});

document.querySelector("#citizenReportList").addEventListener("submit", async (event) => {
  const form = event.target.closest(".work-order-create-form");
  if (!form) return;
  event.preventDefault();
  const values = new FormData(form);
  const submitButton = form.querySelector('button[type="submit"]');
  submitButton.disabled = true;
  try {
    await fetchJson(`/api/citizen-reports/${encodeURIComponent(form.dataset.reportId)}/work-orders`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        department: values.get("department"),
        priority: values.get("priority") || "normal",
        due_date: values.get("due_date") || "",
      }),
    });
    hideNotice();
    await Promise.all([loadWorkflowData(), reloadGeoPoints()]);
  } catch (error) {
    showNotice(`İş emri oluşturulamadı. ${error.message}`);
  } finally {
    if (form.isConnected) submitButton.disabled = false;
  }
});

document.querySelector("#workOrderList").addEventListener("click", (event) => {
  const reviewButton = event.target.closest("[data-go-to-finding-review]");
  if (reviewButton) {
    const target = document.querySelector("#selectMapRegion");
    target?.scrollIntoView({ behavior: "auto", block: "center" });
    target?.classList.add("attention-pulse");
    target?.focus({ preventScroll: true });
    window.setTimeout(() => target?.classList.remove("attention-pulse"), 1800);
    return;
  }
  const button = event.target.closest("[data-open-order-image]");
  if (!button) return;
  void openMapImage(button.dataset.openOrderImage);
});

document.querySelector("#workOrderList").addEventListener("submit", async (event) => {
  const form = event.target.closest(".work-order-update-form");
  if (!form) return;
  event.preventDefault();
  const values = new FormData(form);
  const status = values.get("status");
  const resolutionNote = String(values.get("resolution_note") || "");
  if (status === "completed" && !resolutionNote.trim()) {
    showNotice("İş emri Tamamlandı olarak kaydedilirken çözüm / saha notu girilmelidir.");
    form.querySelector('textarea[name="resolution_note"]')?.focus();
    return;
  }
  try {
    await fetchJson(`/api/work-orders/${encodeURIComponent(form.dataset.workOrderId)}`, {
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
    hideNotice();
    await loadWorkflowData();
  } catch (error) {
    showNotice(`İş emri güncellenemedi. ${error.message}`);
  }
});

document.querySelector("#workOrderStatusTabs").addEventListener("click", (event) => {
  const button = event.target.closest("[data-order-status]");
  if (!button) return;
  workOrderStatusFilter = button.dataset.orderStatus;
  renderWorkOrders();
});

document.querySelector("#workOrderSourceFilter").addEventListener("change", (event) => {
  workOrderSourceFilter = event.target.value;
  renderWorkOrders();
});

document.addEventListener("click", (event) => {
  const button = event.target.closest("[data-focus-work-order]");
  if (!button) return;
  focusWorkOrder(button.dataset.focusWorkOrder);
});

document.querySelector("#priorityQueueTabs").addEventListener("click", (event) => {
  const button = event.target.closest("[data-finding-filter]");
  if (!button) return;
  priorityQueueFilter = button.dataset.findingFilter;
  renderPriorityFindings();
});

document.querySelector("#priorityFindingList").addEventListener("click", async (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  if (button.matches("[data-open-finding-image]")) {
    void openMapImage(button.dataset.openFindingImage, button.dataset.findingId);
    return;
  }
  if (!["admin", "reviewer"].includes(currentUser?.role)) return;
  const findingById = (id) => regionFindings.find((item) => item.id === id);
  if (button.matches("[data-approve-finding]")) {
    const item = findingById(button.dataset.approveFinding);
    if (!item) return;
    await submitFindingDecision(
      item.id,
      { status: "approved", field_note: item.fieldNote ?? "", reason_code: "" },
      "Bulgu onaylandı. Şimdi “İş emrine gönder” ile sorumlu belediye birimine iletebilirsiniz.",
    );
    return;
  }
  if (button.matches("[data-eliminate-finding]")) {
    const panel = button.closest(".priority-finding-card")?.querySelector(".eliminate-panel");
    if (panel) {
      panel.hidden = false;
      panel.querySelector("select")?.focus();
    }
    return;
  }
  if (button.matches("[data-cancel-eliminate]")) {
    const panel = button.closest(".eliminate-panel");
    if (panel) panel.hidden = true;
    return;
  }
  if (button.matches("[data-confirm-eliminate]")) {
    const item = findingById(button.dataset.confirmEliminate);
    const reason = button.closest(".eliminate-panel")?.querySelector("select")?.value || "other";
    if (!item) return;
    await submitFindingDecision(
      item.id,
      { status: "false_positive", field_note: item.fieldNote ?? "", reason_code: reason },
      `Bulgu elendi (${reasonLabels[reason] ?? reason}). “Elendi” sekmesinden görebilirsiniz.`,
    );
    return;
  }
  if (button.matches("[data-restore-finding]")) {
    const item = findingById(button.dataset.restoreFinding);
    if (!item) return;
    await submitFindingDecision(
      item.id,
      { status: "pending", field_note: item.fieldNote ?? "", reason_code: "" },
      "Bulgu inceleme kuyruğuna geri alındı.",
    );
    return;
  }
  if (button.matches("[data-order-finding]")) {
    const item = findingById(button.dataset.orderFinding);
    if (!item) return;
    await openMapImage(item.image, item.id);
    document.querySelector("#findingWorkOrderForm")?.scrollIntoView({ behavior: "auto", block: "center" });
    document.querySelector("#findingDepartment")?.focus({ preventScroll: true });
    showNotice("Bulgu sağ panelde açıldı. Sorumlu birim, öncelik ve hedef tarihi seçip iş emrini oluşturun; iş emri oluşturulunca bulgu ilgili birime iletilir.");
  }
});

document.querySelector("#downloadAreaSummary").addEventListener("click", async () => {
  const params = addRegionBounds(new URLSearchParams({ confidence: confidence.value }));
  try {
    const summary = await fetchJson(`/api/review/summary?${params}`);
    const rows = [["Kapsam", "Güven eşiği", "Bulgu sınıfı", "Toplam", "Onaylı", "Bekleyen", "Hatalı"]];
    for (const [className, counts] of Object.entries(summary.by_class)) {
      if (!counts.total) continue;
      rows.push([
        "Seçili bölge",
        Number(confidence.value).toFixed(2),
        classLabels[className] ?? className,
        counts.total,
        counts.approved,
        counts.pending,
        counts.false_positive,
      ]);
    }
    rows.push([
      "TOPLAM",
      Number(confidence.value).toFixed(2),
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
});

document.querySelector("#pendingWorkOrderList").addEventListener("click", (event) => {
  const button = event.target.closest("[data-open-pending-image]");
  if (!button) return;
  void openMapImage(button.dataset.openPendingImage);
});

document.querySelector("#pendingWorkOrderList").addEventListener("submit", async (event) => {
  const form = event.target.closest(".pending-work-order-form");
  if (!form) return;
  event.preventDefault();
  const result = document.querySelector("#pendingWorkOrderStatus");
  const submitButton = form.querySelector('button[type="submit"]');
  submitButton.disabled = true;
  result.textContent = "İş emri oluşturuluyor…";
  try {
    const values = new FormData(form);
    const order = await fetchJson(`/api/detections/${encodeURIComponent(form.dataset.detectionId)}/work-orders`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        department: values.get("department"),
        priority: values.get("priority") || "normal",
        due_date: values.get("due_date") || "",
      }),
    });
    hideNotice();
    await Promise.all([loadWorkflowData(), reloadGeoPoints()]);
    result.innerHTML = `İş emri oluşturuldu: ${escapeHtml(order.title)} · ${escapeHtml(order.department)}. ${workOrderInlineLink(order)}`;
  } catch (error) {
    result.textContent = `İş emri oluşturulamadı: ${error.message}`;
  } finally {
    if (submitButton.isConnected) submitButton.disabled = false;
  }
});

document.querySelector("#findingWorkOrderForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const detection = images[imageIndex]?.detections.find((item) => item.id === selectedDetectionId);
  if (!detection) return;
  const submitButton = event.target.querySelector('button[type="submit"]');
  const result = document.querySelector("#findingWorkOrderResult");
  submitButton.disabled = true;
  const needsApproval = (detection.review_status ?? "pending") !== "approved";
  result.textContent = needsApproval
    ? "Bulgu onaylanıyor ve iş emri oluşturuluyor…"
    : "İş emri oluşturuluyor…";
  try {
    if (needsApproval) {
      await fetchJson(`/api/review/${encodeURIComponent(detection.id)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          status: "approved",
          field_note: document.querySelector("#fieldNote").value,
          reason_code: "",
        }),
      });
    }
    const order = await fetchJson(`/api/detections/${encodeURIComponent(detection.id)}/work-orders`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        department: document.querySelector("#findingDepartment").value,
        priority: document.querySelector("#findingPriority").value,
        due_date: document.querySelector("#findingDueDate").value || "",
      }),
    });
    hideNotice();
    await Promise.all([
      loadImages(),
      loadApprovedReports(),
      loadReviewSummary(),
      loadWorkflowData(),
    ]);
    await reloadGeoPoints();
    result.innerHTML = `İş emri oluşturuldu: ${escapeHtml(order.title)} · ${escapeHtml(order.department)}. ${workOrderInlineLink(order)}`;
  } catch (error) {
    result.textContent = `İş emri oluşturulamadı: ${error.message}`;
  } finally {
    if (submitButton.isConnected) submitButton.disabled = false;
  }
});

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
  updateAnalyzeRegionButton();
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
      loadWorkflowData(),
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
  reviewActionResult.textContent = "";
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
  const detectionId = selectedDetectionId;
  if (!detectionId) {
    reviewActionResult.textContent = "Önce tespit listesinden bir bulgu seçin.";
    return;
  }
  if (!["admin", "reviewer"].includes(currentUser?.role)) return;
  if (status === "false_positive" && !falsePositiveReason.value) {
    reviewActionResult.textContent = "Hatalı tespit için önce hata nedeni seçin.";
    falsePositiveReason.focus();
    return;
  }
  reviewButtons.forEach((button) => { button.disabled = true; });
  reviewActionResult.textContent = `${statusLabels[status]} kaydediliyor…`;
  let saved = false;
  try {
    const response = await fetch(`/api/review/${encodeURIComponent(detectionId)}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        status,
        field_note: document.querySelector("#fieldNote").value,
        reason_code: status === "false_positive" ? falsePositiveReason.value : "",
      }),
    });
    const result = await response.json().catch(() => null);
    if (!response.ok) {
      throw new Error(result?.detail ?? `Sunucu isteği başarısız (${response.status}).`);
    }
    saved = true;
    await Promise.all([loadImages(), loadApprovedReports(), loadReviewSummary(), loadWorkflowData()]);
    await reloadGeoPoints();
    const reviewed = images[imageIndex]?.detections.find((item) => item.id === detectionId);
    reviewActionResult.textContent =
      status === "approved" && reviewed && reviewed.class_id !== 0
        ? "Onaylandı olarak kaydedildi. İş emri bölümünden sorumlu birimi seçip iş emri oluşturabilirsiniz."
        : `${statusLabels[status]} olarak kaydedildi.`;
  } catch (error) {
    reviewActionResult.textContent = saved
      ? `${statusLabels[status]} kaydedildi; ancak ekran yenilenemedi. ${error.message}`
      : `Kaydedilemedi: ${error.message}`;
  } finally {
    updateReviewControls(images[imageIndex]?.detections.find((item) => item.id === selectedDetectionId));
  }
}

runInferenceButton.addEventListener("click", async () => {
  const record = images[imageIndex];
  if (!record || inferenceRunning) return;
  const currentImage = record.image;
  inferenceRunning = true;
  const inferenceThreshold = confidence.value;
  const params = new URLSearchParams({
    image: currentImage,
    confidence: inferenceThreshold,
  });
  runInferenceButton.disabled = true;
  runInferenceButton.textContent = "Analiz ediliyor…";
  showNotice("Seçili kare için model çıkarımı çalışıyor…");
  try {
    const inferenceResult = await fetchJson(`/api/infer?${params}`, { method: "POST" });
    selectedDetectionId = null;
    await Promise.all([loadMeta(), loadImages(), loadApprovedReports(), loadReviewSummary(), loadWorkflowData()]);
    await reloadGeoPoints();
    const updatedIndex = images.findIndex((item) => item.image === currentImage);
    if (updatedIndex >= 0) {
      imageIndex = updatedIndex;
      await renderImage();
    }
    if (inferenceResult.detections.length) {
      hideNotice();
    } else {
      showNotice(
        `Model ${Number(inferenceThreshold).toFixed(2)} güven eşiğinde bu kare için bulgu üretmedi. ` +
        "Bu, sorun olmadığı anlamına gelmez; eşiği düşürüp yeniden deneyin veya saha kontrolü/bildirimi isteyin. " +
        "Düşük eşik yanlış bulguları artırabilir.",
      );
    }
  } catch (error) {
    showNotice(`Çıkarım tamamlanamadı. ${error.message}`);
  } finally {
    inferenceRunning = false;
    await renderImage();
    updateAnalyzeRegionButton();
  }
});

async function analyzeSelectedRegion() {
  if (!selectedRegionBounds || regionInferenceRunning || inferenceRunning) return;
  if (!["admin", "reviewer"].includes(currentUser?.role)) return;
  const boundsParam = boundsToParam(selectedRegionBounds);
  const threshold = confidence.value;
  const pendingAtStart = geoPoints.filter(
    (point) => point.kind !== "citizen_report"
      && point.analysis_status === "not_analyzed"
      && regionContains(point, selectedRegionBounds)
  ).length;
  regionInferenceRunning = true;
  inferenceRunning = true;
  runInferenceButton.disabled = true;
  updateAnalyzeRegionButton();
  let analyzedTotal = 0;
  let detectionsTotal = 0;
  showNotice(`Bölge analizi sürüyor: 0 / ${pendingAtStart} kare işlendi…`);
  try {
    while (true) {
      const params = new URLSearchParams({
        bbox: boundsParam,
        confidence: threshold,
        limit: "25",
      });
      const result = await fetchJson(`/api/infer/region?${params}`, { method: "POST" });
      analyzedTotal += result.analyzed_count;
      detectionsTotal += result.detections_count;
      showNotice(
        `Bölge analizi sürüyor: ${Math.min(analyzedTotal, pendingAtStart)} / ${pendingAtStart} kare işlendi, ` +
        `${result.remaining} kare kaldı… ${detectionsTotal} model bulgusu üretildi.`,
      );
      await reloadGeoPoints();
      if (result.analyzed_count === 0 || result.remaining <= 0) break;
    }
    selectedDetectionId = null;
    imageIndex = 0;
    priorityQueueFilter = "queue";
    await Promise.all([
      loadMeta(),
      loadImages(),
      loadApprovedReports(),
      loadReviewSummary(),
      loadWorkflowData(),
    ]);
    const firstActionableIndex = images.findIndex((item) =>
      item.detections.some((detection) => detection.class_id !== 0)
    );
    const firstWithDetections = images.findIndex((item) => item.detections.length > 0);
    const targetIndex = firstActionableIndex >= 0 ? firstActionableIndex : firstWithDetections;
    let targetFinding = null;
    if (targetIndex >= 0) {
      imageIndex = targetIndex;
      targetFinding =
        images[targetIndex].detections.find((detection) => detection.class_id !== 0)
        ?? images[targetIndex].detections[0]
        ?? null;
      selectedDetectionId = targetFinding?.id ?? null;
      await renderImage();
    }
    if (!analyzedTotal) {
      showNotice("Seçilen bölgede analiz edilecek yeni kare kalmadı.");
    } else if (detectionsTotal) {
      const nextStep =
        targetFinding && targetFinding.class_id !== 0
          ? "İlk sorun bulgusu sağ panelde açıldı. Bulgu kuyruğunda doğru bulguları Onayla ile işleme alıp İş emrine gönder ile ilgili birime iletin; hatalı tespitleri Ele ile kuyruktan çıkarın."
          : "Bulgu kuyruğunda doğru bulguları Onayla ile işleme alıp İş emrine gönderin; hatalı tespitleri Ele ile kuyruktan çıkarın.";
      showNotice(
        `${analyzedTotal} kare analiz edildi, ${detectionsTotal} model bulgusu üretildi. ${nextStep}`,
      );
    } else {
      showNotice(
        `${analyzedTotal} kare analiz edildi; ${Number(threshold).toFixed(2)} güven eşiğinde bulgu üretilmedi. ` +
        "Bu, bu bölgede sorun olmadığı anlamına gelmez; eşiği düşürüp yeniden deneyebilir veya saha kontrolü isteyebilirsiniz.",
      );
    }
    const prioritySection = document.querySelector("#priorityFindings");
    if (prioritySection && !prioritySection.hidden) {
      prioritySection.scrollIntoView({ behavior: "auto", block: "start" });
    } else {
      document.querySelector(".canvas-panel")?.scrollIntoView({ behavior: "auto", block: "start" });
    }
  } catch (error) {
    showNotice(`Bölge analizi tamamlanamadı. ${error.message}`);
    await reloadGeoPoints().catch(() => {});
  } finally {
    regionInferenceRunning = false;
    inferenceRunning = false;
    updateAnalyzeRegionButton();
    await renderImage();
  }
}

analyzeRegionButton.addEventListener("click", () => {
  void analyzeSelectedRegion();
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
    await Promise.all([loadMeta(), loadImages(), loadApprovedReports(), loadReviewSummary(), loadWorkflowData()]);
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
