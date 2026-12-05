// Profile audit tab: order posts -> cross-post attack -> keystones -> fix & re-attack.
const A = { files: [], urls: [], audit: null, fixed: null };

function renderStrip() {
  $("a-strip").innerHTML = A.urls.map((u, i) =>
    `<figure class="thumb"><img src="${u}" alt=""><figcaption>${i + 1}  ${esc(A.files[i].name)}</figcaption></figure>`).join("");
}

function pickPosts(fileList) {
  const files = [...fileList].filter((f) => f.type.startsWith("image/"));
  if (files.length < 2 || files.length > 20) { status(`Pick between 2 and 20 photos (you picked ${files.length}).`, true); return; }
  status();
  A.urls.forEach((u) => URL.revokeObjectURL(u));
  A.files = files.sort((a, b) => a.lastModified - b.lastModified); // oldest first, like a feed
  A.urls = A.files.map((f) => URL.createObjectURL(f));
  A.audit = A.fixed = null;
  renderStrip();
  $("a-drop").hidden = true; $("a-ready").hidden = false; $("a-result").hidden = true;
}

async function runAudit() {
  $("a-run").disabled = true;
  status(`Attacking ${A.files.length} posts together, the way a patient stalker would. On the free tier this can take a few minutes…`);
  const fd = new FormData();
  A.files.forEach((f) => fd.append("files", f));
  try {
    A.audit = await postJSON("/api/audit", fd);
    status(); showAudit();
  } catch (e) { status("Audit failed: " + e.message, true); }
  $("a-run").disabled = false;
}

async function cardCanvas(src, clues, cls) {
  const [img] = await Promise.all([loadImg(src), markerReady]);
  const cv = document.createElement("canvas");
  cv.width = img.naturalWidth; cv.height = img.naturalHeight;
  const ctx = cv.getContext("2d");
  ctx.drawImage(img, 0, 0);
  const k = Math.max(1, cv.width / 300);  // frames show at ~230px wide, so thicken the stroke to stay visible
  (clues || []).forEach((c) => {
    const color = cls === "keystone" ? "#c42b1c" : cls === "supporting" ? "#d9a21b" : "#3c6e9e";
    markerRing(ctx, c.box, color, k);
  });
  return cv;
}

const PLACE = { exact_address: "building", street: "street", neighbourhood: "estate", city: "city", country: "country", none: "nothing" };

function verdictHtml(gran, gps, after) {
  const lvl = granLevel(gran);
  const what = GRAN_LABEL[gran] || gran;
  if (lvl <= 3 && !gps) {
    return [`ok`, after ? `Fixed. A stranger can no longer find your block, only your ${PLACE[gran]}.`
      : `A stranger can't find your block from these posts, only your ${PLACE[gran]}.`,
      after ? "The attacker ran again on the fixed posts and lost your block. Your general area may still be visible."
            : "Your general area may be visible, but nothing here points to your building."];
  }
  const gpsNote = gps ? ` ${plural(gps, "photo")} also store${gps === 1 ? "s" : ""} GPS in the file, which gives the exact spot by itself.` : "";
  return [`bad`, `From these posts, a stranger could find your ${PLACE[gran]}.`,
    `No special skills needed: just a free AI model and these posts.${gpsNote}`];
}

async function showAudit() {
  const a = A.audit;
  const [cls, head, sub] = verdictHtml(a.final.granularity, a.gps_count, false);
  $("a-verdict").className = "verdict " + (cls === "ok" ? "ok" : "bad");
  $("a-verdict").innerHTML = `${esc(head)}<span class="sub">${esc(sub)}</span>`;

  $("a-timeline").innerHTML = a.checkpoints.map((c) =>
    `<div class="step"><div class="k">After ${plural(c.k, "post")}</div>${granBar(c.granularity)}</div>`).join("");

  const grid = $("a-grid");
  grid.innerHTML = "";
  for (const p of a.photos) {
    const card = document.createElement("div");
    card.className = "pcard " + p.importance;
    const badge = { keystone: "Keystone", supporting: "Helps", none: "Harmless" }[p.importance];
    card.innerHTML = `<div class="pc-img" data-frame="${p.index + 1}"></div>
      <div class="pc-body"><div><span class="badge ${p.importance}">${badge}</span>
      ${p.gps ? '<span class="badge keystone">GPS in file</span>' : ""}</div>
      ${p.clues.length ? `<ul class="clues">${p.clues.map((c) => `<li>${esc(c.what)}</li>`).join("")}</ul>` : '<p class="muted small">Nothing used.</p>'}
      <div class="pc-dl"></div></div>`;
    card.querySelector(".pc-img").appendChild(await cardCanvas(A.urls[p.index], p.clues, p.importance));
    grid.appendChild(card);
  }
  const needsFix = granLevel(a.final.granularity) > 2 || a.gps_count > 0;
  $("a-fix").hidden = !needsFix;
  $("a-rounds-card").hidden = true;
  $("a-ready").hidden = true; $("a-result").hidden = false;
}

