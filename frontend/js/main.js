/* ==========================================================================
   SmartBiz AI — Public Website Interactions
   ========================================================================== */

const EMAIL_PATTERN = /^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+$/;
const PHONE_ALLOWED_PATTERN = /^[0-9+\-()\s]{7,32}$/;

document.addEventListener("DOMContentLoaded", () => {
  initHeaderScroll();
  initMobileNav();
  initScrollReveal();
  initFaqAccordion();
  initServicePreselection();
  initChatWidget();
  initWhatsAppCta();
  initEnquiryForms();
  initCallbackForms();
  updateFooterYear();
});

function initHeaderScroll() {
  const header = document.getElementById("siteHeader");
  if (!header) return;

  const onScroll = () => {
    header.classList.toggle("is-scrolled", window.scrollY > 8);
  };

  window.addEventListener("scroll", onScroll, { passive: true });
  onScroll();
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

  nav.querySelectorAll("a, button").forEach((el) => {
    el.addEventListener("click", () => {
      if (window.innerWidth <= 768) {
        closeMenu();
      }
    });
  });

  window.addEventListener("resize", () => {
    if (window.innerWidth > 768) {
      closeMenu();
    }
  });
}

function initScrollReveal() {
  const items = document.querySelectorAll(".reveal-on-scroll");
  if (!items.length || !("IntersectionObserver" in window)) return;

  const prefersReduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (prefersReduced) return;

  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (entry.isIntersecting) {
          entry.target.classList.add("is-visible");
          observer.unobserve(entry.target);
        }
      });
    },
    { threshold: 0.1 }
  );

  items.forEach((el) => {
    el.classList.add("is-ready");
    observer.observe(el);
  });
}

function initFaqAccordion() {
  const container = document.querySelector("[data-faq-accordion]");
  if (!container) return;

  const buttons = container.querySelectorAll(".faq-question");
  buttons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const item = btn.closest(".faq-item");
      const answerId = btn.getAttribute("aria-controls");
      const answerEl = answerId ? document.getElementById(answerId) : null;
      if (!item || !answerEl) return;

      const isExpanded = btn.getAttribute("aria-expanded") === "true";
      btn.setAttribute("aria-expanded", String(!isExpanded));
      item.classList.toggle("is-open", !isExpanded);
      answerEl.hidden = isExpanded;
    });
  });
}

function initServicePreselection() {
  const params = new URLSearchParams(window.location.search);
  const requestedService = (params.get("service") || "").trim();
  if (!requestedService) return;

  const selectTargets = [
    document.getElementById("contactService"),
    document.getElementById("cbInlineService"),
    document.getElementById("cbModalService")
  ];

  selectTargets.forEach((selectEl) => {
    if (!selectEl) return;
    const match = Array.from(selectEl.options).find(
      (opt) => opt.value.toLowerCase() === requestedService.toLowerCase()
    );
    if (match) {
      selectEl.value = match.value;
    }
  });
}

function isValidEmail(email) {
  return Boolean(email && email.length <= 254 && !email.includes("..") && EMAIL_PATTERN.test(email));
}

function isValidPhone(rawPhone) {
  const trimmed = (rawPhone || "").trim();
  if (!trimmed) return false;
  const digits = trimmed.replace(/\D/g, "");
  return PHONE_ALLOWED_PATTERN.test(trimmed) && digits.length >= 7 && digits.length <= 15;
}

function clearFormErrors(form) {
  form.querySelectorAll(".field-error").forEach((el) => {
    el.textContent = "";
  });
  form.querySelectorAll(".is-invalid").forEach((el) => {
    el.classList.remove("is-invalid");
  });
}

function setFieldError(form, fieldName, message) {
  const input = form.querySelector(`[name="${fieldName}"]`);
  const errorEl = form.querySelector(`[data-error-for="${fieldName}"]`);
  if (input) input.classList.add("is-invalid");
  if (errorEl) errorEl.textContent = message;
}

