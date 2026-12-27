/* ==========================================================================
   SmartBiz AI — Homepage Interactions
   ========================================================================== */

document.addEventListener("DOMContentLoaded", () => {
  initHeaderScroll();
  initMobileNav();
  initScrollReveal();
  initChatWidget();
  initWhatsAppCta();
  initEnquiryForms();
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

  nav.querySelectorAll("a").forEach((link) => {
    link.addEventListener("click", closeMenu);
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
    { threshold: 0.12 }
  );

  items.forEach((el) => {
    el.classList.add("is-ready");
    observer.observe(el);
  });
}

function initChatWidget() {
  const panel = document.getElementById("chatPanel");
  const launcher = document.getElementById("chatLauncher");
  const closeBtn = document.getElementById("chatCloseBtn");
  const messagesEl = document.getElementById("chatMessages");
  const chatForm = document.getElementById("chatForm");
  const chatInput = document.getElementById("chatInput");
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
      const nav = document.getElementById("primaryNav");
      const toggleBtn = document.getElementById("navToggle");
      if (nav && nav.classList.contains("is-open")) {
        nav.classList.remove("is-open");
        if (toggleBtn) toggleBtn.setAttribute("aria-expanded", "false");
      }
      setOpen(true);
    });
  });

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

      let data = null;
      try {
        data = await response.json();
      } catch {
        data = null;
      }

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
          ? "Connection error: unable to reach the SmartBiz AI server. Ensure the FastAPI backend is running."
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
  const btn = document.getElementById("whatsappCtaBtn");
  const statusEl = document.getElementById("whatsappStatus");
  if (!btn) return;

  btn.addEventListener("click", () => {
    const configuredNumber = (btn.getAttribute("data-whatsapp-number") || "").replace(/\D/g, "");
    if (!configuredNumber) {
      if (statusEl) {
        statusEl.textContent = "WhatsApp channel will open automatically once your business number is configured in environment settings.";
      }
      return;
    }

    const message = encodeURIComponent("Hello SmartBiz AI, I would like to discuss a digital services project.");
    window.open(`https://wa.me/${configuredNumber}?text=${message}`, "_blank", "noopener,noreferrer");
  });
}

function initEnquiryForms() {
  const formConfigs = [
    { formId: "homeEnquiryForm", feedbackId: "homeFormFeedback" },
    { formId: "contactEnquiryForm", feedbackId: "contactFormFeedback" }
  ];

  const preselectedService = new URLSearchParams(window.location.search).get("service");

  formConfigs.forEach(({ formId, feedbackId }) => {
    const form = document.getElementById(formId);
    const feedback = document.getElementById(feedbackId);
    if (!form || !feedback) return;

    if (preselectedService && form.service) {
      const matchingOption = Array.from(form.service.options).find(
        (opt) => opt.value.toLowerCase() === preselectedService.toLowerCase()
      );
      if (matchingOption) {
        form.service.value = matchingOption.value;
      }
    }

    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      feedback.className = "form-feedback";
      feedback.textContent = "";

      const name = form.name.value.trim();
      const email = form.email.value.trim();
      const service = form.service.value.trim();
      const message = form.message.value.trim();

      if (!name || !email || !service || !message) {
        feedback.classList.add("is-error");
        feedback.textContent = "Please complete all fields before submitting your enquiry.";
        return;
      }

      const emailValid = /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email);
      if (!emailValid) {
        feedback.classList.add("is-error");
        feedback.textContent = "Please enter a valid business email address.";
        return;
      }

      if (message.length < 5) {
        feedback.classList.add("is-error");
        feedback.textContent = "Please enter a brief project summary (at least 5 characters).";
        return;
      }

      if (message.length > 3000) {
        feedback.classList.add("is-error");
        feedback.textContent = "Message is too long. Please keep it under 3,000 characters.";
        return;
      }

      const submitBtn = form.querySelector('button[type="submit"]');
      if (submitBtn) submitBtn.disabled = true;

      try {
        const response = await fetch("/api/enquiries", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name, email, service, message })
        });

        let data = null;
        try {
          data = await response.json();
        } catch {
          data = null;
        }

        if (!response.ok) {
          let errorDetail = `Unable to submit enquiry (HTTP ${response.status}).`;
          if (data && typeof data.detail === "string" && data.detail.trim()) {
            errorDetail = data.detail;
          } else if (data && Array.isArray(data.detail) && data.detail.length > 0) {
            const firstIssue = data.detail[0];
            if (firstIssue && typeof firstIssue.msg === "string") {
              errorDetail = firstIssue.msg.replace(/^Value error,\s*/i, "");
            }
          }
          throw new Error(errorDetail);
        }

        feedback.classList.add("is-success");
        feedback.textContent =
          (data && typeof data.message === "string" && data.message) ||
          "Thank you! Your enquiry has been received by SmartBiz AI.";
        form.reset();
      } catch (error) {
        if (error instanceof TypeError) {
          feedback.classList.add("is-error");
          feedback.textContent =
            "Connection error: unable to reach the SmartBiz AI server. Please ensure the backend is running.";
        } else {
          feedback.classList.add("is-error");
          feedback.textContent =
            error.message || "Unable to submit your enquiry right now. Please try again later.";
        }
      } finally {
        if (submitBtn) submitBtn.disabled = false;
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
