# SmartBiz AI

**SmartBiz AI** is a professional AI-powered digital services platform featuring a multi-page light-theme storefront, a Google Gemini customer assistant, persistent customer enquiry management, and a secure browser-based admin portal.

---

## 1. Project Overview

The **SmartBiz AI** web application combines a clean, responsive HTML/CSS/JavaScript frontend with a FastAPI + SQLite backend. Visitors can explore agency capabilities across dedicated pages, ask questions in real time through the Gemini-powered AI Customer Assistant, and submit project enquiries that are validated and stored securely for administrative review.

---

## 2. Features

- **Multi-Page Light-Theme Website:** Clean, SaaS-inspired design across `index.html`, `about.html`, `services.html`, and `contact.html` with responsive desktop, tablet, and mobile layouts.
- **Core Digital Services Showcase:** Covers Custom Web Development, AI Customer Support, Business Automation, UI/UX and SaaS Design, Technical SEO and Digital Growth, and Website Maintenance.
- **Google Gemini AI Customer Assistant:** Interactive chat widget on public pages backed by `POST /api/chat` and the official `google-genai` Python SDK (`gemini-3.5-flash-lite` / `gemini-helium`), keeping API keys strictly on the server.
- **Customer Enquiry System:** Validated enquiry forms on the homepage and Contact page backed by `POST /api/enquiries` and automatic SQLite persistence (`backend/smartbiz.db`).
- **Configurable WhatsApp Integration:** Optional click-to-chat button (`wa.me`) without hardcoded phone numbers.
- **First-Time Browser Admin Setup (`/admin-setup.html`):** One-time administrator account creation with PBKDF2-HMAC-SHA256 salted password hashing and automatic lockout (`409 Conflict`) once an admin exists.
- **Protected Admin Dashboard (`/admin.html`):** Authenticated portal with signed `HttpOnly` session cookies, CSRF token verification, enquiry summary counts (`Total`, `New`, `Reviewed`), search and status filtering, status updates, and confirmation-guarded deletion.
- **Basic On-Page SEO:** Semantic HTML5 landmarks, per-page meta descriptions, Open Graph tags, and clean heading hierarchy.

---

## 3. Technology Stack

- **Frontend:** HTML5, CSS3 (Flexbox, Grid, custom properties), Vanilla JavaScript (ES6+)
- **Backend:** Python 3.12+, FastAPI, Uvicorn
- **AI Integration:** Official Google GenAI Python SDK (`google-genai`)
- **Database:** SQLite (`sqlite3`, parameterized queries)
- **Configuration & Security:** `python-dotenv`, PBKDF2-HMAC-SHA256 password hashing, HMAC-SHA256 signed `HttpOnly` cookies, CSRF header validation

---

## 4. Project Folder Structure

```text
SmartBiz-AI/
├── .env.example                 # Environment variable template (no real secrets)
├── .gitignore                   # Excludes .env, *.db, __pycache__, virtualenvs, logs
├── README.md                    # Project documentation and setup guide
├── backend/
│   ├── app.py                   # FastAPI application, API routes, and static file serving
│   ├── auth.py                  # Password hashing, session tokens, CSRF, and setup logic
│   ├── chatbot.py               # Google Gemini customer assistant integration
│   ├── database.py              # SQLite schema initialization and parameterized CRUD helpers
│   └── requirements.txt         # Python dependencies
└── frontend/
    ├── index.html               # Home page
    ├── about.html               # Company mission, approach, and values
    ├── services.html            # Digital services catalog
    ├── contact.html             # Project enquiry form and direct channels
    ├── admin.html               # Admin login and enquiry management dashboard
    ├── admin-setup.html         # One-time initial admin account setup page
    ├── assets/                  # Media and static assets
    ├── css/
    │   └── style.css            # Responsive light-theme stylesheet
    └── js/
        ├── main.js              # Public navigation, AI chat widget, WhatsApp, and enquiry form
        ├── admin.js             # Admin authentication, search/filtering, status, and delete controls
        └── admin-setup.js       # First-time admin setup form logic
```

---

## 5. Installation Instructions

1. **Clone or download the repository** and open a terminal in the `SmartBiz-AI` project root.
2. *(Recommended)* **Create and activate a Python virtual environment:**
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   ```
   On macOS/Linux:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate
   ```
3. **Install backend dependencies:**
   ```bash
   pip install -r backend/requirements.txt
   ```

---

## 6. Configure the Local `.env` File

1. Copy `.env.example` to `.env` in the project root:
   - **Windows (PowerShell):**
     ```powershell
     Copy-Item .env.example .env
     ```
   - **macOS/Linux:**
     ```bash
     cp .env.example .env
     ```
2. Open `.env` and add your own local configuration:
   - `AI_API_KEY`: Your Google Gemini API key.
   - `AI_MODEL`: Recommended `gemini-3.5-flash-lite` or `gemini-helium`.
   - `SECRET_KEY`: A random string of at least 32 characters for signing admin session cookies (if left as the placeholder, the backend automatically generates and persists one in SQLite).
   - `ADMIN_USERNAME` and `ADMIN_PASSWORD_HASH`: Can be left blank if you want to create your admin account directly in the browser via `/admin-setup.html`.

---

## 7. Start the FastAPI Server

From the project root (`SmartBiz-AI`), start Uvicorn:

```bash
python -m uvicorn backend.app:app --host 127.0.0.1 --port 5000
```

FastAPI serves both the frontend pages and `/api/*` endpoints from the same origin (`http://127.0.0.1:5000`).

---

## 8. Access the Website & Admin Setup

- **Public Website:** `http://127.0.0.1:5000/`
  - About: `http://127.0.0.1:5000/about.html`
  - Services: `http://127.0.0.1:5000/services.html`
  - Contact: `http://127.0.0.1:5000/contact.html`
- **First-Time Admin Setup:** `http://127.0.0.1:5000/admin-setup.html`
  - Create your administrator username and password directly through the web form.
  - Once created, `/admin-setup.html` locks permanently and redirects you to the login page.
- **Admin Dashboard:** `http://127.0.0.1:5000/admin.html`
  - Sign in to view enquiry totals, search/filter customer enquiries, mark enquiries as reviewed, or delete entries.

---

## 9. Security Notes

- **Never commit `.env` or secrets:** Real API keys (`AI_API_KEY`), `SECRET_KEY`, admin passwords, and `ADMIN_PASSWORD_HASH` values belong strictly in your local `.env` or local database—never in `.env.example`, source files, or Git commits.
- **Never commit local databases (`*.db`):** Customer enquiries, admin password hashes, and generated keys stored in `backend/smartbiz.db` contain sensitive runtime data and must stay local.
- **Verify `.gitignore`:** `.gitignore` is configured to exclude `.env`, `.env.*` (except `.env.example`), `*.db`, `*.sqlite*`, `__pycache__/`, and virtual environments before uploading to GitHub.
