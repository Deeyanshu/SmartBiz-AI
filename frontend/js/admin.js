import {
  firebaseSignOut,
  isEnrollmentAvailable,
  isGooglePopupInFlight,
  mapFirebaseError,
  signInWithEmail,
  signInWithGoogle
} from "./firebase-client.js";
import {
  renderHorizontalBreakdown,
  renderPriorityChart,
  renderStatusDonutChart,
  renderTrendChart
} from "./admin-charts.js";

/* ==========================================================================
   SmartBiz AI — Admin Authentication & Full CRM Portal
   Security guarantees:
   - Never renders untrusted customer strings as HTML markup (textContent only).
   - Never writes customer PII into browser web storage.
   - Clears all in-memory & rendered CRM state immediately on 401 or logout.
   ========================================================================== */

const STATUS_LABELS = {
  new: "New",
  reviewed: "Reviewed",
  contacted: "Contacted",
  in_progress: "In Progress",
  converted: "Converted",
  archived: "Archived"
};

const PRIORITY_LABELS = {
  low: "Low",
  normal: "Normal",
  high: "High",
  urgent: "Urgent"
};

const SOURCE_LABELS = {
  contact_form: "Contact Form",
  callback_request: "Callback Request",
  chatbot: "AI Chatbot",
  manual: "Manual Entry",
  website: "Website"
};

const CHANNEL_LABELS = {
  email: "Email",
  phone: "Phone Call",
  whatsapp: "WhatsApp"
};

const ROLE_LABELS = {
  owner: "Owner",
  manager: "Manager",
  viewer: "Viewer"
};

const DEFAULT_SERVICES = [
  "Custom Web Development",
  "AI Customer Support",
  "Business Automation",
  "UI/UX and SaaS Design",
  "Technical SEO and Digital Growth",
  "Website Maintenance",
  "Other"
];

const VIEW_TITLES = {
  overview: "Dashboard Overview",
  customers: "Customers",
  enquiries: "Enquiries",
  callbacks: "Callback Requests",
  followups: "Follow-Ups",
  users: "User Management",
  profile: "My Profile"
};

document.addEventListener("DOMContentLoaded", () => {
  initPasswordToggles();
  initMobileNav();
  updateFooterYear();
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
    if (window.innerWidth > 768) closeMenu();
  });
}

function updateFooterYear() {
  const yearEl = document.getElementById("currentYear");
  if (yearEl) yearEl.textContent = String(new Date().getFullYear());
}

function el(tag, className = "", text = null) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== null && text !== undefined) {
    node.textContent = String(text);
  }
  return node;
}

function getInitials(name, email) {
  const src = String(name || email || "SB").trim();
  const parts = src.split(/\s+/).filter(Boolean);
  if (parts.length >= 2) {
    return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
  }
  return src.slice(0, 2).toUpperCase();
}

function resolveStaffDisplayName(userData) {
  if (!userData) return "Staff";
  const rawDisplay = String(userData.display_name || "").trim();
  const genericNames = new Set(["owner", "manager", "viewer", "admin", "administrator", "staff"]);
  if (rawDisplay && !genericNames.has(rawDisplay.toLowerCase())) {
    return rawDisplay;
  }

  const email = String(userData.email || "").trim();
  if (email.includes("@")) {
    const localPart = email.split("@")[0];
    const words = localPart
      .split(/[._-]+/)
      .filter(Boolean)
      .map((w) => w.charAt(0).toUpperCase() + w.slice(1));
    if (words.length > 0) return words.join(" ");
  }

  const rawUser = String(userData.username || "").trim();
  if (rawUser && !genericNames.has(rawUser.toLowerCase())) {
    return rawUser;
  }
  return rawDisplay || email || "Administrator";
}

function createKpiIconSvg(iconName) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("width", "18");
  svg.setAttribute("height", "18");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "2");
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  svg.setAttribute("aria-hidden", "true");

  const addShape = (tag, attrs) => {
    const s = document.createElementNS(ns, tag);
    Object.entries(attrs).forEach(([k, v]) => s.setAttribute(k, String(v)));
    svg.appendChild(s);
  };

  if (iconName === "enquiries") {
    addShape("path", { d: "M4 4h16c1.1 0 2 .9 2 2v12c0 1.1-.9 2-2 2H4c-1.1 0-2-.9-2-2V6c0-1.1.9-2 2-2z" });
    addShape("polyline", { points: "22,6 12,13 2,6" });
  } else if (iconName === "customers") {
    addShape("path", { d: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2" });
    addShape("circle", { cx: "9", cy: "7", r: "4" });
    addShape("path", { d: "M22 21v-2a4 4 0 0 0-3-3.87" });
    addShape("path", { d: "M16 3.13a4 4 0 0 1 0 7.75" });
  } else if (iconName === "new") {
    addShape("path", { d: "M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9" });
    addShape("path", { d: "M13.73 21a2 2 0 0 1-3.46 0" });
  } else if (iconName === "pending") {
    addShape("rect", { x: "3", y: "4", width: "18", height: "18", rx: "2" });
    addShape("line", { x1: "16", y1: "2", x2: "16", y2: "6" });
    addShape("line", { x1: "8", y1: "2", x2: "8", y2: "6" });
    addShape("line", { x1: "3", y1: "10", x2: "21", y2: "10" });
  } else if (iconName === "overdue") {
    addShape("circle", { cx: "12", cy: "12", r: "10" });
    addShape("line", { x1: "12", y1: "8", x2: "12", y2: "12" });
    addShape("line", { x1: "12", y1: "16", x2: "12.01", y2: "16" });
  } else if (iconName === "converted") {
    addShape("path", { d: "M22 11.08V12a10 10 0 1 1-5.93-9.14" });
    addShape("polyline", { points: "22 4 12 14.01 9 11.01" });
  } else if (iconName === "rate") {
    addShape("polyline", { points: "23 6 13.5 15.5 8.5 10.5 1 18" });
    addShape("polyline", { points: "17 6 23 6 23 12" });
  } else {
    addShape("path", { d: "M22 16.92v3a2 2 0 0 1-2.18 2 19.79 19.79 0 0 1-8.63-3.07 19.5 19.5 0 0 1-6-6 19.79 19.79 0 0 1-3.07-8.67A2 2 0 0 1 4.11 2h3a2 2 0 0 1 2 1.72c.127.96.362 1.903.7 2.81a2 2 0 0 1-.45 2.11L8.09 9.91a16 16 0 0 0 6 6l1.27-1.27a2 2 0 0 1 2.11-.45c.907.338 1.85.573 2.81.7A2 2 0 0 1 22 16.92z" });
  }
  return svg;
}

function formatDateTime(isoString) {
  if (!isoString) return "-";
  const parsed = new Date(isoString);
  if (Number.isNaN(parsed.getTime())) return String(isoString);
  return parsed.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit"
  });
}

function formatFollowUpDate(rawValue) {
  const raw = String(rawValue || "").trim();
  if (!raw) return "Not scheduled";
  if (/^\d{4}-\d{2}-\d{2}$/.test(raw)) {
    const parsed = new Date(`${raw}T00:00:00Z`);
    if (!Number.isNaN(parsed.getTime())) {
      return parsed.toLocaleDateString(undefined, {
        year: "numeric",
        month: "short",
        day: "numeric",
        timeZone: "UTC"
      });
    }
  }
  return formatDateTime(raw);
}

function toInputDateValue(rawValue) {
  const raw = String(rawValue || "").trim();
  if (!raw) return "";
  if (/^\d{4}-\d{2}-\d{2}/.test(raw)) return raw.slice(0, 10);
  const parsed = new Date(raw);
  if (Number.isNaN(parsed.getTime())) return "";
  return parsed.toISOString().slice(0, 10);
}

function getTodayUtcIsoDate() {
  return new Date().toISOString().slice(0, 10);
}

function classifyFollowUp(enquiry) {
  const raw = String(enquiry.follow_up_at || "").trim();
  if (!raw) return "none";
  if (enquiry.status === "converted" || enquiry.status === "archived") {
    return "completed";
  }

  const todayUtc = getTodayUtcIsoDate();
  if (/^\d{4}-\d{2}-\d{2}$/.test(raw)) {
    if (raw < todayUtc) return "overdue";
    if (raw === todayUtc) return "today";
    return "upcoming";
  }

  const ms = Date.parse(raw);
  if (Number.isNaN(ms)) return "upcoming";
  if (ms < Date.now()) return "overdue";
  const datePart = new Date(ms).toISOString().slice(0, 10);
  return datePart === todayUtc ? "today" : "upcoming";
}

function parseCallbackWindow(message) {
  const text = String(message || "");
  const match = text.match(/Preferred callback window:\s*([^\n.]+)/i);
  return match ? match[1].trim() : "Flexible / Not specified";
}

function cleanPhoneDigits(phone) {
  return String(phone || "").replace(/\D/g, "");
}

function sanitizeTelHref(phone) {
  const trimmed = String(phone || "").trim();
  if (!trimmed) return "";
  const hasPlus = trimmed.startsWith("+");
  const digits = cleanPhoneDigits(trimmed);
  if (digits.length < 7) return "";
  return `tel:${hasPlus ? "+" : ""}${digits}`;
}

function buildMailtoHref(enquiry) {
  const cleanEmail = String(enquiry.email || "").trim();
  if (!cleanEmail) return "";
  const serviceName = enquiry.service || "Digital Services";
  const customerName = enquiry.name || "there";
  const subject = `Re: Your ${serviceName} Enquiry — SmartBiz AI`;
  const body =
    `Hi ${customerName},\n\n` +
    `Thank you for contacting SmartBiz AI regarding ${serviceName}. ` +
    `We have reviewed your details and would be glad to discuss the next steps with you.\n\n` +
    `Best regards,\nSmartBiz AI`;
  return `mailto:${cleanEmail}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
}

function buildWhatsAppHref(enquiry) {
  const digits = cleanPhoneDigits(enquiry.phone);
  if (digits.length < 7) return "";
  const serviceName = enquiry.service || "our digital services";
  const customerName = enquiry.name || "there";
  const msg = `Hi ${customerName}, thank you for contacting SmartBiz AI regarding ${serviceName}. We are following up on your request.`;
  return `https://wa.me/${digits}?text=${encodeURIComponent(msg)}`;
}

function formatSourceLabel(source) {
  return SOURCE_LABELS[source] || String(source || "Website").replace(/_/g, " ");
}

function formatStatusLabel(status) {
  return STATUS_LABELS[status] || String(status || "New");
}

function formatPriorityLabel(priority) {
  return PRIORITY_LABELS[priority] || String(priority || "Normal");
}

function formatChannelLabel(channel) {
  return CHANNEL_LABELS[channel] || String(channel || "Email");
}

function createStatusBadge(status) {
  const s = String(status || "new");
  return el("span", `status-pill is-${s}`, formatStatusLabel(s));
}

function createPriorityBadge(priority) {
  const p = String(priority || "normal");
  return el("span", `priority-pill is-${p}`, formatPriorityLabel(p));
}

function groupCustomers(enquiries) {
  const map = new Map();

  enquiries.forEach((item) => {
    const emailKey = String(item.email || "").trim().toLowerCase();
    const phoneDigits = cleanPhoneDigits(item.phone);
    let key = `id:${item.id}`;
    if (emailKey) {
      key = `email:${emailKey}`;
    } else if (phoneDigits.length >= 7) {
      key = `phone:${phoneDigits}`;
    }

    const existing = map.get(key);
    if (!existing) {
      map.set(key, {
        key,
        name: item.name || "Unnamed Customer",
        email: item.email || "",
        phone: item.phone || "",
        company: item.company || "",
        preferred_contact: item.preferred_contact || "email",
        totalEnquiries: 1,
        lastEnquiryAt: item.created_at || "",
        lastContactedAt: item.last_contacted_at || "",
        latestEnquiryId: item.id,
        services: item.service ? [item.service] : []
      });
      return;
    }

    existing.totalEnquiries += 1;
    if (!existing.phone && item.phone) existing.phone = item.phone;
    if (!existing.company && item.company) existing.company = item.company;
    if (item.created_at && item.created_at > existing.lastEnquiryAt) {
      existing.lastEnquiryAt = item.created_at;
      existing.latestEnquiryId = item.id;
      if (item.name) existing.name = item.name;
      if (item.preferred_contact) existing.preferred_contact = item.preferred_contact;
    }
    if (
      item.last_contacted_at &&
      (!existing.lastContactedAt || item.last_contacted_at > existing.lastContactedAt)
    ) {
      existing.lastContactedAt = item.last_contacted_at;
    }
    if (item.service && !existing.services.includes(item.service)) {
      existing.services.push(item.service);
    }
  });

  return Array.from(map.values());
}

