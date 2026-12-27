"""SmartBiz AI — Google Gemini customer assistant integration."""

import logging
import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai

logger = logging.getLogger(__name__)

ROOT_DIR = Path(__file__).resolve().parent.parent
ENV_PATH = ROOT_DIR / ".env"
DEFAULT_MODEL = "gemini-helium"
DEPRECATED_MODEL_PREFIXES = ("gemini-1.5-", "gemini-2.0-", "gemini-2.5-")

SYSTEM_INSTRUCTION = (
    "You are the official AI Customer Assistant for SmartBiz AI, a professional "
    "digital services agency. Your role is to help prospective clients understand "
    "SmartBiz AI's six core services clearly, concisely, and professionally.\n\n"
    "Core services offered by SmartBiz AI:\n"
    "1. Custom Web Development: responsive company websites and custom web "
    "applications built with semantic HTML5, modern CSS, JavaScript, and dependable "
    "Python/FastAPI backends, including REST APIs and validated lead capture.\n"
    "2. AI Customer Support: intelligent, brand-aligned AI customer assistants "
    "powered by server-side Gemini APIs with tailored instructions, secure key "
    "management, and seamless enquiry handoff.\n"
    "3. Business Automation: practical workflow automation connecting customer "
    "enquiries, automated lead intake and routing, notifications, messaging hooks, "
    "and internal admin dashboards.\n"
    "4. UI/UX and SaaS Design: clean, high-trust light-theme interfaces engineered "
    "for readability, accessible contrast, SaaS visual hierarchy, reusable "
    "components, and smooth cross-device usability.\n"
    "5. Technical SEO and Digital Growth: search-ready foundations combining "
    "semantic HTML, canonical and social metadata, clean URLs, sitemaps, structured "
    "headings, and performance-focused page delivery.\n"
    "6. Website Maintenance: dependable ongoing updates, frontend and backend "
    "dependency hygiene, security and configuration reviews, technical health "
    "checks, and UI or content refinements.\n\n"
    "Response guidelines:\n"
    "- When a visitor asks about all services or what SmartBiz AI offers, list all "
    "six services clearly by exact name with a concise description.\n"
    "- Use clean formatting (short paragraphs, bold service titles, and bullet or "
    "numbered lists) and keep answers concise, helpful, and business-focused.\n"
    "- When appropriate, invite interested visitors to share their requirements "
    "via the SmartBiz AI enquiry form on the Contact page or connect directly using "
    "the WhatsApp option on the website.\n\n"
    "Strict rules:\n"
    "- Never invent prices, quotes, guarantees, delivery timelines, phone numbers, "
    "email addresses, street addresses, client names, testimonials, or business "
    "statistics.\n"
    "- Never mention internships, students, colleges, academic projects, or "
    "submissions.\n"
    "- Rely only on the verified SmartBiz AI capabilities above."
)


class ChatbotConfigError(RuntimeError):
    """Raised when required AI configuration is missing."""


class ChatbotServiceError(RuntimeError):
    """Raised when the Gemini API call fails."""


def _load_config() -> tuple[str, str]:
    """Load API key and model name from the project root .env file."""
    load_dotenv(dotenv_path=ENV_PATH)

    api_key = (os.getenv("AI_API_KEY") or "").strip()
    if not api_key or api_key.startswith("your_"):
        raise ChatbotConfigError(
            "AI assistant is not configured. Set AI_API_KEY in the root .env file."
        )

    model = (os.getenv("AI_MODEL") or "").strip() or DEFAULT_MODEL
    normalized_model = model.removeprefix("models/")
    if normalized_model.startswith(DEPRECATED_MODEL_PREFIXES):
        logger.warning(
            "Configured AI_MODEL '%s' is deprecated; substituting '%s'.",
            model,
            DEFAULT_MODEL,
        )
        model = DEFAULT_MODEL
    return api_key, model


def generate_reply(user_message: str) -> str:
    """Send a user message to Gemini and return the generated assistant reply."""
    cleaned = (user_message or "").strip()
    if not cleaned:
        raise ValueError("Message cannot be empty.")

    api_key, model = _load_config()

    try:
        with genai.Client(api_key=api_key) as client:
            interaction = client.interactions.create(
                model=model,
                system_instruction=SYSTEM_INSTRUCTION,
                input=cleaned,
                store=False,
            )
    except ChatbotConfigError:
        raise
    except Exception as exc:
        logger.error("Gemini API request failed (%s)", type(exc).__name__)
        raise ChatbotServiceError(
            "The AI assistant could not process your request right now. Please try again shortly."
        ) from exc

    reply = (getattr(interaction, "output_text", None) or "").strip()
    if not reply:
        logger.warning("Gemini API returned an empty output_text response.")
        raise ChatbotServiceError(
            "The AI assistant returned an empty response. Please try rephrasing your question."
        )

    return reply