async function runFix() {
  $("a-fix").disabled = true;
  status("Hiding the keystone clues, then attacking the whole set again…");
  try {
    const f = await postJSON("/api/audit/fix", { audit_id: A.audit.audit_id });
    A.fixed = f;
    status(); await showFix();
  } catch (e) { status("Fix failed: " + e.message, true); }
  $("a-fix").disabled = false;
}

async function showFix() {
  const f = A.fixed, a = A.audit;
  const [cls, head, sub] = verdictHtml(f.after.granularity, 0, true);
  const before = GRAN_LABEL[a.final.granularity];
  $("a-verdict").className = "verdict " + (cls === "ok" ? "ok" : "warn");
  $("a-verdict").innerHTML = cls === "ok"
    ? `${esc(head)}<span class="sub">Before: ${esc(before)}. After: ${esc(GRAN_LABEL[f.after.granularity])}. ${plural(f.photos.filter((p) => p.changed).length, "post")} edited; GPS and other metadata removed from all of them.</span>`
    : `Still too precise: a stranger could find your ${PLACE[f.after.granularity]}.<span class="sub">The attacker still found its way after ${plural(f.rounds.length, "round")}. Consider deleting the keystone posts below instead of editing them.</span>`;

  $("a-timeline").querySelector(".step.after")?.remove();
  $("a-timeline").insertAdjacentHTML("beforeend",
    `<div class="step after"><div class="k">After the fix</div>${granBar(f.after.granularity)}</div>`);

  $("a-rounds-card").hidden = false;
  $("a-rounds").innerHTML = f.rounds.map((r) =>
    `<li>Edited ${plural(r.fixed_photos.length, "post")} (${r.fixed_photos.map((i) => "#" + (i + 1)).join(", ")}), and the attacker now gets: ${esc(GRAN_LABEL[r.granularity])}.</li>`).join("")
    || "<li>Nothing to edit; metadata removed.</li>";

  const cards = [...$("a-grid").children];
  for (const p of f.photos) {
    const card = cards[p.index];
    const after = f.after_photos[p.index];
    if (p.changed) {
      const holder = card.querySelector(".pc-img");
      holder.innerHTML = "";
      holder.appendChild(await cardCanvas(p.image, after.clues, after.importance));
      card.className = "pcard fixed";
      card.querySelector(".badge").textContent = "Fixed";
      card.querySelector(".badge").className = "badge fixedb";
      const list = card.querySelector(".clues, .pc-body p.muted");
      const html = after.clues.length
        ? `<ul class="clues">${after.clues.map((c) => `<li>Still visible: ${esc(c.what)}</li>`).join("")}</ul>`
        : '<p class="muted small">Nothing usable left.</p>';
      if (list) list.outerHTML = html;
    }
    if ((f.delete_suggested || []).includes(p.index)) {
      card.querySelector(".pc-body").insertAdjacentHTML("beforeend",
        '<p class="small" style="color:var(--red)">Hiding the text wasn\'t enough, and editing more would ruin the photo. Crop out what gives it away, or don\'t post this one.</p>');
    }
    card.querySelector(".pc-dl").innerHTML = `<a class="link small" download="post-${p.index + 1}-clean.jpg" href="${p.image}">Download clean copy</a>`;
  }
  $("a-fix").hidden = true;
}

function resetAudit() {
  $("a-drop").hidden = false; $("a-ready").hidden = true; $("a-result").hidden = true;
  $("a-file").value = ""; status();
}

const aDrop = $("a-drop");
$("a-pick").onclick = (e) => { e.stopPropagation(); $("a-file").click(); };
aDrop.onclick = () => $("a-file").click();
$("a-file").onchange = (e) => pickPosts(e.target.files);
aDrop.ondragover = (e) => { e.preventDefault(); aDrop.classList.add("over"); };
aDrop.ondragleave = () => aDrop.classList.remove("over");
aDrop.ondrop = (e) => { e.preventDefault(); aDrop.classList.remove("over"); pickPosts(e.dataTransfer.files); };
$("a-run").onclick = runAudit;
$("a-clear").onclick = resetAudit;
$("a-again").onclick = resetAudit;
$("a-fix").onclick = runFix;
