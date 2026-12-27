/* U & ME — Student-Only Ephemeral AI Assistant (Submit Complaint Page)
 * Chat history lives strictly in memory (`messages = []`) and is NEVER saved
 * to localStorage, sessionStorage, cookies, or the database.
 */
(function () {
  "use strict";

  const bubble = document.getElementById("umeBubble");
  const panel = document.getElementById("umePanel");
  if (!bubble || !panel) return;

  const csrfToken = (document.querySelector('meta[name="csrf-token"]') || {}).content || "";
  const closeBtn = document.getElementById("umeCloseBtn");
  const settingsToggle = document.getElementById("umeSettingsToggle");
  const settingsBox = document.getElementById("umeSettings");
  const providerSel = document.getElementById("umeProvider");
  const accountGroup = document.getElementById("umeAccountGroup");
  const accountInput = document.getElementById("umeAccountId");
  const apiKeyInput = document.getElementById("umeApiKey");
  const keyStatus = document.getElementById("umeKeyStatus");
  const modelSel = document.getElementById("umeModel");
  const loadModelsBtn = document.getElementById("umeLoadModelsBtn");
  const saveSettingsBtn = document.getElementById("umeSaveSettingsBtn");
  const clearKeyBtn = document.getElementById("umeClearKeyBtn");
  const settingsMsg = document.getElementById("umeSettingsMsg");
  const providerBadge = document.getElementById("umeProviderBadge");
  const messagesEl = document.getElementById("umeMessages");
  const composerInput = document.getElementById("umeInput");
  const sendBtn = document.getElementById("umeSendBtn");
  const imgInput = document.getElementById("umeImageInput");
  const imgBtn = document.getElementById("umeImageBtn");
  const attachPreview = document.getElementById("umeAttachPreview");
  const attachThumb = document.getElementById("umeAttachThumb");
  const attachName = document.getElementById("umeAttachName");
  const attachRemove = document.getElementById("umeAttachRemove");

  // Ephemeral in-memory state — disappears completely on leave/refresh
  const messages = [];
  let pendingImageDataUrl = "";
  let pendingImageName = "";
  let providersMeta = {};
  let defaultModelsMap = {};
  let settingsLoaded = false;
  let busy = false;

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
      "• Ask me anything or upload a photo for me to analyze.\n" +
      "• Tell me briefly about your issue and I'll draft your Title, Category, Priority & Description so you can fill the form in one click.\n\n" +
      "This chat is completely private and disappears when you leave this page.";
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
      providerBadge.textContent = (meta.label || pid) + " · Clears on exit";
    }
  }

  function populateModels(list, selectedId) {
    modelSel.innerHTML = "";
    const items = Array.isArray(list) && list.length ? list : (defaultModelsMap[providerSel.value] || []);
    items.forEach(function (m) {
      const opt = document.createElement("option");
      opt.value = m.id;
      opt.textContent = m.label || m.id;
      if (selectedId && m.id === selectedId) opt.selected = true;
      modelSel.appendChild(opt);
    });
    if (selectedId && !Array.from(modelSel.options).some(function (o) { return o.value === selectedId; })) {
      const custom = document.createElement("option");
      custom.value = selectedId;
      custom.textContent = selectedId;
      custom.selected = true;
      modelSel.appendChild(custom);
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
      defaultModelsMap = data.default_models || {};

      if (accountInput) accountInput.value = data.account_id || "";
      populateModels(defaultModelsMap[data.provider] || [], data.model);
      syncProviderUI();

      if (data.has_key) {
        keyStatus.textContent = "Saved: " + data.masked_key;
        keyStatus.classList.add("is-saved");
        clearKeyBtn.style.display = "inline-flex";
      } else {
        keyStatus.textContent = "No API key saved yet";
        keyStatus.classList.remove("is-saved");
        clearKeyBtn.style.display = "none";
        // Auto-open settings bar on first tap if student hasn't set up their key yet
        settingsBox.classList.add("is-open");
      }
      settingsLoaded = true;
    } catch (err) {
      setSettingsMsg(err.message || "Unable to load settings.", true);
    }
  }

  async function loadModelsForKey() {
    const pid = providerSel.value;
    setSettingsMsg("Loading accessible models...");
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
          api_key: apiKeyInput.value.trim(),
          account_id: accountInput ? accountInput.value.trim() : "",
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Failed to load models.");
      populateModels(data.models || [], modelSel.value);
      setSettingsMsg(data.message || "Models loaded.", data.source === "fallback" && !apiKeyInput.value.trim());
    } catch (err) {
      setSettingsMsg(err.message || "Failed to load models.", true);
    } finally {
      loadModelsBtn.disabled = false;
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
          model: modelSel.value,
          clear_key: !!clearKey,
        }),
      });
      const data = await res.json();
      if (!res.ok) throw new Error(data.error || "Could not save settings.");

      apiKeyInput.value = "";
      if (data.has_key) {
        keyStatus.textContent = "Saved: " + data.masked_key;
        keyStatus.classList.add("is-saved");
        clearKeyBtn.style.display = "inline-flex";
      } else {
        keyStatus.textContent = "No API key saved yet";
        keyStatus.classList.remove("is-saved");
        clearKeyBtn.style.display = "none";
      }
      syncProviderUI();
      setSettingsMsg(data.message || "Saved.", false);
      if (data.has_key && !clearKey) {
        setTimeout(function () { settingsBox.classList.remove("is-open"); }, 700);
      }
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
    if (prioEl && draft.priority) {
      prioEl.value = draft.priority;
    }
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
    pendingImageName = "";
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
          model: modelSel.value,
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
        if ((data.error || "").toLowerCase().includes("api key")) {
          settingsBox.classList.add("is-open");
        }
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
      composerInput.focus();
    }
  }

  // Open / Close handlers
  bubble.addEventListener("click", function () {
    const opening = !panel.classList.contains("is-open");
    panel.classList.toggle("is-open", opening);
    bubble.setAttribute("aria-expanded", String(opening));
    if (opening) {
      renderWelcome();
      fetchSettings();
      setTimeout(function () { composerInput.focus(); }, 100);
    }
  });

  if (closeBtn) {
    closeBtn.addEventListener("click", function () {
      panel.classList.remove("is-open");
      bubble.setAttribute("aria-expanded", "false");
    });
  }

  if (settingsToggle) {
    settingsToggle.addEventListener("click", function () {
      settingsBox.classList.toggle("is-open");
      if (settingsBox.classList.contains("is-open")) fetchSettings();
    });
  }

  providerSel.addEventListener("change", function () {
    syncProviderUI();
    populateModels(defaultModelsMap[providerSel.value] || [], "");
    setSettingsMsg("");
  });

  loadModelsBtn.addEventListener("click", loadModelsForKey);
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
      pendingImageName = file.name;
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
