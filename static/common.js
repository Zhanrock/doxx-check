// Shared helpers for both tabs.
const $ = (id) => document.getElementById(id);
const GRAN = ["exact_address", "street", "neighbourhood", "city", "country", "none"];
const GRAN_LABEL = { exact_address: "Exact building", street: "Street", neighbourhood: "Neighbourhood",
  city: "City", country: "Country only", none: "Nothing" };
const COLORS = { high: "#ff5d5d", medium: "#ffb547", low: "#6fb3ff" };
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
const granLevel = (g) => { const i = GRAN.indexOf(g); return i < 0 ? 0 : 5 - i; }; // 5 = exact ... 0 = nothing

function status(msg, err = false) {
  const el = $("status");
  if (!msg) { el.hidden = true; return; }
  el.hidden = false;
  el.className = "status" + (err ? " err" : "");
  el.innerHTML = err ? esc(msg) : `<span class="spin"></span>${esc(msg)}`;
}

function granBar(g) {
  const lvl = granLevel(g);
  return `<div class="gran${lvl <= 3 ? " safe" : ""}">${[1, 2, 3, 4, 5].map((i) => `<span class="${i <= lvl ? "on" : ""}"></span>`).join("")}</div>`;
}

function loadImg(src) {
  return new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = src; });
}

async function postJSON(url, body) {
  const r = await fetch(url, body instanceof FormData ? { method: "POST", body }
    : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const text = await r.text();
  let out = {};
  try { out = JSON.parse(text); } catch { if (!r.ok) throw new Error(`HTTP ${r.status}: ${text.slice(0, 200)}`); }
  if (!r.ok) throw new Error(out.error || out.detail || r.statusText);
  return out;
}

document.querySelectorAll(".tab").forEach((t) => t.onclick = () => {
  document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("on", x === t));
  $("tab-audit").hidden = t.dataset.tab !== "audit";
  $("tab-single").hidden = t.dataset.tab !== "single";
  status();
});
