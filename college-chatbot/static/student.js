const $ = s => document.querySelector(s);
const box = $("#messages");

function addMsg(role, text, meta) {
  const div = document.createElement("div");
  div.className = "msg " + role;
  div.innerHTML = `<div class="bubble">${role === "bot" ? md(text) : esc(text)}</div>`;
  if (meta) {
    const m = document.createElement("div");
    m.className = "meta";
    const refs = (meta.references || []).filter(r => r.source && r.source.startsWith("http"))
      .map(r => `<a href="${esc(r.source)}" target="_blank" rel="noopener">${esc(r.topic)}</a>`).join(" · ");
    const label = {records: "From your records", claude: "AI answer", knowledge_base: "Knowledge base", website: "College website", none: ""}[meta.source] || "";
    m.innerHTML = `${label ? `<span class="tag">${label}</span>` : ""}${refs ? " Sources: " + refs : ""}
      <span class="fb"><button data-v="1" title="Helpful">👍</button><button data-v="0" title="Not helpful">👎</button></span>`;
    m.querySelectorAll(".fb button").forEach(b => b.onclick = async () => {
      await api("/api/feedback", {id: meta.id, helpful: b.dataset.v === "1"});
      m.querySelector(".fb").textContent = "Thanks for the feedback!";
    });
    div.appendChild(m);
  }
  box.appendChild(div);
  box.scrollTop = box.scrollHeight;
  return div;
}

async function send(text) {
  text = text.trim();
  if (!text) return;
  addMsg("user", text);
  const typing = addMsg("bot", "…");
  typing.classList.add("typing");
  try {
    const r = await api("/api/chat", {message: text});
    typing.remove();
    addMsg("bot", r.answer, r);
    if (["ticket", "attendance", "fee_due"].includes(r.intent)) loadDash();
  } catch (e) {
    typing.remove();
    addMsg("bot", "Sorry, something went wrong: " + e.message);
  }
}

$("#composer").onsubmit = e => { e.preventDefault(); const v = $("#msg").value; $("#msg").value = ""; send(v); };
$("#chips").onclick = e => { if (e.target.tagName === "BUTTON") send(e.target.textContent); };

$("#ticket-form").onsubmit = async e => {
  e.preventDefault();
  const f = e.target;
  try {
    const r = await api("/api/tickets", {category: f.category.value, description: f.description.value});
    f.reset();
    addMsg("bot", `Request **#${r.id}** submitted. You can track it under *My requests*.`);
    loadDash();
  } catch (err) { alert(err.message); }
};

function setCard(id, html) { document.querySelector(`#${id} .body`).innerHTML = html; }

async function loadDash() {
  const d = await api("/api/dashboard");
  const p = d.profile;
  setCard("c-profile", `<strong>${esc(p.name)}</strong><br>${esc(p.roll)}<br>${esc(p.branch)} · Year ${p.year} · Sec ${esc(p.section)}<br>
    ${p.hostel ? "Hosteller" : "Day scholar"}${p.bus_route ? " · Bus route " + p.bus_route : ""}`);

  const a = d.attendance, cls = a.overall < 75 ? "bad" : a.overall < 80 ? "warn" : "good";
  setCard("c-att", `<div class="big ${cls}">${a.overall}%</div>
    <div class="bar"><span class="${cls}" style="width:${Math.min(a.overall, 100)}%"></span></div>
    ${d.classes_needed ? `<p class="small bad">Attend next ${d.classes_needed} classes to reach 75%</p>` : ""}
    <ul class="small">${a.subjects.map(s => `<li class="${s.percent < 75 ? "bad" : ""}">${esc(s.subject)}: ${s.percent}%</li>`).join("")}</ul>`);

  setCard("c-today", d.today.length ? `<ul class="small">${d.today.map(t => `<li><b>${esc(t.start)}</b> ${esc(t.subject)}</li>`).join("")}</ul>`
    : `<p class="muted">No classes today.</p>`);
  setCard("c-asg", d.assignments.length ? `<ul class="small">${d.assignments.map(x => `<li><b>${esc(x.due)}</b> ${esc(x.subject)}: ${esc(x.title)}</li>`).join("")}</ul>`
    : `<p class="muted">Nothing due.</p>`);
  const r = d.results;
  setCard("c-res", `<div class="big">${r.cgpa}</div><p class="small muted">CGPA</p>
    <ul class="small">${r.semesters.map(s => `<li>Sem ${s.semester}: SGPA ${s.sgpa}</li>`).join("")}</ul>`);
  const f = d.fees;
  setCard("c-fee", !f ? `<p class="muted">No record.</p>` : f.balance > 0
    ? `<div class="big bad">${rupee(f.balance)}</div><p class="small">due by ${esc(f.due_date)} (paid ${rupee(f.paid)} of ${rupee(f.total)})</p>`
    : `<div class="big good">Paid</div><p class="small">${rupee(f.paid)}</p>`);
  setCard("c-notice", d.notices.length ? d.notices.map(n => `<p class="small"><b>${esc(n.title)}</b><br>${esc(n.body)}</p>`).join("")
    : `<p class="muted">No notices.</p>`);
  setCard("c-tickets", d.tickets.length ? `<ul class="small">${d.tickets.slice(0, 6).map(t =>
      `<li>#${t.id} ${esc(t.category)}: <span class="status ${esc(t.status)}">${esc(t.status.replace("_", " "))}</span>
       ${t.admin_note ? `<br><span class="muted">${esc(t.admin_note)}</span>` : ""}</li>`).join("")}</ul>`
    : `<p class="muted">No requests yet.</p>`);
}

addMsg("bot", `Hi ${window.STUDENT_NAME}! 👋 I'm the BVRITH Smart Assistant. Ask me about admissions, fees, placements, ` +
  `hostel, buses or the library, or about your attendance, results, timetable and deadlines. You can also say ` +
  `*"raise a request for a bonafide certificate"*.`);
loadDash().catch(e => setCard("c-profile", esc(e.message)));
