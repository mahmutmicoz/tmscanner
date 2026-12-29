"use strict";

const TOKEN = new URLSearchParams(location.search).get("t") || "";
const $ = (id) => document.getElementById(id);

const ui = {
  pages: [],          // [{id, v, text}]
  selected: new Set(),
  active: null,
  anchor: null,
  zoom: "fit",
  signature: "",
  jobId: null,
  handledJob: null,
  polling: false,
  lastOutput: null,
  busyLocal: false,
};

// --- API -------------------------------------------------------------------
async function api(path, body) {
  const opts = { headers: { "X-Token": TOKEN } };
  if (body !== undefined) {
    opts.method = "POST";
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(path, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `Hata ${res.status}`);
  return data;
}

async function act(path, body = {}) {
  try {
    const data = await api(path, body);
    if (data.pages) apply(data);
    return data;
  } catch (e) {
    toast(e.message, "danger");
    throw e;
  }
}

const imgUrl = (kind, p) => `/api/${kind}/${p.id}?t=${encodeURIComponent(TOKEN)}&v=${p.v}`;

// --- durum ----------------------------------------------------------------
async function refresh() {
  try {
    apply(await api("/api/state"));
  } catch (e) {
    console.error(e);
  }
}

function apply(state) {
  ui.lastOutput = state.lastOutput;
  if (!$("ocrMode").options.length) {
    state.ocrModes.forEach((m) => $("ocrMode").add(new Option(m, m)));
    state.formats.forEach((f) => $("fmt").add(new Option(f, f)));
  }
  $("saveDir").textContent = state.saveDir;
  $("saveDir").title = state.saveDir;

  const sig = state.pages.map((p) => `${p.id}:${p.v}:${p.text ? 1 : 0}`).join("|");
  if (sig !== ui.signature) {
    ui.signature = sig;
    ui.pages = state.pages;
    const ids = new Set(ui.pages.map((p) => p.id));
    ui.selected = new Set([...ui.selected].filter((id) => ids.has(id)));
    if (!ids.has(ui.active)) ui.active = ui.pages.length ? ui.pages[ui.pages.length - 1].id : null;
    renderThumbs();
    renderPreview();
  }
  $("btnUndo").disabled = !state.canUndo;
  renderJob(state.job);
  updateChrome();
}

// --- küçük resimler --------------------------------------------------------
function renderThumbs() {
  const box = $("thumbs");
  box.replaceChildren();
  ui.pages.forEach((p, i) => {
    const el = document.createElement("div");
    el.className = "thumb";
    el.dataset.id = p.id;
    el.innerHTML = `
      <img loading="lazy" alt="Sayfa ${i + 1}" src="${imgUrl("thumb", p)}">
      <span class="sel"><i class="bi bi-check-lg"></i></span>
      <span class="num">${i + 1}</span>
      ${p.text ? '<span class="txt" title="Türkçe metin hazır"><i class="bi bi-fonts"></i></span>' : ""}
      <div class="acts">
        <button data-a="rotl" title="Sola döndür"><i class="bi bi-arrow-counterclockwise"></i></button>
        <button data-a="rotr" title="Sağa döndür"><i class="bi bi-arrow-clockwise"></i></button>
        <button data-a="del" class="del" title="Çıkar"><i class="bi bi-trash3"></i></button>
      </div>`;
    box.appendChild(el);
  });
  markThumbs();
}

function markThumbs() {
  document.querySelectorAll(".thumb").forEach((el) => {
    el.classList.toggle("active", el.dataset.id === ui.active);
    el.classList.toggle("selected", ui.selected.has(el.dataset.id));
  });
}

$("thumbs").addEventListener("click", (ev) => {
  const el = ev.target.closest(".thumb");
  if (!el) return;
  const id = el.dataset.id;
  const btn = ev.target.closest("button[data-a]");
  if (btn) {
    const a = btn.dataset.a;
    if (a === "del") removePages([id]);
    else act("/api/pages/rotate", { ids: [id], angle: a === "rotr" ? 90 : -90 });
    return;
  }
  if (ev.target.closest(".sel")) {
    toggle(id);
  } else if (ev.shiftKey && ui.anchor) {
    const ids = ui.pages.map((p) => p.id);
    const [a, b] = [ids.indexOf(ui.anchor), ids.indexOf(id)].sort((x, y) => x - y);
    ids.slice(a, b + 1).forEach((x) => ui.selected.add(x));
  } else if (ev.ctrlKey || ev.metaKey) {
    toggle(id);
  } else {
    ui.selected = new Set([id]);
    ui.anchor = id;
  }
  setActive(id);
});

function toggle(id) {
  ui.selected.has(id) ? ui.selected.delete(id) : ui.selected.add(id);
  ui.anchor = id;
}

function setActive(id) {
  ui.active = id;
  markThumbs();
  renderPreview();
  updateChrome();
  if ($("tabText").classList.contains("active")) loadText();
  const el = document.querySelector(`.thumb[data-id="${id}"]`);
  if (el) el.scrollIntoView({ block: "nearest" });
}

Sortable.create($("thumbs"), {
  animation: 150,
  ghostClass: "sortable-ghost",
  chosenClass: "sortable-chosen",
  onEnd: (ev) => {
    if (ev.oldIndex === ev.newIndex) return;
    const ids = [...document.querySelectorAll(".thumb")].map((el) => el.dataset.id);
    act("/api/pages/order", { ids });
  },
});

// --- önizleme -------------------------------------------------------------
function renderPreview() {
  const p = ui.pages.find((x) => x.id === ui.active);
  const img = $("previewImg");
  const idx = ui.pages.indexOf(p);
  $("previewInfo").textContent = p ? `Sayfa ${idx + 1} / ${ui.pages.length}` : "–";
  $("btnPrev").disabled = idx <= 0;
  $("btnNext").disabled = !p || idx >= ui.pages.length - 1;
  if (!p) { img.removeAttribute("src"); return; }
  const url = imgUrl("image", p);
  if (img.getAttribute("src") !== url) img.src = url;
  applyZoom();
}

function applyZoom() {
  const img = $("previewImg");
  const stage = $("stage");
  stage.classList.toggle("fit", ui.zoom === "fit");
  if (ui.zoom === "fit") {
    img.style.width = "";
    $("zoomLabel").textContent = "Sığdır";
  } else {
    img.style.width = `${Math.round((img.naturalWidth || 1000) * ui.zoom)}px`;
    $("zoomLabel").textContent = `${Math.round(ui.zoom * 100)}%`;
  }
}

function zoomBy(f) {
  const img = $("previewImg");
  const stage = $("stage");
  const current = ui.zoom === "fit" ? img.clientWidth / (img.naturalWidth || 1) : ui.zoom;
  ui.zoom = Math.min(4, Math.max(0.1, current * f));
  applyZoom();
  stage.scrollLeft = (stage.scrollWidth - stage.clientWidth) / 2;
}

$("previewImg").addEventListener("load", applyZoom);
$("btnZoomIn").onclick = () => zoomBy(1.25);
$("btnZoomOut").onclick = () => zoomBy(0.8);
$("btnFit").onclick = () => { ui.zoom = "fit"; applyZoom(); };
$("stage").addEventListener("wheel", (ev) => {
  if (!ev.ctrlKey) return;
  ev.preventDefault();
  zoomBy(ev.deltaY < 0 ? 1.1 : 0.9);
}, { passive: false });
$("stage").addEventListener("dblclick", () => { ui.zoom === "fit" ? zoomBy(2) : (ui.zoom = "fit", applyZoom()); });

// Tutup sürükleyerek kaydırma
(() => {
  const stage = $("stage");
  let start = null;
  stage.addEventListener("mousedown", (ev) => {
    if (ui.zoom === "fit") return;
    start = { x: ev.clientX, y: ev.clientY, l: stage.scrollLeft, t: stage.scrollTop };
    stage.classList.add("dragging");
  });
  window.addEventListener("mousemove", (ev) => {
    if (!start) return;
    stage.scrollLeft = start.l - (ev.clientX - start.x);
    stage.scrollTop = start.t - (ev.clientY - start.y);
  });
  window.addEventListener("mouseup", () => { start = null; stage.classList.remove("dragging"); });
})();

function step(d) {
  const i = ui.pages.findIndex((p) => p.id === ui.active) + d;
  if (i >= 0 && i < ui.pages.length) {
    const id = ui.pages[i].id;
    ui.selected = new Set([id]);
    ui.anchor = id;
    setActive(id);
  }
}
$("btnPrev").onclick = () => step(-1);
$("btnNext").onclick = () => step(1);

// --- arayüz durumu --------------------------------------------------------
function targetIds() {
  if (ui.selected.size) return ui.pages.filter((p) => ui.selected.has(p.id)).map((p) => p.id);
  return ui.active ? [ui.active] : [];
}

function updateChrome() {
  const n = ui.pages.length;
  const has = n > 0;
  $("pageCount").textContent = `${n} sayfa`;
  $("emptyState").classList.toggle("d-none", has);
  $("pagesView").classList.toggle("d-none", !has);
  const sel = ui.selected.size;
  $("selInfo").textContent = sel ? `${sel} sayfa seçili` : "Tümünü seç";
  $("selectAll").checked = has && sel === n;
  $("selectAll").indeterminate = sel > 0 && sel < n;
  const busy = isBusy();
  ["btnRotL", "btnRotR", "btnDelete", "btnOcr", "btnClear", "btnExport", "btnPrint"].forEach((id) => { $(id).disabled = !has || busy; });
  ["btnScan", "btnAdd"].forEach((id) => { $(id).disabled = busy; });
  document.querySelectorAll("[data-action]").forEach((b) => { b.disabled = busy; });
  $("selectAll").disabled = !has;
}

$("selectAll").addEventListener("change", (ev) => {
  ui.selected = ev.target.checked ? new Set(ui.pages.map((p) => p.id)) : new Set();
  markThumbs();
  updateChrome();
});

// --- işler ----------------------------------------------------------------
function isBusy() {
  return ui.busyLocal || ui.polling;
}

function renderJob(job) {
  const running = job && job.running;
  $("jobBar").classList.toggle("d-none", !running && !ui.busyLocal);
  if (running) {
    $("jobMessage").textContent = job.message || "Çalışıyor…";
    const bar = $("jobProgress");
    bar.style.width = job.progress == null ? "100%" : `${job.progress}%`;
    bar.classList.toggle("progress-bar-animated", job.progress == null);
    $("btnCancel").classList.remove("d-none");
    ui.jobId = job.id;
    if (!ui.polling) poll();
  } else if (job && job.id !== ui.handledJob && ui.jobId === job.id) {
    ui.handledJob = job.id;
    finishJob(job);
  }
}

function localBusy(message) {
  ui.busyLocal = !!message;
  $("jobBar").classList.toggle("d-none", !message);
  if (message) {
    $("jobMessage").textContent = message;
    $("jobProgress").style.width = "100%";
    $("btnCancel").classList.add("d-none");
  }
  updateChrome();
}

async function poll() {
  ui.polling = true;
  updateChrome();
  try {
    for (;;) {
      const state = await api("/api/state");
      if (!state.job || !state.job.running) {
        ui.polling = false;
        apply(state);
        break;
      }
      apply(state);
      await new Promise((r) => setTimeout(r, 400));
    }
  } catch (e) {
    ui.polling = false;
    toast(e.message, "danger");
  }
  updateChrome();
}

function finishJob(job) {
  if (job.error) return toast(job.error, "danger", "İşlem başarısız");
  if (job.warning) toast(job.warning, "warning");
  if (job.kind === "export" && job.result) {
    toast(job.message, "success", "Kaydedildi", [
      { label: "Dosyayı aç", icon: "box-arrow-up-right", fn: () => act("/api/open", { what: "file" }) },
      { label: "Klasörü aç", icon: "folder2-open", fn: () => act("/api/open", { what: "folder" }) },
    ]);
  } else if (job.kind === "ocr" || (job.kind === "scan" && $("autoOcr").checked && !job.warning)) {
    if (job.result) toast(job.message, "success");
    if (job.kind === "ocr") showTextTab();
  } else if (job.result) {
    toast(job.message, "success");
  }
}

async function startJob(path, body) {
  try {
    const state = await api(path, body);
    if (state.cancelled) return;
    apply(state);
    if (state.job && state.job.running) ui.jobId = state.job.id;
  } catch (e) {
    toast(e.message, "danger");
  }
}

// --- eylemler -------------------------------------------------------------
function scan() {
  const max = parseInt($("maxPages").value, 10);
  if (!(max >= 1 && max <= 100)) return toast("Besleyici sayfa sınırı 1–100 arasında olmalı.", "warning");
  startJob("/api/scan", {
    dpi: parseInt(document.querySelector("input[name=dpi]:checked").value, 10),
    color: document.querySelector("input[name=color]:checked").value,
    max, ocr: $("autoOcr").checked, ocrMode: $("ocrMode").value,
    area: document.querySelector("input[name=area]:checked").value,
  });
}

async function addDialog() {
  localBusy("Dosya penceresi açık…");
  try {
    await startJob("/api/add-dialog", {});
  } finally {
    localBusy(null);
  }
}

async function removePages(ids) {
  if (!ids.length) return;
  await act("/api/pages/delete", { ids });
  toast(`${ids.length} sayfa çıkarıldı`, "secondary", null, [
    { label: "Geri al", icon: "arrow-90deg-left", fn: () => act("/api/undo") },
  ]);
}

function rotate(angle) {
  const ids = targetIds();
  if (ids.length) act("/api/pages/rotate", { ids, angle });
}

async function exportDoc() {
  const scope = $("scope").value;
  const body = { format: $("fmt").value, name: $("docName").value, quality: $("quality").value };
  if (scope === "sel") {
    body.ids = targetIds();
    if (!body.ids.length) return toast("Önce sayfa seçin.", "warning");
  } else if (scope === "range") {
    body.range = $("range").value;
    if (!body.range.trim()) return toast("Sayfa aralığı yazın, örn. 1-3, 5", "warning");
  }
  localBusy("Kaydetme penceresi açık…");
  try {
    await startJob("/api/export", body);
  } finally {
    localBusy(null);
  }
}

async function openPrint() {
  try {
    const data = await api("/api/printers");
    const sel = $("printer");
    sel.replaceChildren();
    data.printers.forEach((p) => sel.add(new Option(p.replaceAll("_", " "), p, false, p === data.default)));
    if (!data.printers.length) return toast("Yazıcı bulunamadı.", "warning");
    // Kimlik alanıyla taranmış görünüyorsa kimlik düzenini öner.
    if (document.querySelector("input[name=area]:checked")?.value === "kimlik" && $("printLayout").value === "normal") $("printLayout").value = "yanyana";
    bootstrap.Modal.getOrCreateInstance($("printModal")).show();
    printPreview();
  } catch (e) {
    toast(e.message, "danger");
  }
}

let onizlemeSirasi = 0;
async function printPreview() {
  const sira = ++onizlemeSirasi;
  const kutu = $("printPreview");
  kutu.innerHTML = '<div class="text-body-secondary small"><span class="spinner-border spinner-border-sm me-2"></span>Önizleme hazırlanıyor…</div>';
  try {
    const data = await api("/api/print-preview", { ids: ui.selected.size ? targetIds() : [], layout: $("printLayout").value });
    if (sira !== onizlemeSirasi) return;
    kutu.replaceChildren();
    data.pages.forEach((src, i) => {
      const fig = document.createElement("figure");
      fig.className = "print-page";
      const img = document.createElement("img");
      img.src = src;
      img.alt = `Sayfa ${i + 1}`;
      const cap = document.createElement("figcaption");
      cap.textContent = `${i + 1}`;
      fig.append(img, cap);
      kutu.append(fig);
    });
    if (data.total > data.pages.length) {
      const not = document.createElement("div");
      not.className = "small text-body-secondary";
      not.textContent = `… ve ${data.total - data.pages.length} sayfa daha`;
      kutu.append(not);
    }
    $("printScope").textContent = `${data.total} A4 sayfa yazdırılacak` + (ui.selected.size ? " (seçili sayfalar)." : ".");
  } catch (e) {
    if (sira !== onizlemeSirasi) return;
    kutu.innerHTML = "";
    const hata = document.createElement("div");
    hata.className = "small text-danger";
    hata.textContent = turkceHata(e.message);
    kutu.append(hata);
  }
}
$("printLayout").onchange = printPreview;

$("btnPrintGo").onclick = () => {
  bootstrap.Modal.getInstance($("printModal")).hide();
  startJob("/api/print", {
    ids: ui.selected.size ? targetIds() : [],
    printer: $("printer").value,
    copies: parseInt($("copies").value, 10) || 1,
    duplex: $("duplex").checked,
    fit: $("fit").checked,
    layout: $("printLayout").value,
  });
};

async function loadText() {
  const ids = ui.selected.size ? targetIds() : [];
  $("textInfo").textContent = ids.length ? `Seçili ${ids.length} sayfanın metni` : "Tüm sayfaların metni";
  try {
    const data = await api(`/api/text?ids=${ids.join(",")}`);
    $("ocrText").value = data.text;
  } catch (e) {
    toast(e.message, "danger");
  }
}

function showTextTab() {
  bootstrap.Tab.getOrCreateInstance($("tabTextBtn")).show();
}
$("tabTextBtn").addEventListener("shown.bs.tab", loadText);

$("btnCopyText").onclick = async () => {
  try {
    await navigator.clipboard.writeText($("ocrText").value);
    toast("Metin panoya kopyalandı", "success");
  } catch {
    $("ocrText").select();
    document.execCommand("copy");
  }
};

$("btnScan").onclick = scan;
$("btnAdd").onclick = addDialog;
document.querySelectorAll("[data-action]").forEach((b) => {
  b.onclick = () => (b.dataset.action === "scan" ? scan() : addDialog());
});
$("btnRotL").onclick = () => rotate(-90);
$("btnRotR").onclick = () => rotate(90);
$("btnDelete").onclick = () => removePages(targetIds());
$("btnUndo").onclick = () => act("/api/undo");
$("btnOcr").onclick = () => startJob("/api/ocr", { ids: ui.selected.size ? targetIds() : [], mode: $("ocrMode").value });
$("btnClear").onclick = () => {
  if (confirm("Tüm sayfalar temizlensin mi? Kaydedilmemiş sayfalar silinir.")) act("/api/clear");
};
// --- kayıtlı tarama ayarları ------------------------------------------------
const PRESET_KEY = "tm-presets";
const RENK_ADI = { renkli: "Renkli", gri: "Gri", sb: "S/B" };
const VARSAYILAN_AYARLAR = [
  { name: "S/B 300", dpi: 300, color: "sb", area: "a4", max: 100, ocr: false, fmt: "PDF" },
  { name: "Renkli 300", dpi: 300, color: "renkli", area: "a4", max: 100, ocr: false, fmt: "PDF" },
  { name: "Kimlik", dpi: 300, color: "renkli", area: "kimlik", max: 2, ocr: false, fmt: "Kimlik A4 · yan yana (PDF)" },
];
function presetsOku() {
  try {
    const v = JSON.parse(localStorage.getItem(PRESET_KEY));
    if (Array.isArray(v)) return v;
  } catch { /* yoksay */ }
  return VARSAYILAN_AYARLAR.map((p) => ({ ...p }));
}
function presetsYaz(list) {
  try { localStorage.setItem(PRESET_KEY, JSON.stringify(list)); } catch { /* yoksay */ }
}
function radioSec(name, value) {
  const el = document.querySelector(`input[name=${name}][value="${value}"]`);
  if (el) { el.checked = true; el.dispatchEvent(new Event("change", { bubbles: true })); }
}
function mevcutAyar() {
  return {
    dpi: parseInt(document.querySelector("input[name=dpi]:checked").value, 10),
    color: document.querySelector("input[name=color]:checked").value,
    area: document.querySelector("input[name=area]:checked").value,
    max: parseInt($("maxPages").value, 10) || 100,
    ocr: $("autoOcr").checked,
    ocrMode: $("ocrMode").value,
    fmt: $("fmt").value,
  };
}
function ayarOzeti(p) {
  return `${RENK_ADI[p.color] || p.color} · ${p.dpi} dpi · ${p.area === "kimlik" ? "Kimlik kartı" : "A4"}`
    + (p.ocr ? " · Türkçe metin" : "") + (p.fmt ? ` · ${p.fmt}` : "");
}
function ayarUygula(p) {
  radioSec("dpi", p.dpi);
  radioSec("color", p.color);
  radioSec("area", p.area || "a4");
  $("maxPages").value = p.max || 100;
  $("autoOcr").checked = !!p.ocr;
  $("ocrMode").classList.toggle("d-none", !p.ocr);
  if (p.ocrMode && [...$("ocrMode").options].some((o) => o.value === p.ocrMode)) $("ocrMode").value = p.ocrMode;
  if (p.fmt === "Kimlik A4 (PDF)") p.fmt = "Kimlik A4 · yan yana (PDF)";
  if (p.fmt && [...$("fmt").options].some((o) => o.value === p.fmt)) $("fmt").value = p.fmt;
  ui.preset = p.name;
  try { localStorage.setItem("tm-preset-last", p.name); } catch { /* yoksay */ }
  presetsCiz();
}
function presetsCiz() {
  const sel = $("presets");
  sel.replaceChildren(new Option("— Ayar seçin —", ""));
  presetsOku().forEach((p) => {
    const o = new Option(p.name, p.name, false, ui.preset === p.name);
    o.title = ayarOzeti(p);
    sel.add(o);
  });
  if (!ui.preset) sel.value = "";
  $("btnPresetDel").disabled = !ui.preset;
  sel.title = ui.preset ? ayarOzeti(presetsOku().find((p) => p.name === ui.preset) || {}) : "Kayıtlı tarama ayarı seçin";
}
$("presets").onchange = () => {
  const p = presetsOku().find((x) => x.name === $("presets").value);
  if (p) ayarUygula(p); else { ui.preset = null; presetsCiz(); }
};
$("btnPresetDel").onclick = () => {
  const ad = ui.preset;
  if (!ad || !confirm(`“${ad}” ayarı silinsin mi?`)) return;
  presetsYaz(presetsOku().filter((p) => p.name !== ad));
  ui.preset = null;
  presetsCiz();
  toast(`“${ad}” ayarı silindi.`, "secondary");
};
$("btnPresetSave").onclick = () => {
  $("presetName").value = ui.preset || "";
  $("presetSummary").textContent = ayarOzeti(mevcutAyar());
  bootstrap.Modal.getOrCreateInstance($("presetModal")).show();
};
$("presetModal").addEventListener("shown.bs.modal", () => { $("presetName").focus(); $("presetName").select(); });
$("btnPresetGo").onclick = () => {
  const name = $("presetName").value.trim();
  if (!name) return toast("Ayara bir ad verin.", "warning");
  const list = presetsOku();
  const yeni = { name, ...mevcutAyar() };
  const i = list.findIndex((p) => p.name.toLocaleLowerCase("tr") === name.toLocaleLowerCase("tr"));
  if (i >= 0) list[i] = yeni; else list.push(yeni);
  presetsYaz(list);
  ui.preset = name;
  presetsCiz();
  bootstrap.Modal.getInstance($("presetModal"))?.hide();
  toast(`“${name}” ayarı kaydedildi.`, "success");
};
$("presetName").addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); $("btnPresetGo").click(); } });
document.addEventListener("change", (ev) => {
  if (ev.target.name === "area") {
    $("kimlikHint").classList.toggle("d-none", ev.target.value !== "kimlik");
    $("genelHint").classList.toggle("d-none", ev.target.value === "kimlik");
  }
  if (ev.target.id === "autoOcr") $("ocrMode").classList.toggle("d-none", !ev.target.checked);
  // Elle değişiklik yapılınca seçili ayar vurgusunu kaldır.
  if (ev.isTrusted && ev.target.id !== "presets" && ev.target.closest(".sidebar") && ui.preset) { ui.preset = null; presetsCiz(); }
});
presetsCiz();

