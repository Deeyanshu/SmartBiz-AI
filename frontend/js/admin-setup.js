/* ==========================================================================
   SmartBiz AI — First-Time Admin Setup
   ========================================================================== */

document.addEventListener("DOMContentLoaded", () => {
  initMobileNav();
  updateFooterYear();
  initPasswordToggles();
  initAdminSetup();
});

function initPasswordToggles() {
  document.querySelectorAll("[data-password-toggle]").forEach((btn) => {
    const targetId = btn.getAttribute("data-password-toggle");
    const input = targetId ? document.getElementById(targetId) : null;
    if (!input) return;

    const subject = btn.getAttribute("data-label-subject") || "password";
    const eyeIcon = btn.querySelector(".icon-eye");
    const eyeOffIcon = btn.querySelector(".icon-eye-off");

    btn.addEventListener("click", () => {
      const reveal = input.type === "password";
      input.type = reveal ? "text" : "password";
      btn.setAttribute("aria-pressed", String(reveal));
      btn.setAttribute("aria-label", `${reveal ? "Hide" : "Show"} ${subject}`);
      if (eyeIcon) eyeIcon.classList.toggle("is-hidden", reveal);
      if (eyeOffIcon) eyeOffIcon.classList.toggle("is-hidden", !reveal);
    });
  });
}

function initMobileNav() {
  const toggleBtn = document.getElementById("navToggle");
  const nav = document.getElementById("primaryNav");
  if (!toggleBtn || !nav) return;

  const closeMenu = () => {
    nav.classList.remove("is-open");
    toggleBtn.setAttribute("aria-expanded", "false");
  };

  toggleBtn.addEventListener("click", () => {
    const isOpen = nav.classList.toggle("is-open");
    toggleBtn.setAttribute("aria-expanded", String(isOpen));
  });

  nav.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", closeMenu);
  });

  window.addEventListener("resize", () => {
    if (window.innerWidth > 768) {
      closeMenu();
    }
  });
}

function updateFooterYear() {
  const yearEl = document.getElementById("currentYear");
  if (yearEl) {
    yearEl.textContent = String(new Date().getFullYear());
  }
}

function initAdminSetup() {
  const loadingSection = document.getElementById("setupLoadingSection");
  const setupSection = document.getElementById("adminSetupSection");
  const lockedSection = document.getElementById("adminSetupLockedSection");

  const form = document.getElementById("adminSetupForm");
  const submitBtn = document.getElementById("adminSetupBtn");
  const feedback = document.getElementById("adminSetupFeedback");
  const usernameInput = document.getElementById("setupUsername");
  const passwordInput = document.getElementById("setupPassword");
  const confirmInput = document.getElementById("setupConfirmPassword");

  if (!setupSection || !lockedSection || !form) return;

  const setView = (view) => {
    if (loadingSection) loadingSection.classList.toggle("is-hidden", view !== "loading");
    setupSection.classList.toggle("is-hidden", view !== "setup");
    lockedSection.classList.toggle("is-hidden", view !== "locked");
  };

  const showFeedback = (text, kind) => {
    if (!feedback) return;
    feedback.className = "form-feedback";
    if (!text) {
      feedback.textContent = "";
      return;
    }
    feedback.classList.add(kind === "success" ? "is-success" : "is-error");
    feedback.textContent = text;
  };

  const checkStatus = async () => {
    setView("loading");
    try {
      const response = await fetch("/api/admin/setup-status", {
        credentials: "same-origin"
      });
      if (!response.ok) {
        throw new Error(`Unable to verify setup status (HTTP ${response.status}).`);
      }
      const data = await response.json();
      setView(data.setup_required ? "setup" : "locked");
    } catch (error) {
      setView("setup");
      showFeedback(
        error.message || "Unable to verify setup status with the backend.",
        "error"
      );
    }
  };

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!usernameInput || !passwordInput || !confirmInput) return;

    showFeedback("", "error");

    const username = usernameInput.value.trim();
    const password = passwordInput.value;
    const confirmPassword = confirmInput.value;

    if (!/^[A-Za-z0-9._-]{3,64}$/.test(username)) {
      showFeedback(
        "Username must be 3–64 characters and use only letters, numbers, dots, underscores, or hyphens.",
        "error"
      );
      return;
    }

    if (password.length < 8 || password.length > 128) {
      showFeedback("Password must be between 8 and 128 characters.", "error");
      return;
    }

    if (password !== confirmPassword) {
      showFeedback("Passwords do not match. Please re-enter them.", "error");
      return;
    }

    if (submitBtn) submitBtn.disabled = true;

    try {
      const response = await fetch("/api/admin/setup", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username,
          password,
          confirm_password: confirmPassword
        })
      });

      const data = await response.json().catch(() => null);
      passwordInput.value = "";
      confirmInput.value = "";

      if (response.status === 409) {
        setView("locked");
        return;
      }

      if (!response.ok) {
        let errorDetail = `Unable to create admin account (HTTP ${response.status}).`;
        if (data && typeof data.detail === "string" && data.detail.trim()) {
          errorDetail = data.detail;
        } else if (data && Array.isArray(data.detail) && data.detail.length > 0) {
          const first = data.detail[0];
          if (first && typeof first.msg === "string") {
            errorDetail = first.msg.replace(/^Value error,\s*/i, "");
          }
        }
        throw new Error(errorDetail);
      }

      showFeedback(
        (data && data.message) || "Administrator account created. Redirecting to sign in...",
        "success"
      );
      window.setTimeout(() => {
        window.location.href = "/admin.html";
      }, 1200);
    } catch (error) {
      showFeedback(
        error instanceof TypeError
          ? "Connection error: unable to reach the SmartBiz AI backend."
          : error.message || "Unable to complete admin setup.",
        "error"
      );
      if (submitBtn) submitBtn.disabled = false;
    }
  });

  checkStatus();
}
