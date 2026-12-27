/* U & ME — Student-Only Ephemeral AI Assistant (Submit Complaint Page)
 * - Chat history lives strictly in memory (`messages = []`) and is NEVER saved
 *   to localStorage, sessionStorage, cookies, or the database.
 * - Closing the panel (×) preserves the current session's chat; refreshing or
 *   leaving the page wipes it completely.
 * - Key/Provider Settings is a SEPARATE full-height view opened ONLY when the
 *   student explicitly clicks the Key icon.
 * - Models are loaded strictly from the student's API key with All / Vision / Chat
 *   filter chips + search.
 * - Includes built-in Voice Input (Web Speech API).
 */
(function () {
  "use strict";

  const bubble = document.getElementById("umeBubble");
  const panel = document.getElementById("umePanel");
  const backdrop = document.getElementById("umeBackdrop");
  if (!bubble || !panel) return;

  const csrfToken = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
  const closeBtn = document.getElementById("umeCloseBtn");
  const settingsToggle = document.getElementById("umeSettingsToggle");
  const backToChatBtn = document.getElementById("umeBackToChatBtn");
  const settingsView = document.getElementById("umeSettings");
  const chatView = document.getElementById("umeChatView");

  const providerSel = document.getElementById("umeProvider");
  const accountGroup = document.getElementById("umeAccountGroup");
  const accountInput = document.getElementById("umeAccountId");
  const apiKeyInput = document.getElementById("umeApiKey");
  const keyStatus = document.getElementById("umeKeyStatus");
  const selectedModelVal = document.getElementById("umeSelectedModelValue");
  const modelSel = document.getElementById("umeModel");
  const modelSearch = document.getElementById("umeModelSearch");
  const filterAllBtn = document.getElementById("umeFilterAll");
  const filterVisionBtn = document.getElementById("umeFilterVision");
  const filterChatBtn = document.getElementById("umeFilterChat");
  const loadModelsBtn = document.getElementById("umeLoadModelsBtn");
  const saveSettingsBtn = document.getElementById("umeSaveSettingsBtn");
  const clearKeyBtn = document.getElementById("umeClearKeyBtn");
  const settingsMsg = document.getElementById("umeSettingsMsg");
  const providerBadge = document.getElementById("umeProviderBadge");

  const messagesEl = document.getElementById("umeMessages");
  const composerInput = document.getElementById("umeInput");
  const sendBtn = document.getElementById("umeSendBtn");
  const micBtn = document.getElementById("umeMicBtn");
  const imgInput = document.getElementById("umeImageInput");
  const imgBtn = document.getElementById("umeImageBtn");
  const attachPreview = document.getElementById("umeAttachPreview");
  const attachThumb = document.getElementById("umeAttachThumb");
  const attachName = document.getElementById("umeAttachName");
  const attachRemove = document.getElementById("umeAttachRemove");

  // Ephemeral in-memory state — disappears completely on refresh / navigation
  const messages = [];
  let pendingImageDataUrl = "";
  let providersMeta = {};
  let savedProvider = "";
  let savedHasKey = false;
  let savedModel = "";
  let allLoadedModels = []; // Strictly populated from live key-based API response
  let activeFilter = "all"; // "all" | "vision" | "chat"
  let settingsLoaded = false;
  let busy = false;
  let inSettingsView = false;

  // Prevent background page scrolling whenever cursor/touch scrolls inside U & ME panel
  function trapScrollInside(el) {
    if (!el) return;
    el.addEventListener(
      "wheel",
      function (e) {
        const scrollable = e.target.closest(".ume-messages, .ume-settings-body, .ume-model-select, .ume-compose-input");
        if (!scrollable) {
          e.preventDefault();
          return;
        }
        const atTop = scrollable.scrollTop <= 0;
        const atBottom = scrollable.scrollTop + scrollable.clientHeight >= scrollable.scrollHeight - 1;
        if ((e.deltaY < 0 && atTop) || (e.deltaY > 0 && atBottom)) {
          e.preventDefault();
        }
      },
      { passive: false }
    );
  }
  trapScrollInside(panel);

  function setSettingsView(showSettings) {
    inSettingsView = !!showSettings;
    settingsView.classList.toggle("is-open", inSettingsView);
    chatView.classList.toggle("is-hidden", inSettingsView);
    if (settingsToggle) settingsToggle.classList.toggle("is-active", inSettingsView);
  }

  function setSettingsMsg(text, isError) {
    if (!settingsMsg) return;
    settingsMsg.textContent = text || "";
    settingsMsg.classList.toggle("is-error", !!isError);
  }

  function scrollBottom() {
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  function renderWelcome() {
    if (messagesEl.children.length > 0) return;
    const div = document.createElement("div");
    div.className = "ume-msg ume-msg--bot";
    div.textContent =
      "Hi! I'm U & ME — your personal assistant.\n\n" +
      "• Click the key icon above to set your own AI provider, API key & model.\n" +
      "• Type, speak (mic), or attach a photo for me to analyze.\n" +
      "• Tell me briefly about your issue and I'll draft Title, Category, Priority & Description so you can fill the form in one click.\n\n" +
      "This chat is private and disappears when you refresh or leave this page.";
    messagesEl.appendChild(div);
  }

  function syncProviderUI() {
    const pid = providerSel.value;
    const meta = providersMeta[pid] || {};
    if (accountGroup) {
      accountGroup.style.display = meta.requires_account_id ? "flex" : "none";
    }
    if (apiKeyInput && meta.key_placeholder) {
      apiKeyInput.placeholder = "Enter key (" + meta.key_placeholder + ")";
    }
    if (providerBadge) {
      providerBadge.textContent = (meta.label || pid) + " · Clears on refresh";
    }
  }

  function updateFilterCounts() {
    const total = allLoadedModels.length;
    const vis = allLoadedModels.filter(function (m) { return !!m.vision; }).length;
    const chat = total - vis;
    if (filterAllBtn) filterAllBtn.textContent = "All (" + total + ")";
    if (filterVisionBtn) filterVisionBtn.textContent = "Vision (" + vis + ")";
    if (filterChatBtn) filterChatBtn.textContent = "Chat (" + chat + ")";
  }

  function updateSelectedModelDisplay(modelId) {
    if (!selectedModelVal) return;
    const val = (modelId || "").trim();
    selectedModelVal.textContent = val || "None selected yet";
  }

  function renderFilteredModels(preferredId) {
    const query = (modelSearch ? modelSearch.value : "").trim().toLowerCase();
    const currentSelection = preferredId || modelSel.value || savedModel;

    updateFilterCounts();

    if (!allLoadedModels.length) {
      modelSel.innerHTML = "";
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "Enter API key & click Load Models";
      modelSel.appendChild(opt);
      modelSel.disabled = true;
      updateSelectedModelDisplay(savedHasKey && providerSel.value === savedProvider ? savedModel : "");
      return;
    }

    const filtered = allLoadedModels.filter(function (m) {
      if (activeFilter === "vision" && !m.vision) return false;
      if (activeFilter === "chat" && m.vision) return false;
      if (query) {
        const hay = (m.id + " " + (m.label || "")).toLowerCase();
        if (!hay.includes(query)) return false;
      }
      return true;
    });

    modelSel.innerHTML = "";
    if (!filtered.length) {
      const opt = document.createElement("option");
      opt.value = "";
      opt.textContent = "No models match this filter";
      modelSel.appendChild(opt);
      modelSel.disabled = true;
      updateSelectedModelDisplay(savedHasKey && providerSel.value === savedProvider ? savedModel : "");
      return;
    }

    modelSel.disabled = false;
    filtered.forEach(function (m) {
      const opt = document.createElement("option");
      opt.value = m.id;
      opt.textContent = m.label || m.id;
      if (currentSelection && m.id === currentSelection) opt.selected = true;
      modelSel.appendChild(opt);
    });
    if (!modelSel.value && filtered.length) {
      modelSel.selectedIndex = 0;
    }
    updateSelectedModelDisplay(modelSel.value || savedModel);
  }

  async function loadModelsForKey(silent) {
    const pid = providerSel.value;
    const typedKey = apiKeyInput.value.trim();
    const canUseSaved = savedHasKey && pid === savedProvider;
    if (!typedKey && !canUseSaved) {
      allLoadedModels = [];
      renderFilteredModels("");
      if (!silent) setSettingsMsg("Please enter your API key for this provider first, then click Load Models.", true);
      return;
    }

    if (!silent) setSettingsMsg("Loading all accessible models from " + ((providersMeta[pid] || {}).label || pid) + "...");
    loadModelsBtn.disabled = true;
    try {
      const res = await fetch("/assistant/models", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken,
          Accept: "application/json",
        },
        body: JSON.stringify({
          provider: pid,
          api_key: typedKey,
          account_id: accountInput ? accountInput.value.trim() : "",
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to load models.");

      allLoadedModels = Array.isArray(data.models) ? data.models : [];
      renderFilteredModels(savedModel);
      if (!silent || data.source === "error") {
        setSettingsMsg(data.message || "Models loaded.", data.source === "error");
      }
    } catch (err) {
      allLoadedModels = [];
      renderFilteredModels("");
      setSettingsMsg(err.message || "Failed to load models.", true);
    } finally {
      loadModelsBtn.disabled = false;
    }
  }

  async function fetchSettings() {
    if (settingsLoaded) return;
    try {
      const res = await fetch("/assistant/settings", { headers: { Accept: "application/json" } });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Could not load settings.");

      providersMeta = {};
      providerSel.innerHTML = "";
      (data.providers || []).forEach(function (p) {
        providersMeta[p.id] = p;
        const opt = document.createElement("option");
        opt.value = p.id;
        opt.textContent = p.label;
        if (p.id === data.provider) opt.selected = true;
        providerSel.appendChild(opt);
      });

      savedProvider = data.provider || "gemini";
      savedHasKey = !!data.has_key;
      savedModel = data.model || "";
      if (accountInput) accountInput.value = data.account_id || "";
      syncProviderUI();

      if (savedHasKey) {
        keyStatus.textContent = "Saved: " + data.masked_key;
        keyStatus.classList.add("is-saved");
        clearKeyBtn.style.display = "inline-flex";
        await loadModelsForKey(true);
      } else {
        keyStatus.textContent = "No API key saved yet";
        keyStatus.classList.remove("is-saved");
        clearKeyBtn.style.display = "none";
        allLoadedModels = [];
        renderFilteredModels("");
      }
      settingsLoaded = true;
    } catch (err) {
      setSettingsMsg(err.message || "Unable to load settings.", true);
    }
  }

  async function saveSettings(clearKey) {
    saveSettingsBtn.disabled = true;
    setSettingsMsg(clearKey ? "Clearing key..." : "Saving...");
    try {
      const res = await fetch("/assistant/settings", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken,
          Accept: "application/json",
        },
        body: JSON.stringify({
          provider: providerSel.value,
          api_key: clearKey ? "" : apiKeyInput.value.trim(),
          account_id: accountInput ? accountInput.value.trim() : "",
          model: modelSel.value || "",
          clear_key: !!clearKey,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Could not save settings.");

      apiKeyInput.value = "";
      savedProvider = data.provider;
      savedHasKey = !!data.has_key;
      savedModel = data.model || "";

      if (savedHasKey) {
        keyStatus.textContent = "Saved: " + data.masked_key;
        keyStatus.classList.add("is-saved");
        clearKeyBtn.style.display = "inline-flex";
      } else {
        keyStatus.textContent = "No API key saved yet";
        keyStatus.classList.remove("is-saved");
        clearKeyBtn.style.display = "none";
        allLoadedModels = [];
        renderFilteredModels("");
      }
      syncProviderUI();
      setSettingsMsg(data.message || "Saved.", false);
    } catch (err) {
      setSettingsMsg(err.message || "Could not save settings.", true);
    } finally {
      saveSettingsBtn.disabled = false;
    }
  }

  function applyDraftToForm(draft, btn) {
    const titleEl = document.getElementById("title");
    const catEl = document.getElementById("category_id");
    const prioEl = document.getElementById("priority");
    const descEl = document.getElementById("description");
    const counterEl = document.getElementById("descCounter");

    if (titleEl && draft.title) titleEl.value = draft.title;
    if (catEl && draft.category_id) {
      catEl.value = String(draft.category_id);
      catEl.dispatchEvent(new Event("change", { bubbles: true }));
    }
    if (prioEl && draft.priority) prioEl.value = draft.priority;
    if (descEl && draft.description) {
      descEl.value = draft.description;
      descEl.dispatchEvent(new Event("input", { bubbles: true }));
      if (counterEl) counterEl.textContent = descEl.value.length + " / 4000";
    }
    if (btn) {
      btn.textContent = "Filled into form";
      btn.disabled = true;
    }
  }

  function appendUserBubble(text, imageUrl) {
    const div = document.createElement("div");
    div.className = "ume-msg ume-msg--user";
    if (imageUrl) {
      const img = document.createElement("img");
      img.src = imageUrl;
      img.alt = "Attached photo";
      img.className = "ume-msg-img";
      div.appendChild(img);
    }
    if (text) {
      const span = document.createElement("span");
      span.textContent = text;
      div.appendChild(span);
    }
    messagesEl.appendChild(div);
    scrollBottom();
  }

  function appendBotBubble(text, draft) {
    const div = document.createElement("div");
    div.className = "ume-msg ume-msg--bot";
    const textNode = document.createElement("div");
    textNode.textContent = text;
    div.appendChild(textNode);

    if (draft && draft.title && draft.description) {
      const card = document.createElement("div");
      card.className = "ume-draft-card";

      const head = document.createElement("div");
      head.className = "ume-draft-head";
      head.textContent = "Suggested Complaint Draft";
      card.appendChild(head);

      [
        ["Title", draft.title],
        ["Category", draft.category || "Other"],
        ["Priority", draft.priority || "Medium"],
        ["Description", draft.description],
      ].forEach(function (pair) {
        const line = document.createElement("div");
        line.className = "ume-draft-line";
        const strong = document.createElement("strong");
        strong.textContent = pair[0] + ": ";
        line.appendChild(strong);
        line.appendChild(document.createTextNode(pair[1]));
        card.appendChild(line);
      });

      const applyBtn = document.createElement("button");
      applyBtn.type = "button";
      applyBtn.className = "btn btn-primary btn-sm ume-draft-apply";
      applyBtn.textContent = "Fill into Form";
      applyBtn.addEventListener("click", function () {
        applyDraftToForm(draft, applyBtn);
      });
      card.appendChild(applyBtn);
      div.appendChild(card);
    }

    messagesEl.appendChild(div);
    scrollBottom();
  }

  function appendErrorBubble(text) {
    const div = document.createElement("div");
    div.className = "ume-msg ume-msg--error";
    div.textContent = text;
    messagesEl.appendChild(div);
    scrollBottom();
  }

  function appendThinkingBubble() {
    const div = document.createElement("div");
    div.className = "ume-msg ume-msg--bot";
    div.innerHTML = '<div class="rd-dots" aria-label="Thinking"><span></span><span></span><span></span></div>';
    messagesEl.appendChild(div);
    scrollBottom();
    return div;
  }

  function clearAttachment() {
    pendingImageDataUrl = "";
    imgInput.value = "";
    attachPreview.classList.remove("is-visible");
  }

  async function sendMessage() {
    if (busy) return;
    const text = composerInput.value.trim();
    const imgData = pendingImageDataUrl;
    if (!text && !imgData) return;

    busy = true;
    sendBtn.disabled = true;
    composerInput.value = "";
    clearAttachment();

    const userText = text || "Please analyze this image and help me draft a complaint.";
    messages.push({ role: "user", text: userText });
    appendUserBubble(text, imgData);
    const thinkingEl = appendThinkingBubble();

    try {
      const res = await fetch("/assistant/chat", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-CSRFToken": csrfToken,
          Accept: "application/json",
        },
        body: JSON.stringify({
          provider: providerSel.value,
          model: modelSel.value || savedModel,
          account_id: accountInput ? accountInput.value.trim() : "",
          api_key: apiKeyInput.value.trim(),
          messages: messages,
          image_data_url: imgData,
        }),
      });
      const data = await res.json();
      thinkingEl.remove();

      if (!res.ok) {
        messages.pop();
        appendErrorBubble(data.error || "Something went wrong.");
        return;
      }

      const reply = data.reply || "Done!";
      messages.push({ role: "assistant", text: reply });
      appendBotBubble(reply, data.draft || null);
    } catch (err) {
      thinkingEl.remove();
      messages.pop();
      appendErrorBubble("Could not reach U & ME right now. Please try again.");
    } finally {
      busy = false;
      sendBtn.disabled = false;
    }
  }

  // Voice Input (Web Speech API)
  const SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
  let recognition = null;
  let recording = false;

  if (micBtn) {
    micBtn.addEventListener("click", function () {
      if (!SpeechRec) {
        appendErrorBubble("Voice input is not supported in this browser. Please use Chrome or Edge.");
        return;
      }
      if (recording && recognition) {
        recognition.stop();
        return;
      }
      recognition = new SpeechRec();
      recognition.lang = "en-IN";
      recognition.interimResults = true;
      recognition.continuous = false;
      const startText = composerInput.value ? composerInput.value.trim() + " " : "";

      recognition.onstart = function () {
        recording = true;
        micBtn.classList.add("is-recording");
        micBtn.title = "Listening... click to stop";
      };
      recognition.onresult = function (event) {
        let transcript = "";
        for (let i = 0; i < event.results.length; i++) {
          transcript += event.results[i][0].transcript;
        }
        composerInput.value = startText + transcript;
      };
      recognition.onerror = function (event) {
        if (event.error !== "aborted") {
          appendErrorBubble("Voice input error: " + event.error + ". Check microphone permission.");
        }
      };
      recognition.onend = function () {
        recording = false;
        micBtn.classList.remove("is-recording");
        micBtn.title = "Voice input";
      };
      try {
        recognition.start();
      } catch (e) {
        recording = false;
        micBtn.classList.remove("is-recording");
      }
    });
  }

  // Open / Close drawer with full backdrop lock (blocks background taps & scroll)
  function setPanelOpen(open) {
    panel.classList.toggle("is-open", open);
    if (backdrop) {
      backdrop.classList.toggle("is-open", open);
      backdrop.setAttribute("aria-hidden", String(!open));
    }
    bubble.setAttribute("aria-expanded", String(open));
    document.body.style.overflow = open ? "hidden" : "";
    document.documentElement.style.overflow = open ? "hidden" : "";
    if (open) {
      setSettingsView(false); // Always open in Chat view; settings ONLY open when user clicks Key icon
      renderWelcome();
      fetchSettings();
    }
  }

  bubble.addEventListener("click", function () {
    setPanelOpen(!panel.classList.contains("is-open"));
  });

  if (closeBtn) {
    closeBtn.addEventListener("click", function () {
      setPanelOpen(false);
    });
  }

  // Absorb all taps/scrolls on the backdrop so the page behind cannot be interacted with
  if (backdrop) {
    backdrop.addEventListener("click", function (e) {
      e.preventDefault();
      e.stopPropagation();
    });
    backdrop.addEventListener("touchmove", function (e) { e.preventDefault(); }, { passive: false });
    backdrop.addEventListener("wheel", function (e) { e.preventDefault(); }, { passive: false });
  }

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && panel.classList.contains("is-open")) {
      setPanelOpen(false);
    }
  });

  // Key icon switches cleanly between Chat view and separate Settings view
  if (settingsToggle) {
    settingsToggle.addEventListener("click", function () {
      const next = !inSettingsView;
      setSettingsView(next);
      if (next) fetchSettings();
    });
  }
  if (backToChatBtn) {
    backToChatBtn.addEventListener("click", function () {
      setSettingsView(false);
    });
  }

  providerSel.addEventListener("change", function () {
    syncProviderUI();
    allLoadedModels = [];
    renderFilteredModels("");
    setSettingsMsg("Enter your key (if not saved for this provider) and click Load Models.", false);
  });

  // Model filter chips: All / Vision / Chat
  document.querySelectorAll("[data-ume-filter]").forEach(function (chip) {
    chip.addEventListener("click", function () {
      activeFilter = chip.dataset.umeFilter || "all";
      document.querySelectorAll("[data-ume-filter]").forEach(function (c) {
        c.classList.toggle("is-active", c === chip);
      });
      renderFilteredModels("");
    });
  });

  if (modelSearch) {
    modelSearch.addEventListener("input", function () {
      renderFilteredModels("");
    });
  }

  if (modelSel) {
    modelSel.addEventListener("change", function () {
      if (modelSel.value) {
        savedModel = modelSel.value;
      }
      updateSelectedModelDisplay(modelSel.value);
    });
  }

  loadModelsBtn.addEventListener("click", function () { loadModelsForKey(false); });
  saveSettingsBtn.addEventListener("click", function () { saveSettings(false); });
  clearKeyBtn.addEventListener("click", function () { saveSettings(true); });

  imgBtn.addEventListener("click", function () { imgInput.click(); });
  imgInput.addEventListener("change", function () {
    const file = imgInput.files && imgInput.files[0];
    if (!file) return;
    if (!/^image\/(png|jpeg|webp|gif)$/i.test(file.type)) {
      appendErrorBubble("Please attach a PNG, JPG, WEBP, or GIF image.");
      clearAttachment();
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      appendErrorBubble("Image must be 5 MB or smaller.");
      clearAttachment();
      return;
    }
    const reader = new FileReader();
    reader.onload = function () {
      pendingImageDataUrl = String(reader.result || "");
      attachThumb.src = pendingImageDataUrl;
      attachName.textContent = file.name;
      attachPreview.classList.add("is-visible");
    };
    reader.readAsDataURL(file);
  });
  attachRemove.addEventListener("click", clearAttachment);

  sendBtn.addEventListener("click", sendMessage);
  composerInput.addEventListener("keydown", function (e) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      sendMessage();
    }
  });
})();