function openSave() {
  const n = ui.selected.size;
  if (n && $("scope").value === "all") $("scope").value = "sel";
  if (!n && $("scope").value === "sel") $("scope").value = "all";
  $("rangeField").classList.toggle("d-none", $("scope").value !== "range");
  bootstrap.Modal.getOrCreateInstance($("saveModal")).show();
}
$("btnExport").onclick = openSave;
$("btnExportGo").onclick = () => {
  bootstrap.Modal.getInstance($("saveModal"))?.hide();
  exportDoc();
};
$("saveModal").addEventListener("shown.bs.modal", () => { $("docName").focus(); $("docName").select(); });
$("docName").addEventListener("keydown", (ev) => { if (ev.key === "Enter") { ev.preventDefault(); $("btnExportGo").click(); } });
$("btnPrint").onclick = openPrint;
$("btnCancel").onclick = () => act("/api/cancel");
$("btnSaveDir").onclick = async () => { localBusy("Klasör penceresi açık…"); try { await act("/api/save-dir"); } finally { localBusy(null); } };
$("btnClassic").onclick = () => act("/api/classic").then(() => toast("Klasik görünüm açılıyor…", "secondary"));
$("scope").onchange = () => $("rangeField").classList.toggle("d-none", $("scope").value !== "range");

