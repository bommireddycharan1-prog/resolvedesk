/* ResolveDesk — Shared UI Interactions */
(function () {
  "use strict";

  // Light / Dark Theme Manager (persistent across all pages and tabs)
  const THEME_STORAGE_KEY = "resolvedesk_theme";

  function getActiveTheme() {
    const attr = document.documentElement.getAttribute("data-theme");
    return attr === "dark" ? "dark" : "light";
  }

  function syncThemeToggles(theme) {
    const isDark = theme === "dark";
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      btn.setAttribute("aria-pressed", String(isDark));
      btn.setAttribute("aria-label", isDark ? "Switch to light mode" : "Switch to dark mode");
      btn.setAttribute("title", isDark ? "Switch to light mode" : "Switch to dark mode");
    });
  }

  function applyTheme(theme, persist) {
    const normalized = theme === "dark" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", normalized);
    if (persist) {
      try {
        localStorage.setItem(THEME_STORAGE_KEY, normalized);
      } catch (e) {
        // Ignore storage errors (e.g., private browsing restrictions)
      }
    }
    syncThemeToggles(normalized);
    document.dispatchEvent(new CustomEvent("resolvedesk:themechange", { detail: { theme: normalized } }));
  }

  // Initialize toggle labels to match the theme set in <head>
  syncThemeToggles(getActiveTheme());

  document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const next = getActiveTheme() === "dark" ? "light" : "dark";
      applyTheme(next, true);
    });
  });

  window.addEventListener("storage", function (e) {
    if (e.key === THEME_STORAGE_KEY && (e.newValue === "dark" || e.newValue === "light")) {
      applyTheme(e.newValue, false);
    }
  });

  // Mobile public navbar toggle
  const siteHeader = document.getElementById("siteHeader");
  const navToggle = document.getElementById("navToggle");
  if (siteHeader && navToggle) {
    navToggle.addEventListener("click", function () {
      const open = siteHeader.classList.toggle("nav-open");
      navToggle.setAttribute("aria-expanded", String(open));
    });
  }

  // Mobile portal sidebar drawer
  const sidebar = document.getElementById("portalSidebar");
  const sidebarOverlay = document.getElementById("sidebarOverlay");
  const openBtn = document.getElementById("sidebarOpenBtn");
  const closeBtn = document.getElementById("sidebarCloseBtn");

  function setSidebar(open) {
    if (!sidebar) return;
    sidebar.classList.toggle("is-open", open);
    if (sidebarOverlay) sidebarOverlay.classList.toggle("is-open", open);
    document.body.style.overflow = open ? "hidden" : "";
  }

  if (openBtn) openBtn.addEventListener("click", () => setSidebar(true));
  if (closeBtn) closeBtn.addEventListener("click", () => setSidebar(false));
  if (sidebarOverlay) sidebarOverlay.addEventListener("click", () => setSidebar(false));

  // Floating flash toasts: manual dismiss + smooth auto-fade after 5 seconds
  function dismissToast(alert) {
    if (!alert || alert.dataset.dismissing === "true") return;
    alert.dataset.dismissing = "true";
    alert.classList.add("is-fading");
    setTimeout(function () {
      alert.remove();
    }, 620);
  }

  document.querySelectorAll("[data-dismiss-alert]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const alert = btn.closest(".alert");
      if (alert && alert.closest(".flash-stack")) {
        dismissToast(alert);
      } else if (alert) {
        alert.remove();
      }
    });
  });

  document.querySelectorAll(".flash-stack .alert").forEach(function (alert) {
    let timer = setTimeout(function () {
      dismissToast(alert);
    }, 5000);

    alert.addEventListener("mouseenter", function () {
      clearTimeout(timer);
    });
    alert.addEventListener("mouseleave", function () {
      timer = setTimeout(function () {
        dismissToast(alert);
      }, 2500);
    });
  });

  // Confirmation modal bound to forms using data-confirm
  const modal = document.getElementById("confirmModal");
  const modalTitle = document.getElementById("confirmModalTitle");
  const modalBody = document.getElementById("confirmModalBody");
  const modalOk = document.getElementById("confirmModalOk");
  const modalCancel = document.getElementById("confirmModalCancel");
  let pendingForm = null;

  function closeModal() {
    if (!modal) return;
    modal.classList.remove("is-open");
    pendingForm = null;
  }

  document.querySelectorAll("form[data-confirm]").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (form.dataset.confirmed === "true") return;
      if (!modal) return;
      e.preventDefault();
      pendingForm = form;
      if (modalTitle) modalTitle.textContent = form.dataset.confirmTitle || "Please confirm";
      if (modalBody) modalBody.textContent = form.dataset.confirm || "Are you sure you want to continue?";
      if (modalOk) {
        modalOk.textContent = form.dataset.confirmButton || "Confirm";
        modalOk.className = "btn " + (form.dataset.confirmStyle === "danger" ? "btn-danger" : "btn-primary");
      }
      modal.classList.add("is-open");
    });
  });

  // Global 3-dot page & action loader
  const pageLoader = document.getElementById("rdPageLoader");
  const loaderText = document.getElementById("rdLoaderText");
  let loaderDelayTimer = null;
  let loaderSafetyTimer = null;

  function showLoader(message, immediate) {
    if (!pageLoader) return;
    clearTimeout(loaderDelayTimer);
    clearTimeout(loaderSafetyTimer);
    const apply = function () {
      if (loaderText) loaderText.textContent = message || "Loading";
      pageLoader.classList.add("is-visible");
      pageLoader.setAttribute("aria-hidden", "false");
    };
    if (immediate) {
      apply();
    } else {
      // Slight delay prevents flicker on instant/cached navigations
      loaderDelayTimer = setTimeout(apply, 110);
    }
    // Safety auto-hide so UI never stays stuck on downloads/cancelled requests
    loaderSafetyTimer = setTimeout(hideLoader, 15000);
  }

  function hideLoader() {
    clearTimeout(loaderDelayTimer);
    clearTimeout(loaderSafetyTimer);
    if (!pageLoader) return;
    pageLoader.classList.remove("is-visible");
    pageLoader.setAttribute("aria-hidden", "true");
  }

  function setButtonLoading(btn, label) {
    if (!btn || btn.classList.contains("is-loading")) return;
    btn.dataset.originalHtml = btn.innerHTML;
    btn.style.minWidth = btn.offsetWidth + "px";
    btn.classList.add("is-loading");
    btn.setAttribute("aria-busy", "true");
    const safeLabel = label ? String(label).trim() : "";
    const textHtml = safeLabel
      ? "<span>" + safeLabel.replace(/[<>&"']/g, "") + "</span>"
      : "";
    btn.innerHTML =
      textHtml +
      '<span class="rd-dots rd-dots--btn" aria-hidden="true"><span></span><span></span><span></span></span>';
  }

  function resetLoadingButtons() {
    document.querySelectorAll(".btn.is-loading").forEach(function (btn) {
      if (btn.dataset.originalHtml !== undefined) {
        btn.innerHTML = btn.dataset.originalHtml;
        delete btn.dataset.originalHtml;
      }
      btn.style.minWidth = "";
      btn.classList.remove("is-loading");
      btn.removeAttribute("aria-busy");
    });
  }

  window.ResolveDeskLoader = {
    show: function (msg) { showLoader(msg, true); },
    hide: hideLoader,
    setButtonLoading: setButtonLoading,
    resetButtons: resetLoadingButtons,
  };

  function guessFormLoaderText(form, btn) {
    if (btn && btn.dataset.loadingText) return btn.dataset.loadingText;
    if (form.dataset.loadingText) return form.dataset.loadingText;
    const action = (form.getAttribute("action") || window.location.pathname || "").toLowerCase();
    if (action.includes("resend") || action.includes("forgot") || action.includes("verify-existing")) return "Sending code";
    if (action.includes("register")) return "Sending verification code";
    if (action.includes("verify")) return "Verifying";
    if (action.includes("login")) return "Signing in";
    if (action.includes("logout")) return "Signing out";
    if (action.includes("support")) return "Sending message";
    if (action.includes("submit") || action.includes("complaints")) return "Submitting";
    if (action.includes("delete")) return "Deleting";
    return "Saving";
  }

  if (modalOk) {
    modalOk.addEventListener("click", function () {
      if (pendingForm) {
        pendingForm.dataset.confirmed = "true";
        showLoader(guessFormLoaderText(pendingForm, null), true);
        pendingForm.submit();
      }
      closeModal();
    });
  }
  if (modalCancel) modalCancel.addEventListener("click", closeModal);
  if (modal) {
    modal.addEventListener("click", function (e) {
      if (e.target === modal) closeModal();
    });
  }
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") {
      closeModal();
      setSidebar(false);
    }
  });

  // Loading state on all non-opted-out form submissions (prevents double submit + shows 3 moving dots)
  document.querySelectorAll("form").forEach(function (form) {
    form.addEventListener("submit", function (e) {
      if (e.defaultPrevented) return;
      if (form.hasAttribute("data-no-loader")) return;
      if (form.hasAttribute("data-confirm") && form.dataset.confirmed !== "true") return;
      if (typeof form.checkValidity === "function" && !form.checkValidity()) return;

      const btn = e.submitter || form.querySelector('button[type="submit"]');
      const method = (form.getAttribute("method") || "GET").toUpperCase();
      const label = method === "GET" ? "Loading" : guessFormLoaderText(form, btn);

      if (btn && btn.tagName === "BUTTON") {
        setButtonLoading(btn, btn.dataset.loadingText || label);
      }
      showLoader(label, true);
    });
  });

  // Show 3-dot page transition loader when navigating between internal pages
  document.addEventListener("click", function (e) {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const link = e.target.closest("a[href]");
    if (!link) return;
    if (link.hasAttribute("data-no-loader") || link.hasAttribute("download")) return;
    const target = (link.getAttribute("target") || "").toLowerCase();
    if (target && target !== "_self") return;
    const rawHref = (link.getAttribute("href") || "").trim();
    if (!rawHref || rawHref.startsWith("#") || rawHref.startsWith("javascript:") || rawHref.startsWith("mailto:") || rawHref.startsWith("tel:")) return;

    let dest;
    try {
      dest = new URL(link.href, window.location.href);
    } catch (err) {
      return;
    }
    if (dest.origin !== window.location.origin) return;
    // Skip same-page hash jumps
    if (dest.pathname === window.location.pathname && dest.search === window.location.search && dest.hash) return;
    // Skip file downloads (CSV/PDF export endpoints)
    if (dest.pathname.includes("/export") || dest.pathname.includes("/download") || dest.pathname.endsWith(".csv") || dest.pathname.endsWith(".pdf")) return;

    showLoader("Loading", false);
  });

  // Always clear loader when page finishes loading or is restored via Back/Forward (bfcache)
  window.addEventListener("pageshow", function () {
    hideLoader();
    resetLoadingButtons();
  });
  window.addEventListener("load", hideLoader);
  document.addEventListener("visibilitychange", function () {
    if (document.visibilityState === "visible") {
      // Clear any orphaned loader if user returned to tab
      clearTimeout(loaderDelayTimer);
    }
  });

  // Copy reference number buttons
  document.querySelectorAll("[data-copy]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const value = btn.dataset.copy || "";
      if (!navigator.clipboard) return;
      navigator.clipboard.writeText(value).then(function () {
        const original = btn.innerHTML;
        btn.textContent = "Copied";
        setTimeout(function () {
          btn.innerHTML = original;
        }, 1500);
      });
    });
  });
})();