function initChatWidget() {
  const panel = document.getElementById("chatPanel");
  const launcher = document.getElementById("chatLauncher");
  const closeBtn = document.getElementById("chatCloseBtn");
  const messagesEl = document.getElementById("chatMessages");
  const chatForm = document.getElementById("chatForm");
  const chatInput = document.getElementById("chatInput");
  const handoffBtn = document.getElementById("chatHandoffBtn");
  const submitBtn = chatForm ? chatForm.querySelector('button[type="submit"]') : null;
  const openTriggers = new Set([
    document.getElementById("navChatBtn"),
    document.getElementById("heroOpenChatBtn"),
    document.getElementById("ctaOpenChatBtn"),
    document.getElementById("footerChatBtn"),
    ...document.querySelectorAll("[data-open-chat]")
  ]);

  if (!panel || !launcher || !messagesEl || !chatForm || !chatInput) return;

  let isSending = false;

  const setOpen = (shouldOpen) => {
    panel.classList.toggle("is-open", shouldOpen);
    panel.setAttribute("aria-hidden", String(!shouldOpen));
    launcher.setAttribute("aria-expanded", String(shouldOpen));
    if (shouldOpen) {
      chatInput.focus();
    }
  };

  launcher.addEventListener("click", () => {
    setOpen(!panel.classList.contains("is-open"));
  });

  if (closeBtn) {
    closeBtn.addEventListener("click", () => setOpen(false));
  }

  openTriggers.forEach((btn) => {
    if (!btn) return;
    btn.addEventListener("click", () => {
      setOpen(true);
    });
  });

  if (handoffBtn) {
    handoffBtn.addEventListener("click", () => {
      setOpen(false);
      const onPageForm =
        document.getElementById("contactEnquiryForm") ||
        document.getElementById("homeEnquiryForm");
      if (onPageForm) {
        onPageForm.scrollIntoView({ behavior: "smooth", block: "center" });
        const nameField = onPageForm.querySelector('[name="name"]');
        if (nameField) {
          window.setTimeout(() => nameField.focus({ preventScroll: true }), 350);
        }
      } else {
        window.location.href = "contact.html#enquiry-section";
      }
    });
  }

  const appendInlineFormatted = (text, parent) => {
    const tokenRegex = /(\*\*[^*\n]+?\*\*|\*\S(?:[^*\n]*?\S)?\*|`[^`\n]+?`)/g;
    let lastIndex = 0;
    let match;

    while ((match = tokenRegex.exec(text)) !== null) {
      if (match.index > lastIndex) {
        parent.appendChild(document.createTextNode(text.slice(lastIndex, match.index)));
      }
      const token = match[0];
      if (token.startsWith("**") && token.endsWith("**") && token.length > 4) {
        const strong = document.createElement("strong");
        strong.textContent = token.slice(2, -2);
        parent.appendChild(strong);
      } else if (token.startsWith("*") && token.endsWith("*") && token.length > 2) {
        const em = document.createElement("em");
        em.textContent = token.slice(1, -1);
        parent.appendChild(em);
      } else if (token.startsWith("`") && token.endsWith("`") && token.length > 2) {
        const code = document.createElement("code");
        code.className = "chat-inline-code";
        code.textContent = token.slice(1, -1);
        parent.appendChild(code);
      } else {
        parent.appendChild(document.createTextNode(token));
      }
      lastIndex = tokenRegex.lastIndex;
    }

    if (lastIndex < text.length) {
      parent.appendChild(document.createTextNode(text.slice(lastIndex)));
    }
  };

  const buildFormattedMessageFragment = (rawText) => {
    const fragment = document.createDocumentFragment();
    const lines = String(rawText || "").replace(/\r\n?/g, "\n").split("\n");

    let paragraphLines = [];
    let activeList = null;
    let activeListType = "";

    const flushParagraph = () => {
      if (paragraphLines.length === 0) return;
      const p = document.createElement("p");
      appendInlineFormatted(paragraphLines.join(" "), p);
      fragment.appendChild(p);
      paragraphLines = [];
    };

    const flushList = () => {
      if (!activeList) return;
      fragment.appendChild(activeList);
      activeList = null;
      activeListType = "";
    };

    lines.forEach((line) => {
      const trimmed = line.trim();
      if (!trimmed) {
        flushParagraph();
        flushList();
        return;
      }

      const headingMatch = trimmed.match(/^#{1,4}\s+(.+)$/);
      if (headingMatch) {
        flushParagraph();
        flushList();
        const h = document.createElement("p");
        h.className = "chat-heading";
        appendInlineFormatted(headingMatch[1], h);
        fragment.appendChild(h);
        return;
      }

      const bulletMatch = line.match(/^\s*[-*•]\s+(.+)$/);
      if (bulletMatch) {
        flushParagraph();
        if (activeListType !== "ul") {
          flushList();
          activeList = document.createElement("ul");
          activeList.className = "chat-list";
          activeListType = "ul";
        }
        const li = document.createElement("li");
        appendInlineFormatted(bulletMatch[1].trim(), li);
        activeList.appendChild(li);
        return;
      }

      const orderedMatch = line.match(/^\s*\d+[.)]\s+(.+)$/);
      if (orderedMatch) {
        flushParagraph();
        if (activeListType !== "ol") {
          flushList();
          activeList = document.createElement("ol");
          activeList.className = "chat-list";
          activeListType = "ol";
        }
        const li = document.createElement("li");
        appendInlineFormatted(orderedMatch[1].trim(), li);
        activeList.appendChild(li);
        return;
      }

      flushList();
      paragraphLines.push(trimmed);
    });

    flushParagraph();
    flushList();
    return fragment;
  };

  const appendMessage = (text, sender, isError = false) => {
    const div = document.createElement("div");
    div.className = `chat-msg ${sender === "user" ? "chat-msg-user" : "chat-msg-bot"}`;
    if (isError) {
      div.style.backgroundColor = "#fef2f2";
      div.style.borderColor = "#fecaca";
      div.style.color = "#b91c1c";
      div.setAttribute("role", "alert");
      div.textContent = text;
    } else if (sender === "bot") {
      div.appendChild(buildFormattedMessageFragment(text));
    } else {
      div.textContent = text;
    }
    messagesEl.appendChild(div);
    messagesEl.scrollTop = messagesEl.scrollHeight;
    return div;
  };

  const setPendingState = (pending) => {
    isSending = pending;
    chatInput.disabled = pending;
    if (submitBtn) {
      submitBtn.disabled = pending;
      submitBtn.textContent = pending ? "..." : "Send";
    }
  };

  const handlePrompt = async (messageText) => {
    const trimmed = messageText.trim();
    if (!trimmed || isSending) return;

    appendMessage(trimmed, "user");
    chatInput.value = "";
    setPendingState(true);

    const statusBubble = appendMessage("Thinking...", "bot");

    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: trimmed })
      });

      const data = await response.json().catch(() => null);
      if (!response.ok) {
        const detail =
          data && typeof data.detail === "string" && data.detail.trim()
            ? data.detail
            : `Unable to reach the AI assistant (HTTP ${response.status}).`;
        throw new Error(detail);
      }

      if (!data || typeof data.reply !== "string" || !data.reply.trim()) {
        throw new Error("Received an invalid response from the AI assistant.");
      }

      statusBubble.remove();
      appendMessage(data.reply, "bot");
    } catch (error) {
      statusBubble.remove();
      const errorMessage =
        error instanceof TypeError
          ? "Connection error: unable to reach the SmartBiz AI server. Please try again shortly."
          : error.message || "Connection error: failed to get a response from the AI assistant.";
      appendMessage(errorMessage, "bot", true);
    } finally {
      setPendingState(false);
      if (panel.classList.contains("is-open")) {
        chatInput.focus();
      }
    }
  };

  chatForm.addEventListener("submit", (event) => {
    event.preventDefault();
    handlePrompt(chatInput.value);
  });

  document.querySelectorAll(".chip-btn").forEach((chip) => {
    chip.addEventListener("click", () => {
      const prompt = chip.getAttribute("data-prompt") || chip.textContent;
      handlePrompt(prompt);
    });
  });
}

function initWhatsAppCta() {
  const buttons = new Set([
    document.getElementById("whatsappCtaBtn"),
    ...document.querySelectorAll("[data-open-whatsapp]")
  ]);
  const fallbackEl = document.querySelector("[data-whatsapp-number]");
  const defaultNumber = fallbackEl
    ? (fallbackEl.getAttribute("data-whatsapp-number") || "").replace(/\D/g, "")
    : "";

  buttons.forEach((btn) => {
    if (!btn) return;
    btn.addEventListener("click", () => {
      const configuredNumber =
        (btn.getAttribute("data-whatsapp-number") || "").replace(/\D/g, "") || defaultNumber;
      const statusEl = document.getElementById("whatsappStatus");

      if (!configuredNumber) {
        if (statusEl) {
          statusEl.textContent = "WhatsApp channel will open once your business number is configured.";
        }
        return;
      }

      const selectedServiceEl =
        document.getElementById("contactService") || document.getElementById("homeService");
      const chosenService = selectedServiceEl ? selectedServiceEl.value.trim() : "";
      const greeting = chosenService
        ? `Hello SmartBiz AI, I would like to discuss ${chosenService}.`
        : "Hello SmartBiz AI, I would like to discuss a digital services project.";

      window.open(
        `https://wa.me/${configuredNumber}?text=${encodeURIComponent(greeting)}`,
        "_blank",
        "noopener,noreferrer"
      );
    });
  });
}

