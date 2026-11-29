// Alondra1 public site: menus, header state, footer year, example lists, templates and article search. Analytics (if enabled) is loaded separately by build.py.
(function () {
  "use strict";
  var root = document.documentElement;
  root.classList.remove("no-js");
  root.classList.add("js");

  // The Downloads section moved to /downloads/. Fragments never reach the server, so links to the old home page
  // anchor (/#download, /#downloads) are handed over here; without JavaScript the anchor shows a link instead.
  if ((location.pathname === "/" || location.pathname === "/index.html") && /^#downloads?$/i.test(location.hash)) {
    location.replace("/downloads/");
    return;
  }

  document.addEventListener("DOMContentLoaded", function () {
    var header = document.querySelector(".site-header");
    var toggle = document.querySelector(".menu-toggle");
    var nav = document.getElementById("primary-nav");
    var desktop = window.matchMedia("(min-width: 1024px)");

    function isOpen() {
      return toggle.getAttribute("aria-expanded") === "true";
    }

    function setOpen(open, returnFocus) {
      toggle.setAttribute("aria-expanded", String(open));
      toggle.setAttribute("aria-label", open ? "Close menu" : "Open menu");
      nav.classList.toggle("is-open", open);
      if (open) {
        var first = nav.querySelector("a, button");
        if (first) first.focus();
      } else if (returnFocus) {
        toggle.focus();
      }
    }

    if (toggle && nav) {
      toggle.addEventListener("click", function () {
        setOpen(!isOpen(), true);
      });

      // Close after choosing a destination, on Escape, and on a click or tap outside the menu.
      nav.addEventListener("click", function (event) {
        if (event.target.closest("a") && isOpen()) setOpen(false, false);
      });
      document.addEventListener("keydown", function (event) {
        if (event.key === "Escape" && isOpen()) setOpen(false, true);
      });
      document.addEventListener("click", function (event) {
        if (isOpen() && !nav.contains(event.target) && !toggle.contains(event.target)) setOpen(false, false);
      });
      // Keep keyboard focus inside the open menu (Tab past the last link returns to the toggle).
      nav.addEventListener("keydown", function (event) {
        if (event.key !== "Tab" || !isOpen()) return;
        var items = nav.querySelectorAll("a, button");
        var last = items[items.length - 1];
        if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          toggle.focus();
        }
      });
      var onBreakpoint = function () {
        if (desktop.matches && isOpen()) setOpen(false, false);
      };
      if (desktop.addEventListener) desktop.addEventListener("change", onBreakpoint);
      else if (desktop.addListener) desktop.addListener(onBreakpoint);
    }

    if (header) {
      var onScroll = function () {
        header.classList.toggle("is-scrolled", window.scrollY > 4);
      };
      window.addEventListener("scroll", onScroll, { passive: true });
      onScroll();
    }

    var year = document.querySelector("[data-year]");
    if (year) year.textContent = String(new Date().getFullYear());

    setUpResourcesMenu();
    setUpUseCases();
    setUpDownloads();
    setUpTemplates();
    setUpArticles();
    setUpClickEvents();
  });

  // Privacy-aware events (Landing V4 §9): only ids and categories, never text, addresses or list contents. They go
  // to Google Tag Manager's queue, which exists only where analytics is configured and loads only after consent.
  function track(event, attrs) {
    if (!Array.isArray(window.dataLayer)) return;
    var payload = { event: event };
    for (var key in attrs) payload[key] = attrs[key];
    window.dataLayer.push(payload);
  }

  function viewport() {
    var w = window.innerWidth;
    return w < 768 ? "mobile" : w < 1024 ? "tablet" : "desktop";
  }

  function reducedMotion() {
    return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  // The 14 example lists: ticking updates the count and bar at once. State lives only in this page.
  function setUpUseCases() {
    var section = document.getElementById("use-cases");
    if (!section) return;
    var viewportEl = section.querySelector(".uc-viewport");
    var controls = section.querySelector(".uc-controls");
    var prev = section.querySelector('[data-uc="prev"]');
    var next = section.querySelector('[data-uc="next"]');

    section.addEventListener("change", function (event) {
      var box = event.target;
      if (!box.matches || !box.matches('input[type="checkbox"]')) return;
      var card = box.closest(".uc-card");
      var done = card.querySelectorAll('input[type="checkbox"]:checked').length;
      card.querySelector("[data-count]").textContent = done + " of 5 done";
      card.querySelector(".uc-progress").value = done;
      track("use_case_task_toggled", { scenario_id: card.getAttribute("data-scenario"), completed_count: done });
    });

    section.addEventListener("click", function (event) {
      var link = event.target.closest && event.target.closest("[data-scenario-cta]");
      if (link) track("use_case_demo_clicked", { scenario_id: link.getAttribute("data-scenario-cta") });
    });

    if (!viewportEl || !controls || !prev || !next) return;
    controls.hidden = false;
    function step() {
      var card = viewportEl.querySelector(".uc-card");
      var gap = 16;
      var width = card ? card.getBoundingClientRect().width + gap : viewportEl.clientWidth;
      return Math.max(width, Math.floor(viewportEl.clientWidth / width) * width);
    }
    var position = section.querySelector("[data-uc-position]");
    function update() {
      var max = viewportEl.scrollWidth - viewportEl.clientWidth - 2;
      prev.disabled = viewportEl.scrollLeft <= 2;
      next.disabled = viewportEl.scrollLeft >= max;
      var card = viewportEl.querySelector(".uc-card");
      if (position && card) {
        var width = card.getBoundingClientRect().width + 16;
        position.textContent = String(Math.min(Math.round(viewportEl.scrollLeft / width) + 1,
          viewportEl.querySelectorAll(".uc-card").length));
      }
    }
    prev.addEventListener("click", function () {
      viewportEl.scrollBy({ left: -step(), behavior: reducedMotion() ? "auto" : "smooth" });
    });
    next.addEventListener("click", function () {
      viewportEl.scrollBy({ left: step(), behavior: reducedMotion() ? "auto" : "smooth" });
    });
    viewportEl.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", update);
    update();

    if ("IntersectionObserver" in window) {
      var seen = {};
      var sectionSeen = false;
      var observer = new IntersectionObserver(function (entries) {
        entries.forEach(function (entry) {
          if (!entry.isIntersecting) return;
          if (entry.target === section) {
            if (!sectionSeen) track("use_case_section_view", { page: "home", viewport_category: viewport() });
            sectionSeen = true;
            return;
          }
          var id = entry.target.getAttribute("data-scenario");
          if (!seen[id]) track("use_case_card_view", { scenario_id: id });
          seen[id] = true;
        });
      }, { threshold: 0.6 });
      observer.observe(section);
      section.querySelectorAll(".uc-card").forEach(function (card) { observer.observe(card); });
    }
  }

  // Downloads: an optional hint for the visitor's platform from coarse browser hints; every option stays visible.
  function setUpDownloads() {
    var page = document.querySelector(".downloads-page");
    if (!page) return;
    var ua = (navigator.userAgentData && navigator.userAgentData.platform) || navigator.userAgent || "";
    var guess = /android/i.test(ua) ? "android" : /windows/i.test(ua) ? "windows" : "";
    var card = guess && document.getElementById(guess);
    if (card && card.getAttribute("data-status") === "available") {
      card.classList.add("is-suggested");
      var label = card.querySelector(".platform-suggested");
      if (label) label.hidden = false;
    }
    var source = document.referrer && document.referrer.indexOf(location.origin) === 0 ? "site" : document.referrer ? "external" : "direct";
    track("downloads_page_view", { entry_source: source, viewport_category: viewport() });
  }

  // Resources menu in the header: a disclosure button. Escape, a click outside or leaving it with Tab closes it.
  function setUpResourcesMenu() {
    var button = document.querySelector(".nav-menu-toggle");
    var menu = button && document.getElementById(button.getAttribute("aria-controls"));
    if (!button || !menu) return;
    function set(open, focusButton) {
      button.setAttribute("aria-expanded", String(open));
      menu.classList.toggle("is-open", open);
      if (!open && focusButton) button.focus();
    }
    button.addEventListener("click", function (event) {
      event.stopPropagation();
      set(button.getAttribute("aria-expanded") !== "true", false);
    });
    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && button.getAttribute("aria-expanded") === "true") set(false, true);
    });
    document.addEventListener("click", function (event) {
      if (!menu.contains(event.target)) set(false, false);
    });
    menu.addEventListener("focusout", function (event) {
      if (event.relatedTarget && !menu.contains(event.relatedTarget) && event.relatedTarget !== button) set(false, false);
    });
  }

  // Filter cards by a search box and optional category chips; announce the count.
  function filterCards(cards, query, category, countEl, noun) {
    var shown = 0;
    cards.forEach(function (card) {
      var text = card.getAttribute("data-search") || "";
      var match = (!query || text.indexOf(query) !== -1) && (!category || card.getAttribute("data-category") === category);
      var item = card.closest("li") || card;
      if (match) { item.removeAttribute("data-hidden-by-filter"); shown++; } else { item.setAttribute("data-hidden-by-filter", ""); }
    });
    if (countEl) countEl.textContent = shown === cards.length ? "" : shown + " of " + cards.length + " " + noun;
    return shown;
  }

  // Templates: search, category, reset, copy checklist. Nothing is sent or imported without the visitor's action.
  function setUpTemplates() {
    var cards = Array.prototype.slice.call(document.querySelectorAll("[data-template-card]"));
    if (!cards.length) return;
    var bar = document.querySelector("[data-template-filters]");
    var search = document.querySelector("[data-template-search]");
    var count = document.querySelector("[data-template-count]");
    var category = "";
    if (bar) {
      bar.hidden = false;
      var apply = function () { filterCards(cards, search.value.trim().toLowerCase(), category, count, "templates"); };
      search.addEventListener("input", apply);
      bar.addEventListener("click", function (event) {
        var chip = event.target.closest && event.target.closest("[data-filter]");
        if (!chip) return;
        category = chip.getAttribute("data-filter");
        bar.querySelectorAll("[data-filter]").forEach(function (c) { c.setAttribute("aria-pressed", String(c === chip)); });
        apply();
      });
    }
    cards.forEach(function (card) {
      var id = card.getAttribute("data-template-card");
      var reset = card.querySelector("[data-template-reset]");
      var copy = card.querySelector("[data-copy-template]");
      if (reset) {
        reset.hidden = false;
        reset.addEventListener("click", function () {
          card.querySelectorAll('input[type="checkbox"]').forEach(function (box) { box.checked = false; });
        });
      }
      if (copy && navigator.clipboard) {
        copy.hidden = false;
        copy.addEventListener("click", function () {
          var text = card.querySelector("[data-template-text]").textContent;
          navigator.clipboard.writeText(text).then(function () {
            copy.textContent = "Copied";
            track("template_copied", { template_id: id });
          });
        });
      }
      var details = card.querySelector("details");
      if (details) details.addEventListener("toggle", function () {
        if (details.open) track("template_preview", { template_id: id });
      });
    });
  }

  // Articles: search the listed articles (published ones only are built); record which article is read.
  function setUpArticles() {
    var view = document.querySelector("[data-article-view]");
    if (view) track("article_view", { article_slug: view.getAttribute("data-article-view") });
    var cards = Array.prototype.slice.call(document.querySelectorAll("[data-article]"));
    var bar = document.querySelector("[data-article-filters]");
    var search = document.querySelector("[data-article-search]");
    if (!cards.length || !bar || !search) return;
    bar.hidden = false;
    var count = document.querySelector("[data-article-count]");
    search.addEventListener("input", function () {
      filterCards(cards, search.value.trim().toLowerCase(), "", count, "articles");
    });
  }

  // Clicks on calls to action: which one and where, never more. A click is not a completed download or install.
  function setUpClickEvents() {
    document.addEventListener("click", function (event) {
      var el = event.target.closest && event.target.closest("[data-cta], [data-platform-cta], [data-acquire]");
      if (!el) return;
      if (el.getAttribute("data-cta") === "template-use") {
        track("template_use", { template_id: el.getAttribute("data-template") });
        return;
      }
      if (el.hasAttribute("data-acquire")) {
        var card = el.closest(".platform");
        track("download_acquisition_clicked", {
          platform_id: el.getAttribute("data-acquire"),
          release_channel: card && card.querySelector(".platform-channel") ? "dev" : "default",
          action_type: el.getAttribute("data-action")
        });
      } else if (el.hasAttribute("data-platform-cta")) {
        track("platform_cta_clicked", { platform_id: el.getAttribute("data-platform-cta") });
      } else {
        var cta = el.getAttribute("data-cta");
        track(cta === "sign-in" ? "auth_started" : "landing_cta_clicked",
          cta === "sign-in" ? { entry_point: "landing_header" } : { cta_id: cta, section_id: el.getAttribute("data-section") || "" });
      }
    });
  }
})();
