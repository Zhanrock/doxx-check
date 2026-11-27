// Doxx-check front end: upload -> scan -> choose -> redact & verify.
const $ = (id) => document.getElementById(id);
const GRAN = ["exact_address", "street", "neighbourhood", "city", "country", "none"];
const GRAN_LABEL = { exact_address: "Exact address", street: "Street", neighbourhood: "Neighbourhood",
  city: "City", country: "Country only", none: "Nothing" };
const COLORS = { high: "#ff5d5d", medium: "#ffb547", low: "#6fb3ff" };
const SOURCE = { detector: "vision model", attacker: "attacker", face_model: "face model", exif: "file metadata" };

let state = { file: null, url: null, scan: null, img: null, on: new Set(), hl: null };

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function status(msg, err = false) {
  const el = $("status");
  if (!msg) { el.hidden = true; return; }
  el.hidden = false;
  el.className = "status" + (err ? " err" : "");
  el.innerHTML = err ? esc(msg) : `<span class="spin"></span>${esc(msg)}`;
}

function granBar(g) {
  const idx = GRAN.indexOf(g);
  const lvl = idx < 0 ? 0 : 5 - idx; // 5 = exact address, 0 = nothing
  const safe = lvl <= 1;
  return `<div class="gran${safe ? " safe" : ""}">${[1, 2, 3, 4, 5].map((i) => `<span class="${i <= lvl ? "on" : ""}"></span>`).join("")}</div>`;
}

function attackHtml(a) {
  const clues = a.clues.length
    ? `<ul class="clues">${a.clues.map((c) => `<li>${esc(c.what)}</li>`).join("")}</ul>` : `<p class="muted small">No usable clues.</p>`;
  return `<div class="g">Attacker's best guess · ${esc(GRAN_LABEL[a.granularity] || a.granularity)} · ${Math.round(a.confidence * 100)}% sure</div>
    <div class="guess">${esc(a.location_guess || "—")}</div>${granBar(a.granularity)}
    <div class="small">${a.clues.length} clue${a.clues.length === 1 ? "" : "s"} used</div>${clues}`;
}

function draw() {
  const { img, scan } = state;
  const cv = $("cv");
  cv.width = img.naturalWidth; cv.height = img.naturalHeight;
  const ctx = cv.getContext("2d");
  ctx.drawImage(img, 0, 0);
  const lw = Math.max(2, Math.round(cv.width / 400));
  scan.leaks.forEach((lk, i) => {
    if (!lk.box) return;
    const [x1, y1, x2, y2] = lk.box;
    const on = state.on.has(lk.id);
    ctx.globalAlpha = on ? 1 : 0.35;
    ctx.strokeStyle = COLORS[lk.severity] || "#fff";
    ctx.lineWidth = state.hl === lk.id ? lw * 2.5 : lw;
    ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);
    const r = Math.max(11, Math.round(cv.width / 90));
    ctx.fillStyle = ctx.strokeStyle;
    ctx.beginPath(); ctx.arc(x1, y1, r, 0, 7); ctx.fill();
    ctx.fillStyle = "#111"; ctx.font = `bold ${Math.round(r * 1.1)}px system-ui`;
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillText(String(i + 1), x1, y1 + 1);
  });
  ctx.globalAlpha = 1;
}

function renderList() {
  const ul = $("leaks");
  ul.innerHTML = "";
  state.scan.leaks.forEach((lk, i) => {
    const li = document.createElement("li");
    const on = state.on.has(lk.id);
    li.className = on ? "" : "off";
    const locked = lk.source === "exif";
    li.innerHTML = `<input type="checkbox" ${on ? "checked" : ""} ${locked ? "disabled" : ""}>
      <div class="t"><b class="sev-${esc(lk.severity)}">${lk.box ? i + 1 : "•"}</b>${esc(lk.label)}
      <span class="chip">${esc(SOURCE[lk.source] || lk.source)}</span>
      <div class="reason">${esc(lk.reason)}${locked ? " <i>Always removed.</i>" : ""}</div></div>`;
    li.onclick = (e) => {
      if (locked) return;
      if (e.target.tagName !== "INPUT") li.querySelector("input").checked = !li.querySelector("input").checked;
      li.querySelector("input").checked ? state.on.add(lk.id) : state.on.delete(lk.id);
      li.className = state.on.has(lk.id) ? "" : "off";
      draw();
    };
    li.onmouseenter = () => { state.hl = lk.id; draw(); };
    li.onmouseleave = () => { state.hl = null; draw(); };
    ul.appendChild(li);
  });
  const n = state.scan.leaks.length;
  $("count").textContent = `· ${n} found`;
}

