"""
services.py — All external integrations for GridGuard AI
===========================================================
Step 02 — File parsing (TXT, PDF, DOCX, MD)
Step 03 — Claude AI: understand product
Step 04 — Google Custom Search + Hunter.io: find companies
Step 05 — Claude AI: draft personalised emails
Step 06 — Gmail SMTP: send emails
"""

import os
import json
import smtplib
import re
import base64
import html as html_lib
from urllib.parse import parse_qs, unquote, urlparse
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime

import requests
import pdfplumber
from docx import Document
import anthropic
from anthropic import AnthropicError, BadRequestError

AI_PROVIDER = os.getenv("AI_PROVIDER", "anthropic").strip().lower()
AI_MODEL = os.getenv("AI_MODEL", "claude-sonnet-4-20250514")
NVAPI_BASE_URL = os.getenv("NVAPI_BASE_URL", "https://api.openai.com/v1/chat/completions")
SEARCH_PROVIDER = os.getenv("SEARCH_PROVIDER", "auto").strip().lower()
DEFAULT_SENDER_NAME = os.getenv("DEFAULT_SENDER_NAME", "Krupa Thakkar")
DEFAULT_SENDER_COMPANY = os.getenv("DEFAULT_SENDER_COMPANY", "")
AI_TOKEN_USAGE = 0

# ── Step 02 — File Parsing ────────────────────────────────────────────────────

ALLOWED_EXTENSIONS = {"txt", "pdf", "docx", "md"}
MIN_WORDS = 50
MAX_WORDS = 500


def allowed_file(filename: str) -> bool:
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS


