// Alondra1 landing: mobile menu, header state, footer year. Analytics (if enabled) is loaded separately by build.py.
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

    setUpUseCases();
    setUpDownloads();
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
    function update() {
      var max = viewportEl.scrollWidth - viewportEl.clientWidth - 2;
      prev.disabled = viewportEl.scrollLeft <= 2;
      next.disabled = viewportEl.scrollLeft >= max;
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

  // Clicks on calls to action: which one and where, never more. A click is not a completed download or install.
  function setUpClickEvents() {
    document.addEventListener("click", function (event) {
      var el = event.target.closest && event.target.closest("[data-cta], [data-platform-cta], [data-acquire]");
      if (!el) return;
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