function initEnquiryForms() {
  const formConfigs = [
    { formId: "homeEnquiryForm", feedbackId: "homeFormFeedback" },
    { formId: "contactEnquiryForm", feedbackId: "contactFormFeedback" }
  ];

  formConfigs.forEach(({ formId, feedbackId }) => {
    const form = document.getElementById(formId);
    const feedback = document.getElementById(feedbackId);
    if (!form || !feedback) return;

    const submitBtn = form.querySelector('button[type="submit"]');
    const defaultBtnText = submitBtn ? submitBtn.textContent : "Submit Enquiry";

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (form.dataset.submitting === "true") return;

      clearFormErrors(form);
      feedback.className = "form-feedback";
      feedback.textContent = "";

      const name = (form.name.value || "").trim();
      const email = (form.email.value || "").trim();
      const phone = form.phone ? (form.phone.value || "").trim() : "";
      const company = form.company ? (form.company.value || "").trim() : "";
      const service = (form.service.value || "").trim();
      const preferredContact = form.preferred_contact
        ? (form.preferred_contact.value || "email").trim()
        : "email";
      const source = form.getAttribute("data-source") || "contact_form";
      const message = (form.message.value || "").trim();

      let hasErrors = false;
      if (name.length < 2) {
        setFieldError(form, "name", "Please enter your full name (at least 2 characters).");
        hasErrors = true;
      }
      if (!isValidEmail(email)) {
        setFieldError(form, "email", "Please enter a valid email address.");
        hasErrors = true;
      }
      if ((preferredContact === "phone" || preferredContact === "whatsapp") && !isValidPhone(phone)) {
        setFieldError(
          form,
          "phone",
          "Enter a valid international phone number (7–15 digits) for Phone or WhatsApp contact."
        );
        hasErrors = true;
      } else if (phone && !isValidPhone(phone)) {
        setFieldError(form, "phone", "Phone number must contain 7–15 digits.");
        hasErrors = true;
      }
      if (!service) {
        setFieldError(form, "service", "Please select the service you need.");
        hasErrors = true;
      }
      if (message.length < 5) {
        setFieldError(form, "message", "Please share a brief project description (at least 5 characters).");
        hasErrors = true;
      } else if (message.length > 3000) {
        setFieldError(form, "message", "Project description must stay under 3,000 characters.");
        hasErrors = true;
      }

      if (hasErrors) {
        feedback.classList.add("is-error");
        feedback.textContent = "Please review the highlighted fields before submitting.";
        return;
      }

      form.dataset.submitting = "true";
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = "Sending Enquiry...";
      }

      try {
        const response = await fetch("/api/enquiries", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name,
            email,
            phone,
            company,
            preferred_contact: preferredContact,
            service,
            source,
            message
          })
        });

        const data = await response.json().catch(() => null);
        if (!response.ok) {
          let errorMessage = `Unable to submit your enquiry (HTTP ${response.status}).`;
          if (data && typeof data.detail === "string" && data.detail.trim()) {
            errorMessage = data.detail;
          } else if (data && Array.isArray(data.detail) && data.detail.length > 0 && data.detail[0].msg) {
            errorMessage = String(data.detail[0].msg).replace(/^Value error,\s*/i, "");
          }
          throw new Error(errorMessage);
        }

        const successMessage =
          (data && typeof data.message === "string" && data.message) ||
          "Thank you! Your enquiry has been received by SmartBiz AI.";
        const refId = data && data.id ? ` (Reference #${data.id})` : "";
        feedback.classList.add("is-success");
        feedback.textContent = `${successMessage}${refId}`;
        form.reset();
      } catch (error) {
        feedback.classList.add("is-error");
        feedback.textContent =
          error instanceof TypeError
            ? "Connection error: unable to reach the SmartBiz AI server. Please try again later."
            : error.message || "Unable to submit your enquiry right now.";
      } finally {
        form.dataset.submitting = "false";
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.textContent = defaultBtnText;
        }
      }
    });
  });
}

