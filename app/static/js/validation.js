/* ResolveDesk — Client-Side Validation, Password Toggle & OTP UX */
(function () {
  "use strict";

  // 1. Password visibility toggles
  document.querySelectorAll("[data-toggle-password]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      const targetId = btn.dataset.togglePassword;
      const input = document.getElementById(targetId);
      if (!input) return;
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      btn.setAttribute("aria-label", show ? "Hide password" : "Show password");
      btn.setAttribute("aria-pressed", String(show));
      const eye = btn.querySelector(".icon-eye");
      const eyeOff = btn.querySelector(".icon-eye-off");
      if (eye) eye.style.display = show ? "none" : "block";
      if (eyeOff) eyeOff.style.display = show ? "block" : "none";
    });
  });

  // 2. Password strength meter
  document.querySelectorAll("[data-password-strength]").forEach(function (input) {
    const meter = document.getElementById(input.dataset.passwordStrength);
    if (!meter) return;
    input.addEventListener("input", function () {
      const val = input.value;
      let score = 0;
      if (val.length >= 8) score += 1;
      if (/[A-Za-z]/.test(val) && /\d/.test(val)) score += 1;
      if (/[A-Z]/.test(val) && /[a-z]/.test(val)) score += 1;
      if (/[^A-Za-z0-9]/.test(val) || val.length >= 12) score += 1;
      meter.className = "password-strength" + (val.length ? " level-" + Math.max(score, 1) : "");
    });
  });

  // 3. Confirm password live match
  document.querySelectorAll("[data-match-target]").forEach(function (confirmInput) {
    const target = document.getElementById(confirmInput.dataset.matchTarget);
    if (!target) return;
    function checkMatch() {
      if (confirmInput.value && confirmInput.value !== target.value) {
        confirmInput.setCustomValidity("Passwords do not match.");
      } else {
        confirmInput.setCustomValidity("");
      }
    }
    confirmInput.addEventListener("input", checkMatch);
    target.addEventListener("input", checkMatch);
  });

  // 4. Live @sasi.ac.in college email hint (UX only; backend strictly enforces)
  document.querySelectorAll("[data-college-domain]").forEach(function (input) {
    const domain = (input.dataset.collegeDomain || "sasi.ac.in").toLowerCase();
    const hint = document.getElementById(input.dataset.domainHint);
    if (!hint) return;
    function checkDomain() {
      const val = input.value.trim().toLowerCase();
      if (!val) {
        hint.textContent = "Use your official @" + domain + " college email address.";
        hint.className = "form-hint";
        return;
      }
      if (val.includes("@")) {
        const parts = val.split("@");
        if (parts.length === 2 && parts[0] && parts[1] === domain) {
          hint.textContent = "Valid @" + domain + " email domain.";
          hint.className = "form-hint is-ok";
        } else {
          hint.textContent = "Only @" + domain + " addresses are accepted for registration.";
          hint.className = "form-hint is-warn";
        }
      }
    }
    input.addEventListener("input", checkDomain);
    checkDomain();
  });

  // 5. Segmented 6-digit OTP input (auto-advance, backspace, paste, submit aggregation)
  const otpContainer = document.getElementById("otpInputs");
  const otpHidden = document.getElementById("otpHiddenValue");
  if (otpContainer) {
    const boxes = Array.from(otpContainer.querySelectorAll(".otp-digit"));
    function syncHidden() {
      if (otpHidden) otpHidden.value = boxes.map((b) => b.value).join("");
    }
    boxes.forEach(function (box, idx) {
      box.addEventListener("input", function () {
        box.value = box.value.replace(/\D/g, "").slice(0, 1);
        syncHidden();
        if (box.value && idx < boxes.length - 1) {
          boxes[idx + 1].focus();
        }
      });
      box.addEventListener("keydown", function (e) {
        if (e.key === "Backspace" && !box.value && idx > 0) {
          boxes[idx - 1].focus();
          boxes[idx - 1].value = "";
          syncHidden();
        }
      });
      box.addEventListener("paste", function (e) {
        const text = (e.clipboardData || window.clipboardData).getData("text");
        const digits = (text || "").replace(/\D/g, "").slice(0, 6);
        if (!digits) return;
        e.preventDefault();
        digits.split("").forEach(function (ch, i) {
          if (boxes[i]) boxes[i].value = ch;
        });
        syncHidden();
        const nextIdx = Math.min(digits.length, boxes.length - 1);
        if (boxes[nextIdx]) boxes[nextIdx].focus();
      });
    });
    const form = otpContainer.closest("form");
    if (form) {
      form.addEventListener("submit", syncHidden);
    }
  }

  // 6. Live resend countdown timer
  const resendBtn = document.getElementById("otpResendBtn");
  const countdownEl = document.getElementById("otpCountdown");
  if (resendBtn && countdownEl) {
    let remaining = parseInt(resendBtn.dataset.cooldown || "0", 10);
    function tick() {
      if (remaining > 0) {
        resendBtn.disabled = true;
        countdownEl.textContent = "Resend available in " + remaining + "s";
        remaining -= 1;
        setTimeout(tick, 1000);
      } else {
        resendBtn.disabled = false;
        countdownEl.textContent = "Didn't receive the code?";
      }
    }
    tick();
  }

  // 7. Character counter for description textarea
  document.querySelectorAll("[data-char-count]").forEach(function (field) {
    const counter = document.getElementById(field.dataset.charCount);
    if (!counter) return;
    const max = field.getAttribute("maxlength");
    function update() {
      counter.textContent = max
        ? `${field.value.length} / ${max}`
        : `${field.value.length} characters`;
    }
    field.addEventListener("input", update);
    update();
  });

  // 8. Admin resolution notes requirement hint toggle
  const statusSelect = document.getElementById("newStatusSelect");
  const resolutionField = document.getElementById("statusResolutionNotes");
  const resolutionHint = document.getElementById("resolutionRequiredHint");
  if (statusSelect && resolutionField) {
    function syncResolutionRequirement() {
      const isResolve = statusSelect.value === "Resolved";
      if (resolutionHint) resolutionHint.style.display = isResolve ? "inline" : "none";
      resolutionField.required = isResolve && resolutionField.dataset.hasExisting !== "true";
    }
    statusSelect.addEventListener("change", syncResolutionRequirement);
    syncResolutionRequirement();
  }
})();
