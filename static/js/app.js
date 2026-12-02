/* SkillSync front-end: live updates, motion and progressive enhancement. No framework. */
(function () {
  "use strict";

  var doc = document;
  var root = doc.documentElement;
  var reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  var finePointer = window.matchMedia("(hover: hover) and (pointer: fine)").matches;

  function $(sel, ctx) { return (ctx || doc).querySelector(sel); }
  function $$(sel, ctx) { return Array.prototype.slice.call((ctx || doc).querySelectorAll(sel)); }

  function getCookie(name) {
    var match = doc.cookie.match(new RegExp("(?:^|; )" + name + "=([^;]*)"));
    return match ? decodeURIComponent(match[1]) : "";
  }

  function postForm(url, data) {
    var body = new URLSearchParams();
    Object.keys(data || {}).forEach(function (k) { body.append(k, data[k]); });
    return fetch(url, {
      method: "POST",
      credentials: "same-origin",
      headers: { "X-CSRFToken": getCookie("csrftoken"), Accept: "application/json", "Content-Type": "application/x-www-form-urlencoded" },
      body: body.toString()
    }).then(function (res) {
      return res.json().catch(function () { return {}; }).then(function (json) {
        if (!res.ok) { var err = new Error(json.error || json.detail || "Something went wrong."); err.data = json; throw err; }
        return json;
      });
    });
  }

  function withTransition(update) {
    if (!reduceMotion && doc.startViewTransition) { doc.startViewTransition(update); } else { update(); }
  }

  /* Toasts ------------------------------------------------------------------------------- */
  var toastBox = $(".toasts");
  function dismiss(toast) {
    if (!toast || toast.classList.contains("is-leaving")) return;
    toast.classList.add("is-leaving");
    setTimeout(function () { toast.remove(); }, 320);
  }
  function armToast(toast) {
    var timer = setTimeout(function () { dismiss(toast); }, 6000);
    toast.addEventListener("mouseenter", function () { clearTimeout(timer); });
    toast.addEventListener("mouseleave", function () { timer = setTimeout(function () { dismiss(toast); }, 2500); });
    var close = toast.querySelector("[data-dismiss]");
    if (close) close.addEventListener("click", function () { dismiss(toast); });
  }
  function toast(title, body, url, kind) {
    if (!toastBox) return;
    var el = doc.createElement("div");
    el.className = "toast" + (kind === "error" ? " toast--error" : "");
    el.setAttribute("role", "status");
    var icon = kind === "error" ? "circle-alert" : "bell";
    el.innerHTML = '<svg class="icon" width="18" height="18" aria-hidden="true"><use href="#i-' + icon + '"></use></svg><div></div><button type="button" data-dismiss aria-label="Dismiss"><svg class="icon" width="16" height="16" aria-hidden="true"><use href="#i-x"></use></svg></button>';
    var content = el.children[1];
    var strong = doc.createElement("strong");
    strong.textContent = title;
    content.appendChild(strong);
    if (body) { var p = doc.createElement("span"); p.textContent = body; content.appendChild(p); }
    if (url) { var a = doc.createElement("a"); a.href = url; a.textContent = " View"; content.appendChild(a); }
    toastBox.appendChild(el);
    armToast(el);
    while (toastBox.children.length > 4) dismiss(toastBox.firstElementChild);
  }
  $$(".toast").forEach(armToast);
  window.SkillSync = { toast: toast };

  /* Header -------------------------------------------------------------------------------- */
  var header = $(".site-header");
  if (header) {
    var onScroll = function () { header.classList.toggle("is-scrolled", window.scrollY > 4); };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    var toggle = $(".nav-toggle", header);
    if (toggle) {
      toggle.addEventListener("click", function () {
        var open = header.classList.toggle("nav-open");
        toggle.setAttribute("aria-expanded", open ? "true" : "false");
      });
    }
  }
  doc.addEventListener("click", function (e) {
    $$("details.menu[open]").forEach(function (menu) { if (!menu.contains(e.target)) menu.removeAttribute("open"); });
  });
  doc.addEventListener("keydown", function (e) {
    if (e.key === "Escape") $$("details.menu[open]").forEach(function (m) { m.removeAttribute("open"); });
  });

  /* Confirm dangerous actions ------------------------------------------------------------- */
  doc.addEventListener("submit", function (e) {
    var form = e.target;
    if (form.matches && form.matches("[data-confirm]") && !window.confirm(form.getAttribute("data-confirm"))) {
      e.preventDefault();
    }
  });

  /* Forms that save on change (the button stays as a no-JS fallback). */
  $$("form[data-autosubmit]").forEach(function (form) {
    var btn = $("[data-autosubmit-button]", form);
    if (btn) btn.hidden = true;
    form.addEventListener("change", function () { if (form.requestSubmit) { form.requestSubmit(); } else { form.submit(); } });
  });

  /* Motion: headline rise, reveal, tally, spotlight, magnetic ------------------------------ */
  function riseHeadline(el) {
    var words = el.textContent.trim().split(/\s+/);
    var accent = el.getAttribute("data-accent-from");
    el.textContent = "";
    words.forEach(function (word, i) {
      var outer = doc.createElement("span");
      outer.className = "word";
      var inner = doc.createElement(accent && i >= parseInt(accent, 10) ? "em" : "span");
      inner.textContent = word;
      var holder = doc.createElement("span");
      holder.style.setProperty("--w", i);
      holder.appendChild(inner);
      outer.appendChild(holder);
      el.appendChild(outer);
      if (i < words.length - 1) el.appendChild(doc.createTextNode(" "));
    });
    requestAnimationFrame(function () { requestAnimationFrame(function () { el.classList.add("is-risen"); }); });
  }
  $$("[data-rise]").forEach(function (el) {
    if (reduceMotion) return;
    riseHeadline(el);
  });

  function tally(el) {
    var target = parseInt(el.getAttribute("data-tally"), 10);
    if (!isFinite(target) || reduceMotion || target === 0) return;
    var fmt = new Intl.NumberFormat("en-IN");
    var start = performance.now();
    var duration = Math.min(1400, 500 + target * 6);
    function frame(now) {
      var t = Math.min(1, (now - start) / duration);
      var eased = 1 - Math.pow(1 - t, 4);
      el.textContent = fmt.format(Math.round(target * eased));
      if (t < 1) requestAnimationFrame(frame);
    }
    el.textContent = "0";
    requestAnimationFrame(frame);
  }

  function setupReveal(scope) {
    var items = $$("[data-reveal]:not(.is-revealed)", scope);
    var tallies = $$("[data-tally]:not([data-tallied])", scope);
    if (reduceMotion || !("IntersectionObserver" in window)) {
      items.forEach(function (el) { el.classList.add("is-revealed"); });
      return;
    }
    items.forEach(function (el) {
      var siblings = Array.prototype.filter.call(el.parentNode.children, function (c) { return c.hasAttribute("data-reveal"); });
      el.style.setProperty("--i", Math.min(siblings.indexOf(el), 12));
    });
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) return;
        var el = entry.target;
        io.unobserve(el);
        if (el.hasAttribute("data-tally")) { el.setAttribute("data-tallied", ""); tally(el); }
        else el.classList.add("is-revealed");
      });
    }, { rootMargin: "0px 0px -6% 0px", threshold: 0.05 });
    items.concat(tallies).forEach(function (el) { io.observe(el); });
    // Safety net: never leave content hidden.
    setTimeout(function () { items.forEach(function (el) { el.classList.add("is-revealed"); }); }, 2500);
  }
  setupReveal(doc);

  if (finePointer && !reduceMotion) {
    doc.addEventListener("pointermove", function (e) {
      var row = e.target.closest && e.target.closest(".job-row");
      if (!row) return;
      var r = row.getBoundingClientRect();
      row.style.setProperty("--mx", (e.clientX - r.left) + "px");
      row.style.setProperty("--my", (e.clientY - r.top) + "px");
    }, { passive: true });

    $$("[data-magnetic]").forEach(function (btn) {
      btn.addEventListener("pointermove", function (e) {
        var r = btn.getBoundingClientRect();
        var x = (e.clientX - r.left - r.width / 2) * 0.18;
        var y = (e.clientY - r.top - r.height / 2) * 0.28;
        btn.style.transform = "translate(" + x.toFixed(1) + "px," + y.toFixed(1) + "px)";
      });
      btn.addEventListener("pointerleave", function () {
        btn.animate([{ transform: btn.style.transform || "none" }, { transform: "translate(0,0)" }], { duration: 450, easing: "cubic-bezier(.22,1,.36,1)" });
        btn.style.transform = "";
      });
    });
  }

  /* Signature visual on the home page: the application timeline plays through its stages. */
  var tl = $("[data-timeline-demo]");
  if (tl) {
    var steps = $$("li", tl);
    var badge = $("[data-timeline-badge]");
    var labels = ["Applied", "Shortlisted", "Selected"];
    var classes = ["badge--applied", "badge--shortlisted", "badge--selected"];
    var idx = 0;
    var paint = function () {
      steps.forEach(function (li, i) {
        li.classList.toggle("is-done", i < idx);
        li.classList.toggle("is-now", i === idx);
      });
      if (badge) {
        badge.className = "badge " + classes[idx];
        badge.textContent = labels[idx];
        if (!reduceMotion) { badge.classList.add("is-settling"); }
      }
    };
    paint();
    if (!reduceMotion) setInterval(function () { idx = (idx + 1) % steps.length; paint(); }, 2600);
  }

  /* Recruiter sign-up fields ---------------------------------------------------------------- */
  var rolePicker = $("[data-role-picker]");
  if (rolePicker) {
    var sync = function () {
      var checked = $("input:checked", rolePicker);
      var isRecruiter = checked && checked.value === "recruiter";
      $$("[data-recruiter-only]").forEach(function (el) { el.hidden = !isRecruiter; });
    };
    rolePicker.addEventListener("change", sync);
    sync();
  }

  /* Comma-separated skill input with live suggestions ---------------------------------------- */
  var skillList = $("#skill-suggestions");
  if (skillList) {
    var names = $$("option", skillList).map(function (o) { return o.value; });
    $$("[data-skill-input]").forEach(function (input) {
      var listId = "skill-suggest-" + Math.random().toString(36).slice(2, 8);
      var dl = doc.createElement("datalist");
      dl.id = listId;
      doc.body.appendChild(dl);
      input.setAttribute("list", listId);
      input.addEventListener("input", function () {
        var value = input.value;
        var cut = value.lastIndexOf(",");
        var prefix = cut >= 0 ? value.slice(0, cut + 1) + " " : "";
        var term = value.slice(cut + 1).trim().toLowerCase();
        var chosen = value.toLowerCase().split(",").map(function (s) { return s.trim(); });
        dl.innerHTML = "";
        if (!term) return;
        names.filter(function (n) { var l = n.toLowerCase(); return l.indexOf(term) === 0 && chosen.indexOf(l) === -1; })
          .slice(0, 8)
          .forEach(function (n) { var o = doc.createElement("option"); o.value = prefix + n; dl.appendChild(o); });
      });
    });
  }

  /* Job search: filters update results without a full reload -------------------------------- */
  var filterForm = $("#filters");
  var results = $("#results");
  if (filterForm && results) {
    var timer = null;
    var controller = null;
    var load = function (url, push) {
      if (controller) controller.abort();
      controller = new AbortController();
      results.classList.add("is-loading");
      fetch(url, { headers: { "X-Partial": "results" }, credentials: "same-origin", signal: controller.signal })
        .then(function (res) { if (!res.ok) throw new Error("HTTP " + res.status); return res.text(); })
        .then(function (html) {
          withTransition(function () {
            results.innerHTML = html;
            results.classList.remove("is-loading");
            setupReveal(results);
          });
          if (push) history.replaceState(null, "", url);
        })
        .catch(function (err) {
          if (err.name === "AbortError") return;
          results.classList.remove("is-loading");
          window.location.href = url;
        });
    };
    var currentUrl = function () {
      var params = new URLSearchParams(new FormData(filterForm));
      Array.from(params.keys()).forEach(function (k) { if (!params.get(k)) params.delete(k); });
      var qs = params.toString();
      return filterForm.getAttribute("action") + (qs ? "?" + qs : "");
    };
    filterForm.addEventListener("change", function () { load(currentUrl(), true); });
    results.addEventListener("change", function (e) { if (e.target.name === "sort") load(currentUrl(), true); });
    filterForm.addEventListener("input", function (e) {
      if (e.target.type !== "search") return;
      clearTimeout(timer);
      timer = setTimeout(function () { load(currentUrl(), true); }, 380);
    });
    filterForm.addEventListener("submit", function (e) { e.preventDefault(); load(currentUrl(), true); });
    results.addEventListener("click", function (e) {
      var link = e.target.closest("a[data-page-link]");
      if (!link) return;
      e.preventDefault();
      load(link.href, true);
      window.scrollTo({ top: 0, behavior: reduceMotion ? "auto" : "smooth" });
    });
  }
  var sheetBtn = $("[data-open-sheet]");
  if (sheetBtn) {
    var sheet = doc.getElementById(sheetBtn.getAttribute("data-open-sheet"));
    sheetBtn.addEventListener("click", function () { if (sheet && sheet.showModal) sheet.showModal(); });
    if (sheet) {
      sheet.addEventListener("click", function (e) { if (e.target === sheet) sheet.close(); });
      $$("[data-close-sheet]", sheet).forEach(function (b) { b.addEventListener("click", function () { sheet.close(); }); });
    }
  }

  /* Save / unsave without reloading ----------------------------------------------------------- */
  doc.addEventListener("submit", function (e) {
    var form = e.target;
    if (!form.matches || !form.matches("form[data-save-form]")) return;
    e.preventDefault();
    var btn = $("button", form);
    postForm(form.action, {})
      .then(function (json) {
        btn.setAttribute("aria-pressed", json.saved ? "true" : "false");
        btn.setAttribute("aria-label", json.saved ? "Remove from saved" : "Save for later");
        var label = $("[data-save-label]", form);
        if (label) label.textContent = json.saved ? "Saved" : "Save";
        if (!reduceMotion) { btn.classList.add("is-bumped"); setTimeout(function () { btn.classList.remove("is-bumped"); }, 220); }
      })
      .catch(function () { form.submit(); });
  });

  /* Fragment refresh used by live updates --------------------------------------------------- */
  function refreshFragments(ids) {
    var targets = ids.map(function (id) { return doc.getElementById(id); }).filter(Boolean);
    if (!targets.length) return Promise.resolve();
    return fetch(window.location.href, { credentials: "same-origin", headers: { "X-Live-Refresh": "1" } })
      .then(function (res) { return res.ok ? res.text() : Promise.reject(); })
      .then(function (html) {
        var fresh = new DOMParser().parseFromString(html, "text/html");
        withTransition(function () {
          targets.forEach(function (el) {
            var next = fresh.getElementById(el.id);
            if (next) { el.replaceWith(doc.importNode(next, true)); }
          });
          // Runs inside the update: with View Transitions the swap happens later, not synchronously.
          $$("[data-reveal]").forEach(function (el) { el.classList.add("is-revealed"); });
          setupBoard();
        });
      })
      .catch(function () { /* the next event or a manual reload will catch up */ });
  }

  function settleBadge(appId, stage, label) {
    $$('[data-stage-badge="' + appId + '"]').forEach(function (badge) {
      badge.className = "badge badge--" + stage;
      badge.setAttribute("data-stage", stage);
      badge.textContent = label;
      if (!reduceMotion) { void badge.offsetWidth; badge.classList.add("is-settling"); }
    });
    var card = doc.getElementById("application-" + appId);
    if (card) {
      refreshFragments([card.id]).then(function () {
        var fresh = doc.getElementById("application-" + appId);
        if (fresh) { fresh.classList.add("is-updated"); setTimeout(function () { fresh.classList.remove("is-updated"); }, 2400); }
      });
    }
  }

  /* Live connection: WebSocket first, polling as a fallback ---------------------------------- */
  var bell = $("[data-bell]");
  var bellCount = bell ? $(".bell-count", bell) : null;
  var liveStatus = $("[data-live-status]");
  var lastId = 0;
  function setUnread(n) {
    if (!bellCount) return;
    bellCount.textContent = n > 99 ? "99+" : String(n);
    bellCount.hidden = !n;
    bell.setAttribute("aria-label", n ? n + " unread notifications" : "Notifications");
  }
  function ring() {
    if (!bell || reduceMotion) return;
    bell.classList.remove("is-ringing"); void bell.offsetWidth; bell.classList.add("is-ringing");
  }
  function handleEvent(msg) {
    if (msg.type === "hello") { setUnread(msg.unread || 0); return; }
    if (msg.type === "pipeline") { refreshFragments(["board", "stage-counts"]); return; }
    if (msg.type !== "notification" || !msg.notification) return;
    var n = msg.notification;
    lastId = Math.max(lastId, n.id || 0);
    setUnread(msg.unread || 0);
    ring();
    toast(n.title, n.body, n.url);
    var data = n.data || {};
    if (n.kind === "status" && data.application_id) settleBadge(data.application_id, data.stage, data.label);
    if (n.kind === "new_application" || n.kind === "withdrawn") refreshFragments(["recent-applicants", "recruiter-tiles", "board", "stage-counts", "job-table"]);
    if (n.kind === "status") refreshFragments(["student-tiles", "recent-applications"]);
  }

  var pollTimer = null;
  function startPolling() {
    if (pollTimer || !bell) return;
    if (liveStatus) liveStatus.textContent = "Updates every 20 seconds";
    var poll = function () {
      fetch("/notifications/unread.json?since=" + lastId, { credentials: "same-origin" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (json) {
          if (!json) return;
          setUnread(json.unread);
          (json.items || []).slice().reverse().forEach(function (item) {
            handleEvent({ type: "notification", notification: item, unread: json.unread });
          });
        })
        .catch(function () {});
    };
    pollTimer = setInterval(poll, 20000);
  }

  function connect(attempt) {
    if (!bell || !("WebSocket" in window)) { startPolling(); return; }
    var proto = location.protocol === "https:" ? "wss://" : "ws://";
    var ws;
    try { ws = new WebSocket(proto + location.host + "/ws/live/"); } catch (e) { startPolling(); return; }
    var opened = false;
    var pingTimer = null;
    ws.onopen = function () {
      opened = true;
      attempt = 0;
      if (liveStatus) liveStatus.textContent = "Live";
      root.classList.add("is-live");
      pingTimer = setInterval(function () { if (ws.readyState === 1) ws.send('{"type":"ping"}'); }, 25000);
      if (pollTimer) { clearInterval(pollTimer); pollTimer = null; }
    };
    ws.onmessage = function (e) {
      try { handleEvent(JSON.parse(e.data)); } catch (err) { /* ignore malformed frames */ }
    };
    ws.onclose = function () {
      clearInterval(pingTimer);
      root.classList.remove("is-live");
      if (attempt >= 3) { startPolling(); }
      var delay = Math.min(30000, 1000 * Math.pow(2, attempt));
      setTimeout(function () { connect(attempt + 1); }, opened ? 1000 : delay);
    };
  }
  connect(0);

  /* Recruiter pipeline: drag between stages, or use the Move menu (keyboard friendly) -------- */
  var sortables = [];
  function moveCard(card, stage, fromList, oldIndex) {
    var url = card.getAttribute("data-stage-url");
    return postForm(url, { stage: stage })
      .then(function (json) {
        card.setAttribute("data-current", json.stage);
        var select = $("select", card);
        if (select) select.value = json.stage;
        updateCounts(json.counts);
        toast("Moved to " + json.label, "The candidate sees this now.");
      })
      .catch(function (err) {
        if (fromList) { fromList.insertBefore(card, fromList.children[oldIndex] || null); }
        toast("Couldn't move the card", err.message, null, "error");
      });
  }
  function updateCounts(counts) {
    if (!counts) return;
    Object.keys(counts).forEach(function (stage) {
      $$('[data-count="' + stage + '"]').forEach(function (el) { el.textContent = counts[stage]; });
    });
  }
  function setupBoard() {
    var board = doc.getElementById("board");
    sortables.forEach(function (s) { s.destroy(); });
    sortables = [];
    if (!board) return;
    $$(".card select[data-move]", board).forEach(function (select) {
      select.addEventListener("change", function () {
        var card = select.closest(".card");
        var target = $('.column-list[data-stage="' + select.value + '"]', board);
        var from = card.parentNode;
        var oldIndex = Array.prototype.indexOf.call(from.children, card);
        if (target) withTransition(function () { target.prepend(card); });
        moveCard(card, select.value, from, oldIndex);
      });
    });
    if (!window.Sortable) return;
    $$(".column-list", board).forEach(function (list) {
      sortables.push(new window.Sortable(list, {
        group: "pipeline",
        animation: reduceMotion ? 0 : 180,
        easing: "cubic-bezier(.22,1,.36,1)",
        filter: "select, a, button",
        preventOnFilter: false,
        delay: 120,
        delayOnTouchOnly: true,
        onAdd: function (evt) { moveCard(evt.item, list.getAttribute("data-stage"), evt.from, evt.oldIndex); }
      }));
    });
  }
  setupBoard();

  /* Recruiter dashboard rows open on click (links stay real anchors for keyboard users). -------- */
  $$("[data-row-link]").forEach(function (row) {
    row.addEventListener("click", function (e) {
      if (e.target.closest("a, button, form, select")) return;
      window.location.href = row.getAttribute("data-row-link");
    });
  });

  root.classList.add("js-ready");
})();
