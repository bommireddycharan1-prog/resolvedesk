/* ResolveDesk Live Notifications + PWA Web Push (VAPID) Client */
(function () {
  "use strict";

  const body = document.body;
  if (!body || body.dataset.auth !== "1") return;

  const csrfMeta = document.querySelector('meta[name="csrf-token"]');
  const csrfToken = csrfMeta ? csrfMeta.content : "";
  const baseTitle = document.title.replace(/^\(\d+\)\s*/, "");

  // Ensure toast stack container exists
  let toastStack = document.getElementById("rdToastStack");
  if (!toastStack) {
    toastStack = document.createElement("div");
    toastStack.id = "rdToastStack";
    toastStack.className = "rd-toast-stack";
    document.body.appendChild(toastStack);
  }

  // Gentle notification chime (Web Audio)
  let notifAudioCtx = null;
  function unlockChime() {
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      if (!notifAudioCtx) notifAudioCtx = new AC();
      if (notifAudioCtx.state === "suspended") notifAudioCtx.resume().catch(function () {});
    } catch (e) {}
  }
  document.addEventListener("pointerdown", unlockChime, { once: true });

  function getAlertMode() {
    try {
      const m = localStorage.getItem("resolvedesk_alert_mode");
      if (m === "ring" || m === "vibrate" || m === "silent") return m;
      return localStorage.getItem("resolvedesk_ring_muted") === "1" ? "silent" : "ring";
    } catch (e) {
      return "ring";
    }
  }

  function setAlertMode(mode) {
    try {
      localStorage.setItem("resolvedesk_alert_mode", mode);
      localStorage.setItem("resolvedesk_ring_muted", mode === "silent" ? "1" : "0");
    } catch (e) {}
    syncAlertModeUI();
  }

  function syncAlertModeUI() {
    const mode = getAlertMode();
    document.querySelectorAll("[data-alert-mode]").forEach(function (btn) {
      btn.classList.toggle("is-selected", btn.dataset.alertMode === mode);
    });
  }

  function playNotifChime(isCall) {
    if (document.hidden) return;
    const mode = getAlertMode();
    if (mode === "silent") return;
    if (mode === "vibrate") {
      try { if (navigator.vibrate) navigator.vibrate(isCall ? [420, 180, 420, 180, 420] : [160, 80, 160]); } catch (e) {}
      return;
    }
    try {
      if (navigator.vibrate) navigator.vibrate(isCall ? [420, 180, 420] : [120]);
      unlockChime();
      if (!notifAudioCtx) return;
      const t0 = notifAudioCtx.currentTime;
      const notes = isCall
        ? [[523.25, 0, 0.7], [659.25, 0.18, 0.75], [783.99, 0.36, 0.9]]
        : [[659.25, 0, 0.22], [987.77, 0.11, 0.34]];
      notes.forEach(function (pair) {
        const osc = notifAudioCtx.createOscillator();
        const gain = notifAudioCtx.createGain();
        osc.type = "sine";
        osc.frequency.setValueAtTime(pair[0], t0 + pair[1]);
        gain.gain.setValueAtTime(0.0001, t0 + pair[1]);
        gain.gain.linearRampToValueAtTime(isCall ? 0.2 : 0.14, t0 + pair[1] + 0.03);
        gain.gain.exponentialRampToValueAtTime(0.0001, t0 + pair[1] + pair[2]);
        osc.connect(gain);
        gain.connect(notifAudioCtx.destination);
        osc.start(t0 + pair[1]);
        osc.stop(t0 + pair[1] + pair[2] + 0.02);
      });
    } catch (e) {}
  }

  function showToast(item) {
    const isCall = Boolean(
      item.title &&
      (item.title.indexOf("Incoming voice call") === 0 || item.title.indexOf("Call waiting") === 0)
    );
    const el = document.createElement("div");
    el.className = isCall ? "rd-toast is-call" : "rd-toast";
    el.setAttribute("role", "status");
    const link = document.createElement("a");
    link.href = item.url || "/notifications/";
    link.className = "rd-toast-link";

    const titleEl = document.createElement("div");
    titleEl.className = "rd-toast-title";
    titleEl.textContent = item.title || "ResolveDesk Update";

    const msgEl = document.createElement("div");
    msgEl.className = "rd-toast-body";
    msgEl.textContent = item.message || "";

    link.appendChild(titleEl);
    link.appendChild(msgEl);
    el.appendChild(link);

    if (isCall) {
      const answerBtn = document.createElement("a");
      answerBtn.href = item.url || "/notifications/";
      answerBtn.className = "rd-toast-answer";
      answerBtn.textContent = "Answer";
      el.appendChild(answerBtn);
    }

    const closeBtn = document.createElement("button");
    closeBtn.type = "button";
    closeBtn.className = "rd-toast-close";
    closeBtn.setAttribute("aria-label", "Dismiss");
    closeBtn.innerHTML = "&times;";
    closeBtn.addEventListener("click", function () {
      el.classList.remove("is-visible");
      setTimeout(function () { el.remove(); }, 220);
    });

    el.appendChild(closeBtn);
    toastStack.appendChild(el);
    requestAnimationFrame(function () { el.classList.add("is-visible"); });
    setTimeout(function () {
      el.classList.remove("is-visible");
      setTimeout(function () { el.remove(); }, 220);
    }, isCall ? 25000 : 6500);
  }

  function updateTabAndBellBadge(count) {
    const n = Number(count) || 0;
    document.title = n > 0 ? "(" + n + ") " + baseTitle : baseTitle;
    document.querySelectorAll(".notif-badge, .notif-bell-badge, .icon-btn-badge").forEach(function (badge) {
      if (n > 0) {
        badge.textContent = n >= 10 ? "9+" : String(n);
        badge.style.display = "";
      } else {
        badge.style.display = "none";
      }
    });
  }

  // Live background feed for in-app toast + chime + tab title badge
  let lastNotifId = 0;
  let initialized = false;
  async function pollLiveNotifications() {
    try {
      const url = "/notifications/live" + (initialized ? "?after_id=" + lastNotifId : "");
      const res = await fetch(url, { credentials: "same-origin" });
      if (!res.ok) return;
      const data = await res.json();
      updateTabAndBellBadge(data.unread_count);
      if (!initialized) {
        lastNotifId = Number(data.max_id) || 0;
        initialized = true;
        return;
      }
      if (Array.isArray(data.items) && data.items.length > 0) {
        lastNotifId = Math.max(lastNotifId, Number(data.max_id) || 0);
        const hasCall = data.items.some(function (it) {
          return it.title && (it.title.indexOf("Incoming voice call") === 0 || it.title.indexOf("Call waiting") === 0);
        });
        playNotifChime(hasCall);
        data.items.forEach(function (item) {
          showToast(item);
        });
      }
    } catch (e) {}
  }
  pollLiveNotifications();
  setInterval(pollLiveNotifications, 8000);

  // Web Push (Service Worker + VAPID)
  function urlBase64ToUint8Array(base64String) {
    const padding = "=".repeat((4 - (base64String.length % 4)) % 4);
    const base64 = (base64String + padding).replace(/-/g, "+").replace(/_/g, "/");
    const rawData = window.atob(base64);
    const out = new Uint8Array(rawData.length);
    for (let i = 0; i < rawData.length; ++i) {
      out[i] = rawData.charCodeAt(i);
    }
    return out;
  }

  async function registerSW() {
    if (!("serviceWorker" in navigator)) return null;
    try {
      return await navigator.serviceWorker.register("/sw.js", { scope: "/" });
    } catch (e) {
      return null;
    }
  }

  async function getPushState() {
    if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
      return { supported: false, configured: false, subscribed: false, permission: "denied" };
    }
    try {
      const cfgRes = await fetch("/notifications/push/config", { credentials: "same-origin" });
      const cfg = cfgRes.ok ? await cfgRes.json() : { configured: false, public_key: "" };
      const reg = await registerSW();
      const sub = reg ? await reg.pushManager.getSubscription() : null;
      return {
        supported: true,
        configured: Boolean(cfg.configured && cfg.public_key),
        publicKey: cfg.public_key || "",
        subscribed: Boolean(sub),
        permission: Notification.permission,
        reg: reg,
        sub: sub,
      };
    } catch (e) {
      return { supported: false, configured: false, subscribed: false, permission: "default" };
    }
  }

  async function enablePush() {
    const st = await getPushState();
    if (!st.supported) {
      alert("Your browser does not support background push notifications.");
      return false;
    }
    if (!st.configured) {
      alert("Push notifications are not configured on the server yet (missing VAPID keys).");
      return false;
    }
    const perm = await Notification.requestPermission();
    if (perm !== "granted") {
      alert("Please allow notifications in your browser settings to receive push alerts.");
      return false;
    }
    const reg = st.reg || (await registerSW());
    if (!reg) return false;
    let sub = await reg.pushManager.getSubscription();
    if (!sub) {
      sub = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: urlBase64ToUint8Array(st.publicKey),
      });
    }
    const saveRes = await fetch("/notifications/push/subscribe", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
      body: JSON.stringify(sub.toJSON()),
    });
    if (!saveRes.ok) {
      alert("Could not save notification subscription. Please try again.");
      return false;
    }
    showToast({
      title: "Push Alerts Enabled",
      message: "You will now receive ResolveDesk notifications even when this browser is closed.",
      url: "/notifications/",
    });
    playNotifChime();
    refreshPushUI();
    return true;
  }

  async function disablePush() {
    const st = await getPushState();
    if (st.sub) {
      const endpoint = st.sub.endpoint;
      await st.sub.unsubscribe().catch(function () {});
      await fetch("/notifications/push/unsubscribe", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
        body: JSON.stringify({ endpoint: endpoint }),
      }).catch(function () {});
    }
    refreshPushUI();
  }

  async function sendTestPush() {
    const res = await fetch("/notifications/push/test", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
      body: JSON.stringify({}),
    });
    const data = await res.json().catch(function () { return {}; });
    if (!res.ok) {
      alert(data.error || "Could not send test push.");
      return;
    }
    showToast({
      title: "Test Push Sent",
      message: "Sent to " + (data.sent || 1) + " device(s). Check your notification tray!",
      url: "/notifications/",
    });
  }

  async function refreshPushUI() {
    const btn = document.getElementById("pushToggleBtn");
    const testBtn = document.getElementById("pushTestBtn");
    const hint = document.getElementById("pushStatusHint");
    if (!btn) return;
    const st = await getPushState();
    if (!st.supported) {
      btn.style.display = "none";
      if (hint) hint.textContent = "Push alerts not supported on this browser.";
      return;
    }
    if (!st.configured) {
      btn.textContent = "Push Pending Setup";
      btn.disabled = true;
      if (testBtn) testBtn.style.display = "none";
      if (hint) hint.textContent = "Live in-app alerts are active; add VAPID keys on Render for closed-browser push.";
      return;
    }
    btn.disabled = false;
    if (st.subscribed) {
      btn.textContent = "Push Alerts: On";
      btn.classList.add("is-active");
      if (testBtn) testBtn.style.display = "inline-flex";
      if (hint) hint.textContent = "This device receives lock-screen & desktop notifications even when closed.";
    } else {
      btn.textContent = "Enable Push Alerts";
      btn.classList.remove("is-active");
      if (testBtn) testBtn.style.display = "none";
      if (hint) hint.textContent = "Get instant phone & desktop alerts like WhatsApp — even when the browser is closed.";
    }
  }

  // PWA Install / Download App button in topbar
  let deferredInstallPrompt = null;
  function isStandaloneApp() {
    return (
      window.matchMedia("(display-mode: standalone)").matches ||
      window.navigator.standalone === true
    );
  }
  function updateInstallBtn() {
    const installBtn = document.getElementById("pwaInstallBtn");
    if (!installBtn) return;
    if (isStandaloneApp()) {
      installBtn.style.display = "none";
    } else {
      installBtn.style.display = "";
    }
  }
  window.addEventListener("beforeinstallprompt", function (e) {
    e.preventDefault();
    deferredInstallPrompt = e;
    updateInstallBtn();
  });
  window.addEventListener("appinstalled", function () {
    deferredInstallPrompt = null;
    updateInstallBtn();
  });

  // Wire buttons on Notifications page & topbar install button
  document.addEventListener("DOMContentLoaded", function () {
    registerSW();
    updateInstallBtn();
    const installBtn = document.getElementById("pwaInstallBtn");
    if (installBtn) {
      installBtn.addEventListener("click", async function () {
        if (deferredInstallPrompt) {
          deferredInstallPrompt.prompt();
          try {
            await deferredInstallPrompt.userChoice;
          } catch (e) {}
          deferredInstallPrompt = null;
          updateInstallBtn();
          return;
        }
        const isIOS = /iphone|ipad|ipod/i.test(navigator.userAgent || "");
        showToast({
          title: "Install ResolveDesk App",
          message: isIOS
            ? "On iPhone/iPad: tap the Share button in Safari, then choose 'Add to Home Screen'."
            : "Open your browser menu (\u22ee) and tap 'Install ResolveDesk' or 'Add to Home Screen'.",
          url: "/notifications/",
        });
      });
    }
    syncAlertModeUI();
    document.querySelectorAll("[data-alert-mode]").forEach(function (mBtn) {
      mBtn.addEventListener("click", function () {
        setAlertMode(mBtn.dataset.alertMode);
      });
    });
    const btn = document.getElementById("pushToggleBtn");
    const testBtn = document.getElementById("pushTestBtn");
    if (btn) {
      refreshPushUI();
      btn.addEventListener("click", async function () {
        const st = await getPushState();
        if (st.subscribed) {
          await disablePush();
        } else {
          await enablePush();
        }
      });
    }
    if (testBtn) {
      testBtn.addEventListener("click", sendTestPush);
    }
  });

  window.ResolveDeskPush = {
    enable: enablePush,
    disable: disablePush,
    test: sendTestPush,
    refresh: refreshPushUI,
  };
})();