function initCallbackForms() {
  const modal = document.getElementById("callbackModal");
  const closeBtn = document.getElementById("callbackCloseBtn");

  const openModal = () => {
    if (!modal) return;
    modal.classList.remove("is-hidden");
    const firstInput = modal.querySelector('[name="name"]');
    if (firstInput) firstInput.focus();
  };

  const closeModal = () => {
    if (!modal) return;
    modal.classList.add("is-hidden");
  };

  document.querySelectorAll("[data-open-callback]").forEach((trigger) => {
    trigger.addEventListener("click", openModal);
  });

  if (closeBtn) closeBtn.addEventListener("click", closeModal);
  if (modal) {
    modal.addEventListener("click", (event) => {
      if (event.target === modal) closeModal();
    });
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !modal.classList.contains("is-hidden")) {
        closeModal();
      }
    });
  }

  document.querySelectorAll("[data-callback-form]").forEach((form) => {
    const feedback = form.querySelector(".form-feedback");
    const submitBtn = form.querySelector('button[type="submit"]');
    const defaultBtnText = submitBtn ? submitBtn.textContent : "Request Callback";

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      if (form.dataset.submitting === "true") return;

      clearFormErrors(form);
      if (feedback) {
        feedback.className = "form-feedback";
        feedback.textContent = "";
      }

      const name = (form.name.value || "").trim();
      const phone = (form.phone.value || "").trim();
      const company = form.company ? (form.company.value || "").trim() : "";
      const email = form.email ? (form.email.value || "").trim() : "";
      const preferredTime = form.preferred_time ? (form.preferred_time.value || "").trim() : "";
      const preferredContact = form.preferred_contact
        ? (form.preferred_contact.value || "phone").trim()
        : "phone";
      const service = form.service ? (form.service.value || "Callback Request").trim() : "Callback Request";

      let hasErrors = false;
      if (name.length < 2) {
        setFieldError(form, "name", "Please enter your full name (at least 2 characters).");
        hasErrors = true;
      }
      if (!isValidPhone(phone)) {
        setFieldError(form, "phone", "Please enter a valid international phone number (7–15 digits).");
        hasErrors = true;
      }
      if (email && !isValidEmail(email)) {
        setFieldError(form, "email", "Please enter a valid email address or leave blank.");
        hasErrors = true;
      }

      if (hasErrors) {
        if (feedback) {
          feedback.classList.add("is-error");
          feedback.textContent = "Please check the highlighted callback details.";
        }
        return;
      }

      form.dataset.submitting = "true";
      if (submitBtn) {
        submitBtn.disabled = true;
        submitBtn.textContent = "Requesting...";
      }

      try {
        const response = await fetch("/api/callbacks", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name,
            phone,
            company,
            email,
            preferred_time: preferredTime,
            preferred_contact: preferredContact,
            service
          })
        });

        const data = await response.json().catch(() => null);
        if (!response.ok) {
          let detail = `Unable to schedule callback (HTTP ${response.status}).`;
          if (data && typeof data.detail === "string" && data.detail.trim()) {
            detail = data.detail;
          } else if (data && Array.isArray(data.detail) && data.detail[0] && data.detail[0].msg) {
            detail = String(data.detail[0].msg).replace(/^Value error,\s*/i, "");
          }
          throw new Error(detail);
        }

        const msg =
          (data && typeof data.message === "string" && data.message) ||
          "Callback request received! Our team will reach out via your preferred channel.";
        const refId = data && data.id ? ` (Reference #${data.id})` : "";
        if (feedback) {
          feedback.classList.add("is-success");
          feedback.textContent = `${msg}${refId}`;
        }
        form.reset();
      } catch (error) {
        if (feedback) {
          feedback.classList.add("is-error");
          feedback.textContent =
            error instanceof TypeError
              ? "Connection error: unable to reach the SmartBiz AI server."
              : error.message || "Unable to schedule callback right now.";
        }
      } finally {
        form.dataset.submitting = "false";
        if (submitBtn) {
          submitBtn.disabled = false;
          submitBtn.textContent = defaultBtnText;
        }
      }
    });
  });
}

function updateFooterYear() {
  const yearEl = document.getElementById("currentYear");
  if (yearEl) {
    yearEl.textContent = String(new Date().getFullYear());
  }
}