def extract_text_from_file(filepath: str) -> str:
    """Extract plain text from TXT, MD, PDF, or DOCX file."""
    ext = filepath.rsplit(".", 1)[-1].lower()

    if ext in ("txt", "md"):
        with open(filepath, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()

    elif ext == "pdf":
        text_parts = []
        with pdfplumber.open(filepath) as pdf:
            for page in pdf.pages:
                t = page.extract_text()
                if t:
                    text_parts.append(t)
        return "\n".join(text_parts)

    elif ext == "docx":
        doc = Document(filepath)
        return "\n".join(p.text for p in doc.paragraphs if p.text.strip())

    raise ValueError(f"Unsupported file type: .{ext}")


def validate_description(text: str) -> tuple[bool, str]:
    """Return (is_valid, error_message). Trims if too long."""
    words = text.split()
    if len(words) < MIN_WORDS:
        return False, f"Description is too short ({len(words)} words). Please add more detail (minimum {MIN_WORDS} words)."
    return True, ""


def trim_description(text: str) -> str:
    words = text.split()
    if len(words) > MAX_WORDS:
        return " ".join(words[:MAX_WORDS])
    return text


def reset_ai_token_usage():
    global AI_TOKEN_USAGE
    AI_TOKEN_USAGE = 0


def get_ai_token_usage() -> int:
    return AI_TOKEN_USAGE


def _record_ai_token_usage(input_tokens=0, output_tokens=0, total_tokens=None):
    global AI_TOKEN_USAGE
    if total_tokens is None:
        total_tokens = (input_tokens or 0) + (output_tokens or 0)
    AI_TOKEN_USAGE += int(total_tokens or 0)


def _call_ai(prompt: str, max_tokens: int) -> str:
    if AI_PROVIDER == "anthropic":
        client = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))

        try:
            message = client.messages.create(
                model=AI_MODEL,
                max_tokens=max_tokens,
                messages=[{"role": "user", "content": prompt}]
            )
        except BadRequestError as e:
            raise RuntimeError(
                "AI provider rejected the request. Please verify your Anthropic API key and account status; your organization may be disabled."
            ) from e
        except AnthropicError as e:
            raise RuntimeError(
                f"AI provider error: {e}. Please verify your Anthropic API key and account status."
            ) from e

        usage = getattr(message, "usage", None)
        if usage:
            _record_ai_token_usage(
                input_tokens=getattr(usage, "input_tokens", 0),
                output_tokens=getattr(usage, "output_tokens", 0),
            )
        else:
            _record_ai_token_usage(total_tokens=max(1, len(prompt) // 4) + max_tokens)
        return message.content[0].text.strip()

    if AI_PROVIDER in ("nvapi", "openai"):
        api_key = os.getenv("NVAPI_API_KEY") if AI_PROVIDER == "nvapi" else os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise RuntimeError(
                f"Missing API key for provider '{AI_PROVIDER}'. Set NVAPI_API_KEY or OPENAI_API_KEY in your .env file."
            )

        url = NVAPI_BASE_URL if AI_PROVIDER == "nvapi" else os.getenv("OPENAI_API_BASE_URL", "https://api.openai.com/v1/chat/completions")
        
        # NVIDIA uses Authorization header; OpenAI uses Bearer token
        if AI_PROVIDER == "nvapi":
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            }
        else:
            headers = {
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json"
            }
        
        payload = {
            "model": AI_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "temperature": 0.2
        }

        response = requests.post(url, headers=headers, json=payload, timeout=60)
        if response.status_code >= 400:
            raise RuntimeError(
                f"AI provider returned {response.status_code}: {response.text}"
            )

        data = response.json()
        usage = data.get("usage") if isinstance(data, dict) else None
        if usage:
            _record_ai_token_usage(
                input_tokens=usage.get("prompt_tokens", 0),
                output_tokens=usage.get("completion_tokens", 0),
                total_tokens=usage.get("total_tokens"),
            )
        else:
            _record_ai_token_usage(total_tokens=max(1, len(prompt) // 4) + max_tokens)
        choice = None
        if isinstance(data, dict) and data.get("choices"):
            choice = data["choices"][0]
        if not choice:
            raise RuntimeError("AI provider returned an unexpected response format.")

        content = None
        if isinstance(choice, dict):
            content = choice.get("message", {}).get("content") if choice.get("message") else None
            if content is None:
                content = choice.get("text")
        if not content:
            raise RuntimeError("AI provider returned an empty response.")

        return content.strip()

    raise RuntimeError(f"Unsupported AI_PROVIDER '{AI_PROVIDER}'. Set AI_PROVIDER=anthropic or AI_PROVIDER=nvapi.")


# ── Step 03 — Claude: Understand Product ─────────────────────────────────────

def ai_understand_product(description: str) -> dict:
    """
    Send product description to Claude.
    Returns dict: {product_name, industry, problem_solved, target_customers, keywords}
    Token usage: ~300–500 tokens.
    """
    prompt = f"""Analyse this product description and extract structured information.

Product description:
\"\"\"
{description}
\"\"\"

Respond ONLY with a valid JSON object — no markdown, no explanation — with these exact keys:
{{
  "product_name": "short name or label for this product",
  "industry": "primary industry this product targets",
  "problem_solved": "one sentence: the core problem this product solves",
  "target_customers": "types of companies or roles that would buy this",
  "keywords": ["keyword1", "keyword2", "keyword3", "keyword4", "keyword5"]
}}"""

    raw = _call_ai(prompt, max_tokens=600)
    raw = re.sub(r"^```(?:json)?\s*", "", raw)
    raw = re.sub(r"\s*```$", "", raw)
    return json.loads(raw)


# ── Step 04 — Google Search + Hunter.io ──────────────────────────────────────

def search_companies(product_summary: dict, num_results: int = 10) -> list[dict]:
    """
    Search for companies relevant to the product.
    Returns list of {name, url, description}.
    """
    keywords_list = [str(k).strip() for k in product_summary.get("keywords", [])[:3] if str(k).strip()]
    keywords   = " ".join(keywords_list)
    industry   = product_summary.get("industry", "")
    target     = product_summary.get("target_customers", "")
    quoted_keywords = " ".join(f'"{keyword}"' for keyword in keywords_list[:2])
    query      = f"{quoted_keywords or keywords} {industry} companies SaaS platform {target}".strip()

    if SEARCH_PROVIDER == "ai":
        return _search_companies_ai_fallback(product_summary, query, num_results)

    if SEARCH_PROVIDER == "bing":
        return _search_companies_bing(query, num_results)

    if SEARCH_PROVIDER not in ("auto", "google"):
        raise RuntimeError("Unsupported SEARCH_PROVIDER. Set SEARCH_PROVIDER=auto, google, ai, or bing.")

    try:
        return _search_companies_google(query, num_results)
    except RuntimeError as e:
        if SEARCH_PROVIDER == "google" or "403 Forbidden" not in str(e):
            raise
        try:
            return _search_companies_ai_fallback(product_summary, query, num_results)
        except RuntimeError:
            try:
                return _search_companies_bing(query, num_results)
            except RuntimeError as fallback_error:
                raise RuntimeError(f"{e} Fallback search also failed: {fallback_error}") from fallback_error


def _search_companies_google(query: str, num_results: int = 10) -> list[dict]:
    """Search Google Custom Search for companies relevant to the product."""
    google_key = os.getenv("GOOGLE_API_KEY")
    cse_id     = os.getenv("GOOGLE_CSE_ID")
    if not google_key or not cse_id:
        raise RuntimeError(
            "Google Custom Search is not configured. Set GOOGLE_API_KEY and GOOGLE_CSE_ID in your .env file."
        )

    url = "https://www.googleapis.com/customsearch/v1"
    params = {
        "key": google_key,
        "cx":  cse_id,
        "q":   query,
        "num": min(num_results, 10)
    }
    resp  = requests.get(url, params=params, timeout=10)
    try:
        resp.raise_for_status()
    except requests.HTTPError as e:
        details = _google_error_message(resp)
        if resp.status_code == 403:
            raise RuntimeError(
                "Google Custom Search returned 403 Forbidden. "
                "In Google Cloud Console, open APIs & Services > Credentials, edit this API key, "
                "and make sure API restrictions allow the Custom Search API. Also verify the Custom Search API "
                "is enabled, billing/quota is available, any app restrictions allow local development, "
                "and GOOGLE_CSE_ID is correct."
                f"{details}"
            ) from e
        raise RuntimeError(f"Google Custom Search returned {resp.status_code}.{details}") from e
    items = resp.json().get("items", [])

    companies = []
    for item in items:
        link = item.get("link", "")
        domain = _extract_domain(link)
        companies.append({
            "name":        item.get("title", domain),
            "url":         link,
            "description": item.get("snippet", ""),
            "domain":      domain,
            "email":       None,
        })
    return companies


def _search_companies_bing(query: str, num_results: int = 10) -> list[dict]:
    """Fallback web search using Bing's HTML results."""
    resp = requests.get(
        "https://www.bing.com/search",
        params={"q": query},
        headers={"User-Agent": "Mozilla/5.0"},
        timeout=15,
    )
    try:
        resp.raise_for_status()
    except requests.HTTPError as e:
        raise RuntimeError(f"Bing fallback search returned {resp.status_code}.") from e

    matches = re.findall(
        r'<li[^>]+class="[^"]*b_algo[^"]*"[^>]*>.*?<h2[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>.*?</h2>(.*?)(?=<li[^>]+class="[^"]*b_algo|\Z)',
        resp.text,
        flags=re.IGNORECASE | re.DOTALL,
    )

    companies = []
    seen_domains = set()
    for raw_link, raw_title, result_block in matches:
        link = _clean_bing_url(html_lib.unescape(raw_link))
        domain = _extract_domain(link)
        if not link or not domain or domain in seen_domains or domain.endswith("bing.com"):
            continue

        snippet_match = re.search(r"<p[^>]*>(.*?)</p>", result_block, flags=re.IGNORECASE | re.DOTALL)
        snippet_html = snippet_match.group(1) if snippet_match else ""

        seen_domains.add(domain)
        companies.append({
            "name": _clean_html_text(raw_title) or domain,
            "url": link,
            "description": _clean_html_text(snippet_html),
            "domain": domain,
            "email": None,
        })
        if len(companies) >= num_results:
            break

    if not companies:
        raise RuntimeError("Bing fallback did not return any results.")
    return companies


def _search_companies_ai_fallback(product_summary: dict, query: str, num_results: int = 10) -> list[dict]:
    """Use the configured AI provider to suggest prospect companies when web search is blocked."""
    prompt = f"""Suggest {num_results} real companies that could be good B2B prospects for this product.

Product summary:
{json.dumps(product_summary, ensure_ascii=False)}

Search intent:
{query}

Respond ONLY with a valid JSON array. Each item must have:
- name: company name
- url: official website URL
- description: one short sentence explaining why the company is relevant

Use real companies and official website URLs. Do not include markdown."""

    try:
        raw = _call_ai(prompt, max_tokens=900)
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
        items = json.loads(raw)
    except Exception as e:
        raise RuntimeError(f"AI fallback could not suggest companies: {e}") from e

    companies = []
    seen_domains = set()
    for item in items if isinstance(items, list) else []:
        link = str(item.get("url", "")).strip()
        if link and not link.startswith(("http://", "https://")):
            link = f"https://{link}"
        domain = _extract_domain(link)
        if not link or not domain or domain in seen_domains:
            continue
        seen_domains.add(domain)
        companies.append({
            "name": str(item.get("name") or domain).strip(),
            "url": link,
            "description": str(item.get("description") or "").strip(),
            "domain": domain,
            "email": None,
        })
        if len(companies) >= num_results:
            break

    if not companies:
        raise RuntimeError("AI fallback did not return usable company results.")
    return companies


def _google_error_message(resp: requests.Response) -> str:
    """Return a concise Google API error detail, if one is present."""
    try:
        error = resp.json().get("error", {})
    except ValueError:
        return ""

    message = error.get("message")
    reason = ""
    errors = error.get("errors") or []
    if errors and isinstance(errors[0], dict):
        reason = errors[0].get("reason") or ""

    parts = []
    if message:
        parts.append(message)
    if reason and reason not in parts:
        parts.append(reason)

    return f" Google said: {'; '.join(parts)}." if parts else ""


def _clean_bing_url(url: str) -> str:
    parsed = urlparse(url)
    if not parsed.netloc.endswith("bing.com"):
        return url

    encoded = parse_qs(parsed.query).get("u", [""])[0]
    if not encoded:
        return url

    if encoded.startswith("a1"):
        encoded = encoded[2:]

    try:
        padded = encoded + "=" * (-len(encoded) % 4)
        decoded = base64.urlsafe_b64decode(padded).decode("utf-8", errors="ignore")
    except Exception:
        decoded = unquote(encoded)

    return decoded if decoded.startswith(("http://", "https://")) else url


def _clean_html_text(value: str) -> str:
    text = re.sub(r"<[^>]+>", " ", value)
    text = html_lib.unescape(text)
    return re.sub(r"\s+", " ", text).strip()


def _extract_domain(url: str) -> str:
    """Extract bare domain from a URL."""
    url = re.sub(r"https?://", "", url)
    return url.split("/")[0]


def get_company_email(domain: str) -> str | None:
    """Use Hunter.io to find a contact email for a domain."""
    hunter_key = os.getenv("HUNTER_API_KEY")
    if not hunter_key:
        return None
    try:
        resp = requests.get(
            "https://api.hunter.io/v2/domain-search",
            params={"domain": domain, "api_key": hunter_key},
            timeout=8
        )
        data = resp.json().get("data", {})
        emails = data.get("emails", [])
        if emails:
            # Prefer decision-maker titles
            for e in emails:
                position = (e.get("position") or "").lower()
                if any(t in position for t in ("ceo", "founder", "director", "procurement", "manager")):
                    return e.get("value")
            return emails[0].get("value")
    except Exception:
        pass
    return None


def enrich_companies_with_emails(companies: list[dict]) -> list[dict]:
    """Add emails to each company via Hunter.io."""
    for company in companies:
        company["email"] = get_company_email(company.get("domain", ""))
    return companies


# ── Step 05 — Claude: Draft Personalised Emails ──────────────────────────────

def _format_outreach_body(body: str, company_name: str, sender_name: str = None, sender_company: str = None) -> str:
    """Enforce the requested greeting and sender signature on outreach drafts."""
    body = (body or "").strip()
    company_name = (company_name or "there").strip()
    sender_name = (sender_name or DEFAULT_SENDER_NAME).strip()
    sender_company = (sender_company or DEFAULT_SENDER_COMPANY).strip()

    body = re.sub(
        r"^\s*(?:hi|hello|dear)\s+[^,\n]*(?:,|\n)\s*",
        "",
        body,
        flags=re.IGNORECASE,
    ).strip()
    body = re.sub(
        r"\s*(?:best(?:\s+regards)?|kind regards|regards|thanks(?:\s*(?:and|&)\s*regards)?)"
        r"[\s,.-]*(?:\n.*){0,3}\s*$",
        "",
        body,
        flags=re.IGNORECASE,
    ).strip()

    return (
        f"Hi {company_name},\n\n"
        f"{body}\n\n"
        f"Thanks & regards,\n"
        f"{sender_name}\n"
        f"{sender_company}"
    )


def ai_rank_and_draft_emails(
    product_summary: dict,
    product_description: str,
    companies: list[dict],
    sender_name: str = None,
    sender_company: str = None
) -> list[dict]:
    """
    For each company, ask Claude to:
      1. Score the match (0-100)
      2. Write a unique personalised outreach email
    Returns enriched companies list with match_score, match_reason, subject, body.
    Token usage: ~400–600 per company.
    """
    results = []
    sender_name = sender_name or DEFAULT_SENDER_NAME
    sender_company = sender_company or DEFAULT_SENDER_COMPANY
    style_variants = [
        "Use a warm, consultative opening focused on their business context.",
        "Use a concise, direct opening focused on the operational problem.",
        "Use an insight-led opening that references their market or website description.",
        "Use a collaborative opening that suggests a practical next step.",
        "Use a value-led opening that sounds different from the previous emails.",
    ]
    for i, company in enumerate(companies):
        style_instruction = style_variants[i % len(style_variants)]
        prompt = f"""You are a B2B sales expert writing a cold outreach email.

PRODUCT:
Name: {product_summary.get('product_name')}
Industry targeted: {product_summary.get('industry')}
Problem solved: {product_summary.get('problem_solved')}
Target customers: {product_summary.get('target_customers')}
Full description: {product_description[:400]}

PROSPECT COMPANY:
Name: {company.get('name')}
Website: {company.get('url')}
Description: {company.get('description')}

Tasks:
1. Score how well this company matches the product (0–100).
2. Write a short reason why they match (1–2 sentences).
3. Write a personalised cold email to this company. {style_instruction}
4. The email must be unique for this company; do not reuse the same wording or opening across companies.
5. Start the body exactly with: Hi {company.get('name')},
6. End the body exactly with:
Thanks & regards,
{sender_name}
{sender_company}
7. Keep it under 200 words.

Respond ONLY with a JSON object — no markdown:
{{
  "match_score": <integer 0-100>,
  "match_reason": "<1-2 sentence reason>",
  "subject": "<email subject line>",
  "body": "<full email body with greeting and sign-off, plain text>"
}}"""

        try:
            raw = _call_ai(prompt, max_tokens=700)
            raw = re.sub(r"^```(?:json)?\s*", "", raw)
            raw = re.sub(r"\s*```$", "", raw)
            ai_data = json.loads(raw)
        except Exception:
            ai_data = {
                "match_score": 50,
                "match_reason": "Could not score automatically.",
                "subject": f"Introducing {product_summary.get('product_name')} to {company.get('name')}",
                "body": (
                    f"Hi {company.get('name')},\n\n"
                    f"I'd love to explore how {product_summary.get('product_name')} can help "
                    f"{company.get('name')} with the priorities described on your website.\n\n"
                    f"Thanks & regards,\n{sender_name}\n{sender_company}"
                )
            }

        body = _format_outreach_body(ai_data.get("body", ""), company.get("name", ""), sender_name, sender_company)

        results.append({
            **company,
            "match_score":  ai_data.get("match_score", 50),
            "match_reason": ai_data.get("match_reason", ""),
            "subject":      ai_data.get("subject", ""),
            "body":         body,
        })

    # Sort by match score descending
    results.sort(key=lambda x: x.get("match_score", 0), reverse=True)
    return results


# ── Step 06 — Gmail SMTP: Send Emails ────────────────────────────────────────

def send_email_smtp(
    gmail_address: str,
    gmail_app_password: str,
    to_email: str,
    subject: str,
    body: str
) -> tuple[bool, str]:
    """
    Send one email via Gmail SMTP using the user's own Gmail + App Password.
    Returns (success: bool, error_message: str).
    The company receives the email FROM the user's real Gmail address.
    """
    try:
        msg = MIMEMultipart("alternative")
        msg["From"]    = gmail_address
        msg["To"]      = to_email
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))

        with smtplib.SMTP("smtp.gmail.com", 587) as server:
            server.ehlo()
            server.starttls()
            server.login(gmail_address, gmail_app_password)
            server.sendmail(gmail_address, to_email, msg.as_string())

        return True, ""
    except smtplib.SMTPAuthenticationError:
        return False, "Gmail authentication failed. Please check your email and App Password."
    except smtplib.SMTPRecipientsRefused:
        return False, f"Recipient email rejected: {to_email}"
    except Exception as e:
        return False, str(e)
