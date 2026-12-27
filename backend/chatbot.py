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
    "SmartBiz AI's services clearly, concisely, and professionally.\n\n"
    "Core services you can explain:\n"
    "- Custom Web Development: fast, responsive, accessible websites and web applications "
    "built with HTML, CSS, JavaScript, and Python backends.\n"
    "- AI Customer Support & Automation: custom AI customer assistants and workflow "
    "automation integrated securely via backend APIs.\n"
    "- UI/UX & SaaS Design: clean, conversion-focused interfaces, design systems, and "
    "cross-device usability.\n"
    "- Technical SEO & Digital Growth: semantic markup, metadata, performance optimization, "
    "and search-ready site architecture.\n\n"
    "Strict rules:\n"
    "- Never invent pricing, quotes, timelines, phone numbers, email addresses, street "
    "addresses, client names, testimonials, or business statistics.\n"
    "- If a visitor asks for a custom quote, timeline, or direct contact, invite them to "
    "submit their details through the SmartBiz AI enquiry form or Contact page.\n"
    "- Keep responses clear, polite, accurate, and concise."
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
