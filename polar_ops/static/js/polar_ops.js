document.addEventListener("DOMContentLoaded", function () {
  // Mobile sidebar toggle
  var toggle = document.getElementById("sidebar-toggle");
  var sidebar = document.getElementById("polar-sidebar");
  if (toggle && sidebar) {
    toggle.addEventListener("click", function () {
      sidebar.classList.toggle("open");
    });
  }

  // Confirmation prompts
  document.querySelectorAll("[data-confirm]").forEach(function (el) {
    el.addEventListener("submit", function (event) {
      var msg = el.getAttribute("data-confirm");
      if (msg && !window.confirm(msg)) {
        event.preventDefault();
      }
    });
  });

  // Live instant table search for all multi-row data tables
  document.querySelectorAll(".table-wrap").forEach(function (wrap) {
    var table = wrap.querySelector("table");
    if (!table) return;
    var tbody = table.querySelector("tbody");
    if (!tbody) return;
    var rows = Array.prototype.slice.call(tbody.querySelectorAll("tr"));
    if (rows.length < 3) return;
    if (wrap.closest("[data-no-search]")) return;

    var toolbar = document.createElement("div");
    toolbar.className = "table-toolbar";
    var input = document.createElement("input");
    input.type = "search";
    input.className = "table-search";
    input.placeholder = "Quick filter rows...";
    input.setAttribute("aria-label", "Quick filter table rows");
    var countEl = document.createElement("span");
    countEl.className = "page-subtitle";
    countEl.textContent = rows.length + " record(s)";

    toolbar.appendChild(input);
    toolbar.appendChild(countEl);
    wrap.parentNode.insertBefore(toolbar, wrap);

    input.addEventListener("input", function () {
      var term = input.value.trim().toLowerCase();
      var visible = 0;
      rows.forEach(function (row) {
        var text = (row.textContent || "").toLowerCase();
        var match = !term || text.indexOf(term) !== -1;
        row.style.display = match ? "" : "none";
        if (match) visible += 1;
      });
      countEl.textContent = visible + " of " + rows.length + " record(s)";
    });
  });

  // Floating AI Operations Assistant Drawer
  var fab = document.getElementById("ai-fab");
  var drawer = document.getElementById("ai-drawer");
  var closeBtn = document.getElementById("ai-drawer-close");
  var askForm = document.getElementById("ai-drawer-form");
  var askInput = document.getElementById("ai-drawer-input");
  var bodyEl = document.getElementById("ai-drawer-body");

  function getCsrf() {
    var el = document.querySelector("input[name=csrfmiddlewaretoken]");
    return el ? el.value : "";
  }

  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function submitAssistantQuery(q) {
    if (!q || !bodyEl) return;
    bodyEl.innerHTML += '<div style="margin:8px 0; text-align:right;"><span class="badge badge-neutral">' + escapeHtml(q) + '</span></div>';
    bodyEl.scrollTop = bodyEl.scrollHeight;

    fetch("/assistant/ask/", {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCsrf()
      },
      body: JSON.stringify({ query: q })
    })
      .then(function (r) { return r.json(); })
      .then(function (data) {
        var html = '<div style="background:#fff; border:1px solid #d8e3ee; border-radius:8px; padding:9px 11px; margin-bottom:8px;">';
        html += '<div><strong>' + escapeHtml(data.answer || "") + '</strong></div>';
        if (data.items && data.items.length) {
          html += '<ul style="margin:6px 0; padding-left:16px; font-size:12px;">';
          data.items.slice(0, 4).forEach(function (it) {
            html += '<li>' + escapeHtml(it) + '</li>';
          });
          html += '</ul>';
        }
        if (data.links && data.links.length) {
          html += '<div style="display:flex; gap:6px; flex-wrap:wrap; margin-top:6px;">';
          data.links.forEach(function (lk) {
            html += '<a class="btn btn-primary btn-sm" href="' + escapeHtml(lk.url) + '">' + escapeHtml(lk.label) + '</a>';
          });
          html += '</div>';
        }
        html += '</div>';
        bodyEl.innerHTML += html;
        bodyEl.scrollTop = bodyEl.scrollHeight;
      })
      .catch(function () {
        bodyEl.innerHTML += '<div class="alert alert-warning">Unable to reach assistant endpoint right now.</div>';
      });
  }

  if (fab && drawer) {
    fab.addEventListener("click", function () {
      drawer.classList.toggle("open");
      if (drawer.classList.contains("open") && askInput) {
        askInput.focus();
      }
    });
  }
  if (closeBtn && drawer) {
    closeBtn.addEventListener("click", function () {
      drawer.classList.remove("open");
    });
  }
  if (askForm && askInput) {
    askForm.addEventListener("submit", function (e) {
      e.preventDefault();
      var q = askInput.value.trim();
      if (!q) return;
      askInput.value = "";
      submitAssistantQuery(q);
    });
  }
  document.querySelectorAll("[data-ai-prompt]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      submitAssistantQuery(btn.getAttribute("data-ai-prompt"));
    });
  });

  // Real-time Django Channels WebSocket live feed (when running under Daphne/ASGI)
  var wsStation = document.body.getAttribute("data-ws-station");
  if (wsStation && "WebSocket" in window) {
    try {
      var proto = window.location.protocol === "https:" ? "wss://" : "ws://";
      var ws = new WebSocket(proto + window.location.host + "/ws/stations/" + wsStation + "/");
      ws.onmessage = function (ev) {
        try {
          var payload = JSON.parse(ev.data);
          if (payload.event_type === "CONNECTED") return;
          var mainEl = document.getElementById("main-content");
          if (!mainEl) return;
          var banner = document.createElement("div");
          banner.className = "alert " + (payload.level === "CRITICAL" ? "alert-danger" : (payload.level === "WARNING" ? "alert-warning" : "alert-info"));
          banner.setAttribute("role", "status");
          banner.innerHTML = "<strong>LIVE STREAM (" + escapeHtml(payload.station_code) + "):</strong> " + escapeHtml(payload.title) + " — " + escapeHtml(payload.detail);
          mainEl.insertBefore(banner, mainEl.firstChild);
        } catch (err) {}
      };
    } catch (e) {}
  }
});
