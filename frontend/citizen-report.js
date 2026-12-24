const reportForm = document.querySelector("#citizenReportForm");
const locationStatus = document.querySelector("#reportLocationStatus");
const reportMessage = document.querySelector("#citizenReportMessage");
const latitudeInput = document.querySelector("#reportLatitude");
const longitudeInput = document.querySelector("#reportLongitude");
const submitButton = document.querySelector("#submitCitizenReport");
const DUZCE_MAP_BOUNDS = [[40.621751, 30.7781768], [41.1127282, 31.849856]];
let reportMap = null;
let reportMarker = null;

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
    reportMessage.textContent = `Bildiriminiz belediye ekibine iletildi. Referans numarası: ${result.id.slice(0, 8).toUpperCase()}`;
  } catch (error) {
    reportMessage.textContent = error.message;
  } finally {
    submitButton.disabled = false;
    submitButton.textContent = "Bildirimi gönder";
  }
});
