// Review screen. Plain JavaScript, no build step. Talks to app/server.py.
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
let filter = "needs review", current = null, selected = null, queue = [];

const userBox = $("#user");
userBox.value = localStorage.getItem("reviewer") || "";
userBox.addEventListener("input", () => { localStorage.setItem("reviewer", userBox.value.trim()); userBox.classList.remove("need"); });

function toast(msg) { const t = $("#toast"); t.textContent = msg; t.classList.add("on"); setTimeout(() => t.classList.remove("on"), 2200); }

async function api(path, body) {
  const opt = body ? { method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ ...body, user: userBox.value.trim() }) } : {};
  const r = await fetch(path, opt);
  const j = await r.json();
  if (!r.ok) { if (/name/.test(j.error)) { userBox.classList.add("need"); userBox.focus(); } toast(j.error || "Something went wrong"); throw new Error(j.error); }
  return j;
}

// ---- tabs ----
document.querySelectorAll(".tabs button").forEach(b => b.onclick = () => showTab(b.dataset.tab));
function showTab(name) {
  document.querySelectorAll(".tabs button").forEach(b => b.classList.toggle("on", b.dataset.tab === name));
  document.querySelectorAll(".view").forEach(v => v.classList.toggle("on", v.id === name));
  if (name === "dash") loadDash();
  if (name === "log") loadLog();
  if (name === "tray") loadQueue();
}

// ---- in-tray ----
document.querySelectorAll(".filters button").forEach(b => b.onclick = () => {
  filter = b.dataset.f;
  document.querySelectorAll(".filters button").forEach(x => x.classList.toggle("on", x === b));
  renderList();
});

const STATUS = { "needs review": ["needs", n => `${n} to check`], ready: ["ready", () => "ready to approve"],
  approved: ["approved", () => "approved"], auto: ["auto", () => "no check needed"] };

async function loadQueue() { queue = await api("/api/queue"); renderList(); }

function renderList() {
  const items = queue.filter(d => filter === "all" || d.status === "needs review" || d.status === "ready");
  $("#n-needs").textContent = queue.filter(d => d.status === "needs review" || d.status === "ready").length;
  $("#n-all").textContent = queue.length;
  $("#docs").innerHTML = items.map(d => {
    const [cls, txt] = STATUS[d.status];
    return `<li data-id="${d.id}" class="${current && current.id === d.id ? "on" : ""}">
      <div class="t">${esc(d.title)}</div>
      <div class="s">${esc(d.type_label)} <span class="q">${d.quality}</span>
        <span class="pill ${cls}">${txt(d.open)}</span>
        ${d.warnings ? `<span class="pill warn">${d.warnings} warning${d.warnings > 1 ? "s" : ""}</span>` : ""}</div></li>`;
  }).join("") || `<li class="muted">Nothing waiting. Switch to All to see every document.</li>`;
  document.querySelectorAll("#docs li[data-id]").forEach(li => li.onclick = () => openDoc(li.dataset.id));
}

async function openDoc(id) {
  current = await api("/api/doc/" + id);
  selected = (current.fields.find(f => f.status === "open") || current.fields[0]).field;
  showTab("tray");
  renderDoc();
}

const BADGE = { open: "Please check", auto: "Confident", accepted: "Checked", changed: "Changed" };

