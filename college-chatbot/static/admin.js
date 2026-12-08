const $ = s => document.querySelector(s);
const STATUSES = ["open", "in_progress", "resolved", "rejected"];

async function load() {
  const d = await api("/api/admin/overview");
  const s = d.stats;
  $("#stats").innerHTML = [
    ["Students", s.students], ["Questions asked", s.chats], ["Unanswered", s.unanswered],
    ["Open requests", s.open_tickets], ["👍 Helpful", s.helpful], ["👎 Not helpful", s.not_helpful],
  ].map(([k, v]) => `<div class="stat"><div class="big">${v}</div><div class="small muted">${k}</div></div>`).join("");

  $("#tickets").innerHTML = d.tickets.length ? `<table><tr><th>#</th><th>Student</th><th>Category</th><th>Description</th><th>Status</th><th>Note</th><th></th></tr>
    ${d.tickets.map(t => `<tr data-id="${t.id}"><td>${t.id}</td><td>${esc(t.name)}<br><span class="muted small">${esc(t.username)}</span></td>
      <td>${esc(t.category)}</td><td>${esc(t.description)}</td>
      <td><select>${STATUSES.map(x => `<option ${x === t.status ? "selected" : ""}>${x}</option>`).join("")}</select></td>
      <td><input value="${esc(t.admin_note || "")}" placeholder="Note to student"></td><td><button>Save</button></td></tr>`).join("")}</table>`
    : `<p class="muted">No requests.</p>`;
  $("#tickets").querySelectorAll("tr[data-id] button").forEach(b => b.onclick = async () => {
    const tr = b.closest("tr");
    await api(`/api/admin/tickets/${tr.dataset.id}`, {status: tr.querySelector("select").value, note: tr.querySelector("input").value});
    load();
  });

  $("#unanswered").innerHTML = d.unanswered.length ? `<ul>${d.unanswered.map(u =>
    `<li><a href="#" data-id="${u.id}" data-q="${esc(u.question)}">${esc(u.question)}</a> <span class="muted small">${esc(u.created)}</span></li>`).join("")}</ul>`
    : `<p class="muted">Nothing pending. 🎉</p>`;
  $("#unanswered").querySelectorAll("a").forEach(a => a.onclick = e => {
    e.preventDefault();
    const f = $("#faq-form");
    f.question.value = a.dataset.q; f.resolve_id.value = a.dataset.id; f.answer.focus();
  });

  $("#faqs").innerHTML = d.faqs.map(f => `<p class="small"><b>${esc(f.question)}</b> <button class="link" data-id="${f.id}">delete</button><br>${esc(f.answer)}</p>`).join("");
  $("#faqs").querySelectorAll("button").forEach(b => b.onclick = async () => { await api(`/api/admin/faqs/${b.dataset.id}/delete`, {}); load(); });

  $("#notices").innerHTML = d.notices.map(n => `<p class="small"><b>${esc(n.title)}</b> <button class="link" data-id="${n.id}">delete</button><br>${esc(n.body)}</p>`).join("");
  $("#notices").querySelectorAll("button").forEach(b => b.onclick = async () => { await api(`/api/admin/notices/${b.dataset.id}/delete`, {}); load(); });

  const max = Math.max(1, ...d.intents.map(i => i.n));
  $("#intents").innerHTML = d.intents.map(i => `<div class="hbar"><span class="lbl">${esc(i.intent)}</span>
    <span class="track"><span style="width:${100 * i.n / max}%"></span></span><span class="n">${i.n}</span></div>`).join("") || `<p class="muted">No data yet.</p>`;
}

function formJSON(f) { return Object.fromEntries(new FormData(f).entries()); }
$("#faq-form").onsubmit = async e => { e.preventDefault(); try { await api("/api/admin/faqs", formJSON(e.target)); e.target.reset(); load(); } catch (x) { alert(x.message); } };
$("#notice-form").onsubmit = async e => { e.preventDefault(); try { await api("/api/admin/notices", formJSON(e.target)); e.target.reset(); load(); } catch (x) { alert(x.message); } };
load();