function initAdminPortal() {
  // Auth views
  const authHeader = document.getElementById("adminAuthHeader");
  const authMain = document.getElementById("adminAuthMain");
  const authFooter = document.getElementById("adminAuthFooter");
  const loadingSection = document.getElementById("adminLoadingSection");
  const loginSection = document.getElementById("adminLoginSection");
  const dashboardSection = document.getElementById("adminDashboardSection");

  const setupPrompt = document.getElementById("adminSetupPrompt");
  const createAccountRow = document.getElementById("adminCreateAccountRow");
  const loginForm = document.getElementById("adminLoginForm");
  const emailInput = document.getElementById("adminEmail");
  const passwordInput = document.getElementById("adminPassword");
  const rememberCheckbox = document.getElementById("adminRememberMe");
  const loginBtn = document.getElementById("adminLoginBtn");
  const googleLoginBtn = document.getElementById("googleLoginBtn");
  const loginFeedback = document.getElementById("adminLoginFeedback");

  // CRM Navigation & Chrome
  const crmSidebar = document.getElementById("crmSidebar");
  const crmSidebarBackdrop = document.getElementById("crmSidebarBackdrop");
  const crmMobileMenuBtn = document.getElementById("crmMobileMenuBtn");
  const crmSidebarCollapseBtn = document.getElementById("crmSidebarCollapseBtn");
  const crmSidebarCloseBtn = document.getElementById("crmSidebarCloseBtn");
  const crmBreadcrumbView = document.getElementById("crmBreadcrumbView");
  const crmViewTitle = document.getElementById("crmViewTitle");
  const crmRefreshBtn = document.getElementById("crmRefreshBtn");
  const crmProfilePillBtn = document.getElementById("crmProfilePillBtn");
  const crmUserAvatar = document.getElementById("crmUserAvatar");
  const crmUserName = document.getElementById("crmUserName");
  const crmUserRoleBadge = document.getElementById("crmUserRoleBadge");
  const crmGlobalBanner = document.getElementById("crmGlobalBanner");
  const crmLogoutBtn = document.getElementById("crmLogoutBtn");

  const navUsersBtn = document.getElementById("navUsersBtn");
  const navCustomersBadge = document.getElementById("navCustomersBadge");
  const navEnquiriesBadge = document.getElementById("navEnquiriesBadge");
  const navCallbacksBadge = document.getElementById("navCallbacksBadge");
  const navFollowupsBadge = document.getElementById("navFollowupsBadge");

  // Overview DOM
  const overviewPeriodSelect = document.getElementById("overviewPeriodSelect");
  const overviewLastUpdated = document.getElementById("overviewLastUpdated");
  const overviewSkeleton = document.getElementById("overviewSkeleton");
  const overviewErrorState = document.getElementById("overviewErrorState");
  const overviewErrorText = document.getElementById("overviewErrorText");
  const overviewRetryBtn = document.getElementById("overviewRetryBtn");
  const overviewLiveContent = document.getElementById("overviewLiveContent");
  const overviewKpiGrid = document.getElementById("overviewKpiGrid");
  const chartTrendCanvas = document.getElementById("chartTrendCanvas");
  const chartServicesCanvas = document.getElementById("chartServicesCanvas");
  const chartStatusCanvas = document.getElementById("chartStatusCanvas");
  const chartSourceCanvas = document.getElementById("chartSourceCanvas");
  const chartPriorityCanvas = document.getElementById("chartPriorityCanvas");
  const overviewRecentList = document.getElementById("overviewRecentList");
  const overviewUpcomingList = document.getElementById("overviewUpcomingList");
  const overviewUrgentList = document.getElementById("overviewUrgentList");
  const viewAllUrgentBtn = document.getElementById("viewAllUrgentBtn");

  // Customers DOM
  const customersSummaryChip = document.getElementById("customersSummaryChip");
  const customerSearchInput = document.getElementById("customerSearchInput");
  const customerChannelFilter = document.getElementById("customerChannelFilter");
  const customerSortSelect = document.getElementById("customerSortSelect");
  const customerResetBtn = document.getElementById("customerResetBtn");
  const customersTableBody = document.getElementById("customersTableBody");
  const customersEmptyState = document.getElementById("customersEmptyState");
  const customersPagination = document.getElementById("customersPagination");

  // Enquiries DOM
  const enquiryStatusPills = document.getElementById("enquiryStatusPills");
  const enquirySearchInput = document.getElementById("enquirySearchInput");
  const enquiryServiceFilter = document.getElementById("enquiryServiceFilter");
  const enquiryStatusFilter = document.getElementById("enquiryStatusFilter");
  const enquiryPriorityFilter = document.getElementById("enquiryPriorityFilter");
  const enquirySourceFilter = document.getElementById("enquirySourceFilter");
  const enquiryDateFrom = document.getElementById("enquiryDateFrom");
  const enquiryDateTo = document.getElementById("enquiryDateTo");
  const enquiriesResultCount = document.getElementById("enquiriesResultCount");
  const enquiryResetBtn = document.getElementById("enquiryResetBtn");
  const enquiryRefreshBtn = document.getElementById("enquiryRefreshBtn");
  const exportCsvBtn = document.getElementById("exportCsvBtn");
  const enquiriesTableBody = document.getElementById("enquiriesTableBody");
  const enquiriesEmptyState = document.getElementById("enquiriesEmptyState");
  const enquiriesPagination = document.getElementById("enquiriesPagination");

  // Callbacks DOM
  const callbacksSummaryChip = document.getElementById("callbacksSummaryChip");
  const callbackSearchInput = document.getElementById("callbackSearchInput");
  const callbackStatusFilter = document.getElementById("callbackStatusFilter");
  const callbackResetBtn = document.getElementById("callbackResetBtn");
  const callbacksTableBody = document.getElementById("callbacksTableBody");
  const callbacksEmptyState = document.getElementById("callbacksEmptyState");
  const callbacksPagination = document.getElementById("callbacksPagination");

  // Follow-ups DOM
  const followupCountOverdue = document.getElementById("followupCountOverdue");
  const followupCountToday = document.getElementById("followupCountToday");
  const followupCountUpcoming = document.getElementById("followupCountUpcoming");
  const followupCountCompleted = document.getElementById("followupCountCompleted");
  const followupSearchInput = document.getElementById("followupSearchInput");
  const followupsTableBody = document.getElementById("followupsTableBody");
  const followupsEmptyState = document.getElementById("followupsEmptyState");

  // Users DOM (Owner)
  const openAddUserModalBtn = document.getElementById("openAddUserModalBtn");
  const usersFeedbackBanner = document.getElementById("usersFeedbackBanner");
  const usersTableBody = document.getElementById("usersTableBody");
  const usersEmptyState = document.getElementById("usersEmptyState");

  // Profile DOM
  const profileAvatar = document.getElementById("profileAvatar");
  const profileDisplayName = document.getElementById("profileDisplayName");
  const profileEmail = document.getElementById("profileEmail");
  const profileRoleBadge = document.getElementById("profileRoleBadge");
  const profileUsername = document.getElementById("profileUsername");
  const profileEmailDetail = document.getElementById("profileEmailDetail");
  const profileLastLogin = document.getElementById("profileLastLogin");
  const profilePermissionsGrid = document.getElementById("profilePermissionsGrid");
  const profileSignOutBtn = document.getElementById("profileSignOutBtn");

  // Drawer DOM
  const customerDrawerBackdrop = document.getElementById("customerDrawerBackdrop");
  const customerDrawer = document.getElementById("customerDrawer");
  const drawerAvatar = document.getElementById("drawerAvatar");
  const drawerTitle = document.getElementById("drawerTitle");
  const drawerDirtyBadge = document.getElementById("drawerDirtyBadge");
  const drawerSubtitle = document.getElementById("drawerSubtitle");
  const drawerStatusBadge = document.getElementById("drawerStatusBadge");
  const drawerPriorityBadge = document.getElementById("drawerPriorityBadge");
  const drawerSourceBadge = document.getElementById("drawerSourceBadge");
  const drawerCloseBtn = document.getElementById("drawerCloseBtn");
  const drawerFeedbackBanner = document.getElementById("drawerFeedbackBanner");
  const drawerCommsSection = document.getElementById("drawerCommsSection");
  const drawerReadOnlyNotice = document.getElementById("drawerReadOnlyNotice");
  const drawerPreferredHint = document.getElementById("drawerPreferredHint");
  const drawerEmailLink = document.getElementById("drawerEmailLink");
  const drawerCallLink = document.getElementById("drawerCallLink");
  const drawerWaLink = document.getElementById("drawerWaLink");
  const drawerCopyEmailBtn = document.getElementById("drawerCopyEmailBtn");
  const drawerCopyPhoneBtn = document.getElementById("drawerCopyPhoneBtn");
  const drawerMarkContactedBtn = document.getElementById("drawerMarkContactedBtn");
  const drawerJumpFollowupBtn = document.getElementById("drawerJumpFollowupBtn");
  const drawerCreatedAtLabel = document.getElementById("drawerCreatedAtLabel");
  const drawerMessageText = document.getElementById("drawerMessageText");
  const drawerLastContactedLabel = document.getElementById("drawerLastContactedLabel");
  const drawerUpdatedAtLabel = document.getElementById("drawerUpdatedAtLabel");
  const drawerEditForm = document.getElementById("drawerEditForm");
  const drawerNameInput = document.getElementById("drawerNameInput");
  const drawerCompanyInput = document.getElementById("drawerCompanyInput");
  const drawerEmailInput = document.getElementById("drawerEmailInput");
  const drawerPhoneInput = document.getElementById("drawerPhoneInput");
  const drawerServiceSelect = document.getElementById("drawerServiceSelect");
  const drawerChannelSelect = document.getElementById("drawerChannelSelect");
  const drawerStatusSelect = document.getElementById("drawerStatusSelect");
  const drawerPrioritySelect = document.getElementById("drawerPrioritySelect");
  const drawerFollowupInput = document.getElementById("drawerFollowupInput");
  const drawerClearFollowupBtn = document.getElementById("drawerClearFollowupBtn");
  const drawerNotesInput = document.getElementById("drawerNotesInput");
  const drawerQuickNoteForm = document.getElementById("drawerQuickNoteForm");
  const drawerNoteType = document.getElementById("drawerNoteType");
  const drawerNoteChannel = document.getElementById("drawerNoteChannel");
  const drawerQuickNoteInput = document.getElementById("drawerQuickNoteInput");
  const drawerAddNoteBtn = document.getElementById("drawerAddNoteBtn");
  const drawerRelatedList = document.getElementById("drawerRelatedList");
  const drawerActivityList = document.getElementById("drawerActivityList");
  const drawerDeleteBtn = document.getElementById("drawerDeleteBtn");
  const drawerCancelBtn = document.getElementById("drawerCancelBtn");
  const drawerSaveBtn = document.getElementById("drawerSaveBtn");

  // Modals DOM
  const unsavedChangesModal = document.getElementById("unsavedChangesModal");
  const keepEditingBtn = document.getElementById("keepEditingBtn");
  const discardChangesBtn = document.getElementById("discardChangesBtn");
  const deleteModal = document.getElementById("deleteModal");
  const deleteModalBody = document.getElementById("deleteModalBody");
  const cancelDeleteBtn = document.getElementById("cancelDeleteBtn");
  const confirmDeleteBtn = document.getElementById("confirmDeleteBtn");
  const addUserModal = document.getElementById("addUserModal");
  const addUserForm = document.getElementById("addUserForm");
  const addUserEmail = document.getElementById("addUserEmail");
  const addUserName = document.getElementById("addUserName");
  const addUserRole = document.getElementById("addUserRole");
  const addUserFeedback = document.getElementById("addUserFeedback");
  const cancelAddUserBtn = document.getElementById("cancelAddUserBtn");
  const submitAddUserBtn = document.getElementById("submitAddUserBtn");
  const deleteUserModal = document.getElementById("deleteUserModal");
  const deleteUserModalBody = document.getElementById("deleteUserModalBody");
  const cancelDeleteUserBtn = document.getElementById("cancelDeleteUserBtn");
  const confirmDeleteUserBtn = document.getElementById("confirmDeleteUserBtn");
  const followupModal = document.getElementById("followupModal");
  const followupModalSubtitle = document.getElementById("followupModalSubtitle");
  const followupModalForm = document.getElementById("followupModalForm");
  const followupModalDate = document.getElementById("followupModalDate");
  const followupModalFeedback = document.getElementById("followupModalFeedback");
  const clearFollowupModalBtn = document.getElementById("clearFollowupModalBtn");
  const cancelFollowupModalBtn = document.getElementById("cancelFollowupModalBtn");
  const saveFollowupModalBtn = document.getElementById("saveFollowupModalBtn");

  if (!loadingSection || !loginSection || !dashboardSection || !loginForm) return;

  const state = {
    user: null,
    csrfToken: "",
    activeView: "overview",
    periodDays: 30,
    trendMode: "daily",
    analytics: null,
    allEnquiries: [],
    filteredEnquiries: [],
    statusCounts: {},
    users: [],
    activeFollowupTab: "overdue",
    enquiryFilters: {
      search: "",
      service: "all",
      status: "all",
      priority: "all",
      source: "all",
      dateFrom: "",
      dateTo: ""
    },
    customerPage: 1,
    enquiryPage: 1,
    callbackPage: 1,
    activeDetail: null,
    drawerSnapshot: "",
    pendingDrawerAction: null,
    pendingDeleteId: null,
    pendingDeleteUser: null,
    pendingFollowupId: null
  };

  let enquirySearchTimer = null;

  function canEdit() {
    return Boolean(state.user && state.user.permissions && state.user.permissions.can_edit_enquiries);
  }

  function canDelete() {
    return Boolean(state.user && state.user.permissions && state.user.permissions.can_delete_enquiries);
  }

  function canManageUsers() {
    return Boolean(state.user && state.user.permissions && state.user.permissions.can_manage_users);
  }

  function setBanner(elNode, text, kind = "error") {
    if (!elNode) return;
    elNode.className = elNode.id === "crmGlobalBanner" ? "form-feedback crm-global-banner" : "form-feedback";
    if (!text) {
      elNode.textContent = "";
      return;
    }
    elNode.classList.add(kind === "success" ? "is-success" : "is-error");
    elNode.textContent = text;
  }

  function setView(view) {
    const isDash = view === "dashboard";
    if (authHeader) authHeader.classList.toggle("is-hidden", isDash);
    if (authMain) authMain.classList.toggle("is-hidden", isDash);
    if (authFooter) authFooter.classList.toggle("is-hidden", isDash);

    loadingSection.classList.toggle("is-hidden", view !== "loading");
    loginSection.classList.toggle("is-hidden", view !== "login");
    dashboardSection.classList.toggle("is-hidden", !isDash);
  }

  function closeMobileSidebar() {
    dashboardSection.classList.remove("is-mobile-sidebar-open");
    if (crmSidebarBackdrop) crmSidebarBackdrop.classList.add("is-hidden");
    if (crmMobileMenuBtn) crmMobileMenuBtn.setAttribute("aria-expanded", "false");
  }

  function openMobileSidebar() {
    dashboardSection.classList.add("is-mobile-sidebar-open");
    if (crmSidebarBackdrop) crmSidebarBackdrop.classList.remove("is-hidden");
    if (crmMobileMenuBtn) crmMobileMenuBtn.setAttribute("aria-expanded", "true");
  }

  function clearPrivateDashboardState() {
    state.user = null;
    state.csrfToken = "";
    state.analytics = null;
    state.allEnquiries = [];
    state.filteredEnquiries = [];
    state.statusCounts = {};
    state.users = [];
    state.activeDetail = null;
    state.drawerSnapshot = "";
    state.pendingDrawerAction = null;
    state.pendingDeleteId = null;
    state.pendingDeleteUser = null;
    state.pendingFollowupId = null;

    [
      overviewKpiGrid,
      chartTrendCanvas,
      chartServicesCanvas,
      chartStatusCanvas,
      chartSourceCanvas,
      chartPriorityCanvas,
      overviewRecentList,
      overviewUpcomingList,
      overviewUrgentList,
      customersTableBody,
      enquiriesTableBody,
      callbacksTableBody,
      followupsTableBody,
      usersTableBody,
      profilePermissionsGrid,
      drawerRelatedList,
      drawerActivityList
    ].forEach((node) => {
      if (node) node.replaceChildren();
    });

    if (drawerMessageText) drawerMessageText.textContent = "";
    if (drawerEditForm) drawerEditForm.reset();
    if (drawerQuickNoteForm) drawerQuickNoteForm.reset();

    forceCloseDrawer();
    [unsavedChangesModal, deleteModal, addUserModal, deleteUserModal, followupModal].forEach((m) => {
      if (m) m.classList.add("is-hidden");
    });
    closeMobileSidebar();
    setBanner(crmGlobalBanner, "");
  }

  async function handleSessionExpired() {
    await firebaseSignOut();
    clearPrivateDashboardState();
    setView("login");
    setBanner(
      loginFeedback,
      "Your session expired or was revoked. Please sign in again.",
      "error"
    );
    await checkSetupStatus();
  }

  async function apiFetch(url, options = {}) {
    const response = await fetch(url, {
      credentials: "same-origin",
      cache: "no-store",
      ...options
    });
    if (response.status === 401) {
      await handleSessionExpired();
      const err = new Error("Session expired");
      err.isAuthExpired = true;
      throw err;
    }
    return response;
  }

  async function apiJson(url, options = {}) {
    const response = await apiFetch(url, options);
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      const detail = (data && data.detail) || `Request failed (HTTP ${response.status}).`;
      const err = new Error(detail);
      err.status = response.status;
      throw err;
    }
    return data;
  }

  function applySessionProfile(userData) {
    state.user = userData;
    state.csrfToken = userData.csrf_token || "";

    const roleKey = String(userData.role || "viewer").toLowerCase();
    const roleLabel = ROLE_LABELS[roleKey] || "Viewer";
    const displayLabel = resolveStaffDisplayName(userData);
    const initials = getInitials(displayLabel, userData.email);

    if (crmUserAvatar) crmUserAvatar.textContent = initials;
    if (crmUserName) {
      crmUserName.textContent = displayLabel;
      crmUserName.title = `${displayLabel} (${roleLabel})`;
    }
    if (crmUserRoleBadge) {
      crmUserRoleBadge.className = `role-badge is-${roleKey}`;
      crmUserRoleBadge.textContent = roleLabel;
    }

    if (navUsersBtn) {
      navUsersBtn.classList.toggle("is-hidden", !canManageUsers());
    }

    renderProfileView();
  }

  function switchCrmView(viewName) {
    if (viewName === "users" && !canManageUsers()) {
      setBanner(crmGlobalBanner, "Owner permissions are required for User Management.", "error");
      viewName = "overview";
    }

    state.activeView = viewName;
    const sections = {
      overview: document.getElementById("crmViewOverview"),
      customers: document.getElementById("crmViewCustomers"),
      enquiries: document.getElementById("crmViewEnquiries"),
      callbacks: document.getElementById("crmViewCallbacks"),
      followups: document.getElementById("crmViewFollowups"),
      users: document.getElementById("crmViewUsers"),
      profile: document.getElementById("crmViewProfile")
    };

    Object.entries(sections).forEach(([key, node]) => {
      if (node) node.classList.toggle("is-hidden", key !== viewName);
    });

    document.querySelectorAll("[data-crm-view]").forEach((btn) => {
      const match = btn.getAttribute("data-crm-view") === viewName;
      btn.classList.toggle("is-active", match);
    });

    const title = VIEW_TITLES[viewName] || "Dashboard Overview";
    if (crmBreadcrumbView) crmBreadcrumbView.textContent = title;
    if (crmViewTitle) crmViewTitle.textContent = title;

    closeMobileSidebar();

    if (viewName === "users" && canManageUsers()) {
      loadUsers();
    } else if (viewName === "customers") {
      renderCustomersView();
    } else if (viewName === "enquiries") {
      renderEnquiriesView();
    } else if (viewName === "callbacks") {
      renderCallbacksView();
    } else if (viewName === "followups") {
      renderFollowupsView();
    } else if (viewName === "profile") {
      renderProfileView();
    }
  }

  function updateSidebarCounters() {
    const customers = groupCustomers(state.allEnquiries);
    const callbacks = state.allEnquiries.filter((e) => e.source === "callback_request");
    const openCallbacks = callbacks.filter(
      (e) => e.status === "new" || e.status === "reviewed"
    ).length;
    const newCount = state.allEnquiries.filter((e) => e.status === "new").length;
    const pendingFollowups = state.allEnquiries.filter((e) => {
      const bucket = classifyFollowUp(e);
      return bucket === "overdue" || bucket === "today" || bucket === "upcoming";
    }).length;
    const overdueFollowups = state.allEnquiries.filter(
      (e) => classifyFollowUp(e) === "overdue"
    ).length;

    if (navCustomersBadge) navCustomersBadge.textContent = String(customers.length);
    if (navEnquiriesBadge) {
      navEnquiriesBadge.textContent = String(newCount);
      navEnquiriesBadge.classList.toggle("is-alert", newCount > 0);
    }
    if (navCallbacksBadge) {
      navCallbacksBadge.textContent = String(callbacks.length);
      navCallbacksBadge.classList.toggle("is-alert", openCallbacks > 0);
    }
    if (navFollowupsBadge) {
      navFollowupsBadge.textContent = String(pendingFollowups);
      navFollowupsBadge.classList.toggle("is-alert", overdueFollowups > 0);
    }
  }

  function populateDynamicFilterOptions() {
    if (!enquiryServiceFilter || !enquirySourceFilter) return;

    const currentSvc = enquiryServiceFilter.value;
    const serviceSet = new Set(DEFAULT_SERVICES);
    state.allEnquiries.forEach((e) => {
      if (e.service && String(e.service).trim()) serviceSet.add(String(e.service).trim());
    });
    enquiryServiceFilter.replaceChildren(el("option", "", "All Services"));
    enquiryServiceFilter.firstChild.value = "all";
    Array.from(serviceSet).forEach((svc) => {
      const opt = el("option", "", svc);
      opt.value = svc;
      enquiryServiceFilter.appendChild(opt);
    });
    if (Array.from(serviceSet).includes(currentSvc)) {
      enquiryServiceFilter.value = currentSvc;
    }

    if (drawerServiceSelect) {
      const curDrawerSvc = drawerServiceSelect.value;
      drawerServiceSelect.replaceChildren();
      Array.from(serviceSet).forEach((svc) => {
        const opt = el("option", "", svc);
        opt.value = svc;
        drawerServiceSelect.appendChild(opt);
      });
      if (Array.from(serviceSet).includes(curDrawerSvc)) {
        drawerServiceSelect.value = curDrawerSvc;
      }
    }
  }

  async function loadDashboardData({ showSkeleton = false } = {}) {
    if (!state.user) return;
    setBanner(crmGlobalBanner, "");

    if (showSkeleton && overviewSkeleton && overviewLiveContent) {
      overviewSkeleton.classList.remove("is-hidden");
      overviewLiveContent.classList.add("is-hidden");
      if (overviewErrorState) overviewErrorState.classList.add("is-hidden");
    }

    try {
      const tasks = [
        apiJson(`/api/admin/analytics?period_days=${encodeURIComponent(state.periodDays)}`),
        apiJson("/api/admin/enquiries"),
        loadFilteredEnquiries({ silent: true })
      ];
      if (canManageUsers()) {
        tasks.push(
          apiJson("/api/admin/users").catch(() => ({ users: state.users }))
        );
      }

      const [analyticsData, masterData, _filtered, usersData] = await Promise.all(tasks);

      state.analytics = analyticsData;
      state.allEnquiries = Array.isArray(masterData.enquiries) ? masterData.enquiries : [];
      state.statusCounts = masterData.status_counts || {};
      if (usersData && Array.isArray(usersData.users)) {
        state.users = usersData.users;
      }

      populateDynamicFilterOptions();
      updateSidebarCounters();

      if (overviewLastUpdated) {
        overviewLastUpdated.textContent = `Updated ${new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}`;
      }

      if (overviewSkeleton && overviewLiveContent) {
        overviewSkeleton.classList.add("is-hidden");
        overviewLiveContent.classList.remove("is-hidden");
      }
      if (overviewErrorState) overviewErrorState.classList.add("is-hidden");

      renderOverview();
      renderCustomersView();
      renderEnquiriesView();
      renderCallbacksView();
      renderFollowupsView();
      if (canManageUsers()) renderUsersTable();
    } catch (error) {
      if (error && error.isAuthExpired) return;
      if (overviewSkeleton) overviewSkeleton.classList.add("is-hidden");
      if (overviewLiveContent && !state.analytics) {
        overviewLiveContent.classList.add("is-hidden");
        if (overviewErrorState) {
          overviewErrorState.classList.remove("is-hidden");
          if (overviewErrorText) {
            overviewErrorText.textContent = error.message || "Unable to load CRM data.";
          }
        }
      } else {
        setBanner(crmGlobalBanner, error.message || "Unable to refresh CRM data.", "error");
      }
    }
  }

  async function loadFilteredEnquiries({ silent = false } = {}) {
    const params = buildEnquiryFilterParams();
    const query = params.toString();
    const url = query ? `/api/admin/enquiries?${query}` : "/api/admin/enquiries";
    try {
      const data = await apiJson(url);
      state.filteredEnquiries = Array.isArray(data.enquiries) ? data.enquiries : [];
      if (data.status_counts) state.statusCounts = data.status_counts;
      if (!silent) {
        renderEnquiriesView();
      }
      return data;
    } catch (error) {
      if (error && error.isAuthExpired) return null;
      if (!silent) {
        setBanner(crmGlobalBanner, error.message || "Unable to filter enquiries.", "error");
      }
      return null;
    }
  }

  function buildEnquiryFilterParams({ includeDates = true } = {}) {
    const f = state.enquiryFilters;
    const params = new URLSearchParams();
    if (f.search.trim()) params.set("search", f.search.trim());
    if (f.service !== "all") params.set("service", f.service);
    if (f.status !== "all") params.set("status", f.status);
    if (f.priority !== "all") params.set("priority", f.priority);
    if (f.source !== "all") params.set("source", f.source);
    if (includeDates) {
      if (f.dateFrom) params.set("date_from", f.dateFrom);
      if (f.dateTo) params.set("date_to", f.dateTo);
    }
    return params;
  }

  /* ---------- Render View 1: Overview ---------- */

  function getPeriodLabelText(days) {
    const num = Number(days || 30);
    return num === 365 ? "Last 12 Months" : `Last ${num} Days`;
  }

  function formatPeriodDateRange(days) {
    const num = Math.max(1, Number(days || 30));
    const endUtc = new Date();
    const startUtc = new Date(endUtc.getTime() - num * 86400000);
    const fmt = (dt) =>
      dt.toLocaleDateString(undefined, {
        month: "short",
        day: "numeric",
        timeZone: "UTC"
      });
    const yearStr = endUtc.getUTCFullYear();
    return `${fmt(startUtc)} – ${fmt(endUtc)}, ${yearStr}`;
  }

  function renderOverviewTrend() {
    if (!state.analytics) return;
    const trends = state.analytics.trends || {};
    let series = Array.isArray(trends[state.trendMode]) ? trends[state.trendMode] : [];
    let scopeLabel = "Daily (Last 14 Days)";

    if (state.trendMode === "daily") {
      if (state.periodDays <= 7) {
        series = series.slice(-7);
        scopeLabel = "Daily (Last 7 Days)";
      } else {
        scopeLabel = "Daily (Last 14 Days)";
      }
    } else if (state.trendMode === "weekly") {
      if (state.periodDays <= 7) {
        series = series.slice(-2);
        scopeLabel = "Weekly (Last 2 Weeks)";
      } else if (state.periodDays <= 30) {
        series = series.slice(-5);
        scopeLabel = "Weekly (Last 5 Weeks)";
      } else {
        scopeLabel = "Weekly (Last 8 Weeks)";
      }
    } else if (state.trendMode === "monthly") {
      if (state.periodDays <= 30) {
        series = series.slice(-2);
        scopeLabel = "Monthly (Last 2 Months)";
      } else if (state.periodDays <= 90) {
        series = series.slice(-4);
        scopeLabel = "Monthly (Last 4 Months)";
      } else {
        scopeLabel = "Monthly (Last 6 Months)";
      }
    }

    const trendBadge = document.getElementById("chartTrendScopeBadge");
    if (trendBadge) trendBadge.textContent = scopeLabel;
    renderTrendChart(chartTrendCanvas, series, state.trendMode);
  }

  function openFilteredEnquiriesFromKpi(statusValue = "all") {
    state.enquiryFilters.status = statusValue;
    state.enquiryFilters.priority = "all";
    state.enquiryFilters.source = "all";
    if (enquiryStatusFilter) enquiryStatusFilter.value = statusValue;
    if (enquiryPriorityFilter) enquiryPriorityFilter.value = "all";
    if (enquirySourceFilter) enquirySourceFilter.value = "all";
    state.enquiryPage = 1;
    switchCrmView("enquiries");
    loadFilteredEnquiries();
  }

  function renderOverview() {
    if (!state.analytics || !overviewKpiGrid) return;
    const s = state.analytics.summary || {};
    const periodDays = Number(s.period_days || state.periodDays);
    const periodLabel = getPeriodLabelText(periodDays);
    const dateRangeText = formatPeriodDateRange(periodDays);
    const dateRangeBadge = document.getElementById("overviewDateRangeBadge");
    if (dateRangeBadge) dateRangeBadge.textContent = dateRangeText;
    const pm = state.analytics.period_metrics || {
      period_days: periodDays,
      total_enquiries: Number(s.period_enquiries || 0),
      unique_customers: Number(s.unique_customers || 0),
      converted_enquiries: Number(s.converted_enquiries || 0),
      conversion_rate: Number(s.conversion_rate || 0),
      callback_requests: 0,
      status_breakdown: state.analytics.status_breakdown || {},
      service_distribution: state.analytics.service_distribution || [],
      source_distribution: state.analytics.source_distribution || [],
      priority_distribution: state.analytics.priority_distribution || []
    };

    const lifetimeSourceDist = Array.isArray(state.analytics.source_distribution)
      ? state.analytics.source_distribution
      : [];
    const callbackLifetimeEntry = lifetimeSourceDist.find(
      (item) => item.source === "callback_request"
    );
    const callbackLifetime = callbackLifetimeEntry ? Number(callbackLifetimeEntry.count || 0) : 0;

    const kpis = [
      {
        label: "Period Enquiries",
        value: Number(pm.total_enquiries || 0),
        scope: periodLabel,
        filtered: true,
        meta: `Lifetime total: ${Number(s.total_enquiries || 0)}`,
        icon: "enquiries",
        iconTone: "is-emerald",
        highlight: true,
        onClick: () => openFilteredEnquiriesFromKpi("all")
      },
      {
        label: "Unique Customers",
        value: Number(s.unique_customers || 0),
        scope: "Lifetime",
        meta: `${Number(pm.unique_customers || 0)} active in ${periodLabel.toLowerCase()}`,
        icon: "customers",
        iconTone: "is-teal",
        onClick: () => switchCrmView("customers")
      },
      {
        label: "New Enquiries",
        value: Number(s.new_enquiries || 0),
        scope: "Lifetime Open",
        meta: "Awaiting initial review",
        icon: "new",
        iconTone: "is-blue",
        onClick: () => openFilteredEnquiriesFromKpi("new")
      },
      {
        label: "Pending Follow-Ups",
        value: Number(s.pending_follow_ups || 0),
        scope: "Lifetime Open",
        meta: "Scheduled open reminders",
        icon: "pending",
        iconTone: "is-indigo",
        onClick: () => {
          state.activeFollowupTab = "today";
          switchCrmView("followups");
        }
      },
      {
        label: "Overdue Follow-Ups",
        value: Number(s.overdue_follow_ups || 0),
        scope: "Lifetime Open",
        meta: "Past scheduled follow-up date",
        icon: "overdue",
        iconTone: "is-orange",
        warning: Number(s.overdue_follow_ups || 0) > 0,
        onClick: () => {
          state.activeFollowupTab = "overdue";
          switchCrmView("followups");
        }
      },
      {
        label: "Converted Enquiries",
        value: Number(s.converted_enquiries || 0),
        scope: "Lifetime",
        meta: `${Number(pm.converted_enquiries || 0)} converted in ${periodLabel.toLowerCase()}`,
        icon: "converted",
        iconTone: "is-green",
        highlight: true,
        onClick: () => openFilteredEnquiriesFromKpi("converted")
      },
      {
        label: "Conversion Rate",
        value: `${Number(s.conversion_rate || 0)}%`,
        scope: "Lifetime",
        meta: `${Number(pm.conversion_rate || 0)}% in ${periodLabel.toLowerCase()}`,
        icon: "rate",
        iconTone: "is-forest",
        onClick: () => openFilteredEnquiriesFromKpi("converted")
      },
      {
        label: "Callback Requests",
        value: callbackLifetime,
        scope: "Lifetime",
        meta: `${Number(pm.callback_requests || 0)} requested in ${periodLabel.toLowerCase()}`,
        icon: "callbacks",
        iconTone: "is-cyan",
        onClick: () => switchCrmView("callbacks")
      }
    ];

    overviewKpiGrid.replaceChildren();
    kpis.forEach((k) => {
      const cardClass = [
        "crm-kpi-card",
        k.highlight ? "is-highlight" : "",
        k.warning ? "is-warning" : ""
      ]
        .filter(Boolean)
        .join(" ");
      const card = el("button", cardClass);
      card.type = "button";
      card.addEventListener("click", k.onClick);

      const top = el("div", "crm-kpi-top");
      const iconBox = el("span", `crm-kpi-icon ${k.iconTone}`);
      iconBox.appendChild(createKpiIconSvg(k.icon));
      const scopeBadge = el(
        "span",
        `crm-kpi-scope${k.filtered ? " is-filtered" : ""}`,
        k.scope
      );
      top.append(iconBox, scopeBadge);

      const body = el("div");
      body.append(
        el("span", "crm-kpi-label", k.label),
        el("div", "crm-kpi-value", k.value)
      );

      card.append(top, body, el("span", "crm-kpi-meta", k.meta));
      overviewKpiGrid.appendChild(card);
    });

    // Update chart period badges & date-filtered breakdowns
    [
      "chartServicesScopeBadge",
      "chartStatusScopeBadge",
      "chartSourceScopeBadge",
      "chartPriorityScopeBadge"
    ].forEach((badgeId) => {
      const node = document.getElementById(badgeId);
      if (node) node.textContent = `${periodLabel} (${dateRangeText})`;
    });

    renderOverviewTrend();

    renderHorizontalBreakdown(
      chartServicesCanvas,
      pm.service_distribution || [],
      {
        emptyMessage: `No service demand recorded in ${periodLabel.toLowerCase()}.`,
        getLabel: (item) => item.service || "Other",
        getMeta: (item) => `${item.count} total (${item.converted || 0} converted)`
      }
    );

    renderStatusDonutChart(chartStatusCanvas, pm.status_breakdown || {});

    renderHorizontalBreakdown(
      chartSourceCanvas,
      pm.source_distribution || [],
      {
        emptyMessage: `No enquiry source activity in ${periodLabel.toLowerCase()}.`,
        barColor: "linear-gradient(90deg, #064E3B, #059669)",
        getLabel: (item) => formatSourceLabel(item.source),
        getMeta: (item, total) => `${item.count} (${Math.round((item.count / total) * 100)}%)`
      }
    );

    renderPriorityChart(chartPriorityCanvas, pm.priority_distribution || []);

    renderOverviewLists();
  }

  function renderMiniList(container, items, emptyMsg, subtitleFn) {
    if (!container) return;
    container.replaceChildren();
    if (!items || items.length === 0) {
      container.appendChild(el("div", "crm-mini-empty", emptyMsg));
      return;
    }

    items.forEach((item) => {
      const btn = el("button", "crm-mini-item");
      btn.type = "button";
      btn.addEventListener("click", () => requestOpenEnquiry(item.id));

      const top = el("div", "crm-mini-top");
      top.append(
        el("span", "crm-mini-name", item.name || "Unnamed Customer"),
        createStatusBadge(item.status)
      );

      const sub = el("div", "crm-mini-sub");
      sub.append(
        el("span", "", item.service || "General Enquiry"),
        el("span", "", subtitleFn(item))
      );

      btn.append(top, sub);
      container.appendChild(btn);
    });
  }

  function renderOverviewLists() {
    const recent = state.allEnquiries.slice(0, 5);
    renderMiniList(
      overviewRecentList,
      recent,
      "No recent customer enquiries yet.",
      (item) => formatDateTime(item.created_at)
    );

    const pendingFollowups = state.allEnquiries
      .filter((item) => {
        const b = classifyFollowUp(item);
        return b === "overdue" || b === "today" || b === "upcoming";
      })
      .sort((a, b) => String(a.follow_up_at).localeCompare(String(b.follow_up_at)))
      .slice(0, 5);

    renderMiniList(
      overviewUpcomingList,
      pendingFollowups,
      "No pending or overdue follow-ups scheduled.",
      (item) => {
        const bucket = classifyFollowUp(item);
        const prefix = bucket === "overdue" ? "Overdue: " : "";
        return `${prefix}${formatFollowUpDate(item.follow_up_at)}`;
      }
    );

    const urgentItems = state.allEnquiries
      .filter(
        (item) =>
          (item.priority === "urgent" || item.priority === "high") &&
          item.status !== "converted" &&
          item.status !== "archived"
      )
      .slice(0, 5);

    renderMiniList(
      overviewUrgentList,
      urgentItems,
      "No open urgent or high-priority requests.",
      (item) => `${formatPriorityLabel(item.priority)} Priority`
    );
  }

  /* ---------- Render View 2: Customers ---------- */

  function renderCustomersView() {
    if (!customersTableBody || !customersEmptyState) return;
    const allCustomers = groupCustomers(state.allEnquiries);
    const term = (customerSearchInput ? customerSearchInput.value : "").trim().toLowerCase();
    const channel = customerChannelFilter ? customerChannelFilter.value : "all";
    const sortBy = customerSortSelect ? customerSortSelect.value : "recent";

    let filtered = allCustomers.filter((c) => {
      if (channel !== "all" && c.preferred_contact !== channel) return false;
      if (!term) return true;
      return (
        c.name.toLowerCase().includes(term) ||
        c.email.toLowerCase().includes(term) ||
        c.phone.toLowerCase().includes(term) ||
        c.company.toLowerCase().includes(term)
      );
    });

    filtered.sort((a, b) => {
      if (sortBy === "count") return b.totalEnquiries - a.totalEnquiries;
      if (sortBy === "name") return a.name.localeCompare(b.name);
      if (sortBy === "contacted") {
        return String(b.lastContactedAt || "").localeCompare(String(a.lastContactedAt || ""));
      }
      return String(b.lastEnquiryAt || "").localeCompare(String(a.lastEnquiryAt || ""));
    });

    if (customersSummaryChip) {
      customersSummaryChip.textContent = `${filtered.length} customer${filtered.length === 1 ? "" : "s"}`;
    }

    const pageSize = 12;
    const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
    if (state.customerPage > totalPages) state.customerPage = totalPages;
    const start = (state.customerPage - 1) * pageSize;
    const pageRows = filtered.slice(start, start + pageSize);

    customersTableBody.replaceChildren();
    customersEmptyState.classList.toggle("is-hidden", pageRows.length > 0);

    pageRows.forEach((cust) => {
      const tr = el("tr", "crm-row-clickable");
      tr.addEventListener("click", () => requestOpenEnquiry(cust.latestEnquiryId));

      const tdCust = el("td");
      tdCust.setAttribute("data-label", "Customer");
      const wrap = el("div", "crm-cell-customer");
      wrap.append(
        el("span", "crm-avatar-sm", getInitials(cust.name, cust.email)),
        (() => {
          const stack = el("div", "crm-cell-stack");
          stack.append(
            el("span", "crm-cell-primary", cust.name),
            el("span", "crm-cell-secondary", cust.services.slice(0, 2).join(", ") || "General")
          );
          return stack;
        })()
      );
      tdCust.appendChild(wrap);

      const tdContact = el("td");
      tdContact.setAttribute("data-label", "Contact Details");
      const contactStack = el("div", "crm-cell-stack");
      contactStack.append(
        el("span", "crm-cell-primary", cust.email || "No email provided"),
        el("span", "crm-cell-secondary", cust.phone || "No phone provided")
      );
      tdContact.appendChild(contactStack);

      const tdCompany = el("td", "", cust.company || "-");
      tdCompany.setAttribute("data-label", "Company");

      const tdChannel = el("td");
      tdChannel.setAttribute("data-label", "Preferred Channel");
      tdChannel.appendChild(el("span", "source-pill", formatChannelLabel(cust.preferred_contact)));

      const tdTotal = el("td");
      tdTotal.setAttribute("data-label", "Enquiries");
      tdTotal.appendChild(el("span", "crm-count-chip", String(cust.totalEnquiries)));

      const tdLastEnq = el("td", "admin-date-cell", formatDateTime(cust.lastEnquiryAt));
      tdLastEnq.setAttribute("data-label", "Last Enquiry");

      const tdLastContact = el(
        "td",
        "admin-date-cell",
        cust.lastContactedAt ? formatDateTime(cust.lastContactedAt) : "Not contacted yet"
      );
      tdLastContact.setAttribute("data-label", "Last Contacted");

      const tdAct = el("td", "crm-actions-td");
      tdAct.setAttribute("data-label", "Action");
      const actWrap = el("div", "crm-action-group");
      const viewBtn = el("button", "btn btn-outline btn-sm", "View Profile");
      viewBtn.type = "button";
      viewBtn.addEventListener("click", (evt) => {
        evt.stopPropagation();
        requestOpenEnquiry(cust.latestEnquiryId);
      });
      actWrap.appendChild(viewBtn);
      tdAct.appendChild(actWrap);

      tr.append(tdCust, tdContact, tdCompany, tdChannel, tdTotal, tdLastEnq, tdLastContact, tdAct);
      customersTableBody.appendChild(tr);
    });

    renderPaginationControls(
      customersPagination,
      state.customerPage,
      totalPages,
      filtered.length,
      (nextPage) => {
        state.customerPage = nextPage;
        renderCustomersView();
      }
    );
  }

  /* ---------- Render View 3: Enquiries ---------- */

  function renderEnquiryStatusStrip() {
    if (!enquiryStatusPills) return;
    enquiryStatusPills.replaceChildren();
    const counts = state.statusCounts || {};
    const options = [
      { key: "all", label: "All", count: counts.total ?? state.allEnquiries.length },
      { key: "new", label: "New", count: counts.new ?? 0 },
      { key: "reviewed", label: "Reviewed", count: counts.reviewed ?? 0 },
      { key: "contacted", label: "Contacted", count: counts.contacted ?? 0 },
      { key: "in_progress", label: "In Progress", count: counts.in_progress ?? 0 },
      { key: "converted", label: "Converted", count: counts.converted ?? 0 },
      { key: "archived", label: "Archived", count: counts.archived ?? 0 }
    ];

    options.forEach((opt) => {
      const btn = el(
        "button",
        `crm-chip-btn${state.enquiryFilters.status === opt.key ? " is-active" : ""}`,
        `${opt.label} (${Number(opt.count || 0)})`
      );
      btn.type = "button";
      btn.addEventListener("click", () => {
        state.enquiryFilters.status = opt.key;
        if (enquiryStatusFilter) enquiryStatusFilter.value = opt.key;
        state.enquiryPage = 1;
        loadFilteredEnquiries();
      });
      enquiryStatusPills.appendChild(btn);
    });
  }

  function renderEnquiriesView() {
    renderEnquiryStatusStrip();
    if (!enquiriesTableBody || !enquiriesEmptyState) return;

    const list = state.filteredEnquiries;
    if (enquiriesResultCount) {
      enquiriesResultCount.textContent = `${list.length} enquir${list.length === 1 ? "y" : "ies"}`;
    }

    const pageSize = 15;
    const totalPages = Math.max(1, Math.ceil(list.length / pageSize));
    if (state.enquiryPage > totalPages) state.enquiryPage = totalPages;
    const start = (state.enquiryPage - 1) * pageSize;
    const pageRows = list.slice(start, start + pageSize);

    enquiriesTableBody.replaceChildren();
    enquiriesEmptyState.classList.toggle("is-hidden", pageRows.length > 0);

    pageRows.forEach((item) => {
      const tr = el("tr", "crm-row-clickable");
      tr.addEventListener("click", () => requestOpenEnquiry(item.id));

      const tdCustomer = el("td");
      tdCustomer.setAttribute("data-label", "Customer");
      const custStack = el("div", "crm-cell-stack");
      custStack.append(
        el("span", "crm-cell-primary", item.name || "Unnamed"),
        el("span", "crm-cell-secondary", [item.email, item.phone].filter(Boolean).join(" • ") || "No contact"),
        item.company ? el("span", "crm-cell-secondary", item.company) : null
      );
      tdCustomer.appendChild(custStack);

      const tdService = el("td");
      tdService.setAttribute("data-label", "Service & Source");
      const svcStack = el("div", "crm-cell-stack");
      svcStack.append(
        el("span", "crm-cell-primary", item.service || "General"),
        el("span", "source-pill", formatSourceLabel(item.source))
      );
      tdService.appendChild(svcStack);

      const tdPriority = el("td");
      tdPriority.setAttribute("data-label", "Priority");
      tdPriority.appendChild(createPriorityBadge(item.priority));

      const tdStatus = el("td");
      tdStatus.setAttribute("data-label", "Status");
      tdStatus.appendChild(createStatusBadge(item.status));

      const tdFollowup = el(
        "td",
        "admin-date-cell",
        item.follow_up_at ? formatFollowUpDate(item.follow_up_at) : "-"
      );
      tdFollowup.setAttribute("data-label", "Follow-Up");

      const tdDate = el("td", "admin-date-cell", formatDateTime(item.created_at));
      tdDate.setAttribute("data-label", "Submitted");

      const tdActions = el("td", "crm-actions-td");
      tdActions.setAttribute("data-label", "Actions");
      const actWrap = el("div", "crm-action-group");

      const openBtn = el("button", "btn btn-outline btn-sm", "Inspect");
      openBtn.type = "button";
      openBtn.addEventListener("click", (evt) => {
        evt.stopPropagation();
        requestOpenEnquiry(item.id);
      });
      actWrap.appendChild(openBtn);

      if (canDelete()) {
        const delBtn = el("button", "btn btn-danger-outline btn-sm", "Delete");
        delBtn.type = "button";
        delBtn.addEventListener("click", (evt) => {
          evt.stopPropagation();
          openDeleteModal(item);
        });
        actWrap.appendChild(delBtn);
      }
      tdActions.appendChild(actWrap);

      tr.append(tdCustomer, tdService, tdPriority, tdStatus, tdFollowup, tdDate, tdActions);
      enquiriesTableBody.appendChild(tr);
    });

    renderPaginationControls(
      enquiriesPagination,
      state.enquiryPage,
      totalPages,
      list.length,
      (nextPage) => {
        state.enquiryPage = nextPage;
        renderEnquiriesView();
      }
    );
  }

  /* ---------- Render View 4: Callback Requests ---------- */

  function renderCallbacksView() {
    if (!callbacksTableBody || !callbacksEmptyState) return;
    const term = (callbackSearchInput ? callbackSearchInput.value : "").trim().toLowerCase();
    const statusFilter = callbackStatusFilter ? callbackStatusFilter.value : "all";

    const filtered = state.allEnquiries.filter((item) => {
      if (item.source !== "callback_request") return false;
      if (statusFilter !== "all" && item.status !== statusFilter) return false;
      if (!term) return true;
      return (
        String(item.name || "").toLowerCase().includes(term) ||
        String(item.phone || "").toLowerCase().includes(term) ||
        String(item.company || "").toLowerCase().includes(term) ||
        String(item.service || "").toLowerCase().includes(term)
      );
    });

    if (callbacksSummaryChip) {
      callbacksSummaryChip.textContent = `${filtered.length} callback${filtered.length === 1 ? "" : "s"}`;
    }

    const pageSize = 12;
    const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
    if (state.callbackPage > totalPages) state.callbackPage = totalPages;
    const start = (state.callbackPage - 1) * pageSize;
    const pageRows = filtered.slice(start, start + pageSize);

    callbacksTableBody.replaceChildren();
    callbacksEmptyState.classList.toggle("is-hidden", pageRows.length > 0);

    pageRows.forEach((item) => {
      const tr = el("tr", "crm-row-clickable");
      tr.addEventListener("click", () => requestOpenEnquiry(item.id));

      const tdName = el("td", "crm-cell-primary", item.name || "Unnamed");
      tdName.setAttribute("data-label", "Customer");

      const tdPhone = el("td", "", item.phone || "-");
      tdPhone.setAttribute("data-label", "Phone");

      const tdComp = el("td", "", item.company || "-");
      tdComp.setAttribute("data-label", "Company");

      const tdWindow = el("td", "", parseCallbackWindow(item.message));
      tdWindow.setAttribute("data-label", "Preferred Time");

      const tdMethod = el("td");
      tdMethod.setAttribute("data-label", "Method");
      tdMethod.appendChild(el("span", "source-pill", formatChannelLabel(item.preferred_contact)));

      const tdService = el("td", "", item.service || "General");
      tdService.setAttribute("data-label", "Service");

      const tdPrio = el("td");
      tdPrio.setAttribute("data-label", "Priority");
      tdPrio.appendChild(createPriorityBadge(item.priority));

      const tdDate = el("td", "admin-date-cell", formatDateTime(item.created_at));
      tdDate.setAttribute("data-label", "Requested");

      const tdStatus = el("td");
      tdStatus.setAttribute("data-label", "Status");
      tdStatus.appendChild(createStatusBadge(item.status));

      const tdAct = el("td", "crm-actions-td");
      tdAct.setAttribute("data-label", "Actions");
      const actWrap = el("div", "crm-action-group crm-action-wrap");

      const viewBtn = el("button", "btn btn-outline btn-sm", "Open");
      viewBtn.type = "button";
      viewBtn.addEventListener("click", (evt) => {
        evt.stopPropagation();
        requestOpenEnquiry(item.id);
      });
      actWrap.appendChild(viewBtn);

      if (canEdit()) {
        const telHref = sanitizeTelHref(item.phone);
        if (telHref) {
          const callLink = el("a", "btn btn-outline btn-sm", "Call");
          callLink.href = telHref;
          callLink.addEventListener("click", (evt) => evt.stopPropagation());
          actWrap.appendChild(callLink);
        }

        const waHref = buildWhatsAppHref(item);
        if (waHref) {
          const waLink = el("a", "btn btn-outline btn-sm", "WhatsApp");
          waLink.href = waHref;
          waLink.target = "_blank";
          waLink.rel = "noopener noreferrer";
          waLink.addEventListener("click", (evt) => evt.stopPropagation());
          actWrap.appendChild(waLink);
        }

        const fuBtn = el("button", "btn btn-outline btn-sm", "Follow-Up");
        fuBtn.type = "button";
        fuBtn.addEventListener("click", (evt) => {
          evt.stopPropagation();
          openFollowupModal(item);
        });
        actWrap.appendChild(fuBtn);

        if (item.status !== "contacted" && item.status !== "converted") {
          const contactBtn = el("button", "btn btn-primary btn-sm", "Mark Contacted");
          contactBtn.type = "button";
          contactBtn.addEventListener("click", async (evt) => {
            evt.stopPropagation();
            await markEnquiryAsContacted(item.id);
          });
          actWrap.appendChild(contactBtn);
        }
      }
      tdAct.appendChild(actWrap);

      tr.append(
        tdName,
        tdPhone,
        tdComp,
        tdWindow,
        tdMethod,
        tdService,
        tdPrio,
        tdDate,
        tdStatus,
        tdAct
      );
      callbacksTableBody.appendChild(tr);
    });

    renderPaginationControls(
      callbacksPagination,
      state.callbackPage,
      totalPages,
      filtered.length,
      (nextPage) => {
        state.callbackPage = nextPage;
        renderCallbacksView();
      }
    );
  }

  /* ---------- Render View 5: Follow-Ups ---------- */

  function renderFollowupsView() {
    if (!followupsTableBody || !followupsEmptyState) return;
    const term = (followupSearchInput ? followupSearchInput.value : "").trim().toLowerCase();

    const buckets = {
      overdue: [],
      today: [],
      upcoming: [],
      completed: []
    };

    state.allEnquiries.forEach((item) => {
      const b = classifyFollowUp(item);
      if (b === "none") return;
      if (term) {
        const hay = `${item.name} ${item.email} ${item.phone} ${item.service} ${item.internal_notes}`.toLowerCase();
        if (!hay.includes(term)) return;
      }
      if (buckets[b]) buckets[b].push(item);
    });

    Object.keys(buckets).forEach((k) => {
      buckets[k].sort((a, b) => String(a.follow_up_at).localeCompare(String(b.follow_up_at)));
    });

    if (followupCountOverdue) followupCountOverdue.textContent = String(buckets.overdue.length);
    if (followupCountToday) followupCountToday.textContent = String(buckets.today.length);
    if (followupCountUpcoming) followupCountUpcoming.textContent = String(buckets.upcoming.length);
    if (followupCountCompleted) followupCountCompleted.textContent = String(buckets.completed.length);

    document.querySelectorAll("[data-followup-tab]").forEach((btn) => {
      const active = btn.getAttribute("data-followup-tab") === state.activeFollowupTab;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", String(active));
    });

    const rows = buckets[state.activeFollowupTab] || [];
    followupsTableBody.replaceChildren();
    followupsEmptyState.classList.toggle("is-hidden", rows.length > 0);

    rows.forEach((item) => {
      const tr = el("tr", "crm-row-clickable");
      tr.addEventListener("click", () => requestOpenEnquiry(item.id));

      const tdCust = el("td");
      tdCust.setAttribute("data-label", "Customer");
      const stack = el("div", "crm-cell-stack");
      stack.append(
        el("span", "crm-cell-primary", item.name || "Unnamed"),
        el("span", "crm-cell-secondary", item.email || item.phone || "-")
      );
      tdCust.appendChild(stack);

      const tdService = el("td", "", item.service || "General");
      tdService.setAttribute("data-label", "Service");

      const tdFu = el("td", "admin-date-cell", formatFollowUpDate(item.follow_up_at));
      tdFu.setAttribute("data-label", "Follow-Up Date");

      const tdPrio = el("td");
      tdPrio.setAttribute("data-label", "Priority");
      tdPrio.appendChild(createPriorityBadge(item.priority));

      const tdStatus = el("td");
      tdStatus.setAttribute("data-label", "Status");
      tdStatus.appendChild(createStatusBadge(item.status));

      const tdContacted = el(
        "td",
        "admin-date-cell",
        item.last_contacted_at ? formatDateTime(item.last_contacted_at) : "Not contacted yet"
      );
      tdContacted.setAttribute("data-label", "Last Contacted");

      const tdAct = el("td", "crm-actions-td");
      tdAct.setAttribute("data-label", "Actions");
      const actWrap = el("div", "crm-action-group");
      const openBtn = el("button", "btn btn-outline btn-sm", "View");
      openBtn.type = "button";
      openBtn.addEventListener("click", (evt) => {
        evt.stopPropagation();
        requestOpenEnquiry(item.id);
      });
      actWrap.appendChild(openBtn);

      if (canEdit()) {
        const reschedBtn = el("button", "btn btn-outline btn-sm", "Reschedule");
        reschedBtn.type = "button";
        reschedBtn.addEventListener("click", (evt) => {
          evt.stopPropagation();
          openFollowupModal(item);
        });
        actWrap.appendChild(reschedBtn);
      }
      tdAct.appendChild(actWrap);

      tr.append(tdCust, tdService, tdFu, tdPrio, tdStatus, tdContacted, tdAct);
      followupsTableBody.appendChild(tr);
    });
  }

  /* ---------- Render View 6: User Management (Owner Only) ---------- */

  async function loadUsers() {
    if (!canManageUsers()) return;
    setBanner(usersFeedbackBanner, "");
    try {
      const data = await apiJson("/api/admin/users");
      state.users = Array.isArray(data.users) ? data.users : [];
      renderUsersTable();
    } catch (error) {
      if (error && error.isAuthExpired) return;
      setBanner(usersFeedbackBanner, error.message || "Unable to load team members.", "error");
    }
  }

  function renderUsersTable() {
    if (!usersTableBody || !usersEmptyState || !canManageUsers()) return;
    usersTableBody.replaceChildren();
    usersEmptyState.classList.toggle("is-hidden", state.users.length > 0);

    state.users.forEach((user) => {
      const isOwnerRow = String(user.role || "").toLowerCase() === "owner";
      const tr = el("tr");

      const tdName = el("td");
      tdName.setAttribute("data-label", "Team Member");
      const wrap = el("div", "crm-cell-customer");
      wrap.append(
        el("span", "crm-avatar-sm", getInitials(user.display_name, user.email)),
        (() => {
          const st = el("div", "crm-cell-stack");
          st.append(
            el("span", "crm-cell-primary", user.display_name || user.username || user.email),
            el(
              "span",
              "crm-cell-secondary",
              user.firebase_uid_bound ? "Firebase UID verified" : "Pending first Google/Firebase login"
            )
          );
          return st;
        })()
      );
      tdName.appendChild(wrap);

      const tdEmail = el("td", "", user.email || "-");
      tdEmail.setAttribute("data-label", "Email");

      const tdRole = el("td");
      tdRole.setAttribute("data-label", "Role");
      if (isOwnerRow) {
        tdRole.appendChild(el("span", "role-badge is-owner", "Owner"));
      } else {
        const roleSelect = el("select", "admin-filter-select crm-role-select");
        roleSelect.setAttribute("aria-label", `Change role for ${user.email}`);
        [
          { val: "manager", text: "Manager" },
          { val: "viewer", text: "Viewer" }
        ].forEach((r) => {
          const opt = el("option", "", r.text);
          opt.value = r.val;
          roleSelect.appendChild(opt);
        });
        roleSelect.value = user.role;
        roleSelect.addEventListener("change", async () => {
          const nextRole = roleSelect.value;
          roleSelect.disabled = true;
          try {
            await apiJson(`/api/admin/users/${user.id}`, {
              method: "PATCH",
              headers: {
                "Content-Type": "application/json",
                "X-CSRF-Token": state.csrfToken
              },
              body: JSON.stringify({ role: nextRole })
            });
            setBanner(usersFeedbackBanner, `Updated role for ${user.email} to ${ROLE_LABELS[nextRole]}.`, "success");
            await loadUsers();
          } catch (error) {
            if (!error.isAuthExpired) {
              setBanner(usersFeedbackBanner, error.message || "Unable to update role.", "error");
              await loadUsers();
            }
          } finally {
            roleSelect.disabled = false;
          }
        });
        tdRole.appendChild(roleSelect);
      }

      const tdStatus = el("td");
      tdStatus.setAttribute("data-label", "Account Status");
      tdStatus.appendChild(
        el(
          "span",
          `status-pill ${user.is_active ? "is-converted" : "is-archived"}`,
          user.is_active ? "Active" : "Deactivated"
        )
      );

      const tdLastLogin = el(
        "td",
        "admin-date-cell",
        user.last_login_at ? formatDateTime(user.last_login_at) : "Never signed in"
      );
      tdLastLogin.setAttribute("data-label", "Last Login");

      const tdCreated = el("td", "admin-date-cell", formatDateTime(user.created_at));
      tdCreated.setAttribute("data-label", "Created");

      const tdActions = el("td", "crm-actions-td");
      tdActions.setAttribute("data-label", "Actions");
      if (isOwnerRow) {
        tdActions.appendChild(el("span", "admin-field-hint", "Primary Owner (Protected)"));
      } else {
        const actWrap = el("div", "crm-action-group");
        const toggleBtn = el(
          "button",
          "btn btn-outline btn-sm",
          user.is_active ? "Deactivate" : "Activate"
        );
        toggleBtn.type = "button";
        toggleBtn.addEventListener("click", async () => {
          toggleBtn.disabled = true;
          try {
            await apiJson(`/api/admin/users/${user.id}`, {
              method: "PATCH",
              headers: {
                "Content-Type": "application/json",
                "X-CSRF-Token": state.csrfToken
              },
              body: JSON.stringify({ is_active: !user.is_active })
            });
            setBanner(
              usersFeedbackBanner,
              `${user.email} is now ${user.is_active ? "deactivated" : "active"}.`,
              "success"
            );
            await loadUsers();
          } catch (error) {
            if (!error.isAuthExpired) {
              setBanner(usersFeedbackBanner, error.message || "Unable to update status.", "error");
            }
          } finally {
            toggleBtn.disabled = false;
          }
        });

        const delUserBtn = el("button", "btn btn-danger-outline btn-sm", "Remove");
        delUserBtn.type = "button";
        delUserBtn.addEventListener("click", () => openDeleteUserModal(user));
        actWrap.append(toggleBtn, delUserBtn);
        tdActions.appendChild(actWrap);
      }

      tr.append(tdName, tdEmail, tdRole, tdStatus, tdLastLogin, tdCreated, tdActions);
      usersTableBody.appendChild(tr);
    });
  }

  /* ---------- Render View 7: My Profile ---------- */

  function renderProfileView() {
    if (!state.user) return;
    const roleKey = String(state.user.role || "viewer").toLowerCase();
    const display = resolveStaffDisplayName(state.user);

    if (profileAvatar) profileAvatar.textContent = getInitials(display, state.user.email);
    if (profileDisplayName) profileDisplayName.textContent = display;
    if (profileEmail) profileEmail.textContent = state.user.email || "";
    if (profileRoleBadge) {
      profileRoleBadge.className = `role-badge is-${roleKey}`;
      profileRoleBadge.textContent = ROLE_LABELS[roleKey] || "Viewer";
    }
    if (profileUsername) profileUsername.textContent = state.user.username || "-";
    if (profileEmailDetail) profileEmailDetail.textContent = state.user.email || "-";
    if (profileLastLogin) {
      profileLastLogin.textContent = state.user.last_login_at
        ? formatDateTime(state.user.last_login_at)
        : "Active session";
    }

    if (profilePermissionsGrid) {
      profilePermissionsGrid.replaceChildren();
      const perms = state.user.permissions || {};
      const entries = [
        ["View Dashboard Analytics", Boolean(perms.can_view_analytics)],
        ["View & Filter Customer Enquiries", Boolean(perms.can_view_enquiries)],
        ["Edit Profiles, Follow-Ups & Log Contacts", Boolean(perms.can_edit_enquiries)],
        ["Permanently Delete Enquiries", Boolean(perms.can_delete_enquiries)],
        ["Manage Team Members & Roles", Boolean(perms.can_manage_users)]
      ];
      entries.forEach(([label, allowed]) => {
        const row = el("div", "crm-perm-row");
        row.append(
          el("span", "", label),
          el(
            "span",
            `status-pill ${allowed ? "is-converted" : "is-archived"}`,
            allowed ? "Allowed" : "Restricted"
          )
        );
        profilePermissionsGrid.appendChild(row);
      });
    }
  }

  /* ---------- Pagination Helper ---------- */

  function renderPaginationControls(container, currentPage, totalPages, totalItems, onPageChange) {
    if (!container) return;
    container.replaceChildren();
    if (totalItems === 0) return;

    const info = el(
      "span",
      "crm-pagination-info",
      `Page ${currentPage} of ${totalPages} (${totalItems} total)`
    );
    const btns = el("div", "crm-pagination-btns");

    const prev = el("button", "btn btn-outline btn-sm", "Previous");
    prev.type = "button";
    prev.disabled = currentPage <= 1;
    prev.addEventListener("click", () => onPageChange(currentPage - 1));

    const next = el("button", "btn btn-outline btn-sm", "Next");
    next.type = "button";
    next.disabled = currentPage >= totalPages;
    next.addEventListener("click", () => onPageChange(currentPage + 1));

    btns.append(prev, next);
    container.append(info, btns);
  }

  /* ---------- Customer Profile Drawer ---------- */

  function readDrawerFormState() {
    return {
      name: drawerNameInput ? drawerNameInput.value.trim() : "",
      company: drawerCompanyInput ? drawerCompanyInput.value.trim() : "",
      email: drawerEmailInput ? drawerEmailInput.value.trim().toLowerCase() : "",
      phone: drawerPhoneInput ? drawerPhoneInput.value.trim() : "",
      service: drawerServiceSelect ? drawerServiceSelect.value : "",
      preferred_contact: drawerChannelSelect ? drawerChannelSelect.value : "email",
      status: drawerStatusSelect ? drawerStatusSelect.value : "new",
      priority: drawerPrioritySelect ? drawerPrioritySelect.value : "normal",
      follow_up_at: drawerFollowupInput ? drawerFollowupInput.value : "",
      internal_notes: drawerNotesInput ? drawerNotesInput.value.trim() : ""
    };
  }

  function isDrawerDirty() {
    if (!canEdit() || !state.activeDetail || !customerDrawer || customerDrawer.classList.contains("is-hidden")) {
      return false;
    }
    return JSON.stringify(readDrawerFormState()) !== state.drawerSnapshot;
  }

  function syncDirtyIndicator() {
    if (drawerDirtyBadge) {
      drawerDirtyBadge.classList.toggle("is-hidden", !isDrawerDirty());
    }
  }

  function requestOpenEnquiry(enquiryId) {
    if (isDrawerDirty()) {
      state.pendingDrawerAction = () => openEnquiryDrawer(enquiryId);
      if (unsavedChangesModal) unsavedChangesModal.classList.remove("is-hidden");
      return;
    }
    openEnquiryDrawer(enquiryId);
  }

  function requestCloseDrawer() {
    if (isDrawerDirty()) {
      state.pendingDrawerAction = () => forceCloseDrawer();
      if (unsavedChangesModal) unsavedChangesModal.classList.remove("is-hidden");
      return;
    }
    forceCloseDrawer();
  }

  let drawerVersion = 0;

  function forceCloseDrawer() {
    ++drawerVersion;
    if (customerDrawer) customerDrawer.classList.add("is-hidden");
    if (customerDrawerBackdrop) customerDrawerBackdrop.classList.add("is-hidden");
    state.activeDetail = null;
    state.drawerSnapshot = "";
    syncDirtyIndicator();
  }

  async function openEnquiryDrawer(enquiryId) {
    if (!customerDrawer || !customerDrawerBackdrop) return;
    const version = ++drawerVersion;
    state.activeDetail = null;
    state.drawerSnapshot = "";
    syncDirtyIndicator();
    setBanner(drawerFeedbackBanner, "");
    customerDrawer.setAttribute("data-profile-pending", "");
    customerDrawer.setAttribute("aria-busy", "true");
    customerDrawerBackdrop.classList.remove("is-hidden");
    customerDrawer.classList.remove("is-hidden");
    customerDrawer.scrollTop = 0;
    customerDrawer.querySelector(".crm-drawer-body").scrollTop = 0;
    if (drawerQuickNoteInput) drawerQuickNoteInput.value = "";
    if (drawerTitle) drawerTitle.textContent = "Loading customer profile...";

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 20000);
    try {
      const detail = await apiJson(`/api/admin/enquiries/${enquiryId}`, {
        signal: controller.signal
      });
      if (version !== drawerVersion) return;
      if (!detail?.enquiry || String(detail.enquiry.id) !== String(enquiryId)) {
        throw new Error("Unexpected profile response. Close and try again.");
      }
      state.activeDetail = detail;
      renderDrawerContent(detail);
      customerDrawer.removeAttribute("data-profile-pending");
    } catch (error) {
      if (version !== drawerVersion || error?.isAuthExpired) return;
      state.activeDetail = null;
      if (drawerTitle) drawerTitle.textContent = "Unable to load profile";
      setBanner(drawerFeedbackBanner, controller.signal.aborted
        ? "Request timed out. Close and reopen this profile."
        : "Close and reopen this profile to try again.", "error");
    } finally {
      clearTimeout(timer);
      if (version === drawerVersion) customerDrawer.removeAttribute("aria-busy");
    }
  }

  function configureCommButtonState(btnOrLink, enabled, href = "") {
    if (!btnOrLink) return;
    if (btnOrLink.tagName === "A") {
      btnOrLink.href = enabled && href ? href : "#";
      btnOrLink.classList.toggle("is-disabled", !enabled);
      btnOrLink.setAttribute("aria-disabled", String(!enabled));
      if (!enabled) {
        btnOrLink.setAttribute("tabindex", "-1");
      } else {
        btnOrLink.removeAttribute("tabindex");
      }
    } else {
      btnOrLink.disabled = !enabled;
    }
  }

  function renderDrawerContent(detail) {
    const enq = detail.enquiry;
    const activities = Array.isArray(detail.activities) ? detail.activities : [];
    const related = Array.isArray(detail.related_enquiries) ? detail.related_enquiries : [];
    const editable = canEdit();

    if (drawerAvatar) drawerAvatar.textContent = getInitials(enq.name, enq.email);
    if (drawerTitle) drawerTitle.textContent = enq.name || "Unnamed Customer";
    if (drawerSubtitle) {
      drawerSubtitle.textContent = `Enquiry #${enq.id}${enq.company ? ` • ${enq.company}` : ""}`;
    }

    if (drawerStatusBadge) {
      drawerStatusBadge.className = `status-pill is-${enq.status}`;
      drawerStatusBadge.textContent = formatStatusLabel(enq.status);
    }
    if (drawerPriorityBadge) {
      drawerPriorityBadge.className = `priority-pill is-${enq.priority}`;
      drawerPriorityBadge.textContent = `${formatPriorityLabel(enq.priority)} Priority`;
    }
    if (drawerSourceBadge) {
      drawerSourceBadge.textContent = formatSourceLabel(enq.source);
    }

    if (drawerCreatedAtLabel) drawerCreatedAtLabel.textContent = formatDateTime(enq.created_at);
    if (drawerMessageText) drawerMessageText.textContent = enq.message || "No enquiry message recorded.";
    if (drawerLastContactedLabel) {
      drawerLastContactedLabel.textContent = enq.last_contacted_at
        ? formatDateTime(enq.last_contacted_at)
        : "Not contacted yet";
    }
    if (drawerUpdatedAtLabel) {
      drawerUpdatedAtLabel.textContent = enq.updated_at ? formatDateTime(enq.updated_at) : "-";
    }

    // Communication actions gated by backend Manager/Owner permission
    if (drawerCommsSection) drawerCommsSection.classList.toggle("is-hidden", !editable);
    if (drawerReadOnlyNotice) drawerReadOnlyNotice.classList.toggle("is-hidden", editable);

    if (editable) {
      const pref = String(enq.preferred_contact || "email").toLowerCase();
      if (drawerPreferredHint) {
        drawerPreferredHint.textContent = `Preferred method: ${formatChannelLabel(pref)}`;
      }

      const mailHref = buildMailtoHref(enq);
      const telHref = sanitizeTelHref(enq.phone);
      const waHref = buildWhatsAppHref(enq);

      configureCommButtonState(drawerEmailLink, Boolean(mailHref), mailHref);
      configureCommButtonState(drawerCallLink, Boolean(telHref), telHref);
      configureCommButtonState(drawerWaLink, Boolean(waHref), waHref);
      configureCommButtonState(drawerCopyEmailBtn, Boolean((enq.email || "").trim()));
      configureCommButtonState(drawerCopyPhoneBtn, Boolean((enq.phone || "").trim()));

      if (drawerEmailLink) drawerEmailLink.classList.toggle("is-preferred", pref === "email");
      if (drawerCallLink) drawerCallLink.classList.toggle("is-preferred", pref === "phone");
      if (drawerWaLink) drawerWaLink.classList.toggle("is-preferred", pref === "whatsapp");
    }

    // Form population
    if (drawerNameInput) drawerNameInput.value = enq.name || "";
    if (drawerCompanyInput) drawerCompanyInput.value = enq.company || "";
    if (drawerEmailInput) drawerEmailInput.value = enq.email || "";
    if (drawerPhoneInput) drawerPhoneInput.value = enq.phone || "";
    if (drawerServiceSelect) {
      if (
        enq.service &&
        !Array.from(drawerServiceSelect.options).some((o) => o.value === enq.service)
      ) {
        const opt = el("option", "", enq.service);
        opt.value = enq.service;
        drawerServiceSelect.appendChild(opt);
      }
      drawerServiceSelect.value = enq.service || "Other";
    }
    if (drawerChannelSelect) drawerChannelSelect.value = enq.preferred_contact || "email";
    if (drawerStatusSelect) drawerStatusSelect.value = enq.status || "new";
    if (drawerPrioritySelect) drawerPrioritySelect.value = enq.priority || "normal";
    if (drawerFollowupInput) drawerFollowupInput.value = toInputDateValue(enq.follow_up_at);
    if (drawerNotesInput) drawerNotesInput.value = enq.internal_notes || "";

    // Enforce Viewer read-only controls cleanly
    if (drawerEditForm) {
      drawerEditForm.querySelectorAll("input, select, textarea, button").forEach((ctrl) => {
        ctrl.disabled = !editable;
      });
    }
    if (drawerQuickNoteForm) drawerQuickNoteForm.classList.toggle("is-hidden", !editable);
    if (drawerSaveBtn) drawerSaveBtn.classList.toggle("is-hidden", !editable);
    if (drawerDeleteBtn) drawerDeleteBtn.classList.toggle("is-hidden", !canDelete());

    state.drawerSnapshot = JSON.stringify(readDrawerFormState());
    syncDirtyIndicator();

    // Related enquiries
    if (drawerRelatedList) {
      drawerRelatedList.replaceChildren();
      if (related.length === 0) {
        drawerRelatedList.appendChild(el("p", "admin-field-hint", "No other enquiries linked to this customer."));
      } else {
        related.forEach((rel) => {
          const card = el("button", "crm-related-card");
          card.type = "button";
          card.addEventListener("click", () => requestOpenEnquiry(rel.id));
          const left = el("div", "crm-cell-stack");
          left.append(
            el("span", "crm-cell-primary", `#${rel.id} • ${rel.service || "General"}`),
            el("span", "crm-cell-secondary", `${formatSourceLabel(rel.source)} • ${formatDateTime(rel.created_at)}`)
          );
          card.append(left, createStatusBadge(rel.status));
          drawerRelatedList.appendChild(card);
        });
      }
    }

    // Activity history timeline
    if (drawerActivityList) {
      drawerActivityList.replaceChildren();
      if (activities.length === 0) {
        drawerActivityList.appendChild(el("li", "admin-field-hint", "No activity logged yet."));
      } else {
        activities.forEach((act) => {
          const li = el("li", "crm-timeline-item");
          const top = el("div", "crm-timeline-top");
          top.append(
            el("span", "crm-timeline-summary", act.summary || act.action_type),
            el("span", "crm-timeline-time", formatDateTime(act.created_at))
          );
          li.appendChild(top);
          if (act.details) {
            li.appendChild(el("p", "crm-timeline-details", act.details));
          }
          li.appendChild(
            el(
              "span",
              "crm-timeline-actor",
              `${act.actor_email || "system"} (${ROLE_LABELS[act.actor_role] || act.actor_role || "staff"})`
            )
          );
          drawerActivityList.appendChild(li);
        });
      }
    }
  }

  async function saveDrawerChanges() {
    if (!canEdit() || !state.activeDetail || !drawerSaveBtn) return;
    setBanner(drawerFeedbackBanner, "");

    const payload = readDrawerFormState();
    if (!payload.name || payload.name.length < 2) {
      setBanner(drawerFeedbackBanner, "Customer name must be at least 2 characters.", "error");
      return;
    }

    drawerSaveBtn.disabled = true;
    const version = drawerVersion;
    try {
      const id = state.activeDetail.enquiry.id;
      await apiJson(`/api/admin/enquiries/${id}`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": state.csrfToken
        },
        body: JSON.stringify(payload)
      });

      const refreshed = await apiJson(`/api/admin/enquiries/${id}`);
      if (version !== drawerVersion) return;
      state.activeDetail = refreshed;
      renderDrawerContent(refreshed);
      setBanner(drawerFeedbackBanner, "Customer profile saved.", "success");
      await loadDashboardData();
    } catch (error) {
      if (version === drawerVersion && !error.isAuthExpired) {
        setBanner(drawerFeedbackBanner, error.message || "Unable to save customer changes.", "error");
      }
    } finally {
      drawerSaveBtn.disabled = false;
    }
  }

  async function markEnquiryAsContacted(enquiryId, fromDrawer = false) {
    const version = drawerVersion;
    if (!canEdit()) return;
    try {
      await apiJson(`/api/admin/enquiries/${enquiryId}`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          "X-CSRF-Token": state.csrfToken
        },
        body: JSON.stringify({ log_contact: true })
      });

      if (fromDrawer && version !== drawerVersion) return;
      if (fromDrawer && state.activeDetail && state.activeDetail.enquiry.id === enquiryId) {
        const refreshed = await apiJson(`/api/admin/enquiries/${enquiryId}`);
        if (version !== drawerVersion) return;
        state.activeDetail = refreshed;
        renderDrawerContent(refreshed);
        setBanner(drawerFeedbackBanner, "Customer marked as contacted.", "success");
      } else {
        setBanner(crmGlobalBanner, `Enquiry #${enquiryId} marked as contacted.`, "success");
      }
      await loadDashboardData();
    } catch (error) {
      if ((!fromDrawer || version === drawerVersion) && !error.isAuthExpired) {
        const targetBanner = fromDrawer ? drawerFeedbackBanner : crmGlobalBanner;
        setBanner(targetBanner, error.message || "Unable to log contact.", "error");
      }
    }
  }

  /* ---------- Delete & Follow-up Modals ---------- */

  function openDeleteModal(enquiry) {
    if (!canDelete() || !deleteModal) return;
    state.pendingDeleteId = enquiry.id;
    if (deleteModalBody) {
      deleteModalBody.textContent =
        `Are you sure you want to permanently delete the enquiry from "${enquiry.name}" (${enquiry.service})? This action cannot be undone.`;
    }
    deleteModal.classList.remove("is-hidden");
  }

  function closeDeleteModal() {
    if (deleteModal) deleteModal.classList.add("is-hidden");
    state.pendingDeleteId = null;
  }

  function openDeleteUserModal(user) {
    if (!canManageUsers() || !deleteUserModal) return;
    state.pendingDeleteUser = user;
    if (deleteUserModalBody) {
      deleteUserModalBody.textContent =
        `Remove team member "${user.display_name || user.email}" (${user.email})? They will lose access immediately.`;
    }
    deleteUserModal.classList.remove("is-hidden");
  }

  function closeDeleteUserModal() {
    if (deleteUserModal) deleteUserModal.classList.add("is-hidden");
    state.pendingDeleteUser = null;
  }

  function openFollowupModal(enquiry) {
    if (!canEdit() || !followupModal) return;
    state.pendingFollowupId = enquiry.id;
    if (followupModalSubtitle) {
      followupModalSubtitle.textContent = `${enquiry.name} — ${enquiry.service || "General Enquiry"}`;
    }
    if (followupModalDate) {
      followupModalDate.value = toInputDateValue(enquiry.follow_up_at) || getTodayUtcIsoDate();
    }
    setBanner(followupModalFeedback, "");
    followupModal.classList.remove("is-hidden");
  }

  function closeFollowupModal() {
    if (followupModal) followupModal.classList.add("is-hidden");
    state.pendingFollowupId = null;
  }

  /* ---------- Auth & Setup Handlers ---------- */

  async function checkSetupStatus() {
    const { available } = await isEnrollmentAvailable();
    if (setupPrompt) setupPrompt.classList.toggle("is-hidden", !available);
    if (createAccountRow) createAccountRow.classList.toggle("is-hidden", !available);
  }

  async function exchangeTokenWithBackend(idToken) {
    const rememberMe = Boolean(rememberCheckbox && rememberCheckbox.checked);
    const response = await fetch("/api/admin/login", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id_token: idToken, remember_me: rememberMe })
    });

    const data = await response.json().catch(() => null);
    if (!response.ok) {
      await firebaseSignOut();
      const message = (data && data.detail) || `Sign in rejected (HTTP ${response.status}).`;
      throw new Error(message);
    }

    if (passwordInput) passwordInput.value = "";
    applySessionProfile(data);
    setView("dashboard");
    switchCrmView("overview");
    await loadDashboardData({ showSkeleton: true });
  }

  async function checkExistingSession() {
    setView("loading");
    try {
      const response = await fetch("/api/admin/me", {
        method: "GET",
        credentials: "same-origin",
        cache: "no-store"
      });
      if (response.ok) {
        const data = await response.json().catch(() => null);
        if (data && data.authenticated) {
          applySessionProfile(data);
          setView("dashboard");
          switchCrmView("overview");
          await loadDashboardData({ showSkeleton: true });
          return;
        }
      }
    } catch (_error) {
      // Fall through to login view.
    }
    setView("login");
    await checkSetupStatus();
  }

  loginForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!emailInput || !passwordInput || !loginBtn) return;
    setBanner(loginFeedback, "");

    const email = emailInput.value.trim();
    const password = passwordInput.value;
    if (!email || !password) {
      setBanner(loginFeedback, "Please enter your email address and password.");
      return;
    }

    loginBtn.disabled = true;
    if (googleLoginBtn) googleLoginBtn.disabled = true;

    try {
      const { idToken } = await signInWithEmail(email, password);
      await exchangeTokenWithBackend(idToken);
    } catch (error) {
      const msg =
        error instanceof TypeError
          ? "Connection error: unable to reach the SmartBiz AI backend."
          : mapFirebaseError(error, "Sign in failed. Please check your email and password.");
      setBanner(loginFeedback, msg);
    } finally {
      loginBtn.disabled = false;
      if (googleLoginBtn) googleLoginBtn.disabled = false;
    }
  });

  if (googleLoginBtn) {
    googleLoginBtn.addEventListener("click", async () => {
      if (isGooglePopupInFlight()) return;
      setBanner(loginFeedback, "");
      googleLoginBtn.disabled = true;
      if (loginBtn) loginBtn.disabled = true;

      try {
        const { idToken } = await signInWithGoogle();
        await exchangeTokenWithBackend(idToken);
      } catch (error) {
        const msg =
          error instanceof TypeError
            ? "Connection error: unable to reach the SmartBiz AI backend."
            : mapFirebaseError(error, "Google sign-in failed. Please try again.");
        setBanner(loginFeedback, msg);
      } finally {
        googleLoginBtn.disabled = false;
        if (loginBtn) loginBtn.disabled = false;
      }
    });
  }

  async function signOutPortal() {
    try {
      await fetch("/api/admin/logout", {
        method: "POST",
        credentials: "same-origin",
        headers: { "X-CSRF-Token": state.csrfToken }
      });
    } catch (_error) {
      // Clear local session regardless.
    }
    await firebaseSignOut();
    clearPrivateDashboardState();
    setView("login");
    setBanner(loginFeedback, "You have signed out cleanly.", "success");
    await checkSetupStatus();
  }

  if (crmLogoutBtn) crmLogoutBtn.addEventListener("click", signOutPortal);
  if (profileSignOutBtn) profileSignOutBtn.addEventListener("click", signOutPortal);

  /* ---------- Sidebar, Topbar & Navigation Events ---------- */

  document.querySelectorAll("[data-crm-view]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.getAttribute("data-crm-view");
      if (target) switchCrmView(target);
    });
  });

  document.querySelectorAll("[data-jump-view]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.getAttribute("data-jump-view");
      if (target) switchCrmView(target);
    });
  });

  if (viewAllUrgentBtn) {
    viewAllUrgentBtn.addEventListener("click", () => {
      state.enquiryFilters.priority = "urgent";
      if (enquiryPriorityFilter) enquiryPriorityFilter.value = "urgent";
      state.enquiryPage = 1;
      switchCrmView("enquiries");
      loadFilteredEnquiries();
    });
  }

  if (crmProfilePillBtn) {
    crmProfilePillBtn.addEventListener("click", () => switchCrmView("profile"));
  }

  if (crmSidebarCollapseBtn) {
    crmSidebarCollapseBtn.addEventListener("click", () => {
      const collapsed = dashboardSection.classList.toggle("is-sidebar-collapsed");
      crmSidebarCollapseBtn.setAttribute("aria-expanded", String(!collapsed));
    });
  }

  if (crmMobileMenuBtn) crmMobileMenuBtn.addEventListener("click", openMobileSidebar);
  if (crmSidebarCloseBtn) crmSidebarCloseBtn.addEventListener("click", closeMobileSidebar);
  if (crmSidebarBackdrop) crmSidebarBackdrop.addEventListener("click", closeMobileSidebar);
  if (crmRefreshBtn) crmRefreshBtn.addEventListener("click", () => loadDashboardData());

  /* ---------- Overview Interactive Events ---------- */

  if (overviewPeriodSelect) {
    overviewPeriodSelect.addEventListener("change", () => {
      state.periodDays = Number(overviewPeriodSelect.value || 30);
      loadDashboardData();
    });
  }

  if (overviewRetryBtn) {
    overviewRetryBtn.addEventListener("click", () => loadDashboardData({ showSkeleton: true }));
  }

  document.querySelectorAll("[data-trend-mode]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.trendMode = btn.getAttribute("data-trend-mode") || "daily";
      document.querySelectorAll("[data-trend-mode]").forEach((b) => {
        b.classList.toggle("is-active", b === btn);
      });
      renderOverviewTrend();
    });
  });

  /* ---------- Customers Filter Events ---------- */

  if (customerSearchInput) {
    customerSearchInput.addEventListener("input", () => {
      state.customerPage = 1;
      renderCustomersView();
    });
  }
  if (customerChannelFilter) {
    customerChannelFilter.addEventListener("change", () => {
      state.customerPage = 1;
      renderCustomersView();
    });
  }
  if (customerSortSelect) {
    customerSortSelect.addEventListener("change", () => {
      state.customerPage = 1;
      renderCustomersView();
    });
  }
  if (customerResetBtn) {
    customerResetBtn.addEventListener("click", () => {
      if (customerSearchInput) customerSearchInput.value = "";
      if (customerChannelFilter) customerChannelFilter.value = "all";
      if (customerSortSelect) customerSortSelect.value = "recent";
      state.customerPage = 1;
      renderCustomersView();
    });
  }

  /* ---------- Enquiries Filter & CSV Export Events ---------- */

  function syncAndFetchEnquiries() {
    state.enquiryPage = 1;
    loadFilteredEnquiries();
  }

  if (enquirySearchInput) {
    enquirySearchInput.addEventListener("input", () => {
      state.enquiryFilters.search = enquirySearchInput.value;
      clearTimeout(enquirySearchTimer);
      enquirySearchTimer = setTimeout(syncAndFetchEnquiries, 220);
    });
  }

  [
    [enquiryServiceFilter, "service"],
    [enquiryStatusFilter, "status"],
    [enquiryPriorityFilter, "priority"],
    [enquirySourceFilter, "source"],
    [enquiryDateFrom, "dateFrom"],
    [enquiryDateTo, "dateTo"]
  ].forEach(([node, key]) => {
    if (!node) return;
    node.addEventListener("change", () => {
      state.enquiryFilters[key] = node.value;
      syncAndFetchEnquiries();
    });
  });

  if (enquiryResetBtn) {
    enquiryResetBtn.addEventListener("click", () => {
      state.enquiryFilters = {
        search: "",
        service: "all",
        status: "all",
        priority: "all",
        source: "all",
        dateFrom: "",
        dateTo: ""
      };
      if (enquirySearchInput) enquirySearchInput.value = "";
      if (enquiryServiceFilter) enquiryServiceFilter.value = "all";
      if (enquiryStatusFilter) enquiryStatusFilter.value = "all";
      if (enquiryPriorityFilter) enquiryPriorityFilter.value = "all";
      if (enquirySourceFilter) enquirySourceFilter.value = "all";
      if (enquiryDateFrom) enquiryDateFrom.value = "";
      if (enquiryDateTo) enquiryDateTo.value = "";
      syncAndFetchEnquiries();
    });
  }

  if (enquiryRefreshBtn) {
    enquiryRefreshBtn.addEventListener("click", () => loadDashboardData());
  }

  if (exportCsvBtn) {
    exportCsvBtn.addEventListener("click", async () => {
      exportCsvBtn.disabled = true;
      setBanner(crmGlobalBanner, "");
      try {
        const params = buildEnquiryFilterParams({ includeDates: false });
        const query = params.toString();
        const url = query
          ? `/api/admin/enquiries/export.csv?${query}`
          : "/api/admin/enquiries/export.csv";
        const response = await apiFetch(url, { method: "GET" });
        if (!response.ok) {
          throw new Error(`Unable to export CSV (HTTP ${response.status}).`);
        }
        const blob = await response.blob();
        const blobUrl = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = blobUrl;
        a.download = "smartbiz-enquiries.csv";
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(blobUrl);
      } catch (error) {
        if (!error.isAuthExpired) {
          setBanner(crmGlobalBanner, error.message || "CSV export failed.", "error");
        }
      } finally {
        exportCsvBtn.disabled = false;
      }
    });
  }

  /* ---------- Callbacks & Follow-Up Events ---------- */

  if (callbackSearchInput) {
    callbackSearchInput.addEventListener("input", () => {
      state.callbackPage = 1;
      renderCallbacksView();
    });
  }
  if (callbackStatusFilter) {
    callbackStatusFilter.addEventListener("change", () => {
      state.callbackPage = 1;
      renderCallbacksView();
    });
  }
  if (callbackResetBtn) {
    callbackResetBtn.addEventListener("click", () => {
      if (callbackSearchInput) callbackSearchInput.value = "";
      if (callbackStatusFilter) callbackStatusFilter.value = "all";
      state.callbackPage = 1;
      renderCallbacksView();
    });
  }

  document.querySelectorAll("[data-followup-tab]").forEach((btn) => {
    btn.addEventListener("click", () => {
      state.activeFollowupTab = btn.getAttribute("data-followup-tab") || "overdue";
      renderFollowupsView();
    });
  });

  if (followupSearchInput) {
    followupSearchInput.addEventListener("input", renderFollowupsView);
  }

  /* ---------- Drawer & Communication Events ---------- */

  if (drawerEditForm) {
    drawerEditForm.addEventListener("input", syncDirtyIndicator);
    drawerEditForm.addEventListener("change", syncDirtyIndicator);
  }

  if (drawerClearFollowupBtn) {
    drawerClearFollowupBtn.addEventListener("click", () => {
      if (drawerFollowupInput) drawerFollowupInput.value = "";
      syncDirtyIndicator();
    });
  }

  if (drawerJumpFollowupBtn) {
    drawerJumpFollowupBtn.addEventListener("click", () => {
      if (drawerFollowupInput) {
        drawerFollowupInput.scrollIntoView({ behavior: "smooth", block: "center" });
        drawerFollowupInput.focus();
      }
    });
  }

  if (drawerCopyEmailBtn) {
    drawerCopyEmailBtn.addEventListener("click", async () => {
      const emailVal = state.activeDetail && state.activeDetail.enquiry ? state.activeDetail.enquiry.email : "";
      if (!emailVal || !navigator.clipboard) return;
      await navigator.clipboard.writeText(emailVal).catch(() => {});
      setBanner(drawerFeedbackBanner, "Customer email copied to clipboard.", "success");
    });
  }

  if (drawerCopyPhoneBtn) {
    drawerCopyPhoneBtn.addEventListener("click", async () => {
      const phoneVal = state.activeDetail && state.activeDetail.enquiry ? state.activeDetail.enquiry.phone : "";
      if (!phoneVal || !navigator.clipboard) return;
      await navigator.clipboard.writeText(phoneVal).catch(() => {});
      setBanner(drawerFeedbackBanner, "Customer phone number copied to clipboard.", "success");
    });
  }

  if (drawerMarkContactedBtn) {
    drawerMarkContactedBtn.addEventListener("click", async () => {
      if (!state.activeDetail) return;
      drawerMarkContactedBtn.disabled = true;
      try {
        await markEnquiryAsContacted(state.activeDetail.enquiry.id, true);
      } finally {
        drawerMarkContactedBtn.disabled = false;
      }
    });
  }

  if (drawerQuickNoteForm) {
    drawerQuickNoteForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (!canEdit() || !state.activeDetail || !drawerQuickNoteInput || !drawerAddNoteBtn) return;

      const noteText = drawerQuickNoteInput.value.trim();
      if (!noteText) {
        setBanner(drawerFeedbackBanner, "Please enter note details first.", "error");
        return;
      }

      drawerAddNoteBtn.disabled = true;
      const version = drawerVersion;
      setBanner(drawerFeedbackBanner, "");
      try {
        const id = state.activeDetail.enquiry.id;
        await apiJson(`/api/admin/enquiries/${id}/notes`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRF-Token": state.csrfToken
          },
          body: JSON.stringify({
            note: noteText,
            action_type: drawerNoteType ? drawerNoteType.value : "note_added",
            contact_channel: drawerNoteChannel ? drawerNoteChannel.value : ""
          })
        });
        if (version !== drawerVersion) return;
        drawerQuickNoteInput.value = "";
        const refreshed = await apiJson(`/api/admin/enquiries/${id}`);
        if (version !== drawerVersion) return;
        state.activeDetail = refreshed;
        renderDrawerContent(refreshed);
        setBanner(drawerFeedbackBanner, "Activity entry recorded.", "success");
        await loadDashboardData();
      } catch (error) {
        if (version === drawerVersion && !error.isAuthExpired) {
          setBanner(drawerFeedbackBanner, error.message || "Unable to add note.", "error");
        }
      } finally {
        drawerAddNoteBtn.disabled = false;
      }
    });
  }

  if (drawerSaveBtn) drawerSaveBtn.addEventListener("click", saveDrawerChanges);
  if (drawerCloseBtn) drawerCloseBtn.addEventListener("click", requestCloseDrawer);
  if (drawerCancelBtn) drawerCancelBtn.addEventListener("click", requestCloseDrawer);
  if (customerDrawerBackdrop) customerDrawerBackdrop.addEventListener("click", requestCloseDrawer);

  if (drawerDeleteBtn) {
    drawerDeleteBtn.addEventListener("click", () => {
      if (state.activeDetail && state.activeDetail.enquiry) {
        openDeleteModal(state.activeDetail.enquiry);
      }
    });
  }

  /* ---------- Modals Wiring ---------- */

  if (keepEditingBtn) {
    keepEditingBtn.addEventListener("click", () => {
      state.pendingDrawerAction = null;
      if (unsavedChangesModal) unsavedChangesModal.classList.add("is-hidden");
    });
  }

  if (discardChangesBtn) {
    discardChangesBtn.addEventListener("click", () => {
      const action = state.pendingDrawerAction;
      state.pendingDrawerAction = null;
      if (unsavedChangesModal) unsavedChangesModal.classList.add("is-hidden");
      state.drawerSnapshot = JSON.stringify(readDrawerFormState());
      syncDirtyIndicator();
      if (typeof action === "function") action();
    });
  }

  if (cancelDeleteBtn) cancelDeleteBtn.addEventListener("click", closeDeleteModal);
  if (deleteModal) {
    deleteModal.addEventListener("click", (evt) => {
      if (evt.target === deleteModal) closeDeleteModal();
    });
  }

  if (confirmDeleteBtn) {
    confirmDeleteBtn.addEventListener("click", async () => {
      const id = state.pendingDeleteId;
      if (!id || !canDelete()) return;
      confirmDeleteBtn.disabled = true;
      try {
        await apiJson(`/api/admin/enquiries/${id}`, {
          method: "DELETE",
          headers: { "X-CSRF-Token": state.csrfToken }
        });
        const deletedOpen = state.activeDetail && state.activeDetail.enquiry.id === id;
        closeDeleteModal();
        if (deletedOpen) forceCloseDrawer();
        setBanner(crmGlobalBanner, `Enquiry #${id} permanently deleted.`, "success");
        await loadDashboardData();
      } catch (error) {
        closeDeleteModal();
        if (!error.isAuthExpired) {
          setBanner(crmGlobalBanner, error.message || "Unable to delete enquiry.", "error");
        }
      } finally {
        confirmDeleteBtn.disabled = false;
      }
    });
  }

  if (openAddUserModalBtn) {
    openAddUserModalBtn.addEventListener("click", () => {
      if (!canManageUsers() || !addUserModal) return;
      if (addUserForm) addUserForm.reset();
      setBanner(addUserFeedback, "");
      addUserModal.classList.remove("is-hidden");
      if (addUserEmail) addUserEmail.focus();
    });
  }

  if (cancelAddUserBtn) {
    cancelAddUserBtn.addEventListener("click", () => {
      if (addUserModal) addUserModal.classList.add("is-hidden");
    });
  }

  if (addUserForm) {
    addUserForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (!canManageUsers() || !submitAddUserBtn) return;

      const email = addUserEmail ? addUserEmail.value.trim() : "";
      const displayName = addUserName ? addUserName.value.trim() : "";
      const role = addUserRole ? addUserRole.value : "viewer";

      if (!email) {
        setBanner(addUserFeedback, "Please enter a valid email address.", "error");
        return;
      }

      submitAddUserBtn.disabled = true;
      setBanner(addUserFeedback, "");
      try {
        await apiJson("/api/admin/users", {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "X-CSRF-Token": state.csrfToken
          },
          body: JSON.stringify({ email, display_name: displayName, role })
        });
        if (addUserModal) addUserModal.classList.add("is-hidden");
        setBanner(usersFeedbackBanner, `Authorized ${email} as ${ROLE_LABELS[role]}.`, "success");
        await loadUsers();
      } catch (error) {
        if (!error.isAuthExpired) {
          setBanner(addUserFeedback, error.message || "Unable to authorize user.", "error");
        }
      } finally {
        submitAddUserBtn.disabled = false;
      }
    });
  }

  if (cancelDeleteUserBtn) cancelDeleteUserBtn.addEventListener("click", closeDeleteUserModal);
  if (confirmDeleteUserBtn) {
    confirmDeleteUserBtn.addEventListener("click", async () => {
      const target = state.pendingDeleteUser;
      if (!target || !canManageUsers()) return;
      confirmDeleteUserBtn.disabled = true;
      try {
        await apiJson(`/api/admin/users/${target.id}`, {
          method: "DELETE",
          headers: { "X-CSRF-Token": state.csrfToken }
        });
        closeDeleteUserModal();
        setBanner(usersFeedbackBanner, `Removed ${target.email}.`, "success");
        await loadUsers();
      } catch (error) {
        closeDeleteUserModal();
        if (!error.isAuthExpired) {
          setBanner(usersFeedbackBanner, error.message || "Unable to remove team member.", "error");
        }
      } finally {
        confirmDeleteUserBtn.disabled = false;
      }
    });
  }

  if (cancelFollowupModalBtn) cancelFollowupModalBtn.addEventListener("click", closeFollowupModal);
  if (clearFollowupModalBtn) {
    clearFollowupModalBtn.addEventListener("click", async () => {
      if (!state.pendingFollowupId || !canEdit()) return;
      clearFollowupModalBtn.disabled = true;
      try {
        await apiJson(`/api/admin/enquiries/${state.pendingFollowupId}`, {
          method: "PATCH",
          headers: {
            "Content-Type": "application/json",
            "X-CSRF-Token": state.csrfToken
          },
          body: JSON.stringify({ follow_up_at: "" })
        });
        closeFollowupModal();
        setBanner(crmGlobalBanner, "Follow-up reminder cleared.", "success");
        await loadDashboardData();
      } catch (error) {
        if (!error.isAuthExpired) {
          setBanner(followupModalFeedback, error.message || "Unable to clear follow-up.", "error");
        }
      } finally {
        clearFollowupModalBtn.disabled = false;
      }
    });
  }

  if (followupModalForm) {
    followupModalForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (!state.pendingFollowupId || !canEdit() || !saveFollowupModalBtn) return;
      const dateVal = followupModalDate ? followupModalDate.value : "";
      if (!dateVal) {
        setBanner(followupModalFeedback, "Please choose a follow-up date.", "error");
        return;
      }
      saveFollowupModalBtn.disabled = true;
      try {
        await apiJson(`/api/admin/enquiries/${state.pendingFollowupId}`, {
          method: "PATCH",
          headers: {
            "Content-Type": "application/json",
            "X-CSRF-Token": state.csrfToken
          },
          body: JSON.stringify({ follow_up_at: dateVal })
        });
        closeFollowupModal();
        setBanner(crmGlobalBanner, `Follow-up scheduled for ${dateVal}.`, "success");
        await loadDashboardData();
      } catch (error) {
        if (!error.isAuthExpired) {
          setBanner(followupModalFeedback, error.message || "Unable to schedule follow-up.", "error");
        }
      } finally {
        saveFollowupModalBtn.disabled = false;
      }
    });
  }

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (unsavedChangesModal && !unsavedChangesModal.classList.contains("is-hidden")) {
      state.pendingDrawerAction = null;
      unsavedChangesModal.classList.add("is-hidden");
      return;
    }
    if (deleteModal && !deleteModal.classList.contains("is-hidden")) {
      closeDeleteModal();
      return;
    }
    if (addUserModal && !addUserModal.classList.contains("is-hidden")) {
      addUserModal.classList.add("is-hidden");
      return;
    }
    if (deleteUserModal && !deleteUserModal.classList.contains("is-hidden")) {
      closeDeleteUserModal();
      return;
    }
    if (followupModal && !followupModal.classList.contains("is-hidden")) {
      closeFollowupModal();
      return;
    }
    if (customerDrawer && !customerDrawer.classList.contains("is-hidden")) {
      requestCloseDrawer();
    }
  });

  checkExistingSession();
}
