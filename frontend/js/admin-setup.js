import {
  firebaseSignOut,
  isEnrollmentAvailable,
  isGooglePopupInFlight,
  linkEmailPassword,
  mapFirebaseError,
  signInWithGoogle
} from "./firebase-client.js";

/* ==========================================================================
   SmartBiz AI — Google-Verified Administrator Enrollment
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

  const googleStep = document.getElementById("googleVerifyStep");
  const verifyGoogleBtn = document.getElementById("verifyGoogleBtn");
  const form = document.getElementById("adminSetupForm");
  const submitBtn = document.getElementById("adminSetupBtn");
  const feedback = document.getElementById("adminSetupFeedback");
  const verifiedEmailLabel = document.getElementById("verifiedEmailLabel");
  const emailInput = document.getElementById("setupEmail");
  const passwordInput = document.getElementById("setupPassword");
  const confirmInput = document.getElementById("setupConfirmPassword");

  if (!setupSection || !lockedSection || !form || !googleStep) return;

  let verifiedEmail = "";

  const setView = (view) => {
    if (loadingSection) loadingSection.classList.toggle("is-hidden", view !== "loading");
    setupSection.classList.toggle("is-hidden", view !== "setup");
    lockedSection.classList.toggle("is-hidden", view !== "locked");
  };

  const showFeedback = (text, kind = "error") => {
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
    const { available, ok, status } = await isEnrollmentAvailable();
    if (ok && !available) {
      window.location.replace("/admin.html");
      return;
    }
    if (!ok) {
      googleStep.classList.add("is-hidden");
      form.classList.add("is-hidden");
      setView("setup");
      showFeedback(
        status
          ? `Unable to verify enrollment status (HTTP ${status}).`
          : "Unable to verify enrollment status with the backend.",
        "error"
      );
      return;
    }
    googleStep.classList.remove("is-hidden");
    setView("setup");
  };

  if (verifyGoogleBtn) {
    verifyGoogleBtn.addEventListener("click", async () => {
      if (isGooglePopupInFlight()) return;
      showFeedback("");
      verifyGoogleBtn.disabled = true;

      try {
        const { user, idToken } = await signInWithGoogle();
        const response = await fetch("/api/admin/verify-enrollment-google", {
          method: "POST",
          credentials: "same-origin",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ id_token: idToken })
        });

        const data = await response.json().catch(() => null);
        if (response.status === 409) {
          await firebaseSignOut();
          window.location.replace("/admin.html");
          return;
        }
        if (!response.ok) {
          await firebaseSignOut();
          throw new Error((data && data.detail) || `Google verification failed (HTTP ${response.status}).`);
        }

        verifiedEmail = (user && user.email) || "";
        if (verifiedEmailLabel) verifiedEmailLabel.textContent = verifiedEmail;
        if (emailInput) emailInput.value = verifiedEmail;

        googleStep.classList.add("is-hidden");
        form.classList.remove("is-hidden");
        if (passwordInput) passwordInput.focus();
      } catch (error) {
        showFeedback(
          error instanceof TypeError
            ? "Connection error: unable to reach the SmartBiz AI backend."
            : mapFirebaseError(error, "Google ownership verification failed."),
          "error"
        );
      } finally {
        verifyGoogleBtn.disabled = false;
      }
    });
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!emailInput || !passwordInput || !confirmInput) return;

    showFeedback("");

    const email = (emailInput.value || verifiedEmail).trim();
    const password = passwordInput.value;
    const confirmPassword = confirmInput.value;

    if (!email) {
      showFeedback("Please verify your authorized Google account first.", "error");
      return;
    }

    if (password.length < 10 || password.length > 128) {
      showFeedback("Password must be between 10 and 128 characters.", "error");
      return;
    }

    if (password !== confirmPassword) {
      showFeedback("Passwords do not match. Please re-enter them.", "error");
      return;
    }

    if (submitBtn) submitBtn.disabled = true;

    try {
      const { idToken } = await linkEmailPassword(email, password);
      const response = await fetch("/api/admin/enroll", {
        method: "POST",
        credentials: "same-origin",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ id_token: idToken, remember_me: false })
      });

      const data = await response.json().catch(() => null);
      passwordInput.value = "";
      confirmInput.value = "";

      if (response.status === 409) {
        await firebaseSignOut();
        window.location.replace("/admin.html");
        return;
      }

      if (!response.ok) {
        await firebaseSignOut();
        throw new Error((data && data.detail) || `Unable to complete enrollment (HTTP ${response.status}).`);
      }

      showFeedback(
        (data && data.message) || "Administrator account enrolled. Redirecting to dashboard...",
        "success"
      );
      window.setTimeout(() => {
        window.location.href = "/admin.html";
      }, 1000);
    } catch (error) {
      passwordInput.value = "";
      confirmInput.value = "";
      showFeedback(
        error instanceof TypeError
          ? "Connection error: unable to reach the SmartBiz AI backend."
          : mapFirebaseError(error, "Unable to complete administrator enrollment."),
        "error"
      );
      if (error && error.code === "auth/requires-recent-login") {
        form.classList.add("is-hidden");
        googleStep.classList.remove("is-hidden");
      }
      if (submitBtn) submitBtn.disabled = false;
    }
  });

  checkStatus();
}