function renderDoc() {
  const d = current;
  const ok = d.open === 0;
  $("#doc").innerHTML = `
    <div class="page"><div class="frame"><img id="img" src="/data/${d.image}" alt="the document"><div class="hl" id="hl"></div></div>
      <div class="nohl" id="nohl" hidden>Could not find this value on the page</div></div>
    <div class="fields">
      <h2>${esc(d.title)}</h2>
      <div class="sub">${esc(d.type_label)} &middot; ${d.quality} &middot; read in ${d.seconds}s &middot; ${esc(d.id)}</div>
      <div class="help">${d.open ? `<b>${d.open} field${d.open > 1 ? "s" : ""} in amber</b> the assistant is not sure about. Click one to see where it is on the page, then <b>Accept</b> it or <b>Change</b> it.`
        : d.status === "approved" ? `Approved by ${esc(d.approved_by)}.` : "Everything is checked. Approve to send it to the tracking sheet."}</div>
      <div class="warnings">${d.warnings.map(w => `<div>&#9888; ${esc(w.message)}</div>`).join("")}</div>
      ${d.fields.map(f => `
        <div class="f ${f.status === "open" ? "open" : ""} ${f.field === selected ? "sel" : ""}" data-f="${f.field}">
          <div class="row1"><span class="lab">${esc(f.label)}</span>
            <span class="badge ${f.status !== "open" ? "ok" : ""}">${BADGE[f.status]}${f.by ? " &middot; " + esc(f.by) : ""}</span></div>
          <div class="val ${f.value ? "" : "empty"}">${esc(f.value) || "(blank)"}</div>
          ${f.field === selected ? `<div class="acts">
              ${f.status === "open" ? `<button class="btn small" data-act="accept">Accept</button>` : ""}
              <button class="btn small ghost" data-act="change">Change</button></div>` : ""}
        </div>`).join("")}
      <div class="approve">
        ${d.status === "approved" ? `<button class="btn ghost" id="reopen">Reopen</button><span class="note">Approved by ${esc(d.approved_by)}</span>`
          : `<button class="btn" id="approve" ${ok ? "" : "disabled"}>Approve document</button>
             <span class="note">${ok ? "Then it goes into the tracking sheet." : `${d.open} still to check`}</span>`}
      </div>
    </div>`;
  document.querySelectorAll(".f").forEach(el => el.onclick = e => {
    if (e.target.closest("button, input")) return;
    selected = el.dataset.f; renderDoc();
  });
  document.querySelectorAll("[data-act]").forEach(b => b.onclick = () => b.dataset.act === "accept" ? accept() : startEdit());
  const ap = $("#approve"); if (ap) ap.onclick = approve;
  const ro = $("#reopen"); if (ro) ro.onclick = async () => { current = await api(`/api/doc/${d.id}/reopen`, {}); renderDoc(); loadQueue(); };
  const img = $("#img");
  if (img.complete) highlight(); else img.onload = highlight;
}

function highlight() {
  const f = current.fields.find(x => x.field === selected), img = $("#img"), hl = $("#hl");
  if (!f || !f.box || !img.naturalWidth) { hl.style.display = "none"; $("#nohl").hidden = !(f && f.value); return; }
  $("#nohl").hidden = true;
  const s = img.clientWidth / img.naturalWidth, pad = 4;
  Object.assign(hl.style, { display: "block", left: (f.box[0] * s - pad) + "px", top: (f.box[1] * s - pad) + "px",
    width: ((f.box[2] - f.box[0]) * s + 2 * pad) + "px", height: ((f.box[3] - f.box[1]) * s + 2 * pad) + "px" });
  hl.classList.toggle("unsure", f.status === "open");
  hl.scrollIntoView({ block: "center", behavior: "smooth" });
}
window.addEventListener("resize", () => current && highlight());

async function accept() {
  current = await api(`/api/doc/${current.id}/accept`, { field: selected });
  nextOpen(); renderDoc(); loadQueue();
}

function startEdit() {
  const el = $(`.f[data-f="${selected}"]`), f = current.fields.find(x => x.field === selected);
  $(".acts", el).innerHTML = `<input id="edit" value="${esc(f.value)}"><button class="btn small" id="save">Save</button>`;
  const inp = $("#edit"); inp.focus(); inp.select();
  const save = async () => { current = await api(`/api/doc/${current.id}/edit`, { field: selected, value: inp.value }); nextOpen(); renderDoc(); loadQueue(); };
  $("#save").onclick = save;
  inp.onkeydown = e => { if (e.key === "Enter") save(); if (e.key === "Escape") renderDoc(); };
}

function nextOpen() { const n = current.fields.find(f => f.status === "open"); if (n) selected = n.field; }

async function approve() {
  current = await api(`/api/doc/${current.id}/approve`, {});
  toast("Approved. It is in the tracking sheet.");
  await loadQueue();
  const next = queue.find(d => d.status === "needs review" && d.id !== current.id);
  if (next) openDoc(next.id); else renderDoc();
}

// ---- dashboard ----
async function loadDash() {
  const d = await api("/api/dashboard");
  const r = d.requirements;
  $("#dash-lead").textContent = `As of ${d.as_of}. Warnings are checked in plain code against your requirements: ` +
    `expiry within ${r.expiry_warning_days} days, general liability at least $${(r.gl_each_occurrence / 1e6).toFixed(0)}M each occurrence ` +
    `and $${(r.gl_aggregate / 1e6).toFixed(0)}M aggregate, auto at least $${(r.auto_combined_single_limit / 1e6).toFixed(0)}M, ` +
    `and you listed as additional insured.`;
  const li = list => list.map(x => `<li data-id="${x.id}">${esc(x.title)}<span class="m">${esc(x.message || `${x.type}: ${x.open} field${x.open > 1 ? "s" : ""} to check`)}</span></li>`).join("") || `<li class="muted">None</li>`;
  const set = (sel, list, title) => { const ul = $(sel); ul.innerHTML = li(list); ul.previousElementSibling.innerHTML = `${title} <span class="n">(${list.length})</span>`; };
  set("#d-exp", d.expiring, "Certificates expiring or expired");
  set("#d-low", d.low_limits, "Limits below what you require");
  set("#d-wait", d.waiting, "Waiting for a person");
  set("#d-other", d.other, "Other warnings");
  document.querySelectorAll(".card li[data-id]").forEach(el => el.onclick = () => openDoc(el.dataset.id));
}

// ---- log ----
async function loadLog() {
  const rows = await api("/api/audit");
  $("#log-rows").innerHTML = rows.map(a => `<tr><td>${esc(a.at.replace("T", " "))}</td><td>${esc(a.user)}</td><td>${esc(a.doc)}</td>
    <td>${esc(a.field || "")}</td><td>${esc(a.action)}</td><td>${esc(a.old ?? "")}</td><td>${esc(a.new ?? "")}</td></tr>`).join("")
    || `<tr><td colspan="7" class="muted">Nothing yet.</td></tr>`;
}

loadQueue().then(() => { const first = queue.find(d => d.status === "needs review"); if (first) openDoc(first.id); });
