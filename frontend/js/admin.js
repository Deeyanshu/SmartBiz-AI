import {
  firebaseSignOut,
  isEnrollmentAvailable,
  isGooglePopupInFlight,
  mapFirebaseError,
  signInWithEmail,
  signInWithGoogle
} from "./firebase-client.js";

/* ==========================================================================
   SmartBiz AI — Admin Dashboard Interactions
   ========================================================================== */

document.addEventListener("DOMContentLoaded", () => {
  initMobileNav();
  updateFooterYear();
  initPasswordToggles();
  initAdminPortal();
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

function initAdminPortal() {
  const loadingSection = document.getElementById("adminLoadingSection");
  const loginSection = document.getElementById("adminLoginSection");
  const dashboardSection = document.getElementById("adminDashboardSection");
  const navLogoutBtn = document.getElementById("navLogoutBtn");
  const logoutBtn = document.getElementById("adminLogoutBtn");
  const refreshBtn = document.getElementById("adminRefreshBtn");

  const loginForm = document.getElementById("adminLoginForm");
  const loginBtn = document.getElementById("adminLoginBtn");
  const googleLoginBtn = document.getElementById("googleLoginBtn");
  const loginFeedback = document.getElementById("adminLoginFeedback");
  const setupPrompt = document.getElementById("adminSetupPrompt");
  const createAccountRow = document.getElementById("adminCreateAccountRow");
  const emailInput = document.getElementById("adminEmail");
  const passwordInput = document.getElementById("adminPassword");
  const rememberMeInput = document.getElementById("adminRememberMe");

  const adminUserNameEl = document.getElementById("adminUserName");
  const statTotalEl = document.getElementById("statTotal");
  const statNewEl = document.getElementById("statNew");
  const statReviewedEl = document.getElementById("statReviewed");

  const searchInput = document.getElementById("adminSearchInput");
  const statusFilter = document.getElementById("adminStatusFilter");
  const actionFeedback = document.getElementById("adminActionFeedback");
  const tableEl = document.getElementById("enquiriesTable");
  const tableBody = document.getElementById("enquiriesTableBody");
  const emptyState = document.getElementById("enquiriesEmpty");

  const deleteModal = document.getElementById("deleteModal");
  const deleteModalBody = document.getElementById("deleteModalBody");
  const cancelDeleteBtn = document.getElementById("cancelDeleteBtn");
  const confirmDeleteBtn = document.getElementById("confirmDeleteBtn");

  if (!loginSection || !dashboardSection || !loginForm || !tableBody) return;

  let csrfToken = "";
  let pendingDeleteId = null;
  let searchDebounceTimer = null;
  let authRequestInFlight = false;

  const setLoginFeedback = (text, kind = "error") => {
    if (!loginFeedback) return;
    loginFeedback.className = "form-feedback";
    if (!text) {
      loginFeedback.textContent = "";
      return;
    }
    loginFeedback.classList.add(kind === "success" ? "is-success" : "is-error");
    loginFeedback.textContent = text;
  };

  const setAuthBusy = (busy) => {
    authRequestInFlight = busy;
    if (loginBtn) loginBtn.disabled = busy;
    if (googleLoginBtn) googleLoginBtn.disabled = busy;
  };

  const setRegistrationVisible = (visible) => {
    if (setupPrompt) setupPrompt.classList.toggle("is-hidden", !visible);
    if (createAccountRow) createAccountRow.classList.toggle("is-hidden", !visible);
  };

  const setView = (view) => {
    if (loadingSection) loadingSection.classList.toggle("is-hidden", view !== "loading");
    loginSection.classList.toggle("is-hidden", view !== "login");
    dashboardSection.classList.toggle("is-hidden", view !== "dashboard");
    if (navLogoutBtn) navLogoutBtn.classList.toggle("is-hidden", view !== "dashboard");
  };

  const showActionFeedback = (text, kind = "success") => {
    if (!actionFeedback) return;
    actionFeedback.className = "form-feedback admin-action-feedback";
    if (!text) {
      actionFeedback.textContent = "";
      return;
    }
    actionFeedback.classList.add(kind === "error" ? "is-error" : "is-success");
    actionFeedback.textContent = text;
  };

  const formatDate = (isoString) => {
    if (!isoString) return "—";
    const parsed = new Date(isoString);
    if (Number.isNaN(parsed.getTime())) return isoString;
    return parsed.toLocaleString(undefined, {
      year: "numeric",
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit"
    });
  };

  const closeDeleteModal = () => {
    pendingDeleteId = null;
    if (deleteModal) deleteModal.classList.add("is-hidden");
    if (confirmDeleteBtn) confirmDeleteBtn.disabled = false;
  };

  const openDeleteModal = (enquiry) => {
    pendingDeleteId = enquiry.id;
    if (deleteModalBody) {
      deleteModalBody.textContent = `Are you sure you want to permanently delete the enquiry from "${enquiry.name}" (${enquiry.service})? This action cannot be undone.`;
    }
    if (deleteModal) deleteModal.classList.remove("is-hidden");
    if (confirmDeleteBtn) confirmDeleteBtn.focus();
  };

  const renderEnquiries = (enquiries, counts) => {
    if (statTotalEl) statTotalEl.textContent = String(counts.total ?? 0);
    if (statNewEl) statNewEl.textContent = String(counts.new ?? 0);
    if (statReviewedEl) statReviewedEl.textContent = String(counts.reviewed ?? 0);

    tableBody.textContent = "";

    if (!enquiries || enquiries.length === 0) {
      if (tableEl) tableEl.classList.add("is-hidden");
      if (emptyState) emptyState.classList.remove("is-hidden");
      return;
    }

    if (tableEl) tableEl.classList.remove("is-hidden");
    if (emptyState) emptyState.classList.add("is-hidden");

    enquiries.forEach((item) => {
      const tr = document.createElement("tr");

      const tdName = document.createElement("td");
      tdName.setAttribute("data-label", "Customer");
      const strongName = document.createElement("strong");
      strongName.textContent = item.name;
      tdName.appendChild(strongName);

      const tdEmail = document.createElement("td");
      tdEmail.setAttribute("data-label", "Email");
      tdEmail.textContent = item.email;

      const tdService = document.createElement("td");
      tdService.setAttribute("data-label", "Requested Service");
      tdService.textContent = item.service;

      const tdMessage = document.createElement("td");
      tdMessage.setAttribute("data-label", "Message");
      tdMessage.className = "admin-msg-cell";
      tdMessage.textContent = item.message;

      const tdDate = document.createElement("td");
      tdDate.setAttribute("data-label", "Submitted");
      tdDate.className = "admin-date-cell";
      tdDate.textContent = formatDate(item.created_at);

      const tdStatus = document.createElement("td");
      tdStatus.setAttribute("data-label", "Status");
      const statusBadge = document.createElement("span");
      const isReviewed = item.status === "reviewed";
      statusBadge.className = `status-pill ${isReviewed ? "is-reviewed" : "is-new"}`;
      statusBadge.textContent = isReviewed ? "Reviewed" : "New";
      tdStatus.appendChild(statusBadge);

      const tdActions = document.createElement("td");
      tdActions.setAttribute("data-label", "Actions");
      tdActions.className = "admin-actions-cell";

      const toggleStatusBtn = document.createElement("button");
      toggleStatusBtn.type = "button";
      toggleStatusBtn.className = "btn btn-outline btn-sm";
      toggleStatusBtn.textContent = isReviewed ? "Mark New" : "Mark Reviewed";
      toggleStatusBtn.addEventListener("click", () => {
        updateStatus(item.id, isReviewed ? "new" : "reviewed", toggleStatusBtn);
      });

      const deleteBtn = document.createElement("button");
      deleteBtn.type = "button";
      deleteBtn.className = "btn btn-danger-outline btn-sm";
      deleteBtn.textContent = "Delete";
      deleteBtn.addEventListener("click", () => openDeleteModal(item));

      tdActions.append(toggleStatusBtn, deleteBtn);
      tr.append(tdName, tdEmail, tdService, tdMessage, tdDate, tdStatus, tdActions);
      tableBody.appendChild(tr);
    });
  };

  const handleUnauthorized = () => {
    csrfToken = "";
    tableBody.textContent = "";
    closeDeleteModal();
    setRegistrationVisible(false);
    setView("login");
  };

  const fetchEnquiries = async () => {
    const params = new URLSearchParams();
    if (statusFilter && statusFilter.value) {
      params.set("status", statusFilter.value);
    }
    if (searchInput && searchInput.value.trim()) {
      params.set("search", searchInput.value.trim());
    }

    try {
      const response = await fetch(`/api/admin/enquiries?${params.toString()}`, {
        credentials: "same-origin"
      });

      if (response.status === 401) {
        handleUnauthorized();
        return;
      }

      if (!response.ok) {
        throw new Error(`Unable to load enquiries (HTTP ${response.status}).`);
      }

      const data = await response.json();
      renderEnquiries(data.enquiries || [], data.counts || {});
    } catch (error) {
      showActionFeedback(
        error.message || "Unable to load customer enquiries right now.",
        "error"
      );
    }
  };

  const updateStatus = async (enquiryId, nextStatus, btnEl) => {
    if (btnEl) btnEl.disabled = true;
    showActionFeedback("");

    try {
      const response = await fetch(`/api/admin/enquiries/${enquiryId}`, {
        method: "PATCH",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": csrfToken
        },
        body: JSON.stringify({ status: nextStatus })
      });

      if (response.status === 401) {
        handleUnauthorized();
        return;
      }

      const data = await response.json().catch(() => null);
      if (!response.ok) {
        throw new Error((data && data.detail) || "Failed to update enquiry status.");
      }

      showActionFeedback(
        `Enquiry #${enquiryId} marked as ${nextStatus === "reviewed" ? "Reviewed" : "New"}.`,
        "success"
      );
      await fetchEnquiries();
    } catch (error) {
      showActionFeedback(error.message || "Unable to update enquiry status.", "error");
    } finally {
      if (btnEl) btnEl.disabled = false;
    }
  };

  const performDelete = async () => {
    if (pendingDeleteId === null) return;
    const targetId = pendingDeleteId;
    if (confirmDeleteBtn) confirmDeleteBtn.disabled = true;
    showActionFeedback("");

    try {
      const response = await fetch(`/api/admin/enquiries/${targetId}`, {
        method: "DELETE",
        credentials: "same-origin",
        headers: {
          "X-CSRF-Token": csrfToken
        }
      });

      if (response.status === 401) {
        handleUnauthorized();
        return;
      }

      const data = await response.json().catch(() => null);
      if (!response.ok) {
        throw new Error((data && data.detail) || "Failed to delete enquiry.");
      }

      closeDeleteModal();
      showActionFeedback(`Enquiry #${targetId} deleted.`, "success");
      await fetchEnquiries();
    } catch (error) {
      closeDeleteModal();
      showActionFeedback(error.message || "Unable to delete enquiry.", "error");
    }
  };

  const performLogout = async () => {
    try {
      await fetch("/api/admin/logout", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "X-CSRF-Token": csrfToken
        }
      });
    } finally {
      await firebaseSignOut();
      handleUnauthorized();
      setLoginFeedback("");
    }
  };

  const checkSetupStatus = async () => {
    setRegistrationVisible(false);
    const { available } = await isEnrollmentAvailable();
    setRegistrationVisible(available);
  };

  const checkSession = async () => {
    setView("loading");
    setRegistrationVisible(false);
    try {
      const response = await fetch("/api/admin/me", { credentials: "same-origin" });
      if (!response.ok) {
        setView("login");
        await checkSetupStatus();
        return;
      }
      const data = await response.json();
      csrfToken = data.csrf_token || "";
      if (adminUserNameEl) {
        adminUserNameEl.textContent = data.email || data.username || "Administrator";
      }
      setRegistrationVisible(false);
      setView("dashboard");
      await fetchEnquiries();
    } catch {
      setRegistrationVisible(false);
      setView("login");
    }
  };

  const exchangeFirebaseTokenForSession = async (idToken, rememberMe) => {
    const response = await fetch("/api/admin/login", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        id_token: idToken,
        remember_me: Boolean(rememberMe)
      })
    });

    const data = await response.json().catch(() => null);
    if (!response.ok) {
      await firebaseSignOut();
      await checkSetupStatus();
      throw new Error((data && data.detail) || `Sign in failed (HTTP ${response.status}).`);
    }

    csrfToken = (data && data.csrf_token) || "";
    if (adminUserNameEl && data) {
      adminUserNameEl.textContent = data.email || data.username || "Administrator";
    }
    setRegistrationVisible(false);
    setView("dashboard");
    showActionFeedback("");
    await fetchEnquiries();
  };

  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!emailInput || !passwordInput || authRequestInFlight) return;

    setLoginFeedback("");

    const email = emailInput.value.trim();
    const password = passwordInput.value;
    const rememberMe = Boolean(rememberMeInput && rememberMeInput.checked);

    if (!email || !password) {
      setLoginFeedback("Please enter both email address and password.");
      return;
    }

    setAuthBusy(true);

    try {
      const { idToken } = await signInWithEmail(email, password);
      passwordInput.value = "";
      await exchangeFirebaseTokenForSession(idToken, rememberMe);
    } catch (error) {
      passwordInput.value = "";
      setLoginFeedback(
        error instanceof TypeError
          ? "Connection error: unable to reach the SmartBiz AI backend."
          : mapFirebaseError(error, "Unable to sign in.")
      );
    } finally {
      setAuthBusy(false);
    }
  });

  if (googleLoginBtn) {
    googleLoginBtn.addEventListener("click", async () => {
      if (authRequestInFlight || isGooglePopupInFlight()) return;
      setLoginFeedback("");
      const rememberMe = Boolean(rememberMeInput && rememberMeInput.checked);
      setAuthBusy(true);

      try {
        const { idToken } = await signInWithGoogle();
        await exchangeFirebaseTokenForSession(idToken, rememberMe);
      } catch (error) {
        setLoginFeedback(
          error instanceof TypeError
            ? "Connection error: unable to reach the SmartBiz AI backend."
            : mapFirebaseError(error, "Unable to sign in with Google.")
        );
      } finally {
        setAuthBusy(false);
      }
    });
  }

  if (logoutBtn) logoutBtn.addEventListener("click", performLogout);
  if (navLogoutBtn) navLogoutBtn.addEventListener("click", performLogout);
  if (refreshBtn) refreshBtn.addEventListener("click", () => {
    showActionFeedback("");
    fetchEnquiries();
  });

  if (statusFilter) {
    statusFilter.addEventListener("change", fetchEnquiries);
  }

  if (searchInput) {
    searchInput.addEventListener("input", () => {
      window.clearTimeout(searchDebounceTimer);
      searchDebounceTimer = window.setTimeout(fetchEnquiries, 250);
    });
  }

  if (cancelDeleteBtn) cancelDeleteBtn.addEventListener("click", closeDeleteModal);
  if (confirmDeleteBtn) confirmDeleteBtn.addEventListener("click", performDelete);
  if (deleteModal) {
    deleteModal.addEventListener("click", (event) => {
      if (event.target === deleteModal) {
        closeDeleteModal();
      }
    });
  }

  checkSession();
}
