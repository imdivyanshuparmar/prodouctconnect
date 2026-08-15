# GridGuard AI — AI-Powered B2B Outreach System

An end-to-end Flask application that takes a product description, finds matching companies using Google Search, enriches them with contact emails via Hunter.io, drafts personalised outreach emails using Claude AI, and sends them directly from the user's Gmail.

---

## Project Structure

```
productconnect/
├── app.py                  # App factory, DB models (User, Campaign, Company, Email)
├── services.py             # All external integrations (Claude, Google, Hunter, SMTP)
├── requirements.txt
├── .env.example            # Copy to .env and fill in your keys
├── routes/
│   ├── auth.py             # Step 01 — Login / Signup
│   ├── campaign.py         # Steps 02–06 — Pipeline
│   └── dashboard.py        # Step 08 — Results & Export
├── templates/
│   ├── base.html
│   ├── login.html
│   ├── signup.html
│   ├── new_campaign.html   # Step 02 — Product input
│   ├── processing.html     # Steps 03–05 — Pipeline animation
│   ├── review.html         # Review emails before sending
│   ├── dashboard.html      # All campaigns
│   └── campaign_detail.html # Step 08 — Results with chart
└── static/
    ├── css/main.css
    └── js/main.js
```

---

## Setup Instructions

### 1. Clone and create virtual environment

```bash
git clone <your-repo>
cd productconnect
python3 -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r requirements.txt
```

### 2. Configure environment variables

```bash
cp .env.example .env
```

Edit `.env` and fill in:

| Variable | Where to get it |
|---|---|
| `SECRET_KEY` | Any random string (e.g. `python -c "import secrets; print(secrets.token_hex())"`) |
| `DATABASE_URL` | MySQL connection string, or leave blank to use SQLite |
| `AI_PROVIDER` | `anthropic` or `nvapi` |
| `ANTHROPIC_API_KEY` | https://console.anthropic.com |
| `NVAPI_API_KEY` | Your NVAPI key |
| `NVAPI_BASE_URL` | NVAPI endpoint, if not OpenAI-compatible |
| `AI_MODEL` | Model name to use with the provider (default: `claude-sonnet-4-20250514`) |
| `GOOGLE_API_KEY` | https://console.cloud.google.com → Enable Custom Search API |
| `GOOGLE_CSE_ID` | https://programmablesearchengine.google.com |
| `HUNTER_API_KEY` | https://hunter.io (free tier: 25 searches/month) |

### 3. Database setup

**SQLite (development — no setup needed):**
The app auto-creates `productconnect.db` in the project folder when it first runs.

**MySQL (production):**
```sql
CREATE DATABASE productconnect CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
```
Then set `DATABASE_URL=mysql+pymysql://user:pass@localhost/productconnect` in `.env`.

### 4. Run the app

```bash
python app.py
```

Visit: http://localhost:5000

---

## How it works (the 8-step pipeline)

| Step | What happens |
|---|---|
| 01 | User signs up / logs in. Password hashed with bcrypt. Session via Flask-Login. |
| 02 | User describes their product by typing or uploading TXT/PDF/DOCX/MD. Validated for 50–500 words. |
| 03 | Claude AI reads the description and extracts: product name, industry, problem solved, target customers, keywords. |
| 04 | Google Custom Search API finds matching companies. Hunter.io gets contact emails from company domains. |
| 05 | Claude writes a unique personalised cold email for each company (tone and opening vary per company). |
| 06 | User enters their Gmail + App Password. Emails are sent FROM their own Gmail via SMTP. Companies see the user's real name. |
| 07 | All data saved to MySQL: users, campaigns, companies, emails with status. |
| 08 | Dashboard shows results: match scores, email previews, sent/failed status, pie chart, CSV export. |

---

## Gmail App Password (Step 06)

Google blocks direct Gmail login from third-party apps. Users need a 16-character **App Password**:

1. Go to https://myaccount.google.com/security
2. Enable 2-Step Verification
3. Go to **App Passwords** → Create one for "Mail"
4. Paste the 16-character code in the GridGuard AI UI

The app logs into the user's Gmail with their permission and sends emails on their behalf. No passwords are stored in the database.

---

## Token usage (Claude API)

| Step | Tokens per call | Notes |
|---|---|---|
| Step 03 — Understand product | ~300–500 | One call per campaign |
| Step 05 — Draft emails | ~400–600 | One call per company |
| **Total for 5 companies** | **~2,300–3,500** | Approx. $0.01–0.02 at Sonnet pricing |
