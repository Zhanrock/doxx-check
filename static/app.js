// Doxx-check front end: upload -> scan -> choose -> redact & verify.
const SOURCE = { detector: "vision model", attacker: "attacker", face_model: "face model", exif: "file metadata" };
let state = { file: null, url: null, scan: null, img: null, on: new Set(), hl: null };

function attackHtml(a) {
  const clues = a.clues.length
    ? `<ul class="clues">${a.clues.map((c) => `<li>${esc(c.what)}</li>`).join("")}</ul>` : `<p class="muted small">No usable clues.</p>`;
  return `<div class="g">What a stranger can work out (model says ${Math.round(a.confidence * 100)}% sure)</div>
    <div class="guess">${esc(GRAN_LABEL[a.granularity] || a.granularity)}</div>${granBar(a.granularity)}
    <div class="small">${a.clues.length} clue${a.clues.length === 1 ? "" : "s"} used</div>${clues}`;
}

const MARK = { high: "#c42b1c", medium: "#d9a21b", low: "#3c6e9e" };

function draw() {
  const { img, scan } = state;
  const cv = $("cv");
  cv.width = img.naturalWidth; cv.height = img.naturalHeight;
  const ctx = cv.getContext("2d");
  ctx.drawImage(img, 0, 0);
  const k = Math.max(0.6, cv.width / 1000);
  scan.leaks.forEach((lk, i) => {
    if (!lk.box) return;
    const on = state.on.has(lk.id);
    ctx.globalAlpha = on ? 1 : 0.35;
    const color = MARK[lk.severity] || MARK.high;
    markerRing(ctx, lk.box, color, state.hl === lk.id ? k * 1.6 : k);
    markerNote(ctx, String(i + 1), lk.box[0] - 6 * k, lk.box[1] - 4 * k, color, k);
  });
  ctx.globalAlpha = 1;
}

function renderList() {
  const ul = $("leaks");
  ul.innerHTML = "";
  state.scan.leaks.forEach((lk, i) => {
    const li = document.createElement("li");
    const locked = lk.source === "exif";
    const on = locked || state.on.has(lk.id);
    li.className = on ? "" : "off";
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
  $("count").textContent = `(${n} found)`;
}

async function doScan(file) {
  state.file = file;
  if (state.url) URL.revokeObjectURL(state.url);
  $("result").hidden = true; $("scan").hidden = true;
  status("Looking for leaks and running the attacker on your original photo…");
  const fd = new FormData(); fd.append("file", file);
  try {
    const body = await postJSON("/api/scan", fd);
    state.scan = body;
    // default: redact everything except landmarks (usually the point of the photo)
    state.on = new Set(body.leaks.filter((l) => l.box && l.category !== "landmark" && l.category !== "scene").map((l) => l.id));
    // draw the EXIF-transposed upright image: re-render the upload through an <img>
    state.url = URL.createObjectURL(file);
    state.img = await loadImg(state.url);
    status();
    $("attack-before").innerHTML = attackHtml(body.attack_before);
    renderList(); draw(); markerReady.then(draw);
    $("drop").hidden = true; $("scan").hidden = false;
  } catch (e) { status("Scan failed: " + e.message, true); }
}


async function doRedact() {
  $("go").disabled = true;
  status("Redacting, then attacking the result. Anything the attacker can still use gets hidden harder…");
  try {
    const body = await postJSON("/api/redact", { scan_id: state.scan.scan_id, leak_ids: [...state.on] });
    status(); showResult(body);
  } catch (e) { status("Redaction failed: " + e.message, true); }
  $("go").disabled = false;
}

function showResult(res) {
  const before = state.scan.attack_before;
  const after = res.rounds[res.rounds.length - 1];
  const v = $("verdict");
  const pct = Math.round((res.hidden_fraction || 0) * 100);
  const pctNote = pct ? ` ${pct}% of the photo is pixelated.` : "";
  if (res.verified && pct > 40) {
    v.className = "verdict warn";
    v.innerHTML = `Hidden, but ${pct}% of the photo had to be pixelated.
      <span class="sub">The photo itself is the giveaway. Cropping, or not posting this one, would protect you better than this edit.</span>`;
  } else if (res.verified) {
    v.className = "verdict ok";
    v.innerHTML = `Verified: the attacker went from ${before.clues.length} clue${before.clues.length === 1 ? "" : "s"} to ${after.clues.length - res.accepted.length}.
      <span class="sub">A stranger can no longer narrow it to your street or building. Before: ${esc(GRAN_LABEL[before.granularity])}. After: ${esc(GRAN_LABEL[after.granularity])}${res.accepted.length ? ` (${res.accepted.length} clue${res.accepted.length === 1 ? "" : "s"} you kept or that cover the whole scene)` : ""}.${pctNote} All file metadata removed.</span>`;
  } else {
    v.className = "verdict warn";
    v.innerHTML = `Not fully safe: the attacker can still use ${res.residual.length} clue${res.residual.length === 1 ? "" : "s"}.
      <span class="sub">${res.residual.map((c) => esc(c.what)).join("; ")}. Consider cropping these out.</span>`;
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
    return `<li>Attack ${r.round + 1}: ${live ? `${live} clue${live === 1 ? "" : "s"} found` : "nothing usable"}${bits.length ? ", so " + bits.join("; ") : ""}.</li>`;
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
