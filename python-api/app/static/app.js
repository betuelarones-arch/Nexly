const uploadForm = document.getElementById("uploadForm");
const fileInput = document.getElementById("fileInput");
const registrarInput = document.getElementById("registrarInput");
const imagePreview = document.getElementById("imagePreview");
const refreshDashboardButton = document.getElementById("refreshDashboard");
const loadPagosButton = document.getElementById("loadPagos");
const loadReporteButton = document.getElementById("loadReporte");
const fechaPagosInput = document.getElementById("fechaPagos");
const fechaReporteInput = document.getElementById("fechaReporte");
const pagosBody = document.getElementById("pagosBody");

function toApiDate(htmlDate) {
  if (!htmlDate) {
    return null;
  }

  const [year, month, day] = htmlDate.split("-");
  return `${day}/${month}/${year}`;
}

function todayHtmlDate() {
  return new Date().toISOString().split("T")[0];
}

function currency(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) {
    return "-";
  }

  return `S/. ${Number(value).toFixed(2)}`;
}

function setStatus(message, type = "neutral") {
  const statusBox = document.getElementById("ocrStatus");
  statusBox.textContent = message;
  statusBox.className = `status-box ${type}`;
}

function setText(id, value) {
  document.getElementById(id).textContent = value ?? "-";
}

function updateResult(data) {
  setText("ocrNombre", data.nombre || "No identificado");
  setText("ocrMonto", currency(data.monto));
  setText("ocrTipo", data.tipo || "Desconocido");
  setText("ocrOperacion", data.operacion || "Sin codigo");
  setText("ocrFecha", data.fecha || "-");
  setText("ocrHora", data.hora || "-");
  setText("ocrEstado", data.estado || "No registrado");
  setText("ocrGuardado", data.guardado ? "Si" : "No");
  setText("ocrTexto", data.texto_raw || "Sin contenido");

  if (data.valido) {
    setStatus(data.mensaje || "Pago reconocido correctamente.", "success");
  } else {
    setStatus(data.mensaje || "No se pudo reconocer la captura.", "error");
  }
}

function renderPagosTable(items) {
  if (!items.length) {
    pagosBody.innerHTML = `
      <tr>
        <td colspan="7" class="empty-state">No hay pagos registrados para la fecha consultada.</td>
      </tr>
    `;
    return;
  }

  pagosBody.innerHTML = items
    .map((item) => {
      const badgeClass = item.estado === "Registrado" ? "ok" : "warn";
      return `
        <tr>
          <td>${item.fecha}</td>
          <td>${item.hora}</td>
          <td>${item.nombre}</td>
          <td>${currency(item.monto)}</td>
          <td>${item.tipo}</td>
          <td>${item.operacion}</td>
          <td><span class="badge ${badgeClass}">${item.estado}</span></td>
        </tr>
      `;
    })
    .join("");
}

function updateSummary(reporte, pagos) {
  document.getElementById("statTotal").textContent = currency(reporte.total_recaudado || 0);
  document.getElementById("statRegistrados").textContent = String(reporte.cantidad_registrados || 0);
  document.getElementById("statDuplicados").textContent = String(reporte.cantidad_duplicados || 0);
  document.getElementById("statCantidad").textContent = String(pagos.cantidad || 0);

  document.getElementById("reporteTotal").textContent = currency(reporte.total_recaudado || 0);
  document.getElementById("reporteRegistrados").textContent = String(reporte.cantidad_registrados || 0);
  document.getElementById("reporteDuplicados").textContent = String(reporte.cantidad_duplicados || 0);
  document.getElementById("reporteFecha").textContent = reporte.fecha || "-";
}

async function loadPagos() {
  const fecha = toApiDate(fechaPagosInput.value);
  const url = fecha ? `/pagos?fecha=${encodeURIComponent(fecha)}` : "/pagos";
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error("No se pudieron cargar los pagos.");
  }

  const data = await response.json();
  renderPagosTable(data.pagos || []);
  document.getElementById("statCantidad").textContent = String(data.cantidad || 0);
  return data;
}

async function loadReporte() {
  const fecha = toApiDate(fechaReporteInput.value);
  const url = fecha ? `/reporte?fecha=${encodeURIComponent(fecha)}` : "/reporte";
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error("No se pudo cargar el reporte.");
  }

  return response.json();
}

async function refreshDashboard() {
  try {
    const [pagos, reporte] = await Promise.all([loadPagos(), loadReporte()]);
    updateSummary(reporte, pagos);
  } catch (error) {
    setStatus(error.message, "error");
  }
}

fileInput.addEventListener("change", () => {
  const file = fileInput.files[0];
  if (!file) {
    imagePreview.hidden = true;
    imagePreview.removeAttribute("src");
    return;
  }

  imagePreview.src = URL.createObjectURL(file);
  imagePreview.hidden = false;
});

uploadForm.addEventListener("submit", async (event) => {
  event.preventDefault();

  const file = fileInput.files[0];
  if (!file) {
    setStatus("Selecciona una imagen antes de procesarla.", "error");
    return;
  }

  const formData = new FormData();
  formData.append("file", file);

  const registrar = registrarInput.checked;
  setStatus("Procesando imagen con OCR...", "neutral");

  try {
    const response = await fetch(`/procesar-imagen?registrar=${registrar}`, {
      method: "POST",
      body: formData,
    });

    const data = await response.json();

    if (!response.ok) {
      throw new Error(data.detail || "No se pudo procesar la imagen.");
    }

    updateResult(data);
    await refreshDashboard();
  } catch (error) {
    setStatus(error.message, "error");
  }
});

loadPagosButton.addEventListener("click", async () => {
  try {
    const pagos = await loadPagos();
    document.getElementById("statCantidad").textContent = String(pagos.cantidad || 0);
  } catch (error) {
    setStatus(error.message, "error");
  }
});

loadReporteButton.addEventListener("click", async () => {
  try {
    const reporte = await loadReporte();
    const pagos = await loadPagos();
    updateSummary(reporte, pagos);
  } catch (error) {
    setStatus(error.message, "error");
  }
});

refreshDashboardButton.addEventListener("click", refreshDashboard);

fechaPagosInput.value = todayHtmlDate();
fechaReporteInput.value = todayHtmlDate();
refreshDashboard();
