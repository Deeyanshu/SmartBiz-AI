import {
  isEnrollmentAvailable,
  mapFirebaseError,
  sendResetEmail
} from "./firebase-client.js";

/* ==========================================================================
   SmartBiz AI — Firebase Password Recovery
   ========================================================================== */

const GENERIC_CONFIRMATION =
  "If an account matches this email address, a password reset link has been sent. Please check your inbox and spam folder.";

document.addEventListener("DOMContentLoaded", () => {
  initMobileNav();
  updateFooterYear();
  initForgotPassword();
});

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

function initForgotPassword() {
  const form = document.getElementById("requestResetForm");
  const emailInput = document.getElementById("recoveryEmail");
  const submitBtn = document.getElementById("requestResetBtn");
  const feedback = document.getElementById("requestResetFeedback");
  const createAccountLink = document.getElementById("forgotCreateAccountLink");

  if (!form || !emailInput || !feedback) return;

  if (createAccountLink) {
    createAccountLink.classList.add("is-hidden");
    isEnrollmentAvailable().then(({ available }) => {
      createAccountLink.classList.toggle("is-hidden", !available);
    });
  }

  const setFeedback = (text, kind = "error") => {
    feedback.className = "form-feedback";
    if (!text) {
      feedback.textContent = "";
      return;
    }
    feedback.classList.add(kind === "success" ? "is-success" : "is-error");
    feedback.textContent = text;
  };

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    setFeedback("");

    const email = emailInput.value.trim();
    if (!email || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) {
      setFeedback("Please enter a valid administrator email address.");
      return;
    }

    if (submitBtn) submitBtn.disabled = true;

    try {
      await sendResetEmail(email);
      setFeedback(GENERIC_CONFIRMATION, "success");
    } catch (error) {
      const code = error && error.code ? String(error.code) : "";
      if (code === "auth/user-not-found") {
        // Never leak whether an account exists in Firebase Auth.
        setFeedback(GENERIC_CONFIRMATION, "success");
      } else if (code === "auth/too-many-requests") {
        setFeedback("Too many reset requests. Please wait a few minutes and try again.");
      } else if (code === "auth/invalid-email") {
        setFeedback("Please enter a valid administrator email address.");
      } else {
        setFeedback(
          error instanceof TypeError
            ? "Connection error: unable to reach the authentication service."
            : mapFirebaseError(error, "Unable to process password reset request right now.")
        );
      }
    } finally {
      if (submitBtn) submitBtn.disabled = false;
    }
  });
}