async function doScan(file) {
  state.file = file;
  if (state.url) URL.revokeObjectURL(state.url);
  $("result").hidden = true; $("scan").hidden = true;
  status("Looking for leaks and running the attacker on your original photo…");
  const fd = new FormData(); fd.append("file", file);
  try {
    const r = await fetch("/api/scan", { method: "POST", body: fd });
    const body = await r.json();
    if (!r.ok) throw new Error(body.error || body.detail || r.statusText);
    state.scan = body;
    // default: redact everything except landmarks (usually the point of the photo)
    state.on = new Set(body.leaks.filter((l) => l.box && l.category !== "landmark").map((l) => l.id));
    // draw the EXIF-transposed upright image: re-render the upload through an <img>
    state.url = URL.createObjectURL(file);
    state.img = await loadImg(state.url);
    status();
    $("attack-before").innerHTML = attackHtml(body.attack_before);
    renderList(); draw();
    $("drop").hidden = true; $("scan").hidden = false;
  } catch (e) { status("Scan failed: " + e.message, true); }
}

function loadImg(src) {
  return new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = src; });
}

async function doRedact() {
  $("go").disabled = true;
  status("Redacting, then attacking the result. Anything the attacker can still use gets hidden harder…");
  try {
    const r = await fetch("/api/redact", { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scan_id: state.scan.scan_id, leak_ids: [...state.on] }) });
    const body = await r.json();
    if (!r.ok) throw new Error(body.error || body.detail || r.statusText);
    status(); showResult(body);
  } catch (e) { status("Redaction failed: " + e.message, true); }
  $("go").disabled = false;
}

function showResult(res) {
  const before = state.scan.attack_before;
  const after = res.rounds[res.rounds.length - 1];
  const v = $("verdict");
  if (res.verified) {
    v.className = "verdict ok";
    v.innerHTML = `Verified: the attacker went from ${before.clues.length} clue${before.clues.length === 1 ? "" : "s"} to ${after.clues.length - res.accepted.length}.
      <span class="sub">Before: ${esc(GRAN_LABEL[before.granularity])}. After: ${esc(GRAN_LABEL[after.granularity])}${res.accepted.length ? ` (${res.accepted.length} clue${res.accepted.length === 1 ? "" : "s"} you chose to keep)` : ""}. All file metadata removed.</span>`;
  } else {
    v.className = "verdict warn";
    v.innerHTML = `Not fully safe: the attacker can still use ${res.residual.length} clue${res.residual.length === 1 ? "" : "s"}.
      <span class="sub">${res.residual.map((c) => esc(c.what)).join(" · ")}. Consider cropping these out.</span>`;
  }
  $("img-before").src = state.url;
  $("img-after").src = res.image;
  $("dl").href = res.image;
  $("att-b").innerHTML = attackHtml(before);
  $("att-a").innerHTML = attackHtml(after);
  const names = Object.fromEntries(res.leaks.map((l) => [l.id, l.label]));
  $("rounds").innerHTML = res.rounds.map((r) => {
    const bits = [];
    if (r.escalated.length) bits.push(`still readable, so pixelated harder: ${r.escalated.map((id) => esc(names[id] || id)).join(", ")}`);
    if (r.added.length) bits.push(`new clue found and hidden: ${r.added.map((id) => esc(names[id] || id)).join(", ")}`);
    if (r.accepted.length) bits.push(`${r.accepted.length} clue(s) in areas you kept`);
    const live = r.clues.length - r.accepted.length;
    return `<li>Attack ${r.round + 1}: ${live ? `${live} clue${live === 1 ? "" : "s"} found` : "nothing usable"}${bits.length ? " → " + bits.join("; ") : ""}.</li>`;
  }).join("");
  $("scan").hidden = true; $("result").hidden = false;
  window.scrollTo({ top: 0, behavior: "smooth" });
}

function reset() {
  $("result").hidden = true; $("scan").hidden = true; $("drop").hidden = false; $("file").value = "";
}

const drop = $("drop");
$("pick").onclick = (e) => { e.stopPropagation(); $("file").click(); };
drop.onclick = () => $("file").click();
$("file").onchange = (e) => e.target.files[0] && doScan(e.target.files[0]);
drop.ondragover = (e) => { e.preventDefault(); drop.classList.add("over"); };
drop.ondragleave = () => drop.classList.remove("over");
drop.ondrop = (e) => { e.preventDefault(); drop.classList.remove("over"); e.dataTransfer.files[0] && doScan(e.dataTransfer.files[0]); };
$("go").onclick = doRedact;
$("again").onclick = reset;
