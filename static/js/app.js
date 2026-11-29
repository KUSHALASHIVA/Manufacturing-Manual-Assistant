(() => {
  const role = document.body.dataset.role;
  const $ = (s, r = document) => r.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const csrf = () => (document.cookie.match(/csrftoken=([^;]+)/) || [])[1] || "";
  const when = (iso) => new Date(iso).toLocaleString([], { dateStyle: "medium", timeStyle: "short" });

  async function api(path, opts = {}) {
    const isForm = opts.body instanceof FormData;
    const r = await fetch("/api/" + path, {
      method: opts.method || "GET",
      headers: { "X-CSRFToken": csrf(), ...(opts.body && !isForm ? { "Content-Type": "application/json" } : {}) },
      body: opts.body ? (isForm ? opts.body : JSON.stringify(opts.body)) : undefined,
      credentials: "same-origin",
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.detail || Object.values(data).flat().join(" ") || "Request failed (" + r.status + ")");
    return data;
  }

  const badge = (st) => st === "answered"
    ? '<span class="badge text-bg-success">Answered</span>'
    : '<span class="badge text-bg-warning">Insufficient evidence</span>';

  function fmtAnswer(text) {
    return esc(text)
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/\[(\d+)\]/g, '<a href="#" class="cite" data-n="$1">$1</a>')
      .replace(/\n/g, "<br>");
  }

  function sourceHtml(s) {
    return `<div class="source mb-2" data-n="${s.n}">
      <div class="d-flex flex-wrap justify-content-between align-items-center gap-2 mb-1">
        <div><span class="cite">${s.n}</span> <strong>${esc(s.document_id)}</strong> &middot; rev ${esc(s.revision)} &middot; page ${s.page}
          ${s.heading ? `<span class="text-muted small"> &mdash; ${esc(s.heading)}</span>` : ""}</div>
        <div class="d-flex gap-2">
          <button class="btn btn-sm btn-primary open-pdf" data-i="${s.n}">Open PDF page</button>
          <a class="btn btn-sm btn-outline-secondary" target="_blank" href="${esc(s.url)}">New tab</a>
        </div>
      </div>
      <div class="passage">${esc(s.passage)}</div></div>`;
  }

  function answerCard(q, { compact = false } = {}) {
    const el = document.createElement("div");
    el.className = `card shadow-sm border-0 mb-3 answer-card ${q.status}`;
    const srcs = q.sources || [];
    el.innerHTML = `<div class="card-body">
      <div class="d-flex justify-content-between align-items-start gap-2 mb-2">
        <div><div class="small text-muted">${esc(q.machine.model)} &middot; ${esc(q.machine.name)} &middot; ${when(q.created_at)}</div>
          <div class="fw-semibold">${esc(q.question)}</div></div>${badge(q.status)}</div>
      <div class="answer-text mb-3">${fmtAnswer(q.answer)}</div>
      ${srcs.length ? `<div class="small text-uppercase text-muted mb-2">Sources</div>${srcs.map(sourceHtml).join("")}` : ""}
      ${q.status !== "answered" && !srcs.length ? '<div class="small text-muted">No supporting passage is shown because no manual page supports an answer.</div>' : ""}
    </div>`;
    el.querySelectorAll(".open-pdf").forEach((b) => b.addEventListener("click", () => openPdf(srcs.find((s) => s.n == b.dataset.i))));
    el.querySelectorAll(".cite[data-n]").forEach((a) => a.tagName === "A" && a.addEventListener("click", (e) => {
      e.preventDefault();
      const t = el.querySelector(`.source[data-n="${a.dataset.n}"]`);
      if (t) { t.scrollIntoView({ behavior: "smooth", block: "center" }); t.style.outline = "2px solid #2563eb"; setTimeout(() => (t.style.outline = ""), 1400); }
    }));
    return el;
  }

  let modal;
  function openPdf(s) {
    if (!s) return;
    modal = modal || new bootstrap.Modal($("#pdfModal"));
    $("#pdfTitle").textContent = `${s.document_id} · rev ${s.revision} · page ${s.page}`;
    $("#pdfPassage").textContent = s.passage;
    $("#pdfFrame").src = "about:blank";
    setTimeout(() => ($("#pdfFrame").src = `/manuals/${s.manual_id}/pdf/?v=${Date.now()}#page=${s.page}`), 60);
    modal.show();
  }

  // ------------------------------------------------------------- engineer
  async function initEngineer() {
    const sel = $("#machine"), input = $("#question"), btn = $("#askBtn"), thread = $("#thread");
    const machines = await api("machines/");
    sel.innerHTML = machines.map((m) => `<option value="${esc(m.machine_id)}">${esc(m.model)} — ${esc(m.name)}</option>`).join("");

    const common = ["What does E17 mean?", "What is the normal operating pressure range?", "How often is the filter checked?",
      "What should be recorded before escalation?", "What is the pump replacement price?"];
    const extra = {
      "M-HP200": ["What triggers E17 and what should I check first?", "How often should the AF-10 filter indicator be checked?"],
      "M-AC90": ["How often should the AC-90 AF-10 filter indicator be checked, and when is the planned filter replacement due?", "What does E31 mean?"],
    };
    const chips = () => {
      $("#chips").innerHTML = [...(extra[sel.value] || []), ...common]
        .map((t) => `<span class="badge rounded-pill text-bg-light border chip">${esc(t)}</span>`).join("");
      $("#chips").querySelectorAll(".chip").forEach((c) => c.addEventListener("click", () => { input.value = c.textContent; input.focus(); }));
    };
    sel.addEventListener("change", chips); chips();

    async function ask() {
      const question = input.value.trim();
      if (question.length < 3 || !sel.value) return;
      btn.disabled = true; btn.textContent = "Searching manuals…";
      try {
        const q = await api("ask/", { method: "POST", body: { machine_id: sel.value, question } });
        thread.prepend(answerCard(q)); input.value = ""; loadHistory();
      } catch (e) {
        thread.prepend(Object.assign(document.createElement("div"), { className: "alert alert-danger", textContent: e.message }));
      } finally { btn.disabled = false; btn.textContent = "Ask"; }
    }
    btn.addEventListener("click", ask);
    input.addEventListener("keydown", (e) => e.key === "Enter" && ask());

    async function loadHistory() {
      const items = await api("history/");
      const box = $("#history");
      box.innerHTML = items.length ? "" : '<div class="text-muted small">No questions yet.</div>';
      items.forEach((q) => {
        const d = document.createElement("div");
        d.className = "list-group-item hist-item px-1";
        d.innerHTML = `<div class="d-flex justify-content-between gap-2"><span class="small text-muted">${esc(q.machine.model)} · ${when(q.created_at)}</span>${badge(q.status)}</div>
          <div class="small fw-semibold">${esc(q.question)}</div>`;
        d.addEventListener("click", () => { thread.replaceChildren(answerCard(q)); window.scrollTo({ top: 0, behavior: "smooth" }); });
        box.appendChild(d);
      });
    }
    loadHistory();
  }

  // ----------------------------------------------------------- supervisor
  async function initSupervisor() {
    const machines = await api("machines/");
    $("#fMachine").innerHTML += machines.map((m) => `<option value="${esc(m.machine_id)}">${esc(m.model)}</option>`).join("");
    async function load() {
      const p = new URLSearchParams();
      if ($("#fStatus").value) p.set("status", $("#fStatus").value);
      if ($("#fMachine").value) p.set("machine", $("#fMachine").value);
      if ($("#fText").value.trim()) p.set("q", $("#fText").value.trim());
      const { stats, results } = await api("log/?" + p);
      const pct = stats.total ? Math.round((100 * stats.insufficient) / stats.total) : 0;
      $("#stats").innerHTML = [["Total questions", stats.total, "primary"], ["Answered", stats.answered, "success"],
        ["Insufficient evidence", `${stats.insufficient} (${pct}%)`, "warning"]]
        .map(([l, v, c]) => `<div class="col-md-4"><div class="card stat border-0 shadow-sm"><div class="card-body">
          <div class="small text-muted">${l}</div><div class="h3 mb-0 text-${c}">${v}</div></div></div></div>`).join("");
      const tb = $("#logTable tbody"); tb.innerHTML = "";
      results.forEach((q) => {
        const tr = document.createElement("tr"); tr.className = "clickable";
        tr.innerHTML = `<td class="small">${when(q.created_at)}</td><td>${esc(q.user)}</td><td>${esc(q.machine.model)}</td><td>${esc(q.question)}</td><td>${badge(q.status)}</td>`;
        const det = document.createElement("tr"); det.style.display = "none";
        const td = document.createElement("td"); td.colSpan = 5; td.className = "bg-light";
        td.appendChild(answerCard(q)); det.appendChild(td);
        tr.addEventListener("click", () => (det.style.display = det.style.display === "none" ? "" : "none"));
        tb.append(tr, det);
      });
      if (!results.length) tb.innerHTML = '<tr><td colspan="5" class="text-muted">No questions match.</td></tr>';
    }
    $("#fGo").addEventListener("click", load); $("#fStatus").addEventListener("change", load); $("#fMachine").addEventListener("change", load);
    load();
  }

  // ---------------------------------------------------------------- admin
  async function initAdmin() {
    async function refresh() {
      const [machines, manuals] = await Promise.all([api("machines/"), api("manuals/")]);
      $("#uMachine").innerHTML = machines.map((m) => `<option value="${esc(m.machine_id)}">${esc(m.model)} (${esc(m.machine_id)})</option>`).join("");
      const tb = $("#manualTable tbody");
      tb.innerHTML = manuals.map((m) => `<tr><td>${esc(m.model)}<div class="small text-muted">${esc(m.machine_id)}</div></td>
        <td>${esc(m.document_id)}</td><td>${esc(m.revision)}</td><td>${m.page_count}</td>
        <td>${m.is_current ? '<span class="badge text-bg-success">Current</span>' : '<span class="badge text-bg-secondary">Superseded</span>'}</td>
        <td><a class="btn btn-sm btn-outline-primary" target="_blank" href="${esc(m.url)}">Open</a></td></tr>`).join("")
        || '<tr><td colspan="6" class="text-muted">No manuals yet.</td></tr>';
    }
    $("#machineForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      try { await api("machines/", { method: "POST", body: Object.fromEntries(new FormData(e.target)) }); e.target.reset(); refresh(); }
      catch (err) { alert(err.message); }
    });
    $("#manualForm").addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = $("#uploadBtn"), msg = $("#uMsg");
      btn.disabled = true; msg.className = "small text-muted"; msg.textContent = "Extracting text and building embeddings…";
      try {
        const m = await api("manuals/", { method: "POST", body: new FormData(e.target) });
        msg.className = "small text-success"; msg.textContent = `Indexed ${m.document_id} rev ${m.revision} (${m.page_count} pages).`;
        e.target.reset(); refresh();
      } catch (err) { msg.className = "small text-danger"; msg.textContent = err.message; }
      finally { btn.disabled = false; }
    });
    refresh();
  }

  ({ engineer: initEngineer, supervisor: initSupervisor, admin: initAdmin }[role] || (() => {}))();
})();