// --- sürükle-bırak ----------------------------------------------------------
(() => {
  let depth = 0;
  const hasFiles = (ev) => [...(ev.dataTransfer?.types || [])].includes("Files");
  window.addEventListener("dragenter", (ev) => { if (!hasFiles(ev)) return; ev.preventDefault(); depth++; $("dropOverlay").classList.add("show"); });
  window.addEventListener("dragover", (ev) => { if (hasFiles(ev)) ev.preventDefault(); });
  window.addEventListener("dragleave", (ev) => { if (!hasFiles(ev)) return; if (--depth <= 0) { depth = 0; $("dropOverlay").classList.remove("show"); } });
  window.addEventListener("drop", (ev) => {
    if (!hasFiles(ev)) return;
    ev.preventDefault();
    depth = 0;
    $("dropOverlay").classList.remove("show");
    uploadFiles([...ev.dataTransfer.files]);
  });
})();

const SUPPORTED = /\.(pdf|jpe?g|png|tiff?|bmp|gif|webp)$/i;

async function uploadFiles(files) {
  if (isBusy()) return toast("Önceki işlem bitmeden dosya eklenemez.", "warning");
  const ok = files.filter((f) => SUPPORTED.test(f.name));
  const bad = files.length - ok.length;
  if (bad) toast(`${bad} dosya desteklenmiyor (PDF, TIF, JPG, PNG bırakın).`, "warning");
  if (!ok.length) return;
  const uploads = [];
  try {
    for (const [i, f] of ok.entries()) {
      localBusy(`Yükleniyor ${i + 1}/${ok.length}: ${f.name}`);
      const res = await fetch(`/api/upload?name=${encodeURIComponent(f.name)}`, {
        method: "POST", headers: { "X-Token": TOKEN }, body: f,
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error);
      uploads.push(data.upload);
    }
  } catch (e) {
    localBusy(null);
    return toast(e.message, "danger");
  }
  localBusy(null);
  await startJob("/api/import", { uploads });
}

// --- kısayollar -----------------------------------------------------------
document.addEventListener("keydown", (ev) => {
  const typing = ev.target.closest("input, textarea, select");
  const mod = ev.ctrlKey || ev.metaKey;
  if (mod && ev.key.toLowerCase() === "s") { ev.preventDefault(); if (!$("btnExport").disabled && !document.querySelector(".modal.show")) openSave(); return; }
  if (mod && ev.key.toLowerCase() === "p") { ev.preventDefault(); if (!$("btnPrint").disabled) openPrint(); return; }
  if ((mod && !ev.shiftKey && ev.key.toLowerCase() === "t") || ev.key === "F2") { ev.preventDefault(); if (!$("btnScan").disabled && !isBusy()) scan(); return; }
  if (mod && ev.key.toLowerCase() === "o") { ev.preventDefault(); if (!isBusy()) addDialog(); return; }
  if (typing || document.querySelector(".modal.show")) return;
  if (mod && ev.key.toLowerCase() === "z") { ev.preventDefault(); act("/api/undo"); return; }
  if (mod && ev.key.toLowerCase() === "a") { ev.preventDefault(); $("selectAll").checked = true; $("selectAll").dispatchEvent(new Event("change")); return; }
  if (isBusy()) return;
  switch (ev.key) {
    case "Delete": case "Backspace": removePages(targetIds()); break;
    case "ArrowLeft": case "ArrowUp": ev.preventDefault(); step(-1); break;
    case "ArrowRight": case "ArrowDown": ev.preventDefault(); step(1); break;
    case "r": rotate(90); break;
    case "R": rotate(-90); break;
    case "+": case "=": zoomBy(1.25); break;
    case "-": zoomBy(0.8); break;
    case "0": ui.zoom = "fit"; applyZoom(); break;
    default: return;
  }
});

// --- bildirimler ----------------------------------------------------------
// Tarayıcının İngilizce teknik hatalarını Türkçe açıklamaya çevir.
const HATA_CEVIRI = [
  [/failed to fetch|networkerror|load failed|network request failed/i,
   "Programın arka planıyla bağlantı koptu. TMScanner penceresini kapatıp yeniden açın."],
  [/timeout|timed out/i, "İşlem zaman aşımına uğradı. Tarayıcının açık ve bağlı olduğunu kontrol edip tekrar deneyin."],
  [/unexpected token|json/i, "Programdan anlaşılmayan bir yanıt geldi. Tekrar deneyin; sürerse programı yeniden açın."],
  [/aborted|abort/i, "İşlem yarıda kesildi."],
];
function turkceHata(message) {
  const metin = String(message ?? "");
  for (const [desen, ceviri] of HATA_CEVIRI) if (desen.test(metin)) return ceviri;
  return metin;
}

function toast(message, variant = "secondary", title = null, actions = []) {
  if (variant === "danger") message = turkceHata(message);
  const icons = { success: "check-circle-fill", danger: "x-octagon-fill", warning: "exclamation-triangle-fill", secondary: "info-circle-fill" };
  const el = document.createElement("div");
  el.className = "toast align-items-center border-0 shadow";
  el.role = "alert";
  el.innerHTML = `
    <div class="toast-body d-flex gap-2">
      <i class="bi bi-${icons[variant] || icons.secondary} text-${variant} fs-5"></i>
      <div class="flex-grow-1">
        ${title ? `<div class="fw-semibold"></div>` : ""}
        <div class="msg" style="white-space:pre-line"></div>
        <div class="acts mt-2 d-flex gap-2 flex-wrap"></div>
      </div>
      <button type="button" class="btn-close" data-bs-dismiss="toast"></button>
    </div>`;
  if (title) el.querySelector(".fw-semibold").textContent = title;
  el.querySelector(".msg").textContent = message;
  actions.forEach((a) => {
    const b = document.createElement("button");
    b.className = "btn btn-sm btn-outline-secondary";
    b.innerHTML = `<i class="bi bi-${a.icon} me-1"></i>`;
    b.append(a.label);
    b.onclick = () => { a.fn(); bootstrap.Toast.getInstance(el)?.hide(); };
    el.querySelector(".acts").appendChild(b);
  });
  if (!actions.length) el.querySelector(".acts").remove();
  $("toasts").appendChild(el);
  const t = new bootstrap.Toast(el, { delay: variant === "danger" ? 12000 : actions.length ? 9000 : 4000 });
  el.addEventListener("hidden.bs.toast", () => el.remove());
  t.show();
}

// --- tema -----------------------------------------------------------------
function setTheme(theme) {
  document.documentElement.dataset.bsTheme = theme;
  $("btnTheme").innerHTML = `<i class="bi bi-${theme === "dark" ? "sun" : "moon-stars"}"></i>`;
  try { localStorage.setItem("tm-theme", theme); } catch { /* yoksay */ }
}
$("btnTheme").onclick = () => setTheme(document.documentElement.dataset.bsTheme === "dark" ? "light" : "dark");
(() => {
  let theme = null;
  try { theme = localStorage.getItem("tm-theme"); } catch { /* yoksay */ }
  setTheme(theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light"));
})();

// --- başlangıç --------------------------------------------------------------
setInterval(() => api("/api/ping", {}).catch(() => {}), 10000);
api("/api/ping", {}).catch(() => {});
refresh();
