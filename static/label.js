// Minimal box labeller for the eval set. Boxes are stored in natural-image pixels.
const $ = (id) => document.getElementById(id);
const CATS = ["face", "address_number", "street_sign", "vehicle_plate", "transit", "logo_or_uniform",
  "document", "screen", "reflection", "landmark", "other"];
let files = [], idx = 0, img = null, labels = {}, drag = null;

CATS.forEach((c, i) => { const o = document.createElement("option"); o.value = c; o.textContent = `${i < 9 ? i + 1 + " · " : ""}${c}`; $("cat").appendChild(o); });

const cur = () => files[idx]?.name;
const boxes = () => (labels[cur()] ||= []);

function toImg(e) {
  const cv = $("lc"), r = cv.getBoundingClientRect();
  return [Math.round((e.clientX - r.left) * cv.width / r.width), Math.round((e.clientY - r.top) * cv.height / r.height)];
}

function draw() {
  const cv = $("lc"), ctx = cv.getContext("2d");
  if (!img) return;
  ctx.drawImage(img, 0, 0);
  const lw = Math.max(2, cv.width / 400);
  ctx.lineWidth = lw; ctx.font = `${Math.max(14, cv.width / 60)}px system-ui`;
  boxes().forEach((b) => {
    const [x1, y1, x2, y2] = b.box;
    ctx.strokeStyle = "#7c6cff"; ctx.strokeRect(x1, y1, x2 - x1, y2 - y1);
    ctx.fillStyle = "#7c6cff"; ctx.fillText(b.category, x1 + 4, Math.max(16, y1 - 6));
  });
  if (drag?.end) { ctx.strokeStyle = "#ffb547"; const [a, b] = drag.start, [c, d] = drag.end; ctx.strokeRect(a, b, c - a, d - b); }
  $("boxes").innerHTML = boxes().map((b, i) => `<li><span>${b.category} [${b.box.join(", ")}]</span><button class="link" data-i="${i}">remove</button></li>`).join("");
  $("boxes").querySelectorAll("button").forEach((btn) => btn.onclick = () => { boxes().splice(+btn.dataset.i, 1); draw(); });
}

async function show() {
  if (!files.length) return;
  const url = URL.createObjectURL(files[idx]);
  img = await new Promise((res) => { const i = new Image(); i.onload = () => res(i); i.src = url; });
  $("lc").width = img.naturalWidth; $("lc").height = img.naturalHeight;
  $("name").textContent = cur(); $("pos").textContent = `${idx + 1} / ${files.length}`;
  draw();
}

$("files").onchange = (e) => { files = [...e.target.files].sort((a, b) => a.name.localeCompare(b.name)); idx = 0; show(); };
$("prev").onclick = () => { if (idx > 0) { idx--; show(); } };
$("next").onclick = () => { if (idx < files.length - 1) { idx++; show(); } };
$("lc").onmousedown = (e) => { drag = { start: toImg(e) }; };
$("lc").onmousemove = (e) => { if (drag) { drag.end = toImg(e); draw(); } };
window.onmouseup = (e) => {
  if (!drag || !drag.end) { drag = null; return; }
  const [a, b] = drag.start, [c, d] = drag.end;
  const box = [Math.min(a, c), Math.min(b, d), Math.max(a, c), Math.max(b, d)];
  if (box[2] - box[0] > 4 && box[3] - box[1] > 4) boxes().push({ category: $("cat").value, box });
  drag = null; draw();
};
window.onkeydown = (e) => {
  if (e.key >= "1" && e.key <= "9") $("cat").selectedIndex = +e.key - 1;
  else if (e.key === "ArrowRight") $("next").click();
  else if (e.key === "ArrowLeft") $("prev").click();
  else if (e.key === "Backspace" && files.length) { boxes().pop(); draw(); e.preventDefault(); }
};
$("export").onclick = () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(labels, null, 2)], { type: "application/json" }));
  a.download = "labels.json"; a.click();
};
$("import").onclick = () => $("imp").click();
$("imp").onchange = async (e) => { labels = JSON.parse(await e.target.files[0].text()); draw(); };
