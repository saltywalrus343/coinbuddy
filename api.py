import hashlib
import hmac
import html
import json
import os
import random
import re
import sqlite3
import time
from email.message import EmailMessage
from pathlib import Path
from typing import Dict, List, Optional

from fastapi import Cookie, FastAPI, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse
from pydantic import BaseModel, Field
from openai import OpenAI

try:
    import stripe
except ImportError:
    stripe = None

import smtplib
import secrets
import requests

app = FastAPI(title="Coinbuddy Toolkit Pro")

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(exist_ok=True)
COINS_FILE = DATA_DIR / "coins.json"
DB_FILE = DATA_DIR / "coinbuddy.db"

STRIPE_SECRET_KEY = os.getenv("STRIPE_SECRET_KEY", "").strip()
STRIPE_PRICE_PRO = os.getenv("STRIPE_PRICE_PRO", "").strip()
STRIPE_PRICE_CREATOR = os.getenv("STRIPE_PRICE_CREATOR", "").strip()
STRIPE_PRICE_LIFETIME = os.getenv("STRIPE_PRICE_LIFETIME", "").strip()
STRIPE_WEBHOOK_SECRET = os.getenv("STRIPE_WEBHOOK_SECRET", "").strip()
SITE_URL = os.getenv("SITE_URL", "http://127.0.0.1:8000").strip()
SESSION_SECRET = os.getenv("SESSION_SECRET", "change-me-in-production").strip()
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "").strip().lower()
ADMIN_BOOTSTRAP_PASSWORD = os.getenv("ADMIN_BOOTSTRAP_PASSWORD", "").strip()
SHOW_ADMIN_NAV = os.getenv("SHOW_ADMIN_NAV", "0") == "1"
SHOW_DEV_RESET_LINK = os.getenv("SHOW_DEV_RESET_LINK", "0") == "1"
SUPPORT_EMAIL = os.getenv("SUPPORT_EMAIL", ADMIN_EMAIL or "jarrett.griffin@icloud.com").strip()

SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER", "").strip()
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "").strip()
SMTP_FROM = os.getenv("SMTP_FROM", "") or "no-reply@coinbuddy.local"
SMTP_USE_TLS = os.getenv("SMTP_USE_TLS", "1") != "0"

if stripe and STRIPE_SECRET_KEY:
    stripe.api_key = STRIPE_SECRET_KEY

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-5-mini").strip()
client = None

if OPENAI_API_KEY:
    try:
        client = OpenAI(api_key=OPENAI_API_KEY)
    except Exception as e:
        print("OPENAI CLIENT INIT FAILED:", repr(e))
        client = None

print("OPENAI KEY FOUND:", bool(OPENAI_API_KEY))
print("OPENAI CLIENT ACTIVE:", client is not None)
print("OPENAI MODEL:", OPENAI_MODEL)

THEMES = ["ai", "solana", "trading", "dog", "internet", "finance", "politics"]
PLAN_RANK = {"free": 0, "pro": 1, "creator": 2, "lifetime": 3}
FREE_DAILY_LIMIT = 3

TREND_CACHE = []
TREND_LAST_UPDATE = 0

PRICING = {
    "free": {
        "name": "Free",
        "ideas_per_day": 3,
        "cta": "Start Free",
            "features": [
        "Everything in Pro",
        "Full launch export",
        "Idea ranking",
        "Advanced scoring",
        "Early access to new features",
        "Priority creator feedback lane",
    ],
    },
    "pro": {
        "name": "Pro",
        "price_monthly": 15,
        "cta": "Upgrade to Pro",
        "features": [
            "Unlimited generator",
            "Batch generation",
            "Marketing pack",
            "Launch simulator",
            "Save ideas",
            "Dashboard filters",
        ],
    },
    "creator": {
        "name": "Creator",
        "price_monthly": 40,
        "cta": "Get Creator",
        "features": [
            "Everything in Pro",
            "Full launch export",
            "Idea ranking",
            "Advanced scoring",
            "Future automation",
        ],
    },
    "lifetime": {
        "name": "Lifetime",
        "price_one_time": 99,
        "limit": 100,
        "cta": "Buy Lifetime",
        "features": [
            "One-time payment",
            "Creator-tier access",
            "Priority early access",
            "First 100 users only",
        ],
    },
}

TREND_LABELS = [
    "AI agents",
    "Solana speed",
    "sniper trading",
    "internet culture",
    "dog memes",
    "market psychology",
    "degenerate finance",
    "viral loops",
]

PREFIX = [
    "Alpha", "Neural", "Turbo", "Signal", "Viral",
    "Quantum", "Meta", "Dip", "Flash", "Chain",
    "Moon", "Rocket", "Pixel", "Echo", "Pulse",
]

SUFFIX = [
    "Sniper", "Radar", "Bot", "Printer", "Loop",
    "Signal", "Hunter", "Engine", "Oracle", "Forge",
    "Lab", "Wave", "Mint", "Core", "Scout",
]

THEME_NOTES = {
    "ai": {
        "hook": "Where alpha meets automation.",
        "audience": "tech meme traders and AI accounts",
        "logo": "futuristic AI mascot, neon terminal glow, meme coin logo style",
        "meme": "robot trader staring at green candles, internet meme energy",
        "presets": {
            "name_prefixes": ["Neural", "Quantum", "Meta", "Signal", "Echo"],
            "liquidity": 1700,
            "creator": 4,
        },
    },
    "solana": {
        "hook": "Fast chain. Faster meme.",
        "audience": "Solana degens and speed-first traders",
        "logo": "sleek speed logo, chain-inspired meme branding",
        "meme": "racing rocket on a fast blockchain highway, meme format",
        "presets": {
            "name_prefixes": ["Flash", "Chain", "Turbo", "Pulse", "Moon"],
            "liquidity": 1600,
            "creator": 4,
        },
    },
    "trading": {
        "hook": "Buy fear. Sell hype. Repeat.",
        "audience": "chart watchers and trading communities",
        "logo": "candlestick mascot with sharp branding",
        "meme": "trader hitting buy while candles explode green",
        "presets": {
            "name_prefixes": ["Alpha", "Signal", "Dip", "Printer", "Radar"],
            "liquidity": 1800,
            "creator": 4,
        },
    },
    "dog": {
        "hook": "The pack moves together.",
        "audience": "dog meme communities and repost accounts",
        "logo": "cartoon dog mascot logo",
        "meme": "dog pack charging at green candles",
        "presets": {
            "name_prefixes": ["Moon", "Turbo", "Viral", "Alpha", "Rocket"],
            "liquidity": 1200,
            "creator": 4,
        },
    },
    "internet": {
        "hook": "The meme spreads first.",
        "audience": "viral repost pages and culture accounts",
        "logo": "glitchy internet-core meme logo",
        "meme": "chaotic repost storm with a token mascot taking over feeds",
        "presets": {
            "name_prefixes": ["Viral", "Pixel", "Echo", "Meta", "Flash"],
            "liquidity": 1400,
            "creator": 4,
        },
    },
    "finance": {
        "hook": "Printer energy on-chain.",
        "audience": "money Twitter and finance meme accounts",
        "logo": "money printer mascot with premium meme branding",
        "meme": "printer blasting cash into candles",
        "presets": {
            "name_prefixes": ["Alpha", "Printer", "Signal", "Chain", "Quantum"],
            "liquidity": 1500,
            "creator": 4,
        },
    },
    "politics": {
        "hook": "Chaos drives attention.",
        "audience": "news-meme lurkers and edgy attention traders",
        "logo": "bold satirical mascot, memeable political-style branding",
        "meme": "debate podium turning into a green chart",
        "presets": {
            "name_prefixes": ["Viral", "Flash", "Echo", "Meta", "Alpha"],
            "liquidity": 1300,
            "creator": 4,
        },
    },
}

MODES = {
    "fast_pump": {"liquidity": 2000, "creator": 3},
    "community_meme": {"liquidity": 1400, "creator": 4},
    "narrative_coin": {"liquidity": 1600, "creator": 5},
}


class CoinCreate(BaseModel):
    name: str = Field(min_length=1)
    symbol: str = Field(min_length=1)
    theme: str
    supply: int
    creator_allocation: float
    liquidity: float
    narrative: str = ""
    tagline: str = ""
    tweet: str = ""


def esc(v) -> str:
    return html.escape("" if v is None else str(v))


def db():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    return conn


def hash_password(password: str) -> str:
    return hashlib.sha256((SESSION_SECRET + password).encode()).hexdigest()


def sign_session(email: str) -> str:
    sig = hmac.new(SESSION_SECRET.encode(), email.encode(), hashlib.sha256).hexdigest()
    return f"{email}|{sig}"


def verify_session(token: Optional[str]) -> Optional[str]:
    if not token or "|" not in token:
        return None
    email, sig = token.rsplit("|", 1)
    expected = hmac.new(SESSION_SECRET.encode(), email.encode(), hashlib.sha256).hexdigest()
    return email if hmac.compare_digest(sig, expected) else None


def normalize_email(email: str) -> str:
    return email.strip().lower()


def normalize_text(value: str) -> str:
    return re.sub(r"[^a-z0-9]", "", value.lower())


def get_current_user(token: Optional[str]):
    email = verify_session(token)
    if not email:
        return None
    conn = db()
    user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    conn.close()
    return user


def require_user(token: Optional[str]):
    user = get_current_user(token)
    if not user:
        raise HTTPException(status_code=401, detail="Login required")
    return user


def require_admin(token: Optional[str]):
    user = require_user(token)
    if not user["is_admin"]:
        raise HTTPException(status_code=403, detail="Admin access required")
    return user


def plan_label(user) -> str:
    if not user:
        return "Guest"
    plan = user["plan"].title()
    if user["plan"] in {"pro", "creator"} and not user["plan_active"]:
        return f"{plan} (inactive)"
    return plan


def user_has_plan(user, needed: str) -> bool:
    if not user:
        return needed == "free"
    plan = user["plan"]
    if plan == "lifetime":
        return True
    if plan == "free":
        return needed == "free"
    if not user["plan_active"]:
        return needed == "free"
    return PLAN_RANK.get(plan, 0) >= PLAN_RANK.get(needed, 0)


def free_used_today(user_id: int) -> int:
    lt = time.localtime()
    start = int(time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, 0, 0, 0, 0, 0, -1)))
    conn = db()
    count = conn.execute(
        "SELECT COUNT(*) FROM usage_logs WHERE user_id=? AND event_type='generate_single' AND created_at>=?",
        (user_id, start),
    ).fetchone()[0]
    conn.close()
    return int(count)


def record_usage(user_id: int, event_type: str):
    conn = db()
    conn.execute(
        "INSERT INTO usage_logs (user_id,event_type,created_at) VALUES (?,?,?)",
        (user_id, event_type, int(time.time())),
    )
    conn.commit()
    conn.close()


def enforce_feature(user, feature: str):
    if feature == "single":
        if not user:
            raise HTTPException(status_code=401, detail="Create a free account to generate ideas.")
        if user_has_plan(user, "pro"):
            return
        if free_used_today(user["id"]) >= FREE_DAILY_LIMIT:
            raise HTTPException(status_code=403, detail="Free plan limit reached. Upgrade to keep generating.")
        return
    if feature == "batch" and not user_has_plan(user, "pro"):
        raise HTTPException(status_code=403, detail="Batch generation is a Pro feature.")
    if feature == "export" and not user_has_plan(user, "creator"):
        raise HTTPException(status_code=403, detail="Export is a Creator feature")

def send_email_log(user_id, email: str, subject: str, body: str):
    status = "logged"
    try:
        if SMTP_HOST and SMTP_USER and SMTP_PASSWORD:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = SMTP_FROM
            msg["To"] = email
            msg.set_content(body)

            with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
                if SMTP_USE_TLS:
                    server.starttls()
                server.login(SMTP_USER, SMTP_PASSWORD)
                server.send_message(msg)

            status = "sent"
    except Exception:
        status = "failed"

    conn = db()
    conn.execute(
        "INSERT INTO email_logs (user_id,email,subject,body,status,created_at) VALUES (?,?,?,?,?,?)",
        (user_id, email, subject, body, status, int(time.time())),
    )
    conn.commit()
    conn.close()
    


def get_valid_reset_token(token: str):
    conn = db()
    row = conn.execute(
        """
        SELECT * FROM password_resets
        WHERE token = ? AND used = 0 AND expires_at > ?
        ORDER BY id DESC
        LIMIT 1
        """,
        (token, int(time.time())),
    ).fetchone()
    conn.close()
    return row

def stripe_ready() -> bool:
    return bool(
        stripe
        and STRIPE_SECRET_KEY
        and STRIPE_PRICE_PRO
        and STRIPE_PRICE_CREATOR
        and STRIPE_PRICE_LIFETIME
    )

def recent_reset_request(email: str, seconds: int = 120) -> bool:
    conn = db()
    row = conn.execute(
        """
        SELECT 1 FROM password_resets
        WHERE email = ? AND created_at > ?
        ORDER BY id DESC
        LIMIT 1
        """,
        (email, int(time.time()) - seconds),
    ).fetchone()
    conn.close()
    return bool(row)


def invalidate_reset_tokens(email: str):
    conn = db()
    conn.execute(
        "UPDATE password_resets SET used=1 WHERE email=? AND used=0",
        (email,),
    )
    conn.commit()
    conn.close()


def init_db():
    conn = db()
    cur = conn.cursor()
    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            email TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            plan TEXT NOT NULL DEFAULT 'free',
            plan_active INTEGER NOT NULL DEFAULT 1,
            is_admin INTEGER NOT NULL DEFAULT 0,
            stripe_customer_id TEXT,
            stripe_subscription_id TEXT,
            stripe_checkout_session_id TEXT,
            created_at INTEGER NOT NULL,
            updated_at INTEGER NOT NULL
        );

         CREATE TABLE IF NOT EXISTS password_resets (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL,
    token TEXT NOT NULL,
    expires_at INTEGER NOT NULL,
    used INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS usage_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER NOT NULL,
            event_type TEXT NOT NULL,
            created_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS email_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            email TEXT NOT NULL,
            subject TEXT NOT NULL,
            body TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at INTEGER NOT NULL
        );

        CREATE TABLE IF NOT EXISTS webhook_logs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_id TEXT,
            event_type TEXT,
            created_at INTEGER NOT NULL
        );
        """
    )

    now = int(time.time())
    if ADMIN_EMAIL and ADMIN_BOOTSTRAP_PASSWORD:
        admin_exists = cur.execute("SELECT 1 FROM users WHERE email=?", (ADMIN_EMAIL,)).fetchone()
        if not admin_exists:
            cur.execute(
                """
                INSERT INTO users (
                    email, password_hash, plan, plan_active, is_admin, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (ADMIN_EMAIL, hash_password(ADMIN_BOOTSTRAP_PASSWORD), "creator", 1, 1, now, now),
            )

    conn.commit()
    conn.close()


@app.on_event("startup")
def startup():
    init_db()


def nav_html(active: str, user) -> str:
    items = [
        ("/", "Home"),
        ("/pricing", "Pricing"),
        ("/create", "Toolkit"),
        ("/coins", "Dashboard"),
    ]

    links = []
    for href, label in items:
        cls = "active" if active == href else ""
        links.append(f'<a class="{cls}" href="{href}">{esc(label)}</a>')

    if user:
        links.append('<a href="/account">Account</a>')
        links.append('<a href="/logout">Logout</a>')
    else:
        links.append('<a href="/login">Login</a>')

    return "".join(links)


def page(active: str, title: str, body: str, user=None) -> HTMLResponse:
    return HTMLResponse(
        f"""
<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{esc(title)}</title>
<style>
:root{{--bg:#202123;--panel:#2b2d31;--panel2:#343541;--line:#45464d;--text:#fff;--muted:#b7b7b7;--green:#22c55e;--red:#ef4444;--shadow:0 10px 30px rgba(0,0,0,.35);--radius:18px}}
*{{box-sizing:border-box}}
body{{margin:0;font-family:Inter,Arial,sans-serif;color:var(--text);background:var(--bg)}}
a{{text-decoration:none;color:inherit}}
.wrap{{max-width:1380px;margin:0 auto;padding:24px}}
.topbar{{display:flex;justify-content:space-between;align-items:center;gap:16px;margin-bottom:20px;flex-wrap:wrap}}
.brand{{font-weight:900;font-size:26px}}
.nav{{display:flex;gap:10px;flex-wrap:wrap}}
.nav a{{position:relative;padding:11px 15px;border-radius:12px;border:1px solid var(--line);background:#3a3b40;transition:.18s}}
.nav a:hover{{transform:scale(1.05);border-color:#efefef}}
.nav a::after{{content:"";position:absolute;left:14px;right:14px;bottom:7px;height:2px;background:#efefef;transform:scaleX(0);transform-origin:left;transition:.18s}}
.nav a:hover::after,.nav a.active::after{{transform:scaleX(1)}}
.nav a.active{{border-color:#efefef;background:#454852}}
.card{{background:var(--panel);border:1px solid var(--line);border-radius:var(--radius);box-shadow:var(--shadow)}}
.btn{{display:inline-flex;align-items:center;justify-content:center;padding:13px 18px;border-radius:14px;border:1px solid var(--line);cursor:pointer;font-weight:800;background:#3a3b40;color:#fff;transition:.18s}}
.btn:hover{{transform:scale(1.04);border-color:#efefef;filter:brightness(1.05)}}
.btn-primary{{background:#efefef;color:#111;border:none}}
.badge{{display:inline-flex;align-items:center;gap:8px;padding:8px 12px;border-radius:999px;border:1px solid var(--line);background:#3a3b40;font-size:13px;font-weight:800}}
.small{{font-size:14px;color:var(--muted);line-height:1.6}}
.muted{{color:var(--muted)}}
.hover-lift{{transition:.18s}}
.hover-lift:hover{{transform:scale(1.02);border-color:#efefef}}
.underline-hover{{position:relative;display:inline-block}}
.underline-hover::after{{content:"";position:absolute;left:0;bottom:-6px;width:100%;height:2px;background:#efefef;transform:scaleX(0);transform-origin:left;transition:.18s}}
.hover-lift:hover .underline-hover::after,.plan-popular .underline-hover::after{{transform:scaleX(1)}}
input,textarea,select{{width:100%;padding:13px 14px;border-radius:14px;border:1px solid var(--line);background:#1f2023;color:#fff;outline:none}}
textarea{{min-height:110px;resize:vertical}}
button{{padding:13px 16px;border-radius:14px;border:1px solid var(--line);cursor:pointer;font-weight:800;background:#3a3b40;color:#fff}}
button:hover{{transform:scale(1.03);border-color:#efefef;filter:brightness(1.06)}}
.notice{{padding:14px 16px;border-radius:14px;border:1px solid var(--line);background:#26282d}}
.list{{display:grid;gap:8px}}
.list-item{{border:1px solid var(--line);border-radius:12px;padding:10px 12px;background:var(--panel2)}}
table{{width:100%;border-collapse:collapse}}
th,td{{padding:12px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}}
pre{{white-space:pre-wrap;word-break:break-word;padding:14px;border-radius:14px;background:#1a1b1e;border:1px solid var(--line);color:#f0f0f0;font-family:ui-monospace,SFMono-Regular,Menlo,monospace}}
</style>
</head>
<body>
<div class="wrap">
  <div class="topbar">
    <div>
      <div class="brand">Coinbuddy Toolkit ProV1</div>
      <div class="small">Current plan: {esc(plan_label(user))}</div>
    </div>
    <div class="nav">{nav_html(active, user)}</div>
  </div>
  {body}


  <div style="margin-top:26px;padding-top:18px;border-top:1px solid var(--line);display:flex;justify-content:space-between;gap:14px;flex-wrap:wrap" class="small">
    <div>Coinbuddy Toolkit Pro — AI-powered meme coin concept and launch planning toolkit.</div>
    <div style="display:flex;gap:14px;flex-wrap:wrap">
      <a href="/about">About</a>
      <a href="/faq">FAQ</a>
      <a href="/privacy">Privacy</a>
      <a href="/terms">Terms</a>
      <a href="/disclaimer">Disclaimer</a>
    </div>
  </div>

</div>
</body>
</html>
"""
    )

def auth_box(msg: str = "") -> str:
    note = f'<div class="notice" style="margin-bottom:14px">{esc(msg)}</div>' if msg else ""
    return f"""
<div style="max-width:560px;margin:0 auto;display:grid;gap:18px">
  <div class="card" style="padding:22px">
    {note}
    <h2>Sign in</h2>
    <form method="post" action="/login">
      <div style="display:grid;gap:10px">
        <input name="email" type="email" placeholder="Email" required>
        <input name="password" type="password" placeholder="Password" required>
        <button class="btn btn-primary" type="submit">Login</button>
        <a href="/forgot-password" class="small" style="display:inline-block;margin-top:6px">Forgot password?</a>
      </div>
    </form>
  </div>

  <div class="card" style="padding:22px">
    <h2>New here? Create account</h2>
    <form method="post" action="/signup">
      <div style="display:grid;gap:10px">
        <input name="email" type="email" placeholder="Email" required>
        <input name="password" type="password" placeholder="Password" minlength="8" required>
        <button class="btn btn-primary" type="submit">Create free account</button>
      </div>
    </form>
  </div>
</div>
"""


def generate_name(theme: Optional[str] = None) -> str:
    trends = get_trending_keywords()

    theme_words = THEME_NOTES.get(theme, {}).get("presets", {}).get("name_prefixes", []) or PREFIX
    trend_word = random.choice(trends).capitalize() if trends else ""

    suffix_bank = SUFFIX + ["AI", "X", "Labs", "Fi", "Bot", "DAO"]
    prefix_bank = PREFIX + theme_words

    structures = [
        lambda: random.choice(theme_words) + random.choice(SUFFIX),
        lambda: random.choice(prefix_bank) + random.choice(suffix_bank),
        lambda: (trend_word + random.choice(SUFFIX)) if trend_word else random.choice(prefix_bank) + random.choice(SUFFIX),
        lambda: random.choice(theme_words) + random.choice(["AI", "Labs", "Fi", "Bot"]),
    ]

    name = random.choice(structures)()
    name = re.sub(r"[^A-Za-z0-9]", "", name)

    banned = ["coin", "token", "pump", "cash", "money"]
    if any(b in name.lower() for b in banned) or len(name) < 4 or len(name) > 14:
        name = random.choice(theme_words) + random.choice(["Labs", "Fi", "Bot", "X", "Forge"])

    return name


def generate_symbol(name: str) -> str:
    s = "".join(c for c in name.upper() if c.isalpha())
    return (s[:5] or "COIN").upper()


def generate_story(theme: str, name: str) -> str:
    return (
        f"{name} is a meme coin concept built around {theme} culture with a simple narrative "
        f"designed for repost momentum and strong appeal to {THEME_NOTES[theme]['audience']}."
    )


def generate_hook(theme: str) -> str:
    return THEME_NOTES[theme]["hook"]


def generate_tweet(name: str, symbol: str, theme: str, hook: str, story: str) -> str:
    return f"""{name} (${symbol})

Theme: {theme}

{hook}

{story}

Built for attention, identity, and repost momentum.

Generated with Coinbuddy Toolkit Pro
"""


def generate_thread(name: str, symbol: str, theme: str, story: str) -> List[str]:
    return [
        f"1/{name} (${symbol}) is built for {theme} meme momentum.",
        f"2/{story}",
        "3/Clean identity. Clear meme angle. Easy to repost.",
        "4/Best use: simple launch, simple branding, aggressive consistency.",
        "5/If the community gets the joke fast, the spread gets easier.",
    ]


def generate_telegram_shill(name: str, symbol: str, tagline: str) -> str:
    return (
        f"{name} (${symbol}) just dropped.\n"
        f"{tagline}\n"
        f"Clean branding, easy narrative, built for meme spread.\n"
        f"Who's watching this one?"
    )


def generate_reddit_title(name: str, symbol: str, theme: str) -> str:
    return f"New {theme} meme coin idea: {name} (${symbol}) - does this branding actually hit?"


def generate_logo_prompt(theme: str, name: str, symbol: str) -> str:
    return (
        f"{name} {symbol} logo, {THEME_NOTES[theme]['logo']}, "
        f"high contrast, clean vector look, transparent background, premium meme coin brand"
    )


def generate_meme_prompt(theme: str, name: str) -> str:
    return (
        f"{name} meme image, {THEME_NOTES[theme]['meme']}, "
        f"bold internet humor, viral composition, highly shareable"
    )

def safe_int(value, default=0):
    try:
        return int(float(value))
    except Exception:
        return default


def safe_float(value, default=0.0):
    try:
        return float(value)
    except Exception:
        return default


def clamp_int(value: int, low: int, high: int) -> int:
    return max(low, min(high, int(value)))


def normalize_generated_name(name: str, theme: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9]", "", (name or "").strip())
    if 4 <= len(cleaned) <= 14 and not any(b in cleaned.lower() for b in ["coin", "token", "pump", "cash", "money"]):
        return cleaned
    return generate_name(theme)


def parse_json_object(text: str) -> Dict:
    text = (text or "").strip()
    if not text:
        return {}

    text = re.sub(r"^```json\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"^```\s*", "", text)
    text = re.sub(r"\s*```$", "", text)

    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else {}
    except Exception:
        pass

    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        candidate = match.group(0)
        try:
            parsed = json.loads(candidate)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            print("JSON PARSE FAILED ON CANDIDATE:", candidate[:1000])
            return {}

    print("NO JSON OBJECT FOUND IN:", text[:1000])
    return {}


def fallback_generated_idea(theme: Optional[str] = None) -> Dict:
    trends = get_trending_keywords()
    chosen_theme = theme if theme in THEMES else random.choice(THEMES)

    name = generate_name(chosen_theme)
    symbol = generate_symbol(name)

    trend_hint = random.choice(trends) if trends else ""

    if trend_hint:
        story = (
            f"{name} is built around {chosen_theme} culture and current attention around {trend_hint}. "
            f"It is designed to be easy to repost and easy to understand."
        )
    else:
        story = generate_story(chosen_theme, name)

    hook = generate_hook(chosen_theme)
    plan = launch_plan(chosen_theme)

    return {
        "name": name,
        "symbol": symbol,
        "theme": chosen_theme,
        "story": story,
        "tagline": hook,
        "plan": plan,
        "launch_steps": build_launch_steps(chosen_theme, plan["liquidity"], plan["creator"]),
        "marketing": build_marketing_pack(name, symbol, chosen_theme, hook, story),
    }
    

def score_coin(theme: str, liquidity: float, creator: float, supply: int, name: str = "", story: str = "", symbol: str = "") -> Dict:
    base_breakdown = build_score_breakdown(theme, liquidity, creator, supply, name, story)
    base_score = sum(base_breakdown.values())

    ai = ai_evaluate_coin(theme, name, symbol, story, liquidity, creator, supply) if story else {}

    ai_breakdown = {}
    ai_score = 0

    if ai:
        ai_breakdown = {
            "ai_name_quality": clamp_int(safe_int(ai.get("name_quality", 0)), 0, 6),
            "ai_theme_fit": clamp_int(safe_int(ai.get("theme_fit", 0)), 0, 6),
            "ai_narrative_strength": clamp_int(safe_int(ai.get("narrative_strength", 0)), 0, 6),
            "ai_viral_potential": clamp_int(safe_int(ai.get("viral_potential", 0)), 0, 6),
            "ai_originality": clamp_int(safe_int(ai.get("originality", 0)), 0, 6),
        }
        ai_score = sum(ai_breakdown.values())

    total_raw = int(round(base_score * 0.45 + ai_score * 1.75))
    score = clamp_int(total_raw, 0, 30)

    label = (
        "HIGH VIRAL POTENTIAL" if score >= 24 else
        "STRONG" if score >= 18 else
        "WATCH" if score >= 12 else
        "EARLY"
    )

    warnings = []

    if creator > 6:
        warnings.append("Creator allocation is on the high side.")
    if liquidity < 1000:
        warnings.append("Liquidity is low and may hurt confidence.")
    if generic_name_penalty(name) < 0:
        warnings.append("Name feels generic and may be harder to remember.")

    for w in ai.get("warnings", [])[:3]:
        if isinstance(w, str) and w.strip() and w not in warnings:
            warnings.append(w.strip())

    for r in ai.get("reasoning", [])[:2]:
        if isinstance(r, str) and r.strip() and r not in warnings:
            warnings.append(r.strip())

    if not warnings:
        if score >= 24:
            warnings.append("Strong concept with clean meme identity.")
        elif score >= 18:
            warnings.append("Good concept, but some parts could be sharper.")
        else:
            warnings.append("Interesting start, but it needs more punch.")

    simulator = {
        "attention_score": clamp_int(
            safe_int(ai.get("attention_score", min(100, int(score * 3.2)))),
            0,
            100,
        ),
        "virality_score": clamp_int(
            safe_int(ai.get("virality_score", min(100, int(score * 3.0)))),
            0,
            100,
        ),
        "trust_score": clamp_int(
            safe_int(
                ai.get(
                    "trust_score",
                    max(0, min(100, int(68 - creator * 5 + liquidity / 55)))
                )
            ),
            0,
            100,
        ),
        "best_style": (
            str(ai.get("best_style", "")).strip()
            or (
                "FAST LAUNCH" if theme in ["dog", "internet"]
                else "MOMENTUM BUILD" if theme in ["ai", "trading", "solana"]
                else "NICHE COMMUNITY PUSH"
            )
        ),
        "best_launch_window": (
            str(ai.get("best_launch_window", "")).strip()
            or (
                "9 AM - 12 PM EST" if theme in ["finance", "trading", "ai"]
                else "6 PM - 10 PM EST"
            )
        ),
    }

    return {
        "score": score,
        "label": label,
        "breakdown": {**base_breakdown, **ai_breakdown},
        "warnings": warnings[:6],
        "simulator": simulator,
    }
    

def ai_generate_full_coin(theme: Optional[str] = None) -> Dict:
    if not client:
        print("AI GENERATOR: no client")
        return {}

    chosen_theme = theme if theme in THEMES else random.choice(THEMES)
    trend_text = ", ".join(get_trending_keywords()[:10]) or "none"
    theme_note = THEME_NOTES[chosen_theme]

    prompt = f"""
You are creating a meme coin concept that should feel launchable, viral, and distinct.

Return valid JSON only. No markdown. No code fences. No explanation outside JSON.

Theme: {chosen_theme}
Audience: {theme_note['audience']}
Hook direction: {theme_note['hook']}
Trend hints: {trend_text}

JSON schema:
{{
  "name": "",
  "symbol": "",
  "story": "",
  "tagline": "",
  "supply": 1000000000,
  "creator_allocation": 4,
  "liquidity": 1500
}}

Rules:
- name must be short, sharp, and memorable
- avoid bland names like NeuralLabs, MetaBot, SignalFi, AlphaLabs
- make the name feel like it could spread on crypto Twitter
- symbol should be 3 to 5 letters and fit the name
- story should be 1 to 2 punchy sentences
- tagline should be short and sticky
- creator_allocation should usually be between 2 and 6
- liquidity should usually be between 1200 and 3200
- supply should usually be 1000000000
- be creative and specific, not safe and repetitive
"""

    try:
        print("AI GENERATOR RUNNING FOR THEME:", chosen_theme)
        response = client.responses.create(
            model=OPENAI_MODEL,
            input=prompt,
        )
        raw = (response.output_text or "").strip()
        print("AI GENERATOR RAW:", raw[:1000])
        parsed = parse_json_object(raw)
        print("AI GENERATOR PARSED:", parsed)
        return parsed if isinstance(parsed, dict) else {}
    except Exception as e:
        print("AI generator failed:", repr(e))
        return {}

    

def launch_plan(theme: str, liquidity_override: Optional[float] = None, creator_override: Optional[float] = None) -> Dict:
    liquidity = THEME_NOTES[theme]["presets"]["liquidity"] if liquidity_override is None else liquidity_override
    creator = THEME_NOTES[theme]["presets"]["creator"] if creator_override is None else creator_override
    return {
        "supply": 1_000_000_000,
        "creator": creator,
        "liquidity": liquidity,
        "notes": [
            "Keep branding simple.",
            "Have 3-5 posts ready before launch.",
            "Use one clear meme identity.",
            "Avoid complicated tokenomics.",
        ],
    }


def build_launch_steps(theme: str, liquidity: float, creator: float) -> List[str]:
    return [
        f"Finalize branding around the {theme} angle and keep it visually consistent.",
        f"Set total supply to 1B and keep creator allocation near {creator:.0f}% for cleaner optics.",
        f"Seed launch with about ${int(liquidity)} liquidity and avoid overcomplicating setup.",
        "Prepare 3 launch posts, 1 reply chain, and 1 Telegram shill before going live.",
        "Use one mascot, one joke, and one repeated message for stronger recall.",
        "Track engagement in the first hour and double down only if attention sticks.",
    ]


def generic_name_penalty(name: str) -> int:
    lowered = (name or "").lower()

    generic_hits = 0
    for word in ["coin", "token", "moon", "pump", "cash", "money", "labs", "ai", "bot", "dao", "fi"]:
        if word in lowered:
            generic_hits += 1

    if len(name or "") <= 5:
        generic_hits += 1

    if generic_hits >= 3:
        return -4
    if generic_hits == 2:
        return -3
    if generic_hits == 1:
        return -2
    return 0


def identity_bonus(name: str, theme: str) -> int:
    words = {
        "ai": ["neural", "quantum", "meta", "signal", "echo"],
        "solana": ["flash", "chain", "pulse", "turbo"],
        "trading": ["alpha", "dip", "signal", "printer", "radar"],
        "dog": ["dog", "moon", "rocket", "viral"],
        "internet": ["pixel", "viral", "echo", "meta"],
        "finance": ["printer", "alpha", "signal"],
        "politics": ["viral", "echo", "flash"],
    }
    lowered = name.lower()
    return 2 if sum(1 for w in words.get(theme, []) if w in lowered) >= 1 else 0


def build_score_breakdown(theme, liquidity, creator, supply, name="", story=""):
    breakdown = {}

    breakdown["theme_strength"] = 4 if theme in ["ai", "solana", "trading"] else 3

    if liquidity >= 3000:
        breakdown["liquidity_strength"] = 4
    elif liquidity >= 1800:
        breakdown["liquidity_strength"] = 3
    elif liquidity >= 1000:
        breakdown["liquidity_strength"] = 2
    elif liquidity >= 500:
        breakdown["liquidity_strength"] = 1
    else:
        breakdown["liquidity_strength"] = 0

    if creator <= 2:
        breakdown["creator_risk"] = 4
    elif creator <= 4:
        breakdown["creator_risk"] = 3
    elif creator <= 6:
        breakdown["creator_risk"] = 2
    elif creator <= 8:
        breakdown["creator_risk"] = 0
    else:
        breakdown["creator_risk"] = -2

    breakdown["supply_fit"] = 3 if supply == 1_000_000_000 else 1
    breakdown["name_identity"] = identity_bonus(name, theme)
    breakdown["generic_name_penalty"] = generic_name_penalty(name)

    viral_bonus = 0
    lowered = (name or "").lower()
    if 4 <= len(name or "") <= 10:
        viral_bonus += 1
    if any(x in lowered for x in ["ai", "x", "fi", "bot", "labs", "dao"]):
        viral_bonus += 1
    if theme and theme in (story or "").lower():
        viral_bonus += 1

    breakdown["viral_bonus"] = min(viral_bonus, 3)
    return breakdown

def ai_evaluate_coin(theme: str, name: str, symbol: str, story: str, liquidity: float, creator: float, supply: int) -> Dict:
    if not client:
        print("AI EVAL: no client")
        return {}

    trend_text = ", ".join(get_trending_keywords()[:8]) or "none"

    prompt = f"""
You are evaluating a meme coin concept for branding strength, originality, theme fit, and likely meme virality.

Return valid JSON only. No markdown. No code fences. No explanation outside JSON.

INPUT
Theme: {theme}
Name: {name}
Symbol: {symbol}
Narrative: {story}
Liquidity: {liquidity}
Creator allocation percent: {creator}
Supply: {supply}
Trend hints: {trend_text}

JSON schema:
{{
  "name_quality": 0,
  "theme_fit": 0,
  "narrative_strength": 0,
  "viral_potential": 0,
  "originality": 0,
  "attention_score": 0,
  "virality_score": 0,
  "trust_score": 0,
  "best_style": "",
  "best_launch_window": "",
  "warnings": ["", ""],
  "reasoning": ["", "", ""]
}}

Rules:
- each of name_quality, theme_fit, narrative_strength, viral_potential, originality must be an integer from 0 to 6
- attention_score, virality_score, trust_score must be integers from 0 to 100
- punish generic names heavily
- punish weak or mismatched narratives
- reward short, brandable, repostable names
- reward clear meme identity
- trust_score should reflect creator allocation and liquidity too
- be honest and sharp, not generous
"""

    try:
        response = client.responses.create(
            model=OPENAI_MODEL,
            input=prompt,
        )
        raw = (response.output_text or "").strip()
        print("AI EVAL RAW:", raw[:1200])

        parsed = parse_json_object(raw)
        print("AI EVAL PARSED:", parsed)

        return parsed if isinstance(parsed, dict) else {}
    except Exception as e:
        print("AI evaluation failed:", repr(e))
        return {}


def build_marketing_pack(name: str, symbol: str, theme: str, hook: str, story: str) -> Dict:
    return {
        "tweet": generate_tweet(name, symbol, theme, hook, story),
        "thread": generate_thread(name, symbol, theme, story),
        "telegram": generate_telegram_shill(name, symbol, hook),
        "reddit_title": generate_reddit_title(name, symbol, theme),
        "logo_prompt": generate_logo_prompt(theme, name, symbol),
        "meme_prompt": generate_meme_prompt(theme, name),
    }


def build_simulator(theme: str, liquidity: float, creator: float, score: int) -> Dict:
    attention = min(100, int(score * 4 + (liquidity / 100)))
    virality = min(100, int(score * 3.5 + (8 - min(8, creator)) * 4))
    trust = min(100, int((100 - min(100, creator * 10)) * 0.5 + liquidity / 40))
    strategy = "FAST LAUNCH" if theme in ["dog", "internet"] else "MOMENTUM BUILD" if theme in ["ai", "trading", "solana"] else "NICHE COMMUNITY PUSH"
    best_hour = "9 AM - 12 PM EST" if theme in ["finance", "trading", "ai"] else "6 PM - 10 PM EST"
    return {
        "attention_score": attention,
        "virality_score": virality,
        "trust_score": trust,
        "best_style": strategy,
        "best_launch_window": best_hour,
    }


def build_generated_idea(theme: Optional[str] = None) -> Dict:
    print("BUILD GENERATED IDEA THEME:", theme)

    chosen_theme = theme if theme in THEMES else random.choice(THEMES)
    ai_coin = ai_generate_full_coin(chosen_theme)

    if not ai_coin:
        return fallback_generated_idea(chosen_theme)

    name = normalize_generated_name(ai_coin.get("name", ""), chosen_theme)
    symbol = re.sub(r"[^A-Z]", "", str(ai_coin.get("symbol", "")).upper())[:5] or generate_symbol(name)
    story = str(ai_coin.get("story", "")).strip() or generate_story(chosen_theme, name)
    hook = str(ai_coin.get("tagline", "")).strip() or generate_hook(chosen_theme)

    supply = safe_int(ai_coin.get("supply", 1_000_000_000), 1_000_000_000)
    if supply <= 0:
        supply = 1_000_000_000

    creator = safe_float(
        ai_coin.get("creator_allocation", THEME_NOTES[chosen_theme]["presets"]["creator"]),
        THEME_NOTES[chosen_theme]["presets"]["creator"],
    )
    creator = max(0.0, min(20.0, creator))

    liquidity = safe_float(
        ai_coin.get("liquidity", THEME_NOTES[chosen_theme]["presets"]["liquidity"]),
        THEME_NOTES[chosen_theme]["presets"]["liquidity"],
    )
    liquidity = max(100.0, min(10000.0, liquidity))

    plan = {
        "supply": supply,
        "creator": creator,
        "liquidity": liquidity,
        "notes": [
            "Keep branding simple and easy to repost.",
            "Launch with one clear identity and one repeated joke.",
            "Have posts ready before launch.",
            "Do not overcomplicate tokenomics.",
        ],
    }

    result = {
        "name": name,
        "symbol": symbol,
        "theme": chosen_theme,
        "story": story,
        "tagline": hook,
        "plan": plan,
        "launch_steps": build_launch_steps(chosen_theme, liquidity, creator),
        "marketing": build_marketing_pack(name, symbol, chosen_theme, hook, story),
    }

    analysis = score_coin(chosen_theme, liquidity, creator, supply, name=name, story=story, symbol=symbol)
    result["score"] = analysis["score"]
    result["rating_label"] = analysis["label"]
    result["breakdown"] = analysis["breakdown"]
    result["warnings"] = analysis["warnings"]
    result["simulator"] = analysis["simulator"]

    print("FINAL IDEA GENERATED:", result["name"], result["symbol"])
    return result


def coin_exists(name: str, symbol: str, coins: List[Dict]) -> bool:
    n, s = normalize_text(name), normalize_text(symbol)
    return any(normalize_text(c.get("name", "")) == n or normalize_text(c.get("symbol", "")) == s for c in coins)


def build_export_text(coin: Dict) -> str:
    m = coin.get("marketing", {})
    return f"""COINBUDDY TOOLKIT PRO - LAUNCH KIT

Name: {coin.get('name')}
Symbol: {coin.get('symbol')}
Theme: {coin.get('theme')}
Status: {coin.get('status')}

Narrative:
{coin.get('narrative','')}

Tagline:
{coin.get('tagline','')}

Supply:
{coin.get('supply')}

Creator Allocation:
{coin.get('creator_allocation')}%

Liquidity:
${coin.get('liquidity')}

Launch Steps:
{"\n".join(f"- {s}" for s in coin.get('launch_steps',[]))}

Tweet:
{m.get('tweet','')}

Thread:
{"\n".join(m.get('thread',[]))}

Telegram Shill:
{m.get('telegram','')}

Reddit Title:
{m.get('reddit_title','')}

Logo Prompt:
{m.get('logo_prompt','')}

Meme Prompt:
{m.get('meme_prompt','')}
"""


def load_coins() -> List[Dict]:
    if not COINS_FILE.exists():
        return []
    try:
        data = json.loads(COINS_FILE.read_text())
        return data if isinstance(data, list) else []
    except Exception:
        return []


def save_coins(coins: List[Dict]):
    COINS_FILE.write_text(json.dumps(coins, indent=2))

def get_trending_keywords():
    global TREND_CACHE, TREND_LAST_UPDATE

    if time.time() - TREND_LAST_UPDATE < 900:
        return TREND_CACHE

    try:
        r = requests.get(
            "https://api.dexscreener.com/latest/dex/search?q=solana",
            timeout=10
        )
        data = r.json()

        trends = []
        for pair in data.get("pairs", [])[:30]:
            name = pair.get("baseToken", {}).get("name", "")
            if name:
                trends.append(name.lower())

        TREND_CACHE = trends[:15]
        TREND_LAST_UPDATE = time.time()

        return TREND_CACHE

    except Exception:
        return TREND_CACHE

def generate_ai_names(theme: str, count: int = 15) -> List[str]:
    if not client:
        return []

    trend_text = ", ".join(get_trending_keywords()[:5]) or "none"

    try:
        response = client.responses.create(
            model="gpt-5-mini",
            input=f"""
Generate {count} short, brandable meme coin names.

Theme: {theme}
Trend hints: {trend_text}

Rules:
- output only names
- one name per line
- no numbering
- no explanations
- avoid generic words like coin, token, pump, cash, money
- keep names between 4 and 14 characters when possible
- make them feel viral, clean, and launchable
"""
        )

        text = response.output_text.strip()
        names = [line.strip() for line in text.splitlines() if line.strip()]

        cleaned = []
        seen = set()
        banned = {"coin", "token", "pump", "cash", "money"}

        for name in names:
            n = re.sub(r"[^A-Za-z0-9]", "", name).strip()
            if not n:
                continue
            if len(n) < 4 or len(n) > 14:
                continue
            if any(b in n.lower() for b in banned):
                continue
            if n.lower() in seen:
                continue

            seen.add(n.lower())
            cleaned.append(n)

        return cleaned[:count]

    except Exception:
        return []


def get_coin_or_404(coin_id: str) -> Dict:
    for c in load_coins():
        if c["id"] == coin_id:
            return c
    raise HTTPException(status_code=404, detail="Coin not found")

@app.get("/login", response_class=HTMLResponse)
def login_page(session_token: Optional[str] = Cookie(default=None)):
    user = get_current_user(session_token)
    return RedirectResponse("/account", 303) if user else page("/login", "Login", auth_box())


@app.post("/signup")
def signup(email: str = Form(...), password: str = Form(...)):
    email = normalize_email(email)
    if len(password) < 8:
        return page("/login", "Login", auth_box("Password must be at least 8 characters."))

    conn = db()
    if conn.execute("SELECT 1 FROM users WHERE email=?", (email,)).fetchone():
        conn.close()
        return page("/login", "Login", auth_box("That email already exists. Log in instead."))

    now = int(time.time())
    conn.execute(
        """
        INSERT INTO users (email,password_hash,plan,plan_active,is_admin,created_at,updated_at)
        VALUES (?,?,?,?,?,?,?)
        """,
        (email, hash_password(password), "free", 1, 0, now, now),
    )
    user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    conn.commit()
    conn.close()

    send_email_log(user["id"], email, "Welcome to Coinbuddy", "Your free account is ready.")

    r = RedirectResponse("/account", 303)
    r.set_cookie("session_token", sign_session(email), httponly=True, samesite="lax")
    return r


@app.post("/login")
def login(email: str = Form(...), password: str = Form(...)):
    email = normalize_email(email)
    conn = db()
    user = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    conn.close()

    if not user or user["password_hash"] != hash_password(password):
        return page("/login", "Login", auth_box("Invalid email or password."))

    r = RedirectResponse("/account", 303)
    r.set_cookie("session_token", sign_session(email), httponly=True, samesite="lax")
    return r


@app.get("/logout")
def logout():
    r = RedirectResponse("/", 303)
    r.delete_cookie("session_token")
    return r

@app.get("/forgot-password", response_class=HTMLResponse)
def forgot_password_page(session_token: Optional[str] = Cookie(default=None)):
    user = get_current_user(session_token)
    body = """
<div style="max-width:700px;margin:40px auto">
  <div class="card" style="padding:24px">
    <div class="badge">FORGOT PASSWORD</div>
    <h2 style="margin:16px 0 10px">Reset your password</h2>
    <div class="small">Enter your account email and a reset link will be generated.</div>

    <form method="post" action="/forgot-password" style="margin-top:18px;display:grid;gap:12px">
      <input name="email" type="email" placeholder="Email" required>
      <button class="btn btn-primary" type="submit">Send reset link</button>
    </form>
  </div>
</div>
"""
    return page("/login", "Forgot Password", body, user)


def create_reset_token(email: str) -> str:
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    expires_at = now + 3600

    conn = db()
    conn.execute(
        """
        INSERT INTO password_resets (email, token, expires_at, used, created_at)
        VALUES (?, ?, ?, 0, ?)
        """,
        (email, token, expires_at, now),
    )
    conn.commit()
    conn.close()
    return token


@app.post("/forgot-password")
def forgot_password(email: str = Form(...), session_token: Optional[str] = Cookie(default=None)):
    user = get_current_user(session_token)
    email = normalize_email(email)

    conn = db()
    acct = conn.execute("SELECT * FROM users WHERE email=?", (email,)).fetchone()
    conn.close()

    reset_link = None
    message = "If that email exists, a reset link has been generated."

    if acct:
        if recent_reset_request(email, 120):
            message = "A reset was requested recently. Please wait 2 minutes and try again."
        else:
            token = create_reset_token(email)
            reset_link = f"{SITE_URL}/reset-password?token={token}"

            send_email_log(
                acct["id"],
                email,
                "Coinbuddy password reset",
                f"Use this link to reset your password:\n\n{reset_link}\n\nThis link expires in 1 hour.",
            )

    body = f"""
<div style="max-width:700px;margin:40px auto">
  <div class="card" style="padding:24px">
    <div class="badge">PASSWORD RESET</div>
    <h2 style="margin:16px 0 10px">Reset request received</h2>
    <div class="small">{esc(message)}</div>

    {"<div class='notice' style='margin-top:16px'><b>Reset link:</b><br><a href='" + esc(reset_link) + "'>" + esc(reset_link) + "</a></div>" if (reset_link and SHOW_DEV_RESET_LINK) else ""}

    <div style="margin-top:18px">
      <a class="btn btn-primary" href="/login">Back to login</a>
    </div>
  </div>
</div>
"""
    return page("/login", "Forgot Password", body, user)
    


@app.get("/reset-password", response_class=HTMLResponse)
def reset_password_page(token: str = "", session_token: Optional[str] = Cookie(default=None)):
    user = get_current_user(session_token)
    row = get_valid_reset_token(token)

    if not row:
        body = """
<div style="max-width:700px;margin:40px auto">
  <div class="card" style="padding:24px">
    <div class="badge">INVALID LINK</div>
    <h2 style="margin:16px 0 10px">Reset link is invalid or expired</h2>
    <a class="btn btn-primary" href="/forgot-password">Try again</a>
  </div>
</div>
"""
        return page("/login", "Reset Password", body, user)

    body = f"""
<div style="max-width:700px;margin:40px auto">
  <div class="card" style="padding:24px">
    <div class="badge">RESET PASSWORD</div>
    <h2 style="margin:16px 0 10px">Choose a new password</h2>

    <form method="post" action="/reset-password" style="margin-top:18px;display:grid;gap:12px">
      <input type="hidden" name="token" value="{esc(token)}">
      <input name="password" type="password" placeholder="New password" minlength="8" required>
      <button class="btn btn-primary" type="submit">Update password</button>
    </form>
  </div>
</div>
"""
    return page("/login", "Reset Password", body, user)

@app.post("/reset-password")
def reset_password(
    token: str = Form(...),
    password: str = Form(...),
    session_token: Optional[str] = Cookie(default=None),
):
    user = get_current_user(session_token)

    if len(password) < 8:
        body = f"""
<div style="max-width:700px;margin:40px auto">
  <div class="card" style="padding:24px">
    <div class="badge">RESET PASSWORD</div>
    <h2 style="margin:16px 0 10px">Password too short</h2>
    <div class="small">Use at least 8 characters.</div>
    <div style="margin-top:18px">
      <a class="btn btn-primary" href="/reset-password?token={esc(token)}">Go back</a>
    </div>
  </div>
</div>
"""
        return page("/login", "Reset Password", body, user)

    row = get_valid_reset_token(token)
    if not row:
        body = """
<div style="max-width:700px;margin:40px auto">
  <div class="card" style="padding:24px">
    <div class="badge">INVALID LINK</div>
    <h2 style="margin:16px 0 10px">Reset link is invalid or expired</h2>
    <a class="btn btn-primary" href="/forgot-password">Try again</a>
  </div>
</div>
"""
        return page("/login", "Reset Password", body, user)

    conn = db()

    acct = conn.execute("SELECT * FROM users WHERE email=?", (row["email"],)).fetchone()

    if acct:
        conn.execute(
            "UPDATE users SET password_hash=?, updated_at=? WHERE id=?",
            (hash_password(password), int(time.time()), acct["id"]),
        )

    conn.execute("UPDATE password_resets SET used=1 WHERE token=?", (token,))
    conn.execute("UPDATE password_resets SET used=1 WHERE email=?", (row["email"],))
    conn.commit()
    conn.close()

    body = """
<div style="max-width:700px;margin:40px auto">
  <div class="card" style="padding:24px">
    <div class="badge">PASSWORD UPDATED</div>
    <h2 style="margin:16px 0 10px">Your password has been reset</h2>
    <div class="small">You can now log in with your new password.</div>
    <div style="margin-top:18px">
      <a class="btn btn-primary" href="/login">Go to login</a>
    </div>
  </div>
</div>
"""
    return page("/login", "Reset Password", body, user)

@app.get("/api/health")
def health(session_token: Optional[str] = Cookie(default=None)):
    user = get_current_user(session_token)
    return {
        "ok": True,
        "app": "Coinbuddy Toolkit Pro",
        "stripe_ready": stripe_ready(),
        "logged_in": bool(user),
        "plan": user["plan"] if user else None,
    }

@app.get("/api/openai-test")
def openai_test(session_token: Optional[str] = Cookie(default=None)):
    require_admin(session_token)
    if not client:
        return {"ok": False, "error": "OpenAI client not active"}

    try:
        response = client.responses.create(
            model=OPENAI_MODEL,
            input='Return exactly this JSON: {"ok": true, "message": "openai working"}'
        )

        raw = (response.output_text or "").strip()
        print("OPENAI TEST RAW:", raw)

        return {
            "ok": True,
            "raw": raw
        }

    except Exception as e:
        print("OPENAI TEST FAILED:", repr(e))
        return {
            "ok": False,
            "error": repr(e)
        }


@app.get("/api/pricing")
def get_pricing():
    return PRICING


@app.get("/api/trends")
def trends():
    return {"trends": random.sample(TREND_LABELS, min(6, len(TREND_LABELS)))}


@app.get("/api/modes")
def get_modes():
    return MODES


@app.get("/api/presets")
def presets():
    return {
        "presets": {
            t: {
                "recommended_liquidity": THEME_NOTES[t]["presets"]["liquidity"],
                "recommended_creator": THEME_NOTES[t]["presets"]["creator"],
                "hook": THEME_NOTES[t]["hook"],
            }
            for t in THEMES
        }
    }


@app.get("/api/account")
def api_account(session_token: Optional[str] = Cookie(default=None)):
    user = require_user(session_token)
    used = free_used_today(user["id"]) if user["plan"] == "free" else None
    return {
        "email": user["email"],
        "plan": user["plan"],
        "plan_active": bool(user["plan_active"]),
        "is_admin": bool(user["is_admin"]),
        "free_ideas_used_today": used,
        "free_ideas_remaining": None if used is None else max(0, FREE_DAILY_LIMIT - used),
    }


@app.get("/api/generate")
def api_generate(theme: Optional[str] = None, session_token: Optional[str] = Cookie(default=None)):
    user = require_user(session_token)
    enforce_feature(user, "single")
    record_usage(user["id"], "generate_single")
    return build_generated_idea(theme)


@app.get("/api/generate/batch")
def api_generate_batch(theme: Optional[str] = None, session_token: Optional[str] = Cookie(default=None)):
    user = require_user(session_token)
    enforce_feature(user, "batch")
    record_usage(user["id"], "generate_batch")

    ideas = []
    errors = []
    seen = set()
    attempts = 0
    max_attempts = 6

    while len(ideas) < 2 and attempts < max_attempts:
        attempts += 1
        try:
            print("BATCH ITEM START:", attempts)
            idea = build_generated_idea(theme)
            print("BATCH ITEM DONE:", attempts)

            if not idea or not isinstance(idea, dict) or not idea.get("name"):
                errors.append(f"empty idea at attempt {attempts}")
                continue

            key = f"{normalize_text(idea.get('name', ''))}:{normalize_text(idea.get('symbol', ''))}"
            if key in seen:
                errors.append(f"duplicate idea at attempt {attempts}")
                continue

            seen.add(key)
            ideas.append(idea)

        except Exception as e:
            print("BATCH ITEM ERROR:", repr(e))
            errors.append(str(e))

    return {"ideas": ideas, "errors": errors}


@app.get("/api/analytics")
def api_analytics(session_token: Optional[str] = Cookie(default=None)):
    require_user(session_token)
    coins = load_coins()
    total = len(coins)

    theme_counts = {}
    for c in coins:
        theme_name = c.get("theme", "unknown")
        theme_counts[theme_name] = theme_counts.get(theme_name, 0) + 1

    return {
        "total": total,
        "top_theme": max(theme_counts, key=theme_counts.get) if theme_counts else "-",
    }


@app.post("/api/coins")
def api_create_coin(data: CoinCreate, session_token: Optional[str] = Cookie(default=None)):
    user = require_user(session_token)
    coins = load_coins()

    name = data.name.strip()
    symbol = data.symbol.strip().upper()
    theme = data.theme.strip().lower()

    if theme not in THEMES:
        raise HTTPException(status_code=400, detail="Invalid theme")
    if data.supply <= 0:
        raise HTTPException(status_code=400, detail="Supply must be greater than 0")
    if not 0 <= data.creator_allocation <= 100:
        raise HTTPException(status_code=400, detail="Creator allocation must be between 0 and 100")
    if data.liquidity < 0:
        raise HTTPException(status_code=400, detail="Liquidity must be 0 or greater")
    if coin_exists(name, symbol, coins):
        raise HTTPException(status_code=400, detail="Name or symbol already exists")

    hook = data.tagline.strip() or generate_hook(theme)
    story = data.narrative.strip() or generate_story(theme, name)
    marketing = build_marketing_pack(name, symbol, theme, hook, story)

    if data.tweet.strip():
        marketing["tweet"] = data.tweet.strip()

    analysis = score_coin(theme, data.liquidity, data.creator_allocation, data.supply, name=name, story=story, symbol=symbol)

    coin = {
        "id": str(int(time.time() * 1000)),
        "name": name,
        "symbol": symbol,
        "theme": theme,
        "status": "draft",
        "narrative": story,
        "tagline": hook,
        "supply": data.supply,
        "creator_allocation": data.creator_allocation,
        "liquidity": data.liquidity,
        "launch_steps": build_launch_steps(theme, data.liquidity, data.creator_allocation),
        "marketing": marketing,
        "score": analysis["score"],
        "rating_label": analysis["label"],
        "score_breakdown": analysis["breakdown"],
        "score_warnings": analysis["warnings"],
        "simulator": analysis["simulator"],
        "created_at": int(time.time()),
    }

    coins.append(coin)
    save_coins(coins)
    record_usage(user["id"], "save_coin")
    return coin


@app.delete("/api/coins/{coin_id}")
def api_delete_coin(coin_id: str, session_token: Optional[str] = Cookie(default=None)):
    require_user(session_token)
    coins = load_coins()
    new_coins = [c for c in coins if c["id"] != coin_id]

    if len(new_coins) == len(coins):
        raise HTTPException(status_code=404, detail="Coin not found")

    save_coins(new_coins)
    return {"deleted": coin_id}


@app.get("/api/export/{coin_id}", response_class=PlainTextResponse)
def api_export_coin(coin_id: str, session_token: Optional[str] = Cookie(default=None)):
    user = require_user(session_token)
    enforce_feature(user, "export")
    return build_export_text(get_coin_or_404(coin_id))


@app.get("/api/export-json/{coin_id}")
def api_export_json(coin_id: str, session_token: Optional[str] = Cookie(default=None)):
    user = require_user(session_token)
    enforce_feature(user, "export")
    return JSONResponse(get_coin_or_404(coin_id))


@app.get("/checkout")
def checkout(plan: str, session_token: Optional[str] = Cookie(default=None)):
    user = require_user(session_token)
    plan = plan.strip().lower()

    prices = {
        "pro": STRIPE_PRICE_PRO,
        "creator": STRIPE_PRICE_CREATOR,
        "lifetime": STRIPE_PRICE_LIFETIME,
    }

    if plan not in prices:
        raise HTTPException(status_code=400, detail="Invalid plan")

    if not stripe_ready():
        return HTMLResponse("Stripe is not configured")

    mode = "payment" if plan == "lifetime" else "subscription"

    try:
        session = stripe.checkout.Session.create(
            payment_method_types=["card"],
            line_items=[{"price": prices[plan], "quantity": 1}],
            mode=mode,
            success_url=f"{SITE_URL}/success?session_id={{CHECKOUT_SESSION_ID}}",
            cancel_url=f"{SITE_URL}/cancel?plan={plan}",
            metadata={
                "user_id": str(user["id"]),
                "plan": plan,
            },
        )
        return RedirectResponse(session.url, status_code=303)
    except Exception as e:
        return HTMLResponse(f"Checkout error: {esc(e)}")


@app.post("/stripe/webhook")
async def stripe_webhook(request: Request):
    if not stripe or not STRIPE_WEBHOOK_SECRET:
        raise HTTPException(status_code=400, detail="Webhook not configured")

    payload = await request.body()
    sig = request.headers.get("stripe-signature", "")

    try:
        event = stripe.Webhook.construct_event(payload, sig, STRIPE_WEBHOOK_SECRET)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid webhook")

    conn = db()
    conn.execute(
        "INSERT INTO webhook_logs (event_id,event_type,created_at) VALUES (?,?,?)",
        (event.get("id"), event.get("type"), int(time.time())),
    )
    conn.commit()
    conn.close()

    obj = event["data"]["object"]

    if event["type"] == "checkout.session.completed":
        user_id = int(obj.get("metadata", {}).get("user_id", 0) or 0)
        plan = obj.get("metadata", {}).get("plan", "free")
        sub_id = obj.get("subscription")

        conn = db()
        user = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()

        if user:
            active = 1 if plan in {"pro", "creator", "lifetime"} else 0
            conn.execute(
                """
                UPDATE users
                SET plan=?, plan_active=?, stripe_subscription_id=?, stripe_checkout_session_id=?, updated_at=?
                WHERE id=?
                """,
                (plan, active, sub_id, obj.get("id"), int(time.time()), user_id),
            )
            conn.commit()
            conn.close()
            send_email_log(user_id, user["email"], "Coinbuddy payment received", f"Your {plan.title()} plan is now active.")
        else:
            conn.close()

    elif event["type"] in {"customer.subscription.deleted", "invoice.payment_failed"}:
        sub_id = obj.get("id") if event["type"] == "customer.subscription.deleted" else obj.get("subscription")

        conn = db()
        user = conn.execute("SELECT * FROM users WHERE stripe_subscription_id=?", (sub_id,)).fetchone()

        if user:
            conn.execute(
                """
                UPDATE users
                SET plan='free', plan_active=1, stripe_subscription_id=NULL, updated_at=?
                WHERE id=?
                """,
                (int(time.time()), user["id"]),
            )
            conn.commit()
            conn.close()
            send_email_log(
                user["id"],
                user["email"],
                "Coinbuddy subscription update",
                "Your paid plan is no longer active and your account has been moved to Free.",
            )
        else:
            conn.close()

    elif event["type"] == "invoice.paid":
        sub_id = obj.get("subscription")
        conn = db()
        user = conn.execute("SELECT * FROM users WHERE stripe_subscription_id=?", (sub_id,)).fetchone()

        if user:
            conn.execute(
                "UPDATE users SET plan_active=1, updated_at=? WHERE id=?",
                (int(time.time()), user["id"]),
            )
            conn.commit()

        conn.close()
        if user:
            send_email_log(user["id"], user["email"], "Coinbuddy renewal received", "Your subscription payment succeeded.")

    return {"received": True}

@app.get("/", response_class=HTMLResponse)
def home(session_token: Optional[str] = Cookie(default=None)):
    user = get_current_user(session_token)
    body = f"""
<div style="display:grid;grid-template-columns:1.1fr .9fr;gap:24px">

<div class="card" style="padding:40px">

<div style="display:flex;gap:10px;flex-wrap:wrap">
  <div class="badge">MEME COIN BUILDER</div>
  <div class="badge">AI POWERED</div>
</div>

<h1 style="font-size:64px;line-height:1.05;margin:16px 0">
Generate <b>AI-powered viral meme coin concepts</b> in seconds.
</h1>

<div class="small" style="font-size:20px;margin-bottom:26px">
AI-generated names, ticker ideas, branding, launch plans, marketing copy, and scoring -
all in one toolkit.
</div>

<div style="display:flex;gap:14px;flex-wrap:wrap">
<a class="btn btn-primary" href="/create">Open Generator</a>
<a class="btn" href="/pricing">View Pricing</a>
</div>

</div>

<div class="card" style="padding:28px">

<div class="badge">Example Output</div>

<div style="margin-top:16px;font-weight:800;font-size:22px">
QuantumSniper ($QSNIP)
</div>

<div class="badge" style="margin-top:10px">Score 21 / 30</div>

<pre style="margin-top:16px">
QuantumSniper ($QSNIP)

Where alpha meets automation.

Built for traders watching momentum.
Designed for viral repost energy.
</pre>

</div>

</div>

<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:18px;margin-top:28px">

<div class="card hover-lift" style="padding:20px">
<h3>Idea Generator</h3>
<div class="small">Create meme coin concepts instantly.</div>
</div>

<div class="card hover-lift" style="padding:20px">
<h3>Viral Scoring</h3>
<div class="small">Automatic rating and risk breakdown.</div>
</div>

<div class="card hover-lift" style="padding:20px">
<h3>Launch Kit</h3>
<div class="small">Tweets, threads, and marketing pack included.</div>
</div>

</div>
"""
    return page("/", "Coinbuddy Toolkit Pro", body, user)

@app.get("/pricing", response_class=HTMLResponse)
def pricing_page(session_token: Optional[str] = Cookie(default=None)):
    user = get_current_user(session_token)
    body = f"""
<div style="max-width:900px;margin:0 0 28px">
  <div class="badge">MEMBERSHIP PLANS</div>
  <h1 style="font-size:52px;line-height:1.05;margin:12px 0">Choose the plan that fits how hard you want to push.</h1>
  <div class="small">
    Affordable plans for creators and devs who want faster naming, scoring, launch planning, and marketing prep.
  </div>
  <div class="notice" style="margin-top:18px">
    {"Stripe checkout is connected and ready." if stripe_ready() else "Stripe buttons are wired. Add your Stripe keys and webhook secret to make billing fully live."}
  </div>
</div>

<div style="display:grid;grid-template-columns:repeat(4,1fr);gap:18px">
  <div class="card hover-lift" style="padding:24px;min-height:420px;display:flex;flex-direction:column">
    <div class="badge" style="width:max-content">Starter</div>
    <h2 class="underline-hover">Free</h2>
    <div style="font-size:38px;font-weight:900">$0</div>
    <div class="small">Try the product first</div>
    <ul style="line-height:1.8;color:#ddd;flex:1">
      <li>3 ideas per day</li>
      <li>Single generator</li>
      <li>Preview marketing copy</li>
    </ul>
    <a class="btn btn-primary" href="/create">Start Free</a>
  </div>

  <div class="card hover-lift" style="padding:24px;min-height:420px;display:flex;flex-direction:column">
    <div class="badge" style="width:max-content">Growth</div>
    <h2 class="underline-hover">Pro</h2>
    <div style="font-size:38px;font-weight:900">$15</div>
    <div class="small">per month</div>
    <ul style="line-height:1.8;color:#ddd;flex:1">
      <li>Unlimited generator</li>
      <li>Batch generation</li>
      <li>Marketing pack</li>
      <li>Launch simulator</li>
      <li>Save ideas</li>
      <li>Dashboard filters</li>
    </ul>
    <a class="btn btn-primary" href="/checkout?plan=pro">Upgrade to Pro</a>
  </div>

  <div class="card hover-lift plan-popular" style="padding:24px;min-height:420px;display:flex;flex-direction:column;border-color:#f1d08a;background:linear-gradient(180deg,#3a3122,#2b2d31);transform:scale(1.03)">
    <div class="badge" style="width:max-content;background:#40331a;border-color:#7a6229;color:#ffe0a3">MOST POPULAR</div>
    <h2 class="underline-hover">Creator</h2>
    <div style="font-size:38px;font-weight:900">$40</div>
    <div class="small">per month</div>
    <ul style="line-height:1.8;color:#ddd;flex:1">
      <li>Everything in Pro</li>
      <li>Full launch export</li>
      <li>Idea ranking</li>
      <li>Advanced scoring</li>
      <li>Premium creator workflow</li>
    </ul>
    <a class="btn btn-primary" href="/checkout?plan=creator">Get Creator</a>
  </div>

  <div class="card hover-lift" style="padding:24px;min-height:420px;display:flex;flex-direction:column">
    <div class="badge" style="width:max-content">LIMITED</div>
    <h2 class="underline-hover">Lifetime</h2>
    <div style="font-size:38px;font-weight:900">$99</div>
    <div class="small">one-time payment</div>
    <ul style="line-height:1.8;color:#ddd;flex:1">
      <li>Creator-tier access</li>
      <li>One-time payment</li>
      <li>Priority early access</li>
      <li>First 100 users only</li>
    </ul>
    <a class="btn btn-primary" href="/checkout?plan=lifetime">Buy Lifetime</a>
  </div>
</div>

<div class="card" style="margin-top:30px;padding:24px">
  <h2>Feature Comparison</h2>
  <table>
    <tr>
      <th>Feature</th>
      <th>Free</th>
      <th>Pro</th>
      <th>Creator</th>
    </tr>
    <tr><td>Single Generator</td><td>Yes</td><td>Yes</td><td>Yes</td></tr>
    <tr><td>Batch Generation</td><td>No</td><td>Yes</td><td>Yes</td></tr>
    <tr><td>Marketing Pack</td><td>No</td><td>Yes</td><td>Yes</td></tr>
    <tr><td>Launch Simulator</td><td>No</td><td>Yes</td><td>Yes</td></tr>
    <tr><td>Export Launch Kit</td><td>No</td><td>No</td><td>Yes</td></tr>
  </table>
</div>
"""
    return page("/pricing", "Pricing", body, user)


@app.get("/about", response_class=HTMLResponse)
def about_page(session_token: Optional[str] = Cookie(default=None)):
    user = get_current_user(session_token)
    body = """
<div style="max-width:980px;display:grid;gap:18px">
  <div class="card" style="padding:28px">
    <div class="badge">ABOUT COINBUDDY</div>
    <h1 style="font-size:48px;line-height:1.05;margin:14px 0 10px">Affordable launch planning for meme coin creators and devs.</h1>
    <div class="small" style="font-size:18px;max-width:760px">
      Coinbuddy helps turn rough meme coin ideas into cleaner, launch-ready concepts with naming,
      narrative, scoring, launch structure, and marketing copy in one place.
    </div>
  </div>

  <div style="display:grid;grid-template-columns:repeat(3,1fr);gap:18px">
    <div class="card" style="padding:22px">
      <h3 style="margin-top:0">Built for speed</h3>
      <div class="small">Generate concepts fast, compare them, and move on the ones worth pushing.</div>
    </div>
    <div class="card" style="padding:22px">
      <h3 style="margin-top:0">Built to stay affordable</h3>
      <div class="small">The goal is to help creators and devs get useful launch prep without wasting money on scattered tools.</div>
    </div>
    <div class="card" style="padding:22px">
      <h3 style="margin-top:0">Built for practical output</h3>
      <div class="small">Names, themes, launch steps, tweet copy, thread ideas, and exportable launch kits.</div>
    </div>
  </div>
    <div class="card" style="padding:24px">
    <div class="badge">ALWAYS IMPROVING</div>
    <div class="small" style="margin-top:12px">
      Coinbuddy is actively upgraded based on creator feedback. If you want a feature added or improved,
      send it to <a href="mailto:{esc(SUPPORT_EMAIL)}">redhood16055@outlook.com</a>.
    </div>
  </div>
    <div class="card" style="padding:24px">
    <div class="badge">TRUST AND FEEDBACK</div>
    <div class="small" style="margin-top:12px">
      Coinbuddy is AI-powered and actively upgraded based on creator feedback.
      If you want a feature added, improved, or simplified, send it to
      <a href="mailto:{esc(SUPPORT_EMAIL)}">redhood16055@outlook.com</a>.
    </div>
  </div>
  <div class="card" style="padding:24px">
    <div class="badge">WHAT IT HELPS WITH</div>
    <div class="list" style="margin-top:14px">
      <div class="list-item">Finding stronger meme coin names and symbols</div>
      <div class="list-item">Sharpening the theme and narrative before launch</div>
      <div class="list-item">Comparing concepts with score and warnings</div>
      <div class="list-item">Preparing launch steps and marketing copy faster</div>
      <div class="list-item">Helping devs and creators work from one cleaner toolkit</div>
    </div>
  </div>
</div>
f"""
    return page("/about", "About Coinbuddy", body, user)


@app.get("/faq", response_class=HTMLResponse)
def faq_page(session_token: Optional[str] = Cookie(default=None)):
    user = get_current_user(session_token)

    body = f"""
<div style="max-width:900px;margin:auto">
  <div class="badge">FAQ</div>
  <h1 style="font-size:48px;margin:12px 0">Frequently Asked Questions</h1>

  <div class="card" style="padding:22px;margin-top:20px">
    <h3>What does Coinbuddy do?</h3>
    <div class="small">
      Coinbuddy generates meme coin concepts including names, symbols, narratives,
      marketing posts, launch strategy, and virality scoring.
    </div>

    <h3 style="margin-top:18px">How are ideas generated?</h3>
    <div class="small">
      Coinbuddy combines theme-based logic, naming patterns, and current trend signals
      to produce launch-ready meme coin ideas.
    </div>

    <h3 style="margin-top:18px">What does the score mean?</h3>
    <div class="small">
      The score estimates how strong the concept is based on theme fit, liquidity,
      creator allocation, supply fit, and naming quality.
    </div>

    <h3 style="margin-top:18px">What do paid plans unlock?</h3>
    <div class="small">
      Pro unlocks unlimited generation and batch mode. Creator unlocks export tools
      and advanced launch workflow features.
    </div>

    <h3 style="margin-top:18px">Is this financial advice?</h3>
    <div class="small">
      No. Coinbuddy is a creative toolkit for naming, branding, and launch planning.
    </div>
  </div>

  <div class="card" style="padding:22px;margin-top:20px">
    <h3>Support / Contact</h3>
    <div class="small">
      Questions, feedback, or partnership inquiries:
      <a href="mailto:{esc(SUPPORT_EMAIL)}">{esc(SUPPORT_EMAIL)}</a>
    </div>
  </div>
</div>
"""
    return page("/faq", "FAQ", body, user)

@app.get("/privacy", response_class=HTMLResponse)
def privacy_page(session_token: Optional[str] = Cookie(default=None)):
    user = get_current_user(session_token)

    body = f"""
<div style="max-width:980px;display:grid;gap:18px">
  <div class="card" style="padding:28px">
    <div class="badge">PRIVACY POLICY</div>
    <h1 style="font-size:46px;line-height:1.05;margin:14px 0 10px">Privacy</h1>
    <div class="small">
      Coinbuddy is built to help users generate meme coin concepts, launch planning, and marketing copy.
      This page explains what information may be stored and how it is used.
    </div>
  </div>

  <div class="card" style="padding:24px">
    <h3 style="margin-top:0">Information we collect</h3>
    <div class="small">
      We may store account information such as your email address, selected plan, saved ideas, usage history,
      and support messages you send to us.
    </div>

    <h3 style="margin-top:18px">How we use it</h3>
    <div class="small">
      We use this information to provide the product, manage access levels, improve performance,
      support users, and continue upgrading the toolkit.
    </div>

    <h3 style="margin-top:18px">Payments</h3>
    <div class="small">
      Paid plans are handled through third-party payment providers. We do not intend to store full card details directly in Coinbuddy.
    </div>

    <h3 style="margin-top:18px">Saved content</h3>
    <div class="small">
      Saved ideas, launch kits, and related content may be stored so users can return to them later from their dashboard.
    </div>

    <h3 style="margin-top:18px">Contact</h3>
    <div class="small">
      For privacy questions, contact <a href="mailto:{esc(SUPPORT_EMAIL)}">{esc(SUPPORT_EMAIL)}</a>.
    </div>
  </div>
</div>
"""
    return page("/privacy", "Privacy", body, user)

@app.get("/terms", response_class=HTMLResponse)
def terms_page(session_token: Optional[str] = Cookie(default=None)):
    user = get_current_user(session_token)

    body = f"""
<div style="max-width:980px;display:grid;gap:18px">
  <div class="card" style="padding:28px">
    <div class="badge">TERMS OF USE</div>
    <h1 style="font-size:46px;line-height:1.05;margin:14px 0 10px">Terms</h1>
    <div class="small">
      By using Coinbuddy, you agree to use the product responsibly and lawfully.
    </div>
  </div>

  <div class="card" style="padding:24px">
    <h3 style="margin-top:0">Use of the product</h3>
    <div class="small">
      Coinbuddy is provided as a creative and planning tool for concept generation, branding ideas,
      launch prep, and related workflow assistance.
    </div>

    <h3 style="margin-top:18px">Accounts and access</h3>
    <div class="small">
      Access to certain features may depend on account status or paid plan level.
      We may update or change features over time as the product improves.
    </div>

    <h3 style="margin-top:18px">User responsibility</h3>
    <div class="small">
      You are responsible for how you use generated content, launch ideas, exports, or marketing copy.
      You should independently review anything before acting on it publicly or financially.
    </div>

    <h3 style="margin-top:18px">Availability</h3>
    <div class="small">
      We may improve, modify, suspend, or remove parts of the product at any time, including features still in active development.
    </div>

    <h3 style="margin-top:18px">Contact</h3>
    <div class="small">
      Questions about these terms can be sent to <a href="mailto:{esc(SUPPORT_EMAIL)}">{esc(SUPPORT_EMAIL)}</a>.
    </div>
  </div>
</div>
"""
    return page("/terms", "Terms", body, user)

@app.get("/disclaimer", response_class=HTMLResponse)
def disclaimer_page(session_token: Optional[str] = Cookie(default=None)):
    user = get_current_user(session_token)

    body = f"""
<div style="max-width:980px;display:grid;gap:18px">
  <div class="card" style="padding:28px">
    <div class="badge">IMPORTANT DISCLAIMER</div>
    <h1 style="font-size:46px;line-height:1.05;margin:14px 0 10px">Not Financial Advice</h1>
    <div class="small">
      Coinbuddy is an AI-powered creative toolkit. It is not financial, legal, tax, compliance, or investment advice.
    </div>
  </div>

  <div class="card" style="padding:24px">
    <h3 style="margin-top:0">AI-generated output</h3>
    <div class="small">
      Names, tickers, narratives, scoring, launch plans, timing suggestions, and marketing copy are generated for creative and planning purposes only.
      They may be incomplete, imperfect, or unsuitable for your exact use case.
    </div>

    <h3 style="margin-top:18px">No guarantees</h3>
    <div class="small">
      Coinbuddy does not guarantee performance, virality, adoption, profitability, legal compliance, or launch success.
    </div>

    <h3 style="margin-top:18px">Independent review</h3>
    <div class="small">
      You should independently verify any output before using it in a live launch, public campaign, payment flow, or other real-world decision.
    </div>

    <h3 style="margin-top:18px">Contact</h3>
    <div class="small">
      For questions, reach out to <a href="mailto:{esc(SUPPORT_EMAIL)}">{esc(SUPPORT_EMAIL)}</a>.
    </div>
  </div>
</div>
"""
    return page("/disclaimer", "Disclaimer", body, user)





@app.get("/success", response_class=HTMLResponse)
def success(session_id: str = "", session_token: Optional[str] = Cookie(default=None)):
    user = require_user(session_token)
    extra = ""

    if stripe and session_id and stripe_ready():
        try:
            session = stripe.checkout.Session.retrieve(session_id)
            plan = session.get("metadata", {}).get("plan")
            if plan:
                extra = f'<div class="notice" style="margin-top:12px">Your latest checkout was for <b>{esc(plan.title())}</b>.</div>'
        except Exception:
            pass

    body = f"""
<div style="max-width:760px;margin:60px auto">
  <div class="card" style="padding:30px">
    <div class="badge">Payment successful</div>
    <div style="font-size:38px;font-weight:900;margin:14px 0 8px">Your account is ready</div>
    <div class="small">
      Your billing flow completed. Your account page shows your current plan and remaining access.
    </div>
    {extra}
    <div style="display:flex;gap:12px;flex-wrap:wrap;margin-top:22px">
      <a class="btn btn-primary" href="/account">Go to Account</a>
      <a class="btn" href="/create">Open Toolkit</a>
    </div>
  </div>
</div>
"""
    return page("/account", "Payment Success", body, user)


@app.get("/cancel", response_class=HTMLResponse)
def cancel(plan: str = "", session_token: Optional[str] = Cookie(default=None)):
    user = get_current_user(session_token)
    body = f"""
<div style="max-width:760px;margin:60px auto">
  <div class="card" style="padding:30px">
    <div class="badge">Checkout canceled</div>
    <div style="font-size:34px;font-weight:900;margin:14px 0 8px">No charge was made{f" for {esc(plan.title())}" if plan else ""}</div>
    <div class="small">You can review the pricing again whenever you are ready.</div>
    <div style="display:flex;gap:12px;flex-wrap:wrap;margin-top:22px">
      <a class="btn btn-primary" href="/pricing">Back to Pricing</a>
      <a class="btn" href="/">Home</a>
    </div>
  </div>
</div>
"""
    return page("/pricing", "Checkout Canceled", body, user)


@app.get("/account", response_class=HTMLResponse)
def account_page(session_token: Optional[str] = Cookie(default=None)):
    user = get_current_user(session_token)
    if not user:
        return RedirectResponse("/login", 303)

    used = free_used_today(user["id"]) if user["plan"] == "free" else None

    body = f"""
<div style="display:grid;grid-template-columns:1.1fr .9fr;gap:18px">
  <div class="card" style="padding:24px">
    <div class="badge">ACCOUNT</div>
    <h2 style="margin:16px 0 8px">{esc(user['email'])}</h2>

    <div class="list">
      <div class="list-item"><b>Current plan:</b> {esc(plan_label(user))}</div>
      <div class="list-item"><b>Plan active:</b> {"Yes" if user["plan_active"] else "No"}</div>
            {f'<div class="list-item"><b>Free ideas used today:</b> {used} / {FREE_DAILY_LIMIT}</div>' if used is not None else ''}
    </div>

    <div style="display:flex;gap:12px;flex-wrap:wrap;margin-top:18px">
      <a class="btn btn-primary" href="/pricing">Change Plan</a>
      <a class="btn" href="/create">Open Toolkit</a>
    </div>
  </div>

  <div class="card" style="padding:24px">
    <div class="badge">WHAT HAPPENS NEXT</div>
    <div class="list" style="margin-top:14px">
      <div class="list-item">Free users get 3 single ideas per day.</div>
      <div class="list-item">Pro unlocks batch generation.</div>
      <div class="list-item">Creator and Lifetime unlock exports and premium tools.</div>
      <div class="list-item">Your account keeps track of plan access and daily limits automatically.</div>
      <div class="list-item">Email sending can be enabled later when SMTP is configured.</div>
    </div>
  </div>
</div>
"""
    return page("/account", "Account", body, user)


@app.get("/create", response_class=HTMLResponse)
def create_page(session_token: Optional[str] = Cookie(default=None)):
    user = get_current_user(session_token)

    used = None
    if user and user["plan"] == "free":
        used = free_used_today(user["id"])

    if used is not None:
        status_line = f"Free plan usage today: {used}/{FREE_DAILY_LIMIT}"
    elif not user:
        status_line = "Sign in to generate ideas"
    else:
        status_line = f"{plan_label(user)} plan active"

    body = """
<div style="display:grid;grid-template-columns:1.05fr .95fr;gap:18px;align-items:start">
  <div style="display:grid;gap:18px">
    <div class="card" style="padding:22px">
      <div class="badge">Toolkit</div>
      <h2 style="margin:10px 0 6px">Idea Generator</h2>
      <div class="small">__STATUS_LINE__</div>

      <div style="display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-top:18px">
        <div>
          <div class="small" style="margin-bottom:6px">Theme</div>
          <select id="theme">
            <option value="ai">AI</option>
            <option value="solana">Solana</option>
            <option value="trading">Trading</option>
            <option value="dog">Dog</option>
            <option value="internet">Internet</option>
            <option value="finance">Finance</option>
            <option value="politics">Politics</option>
          </select>
        </div>
        <div>
          <div class="small" style="margin-bottom:6px">Ticker</div>
          <input id="symbol" placeholder="Auto / editable">
        </div>

        <div>
          <div class="small" style="margin-bottom:6px">Name</div>
          <input id="name" placeholder="Coin name">
        </div>
        <div>
          <div class="small" style="margin-bottom:6px">Tagline</div>
          <input id="tagline" placeholder="Tagline">
        </div>

        <div style="grid-column:1 / -1">
          <div class="small" style="margin-bottom:6px">Narrative</div>
          <textarea id="narrative" placeholder="Narrative"></textarea>
        </div>

        <div>
          <div class="small" style="margin-bottom:6px">Supply</div>
          <input id="supply" type="number" value="1000000000">
        </div>
        <div>
          <div class="small" style="margin-bottom:6px">Creator Allocation %</div>
          <input id="creator" type="number" step="0.1" value="4">
        </div>

        <div>
          <div class="small" style="margin-bottom:6px">Liquidity</div>
          <input id="liquidity" type="number" step="0.01" value="1500">
        </div>
        <div></div>

        <div style="grid-column:1 / -1">
          <div class="small" style="margin-bottom:6px">Tweet</div>
          <textarea id="tweet" placeholder="Tweet"></textarea>
        </div>
      </div>

      <div style="display:flex;gap:10px;flex-wrap:wrap;margin-top:16px">
        <button id="btn-generate-single">Generate Idea</button>
        <button id="btn-generate-batch">Generate 2 Ideas</button>
        <button id="btn-save" class="btn-primary">Save Idea</button>
      </div>

      <div id="status" class="small" style="margin-top:14px"></div>
    </div>

    <div class="card" style="padding:22px">
      <div class="badge">Batch Ideas</div>
      <div id="batch" style="display:grid;gap:10px;margin-top:14px"></div>
    </div>
  </div>

  <div style="display:grid;gap:18px">
    <div class="card" style="padding:22px">
      <div class="badge">AI GENERATED CONCEPT</div>
      <div id="concept" style="margin-top:14px" class="small">Generate an idea to load details here.</div>
    </div>

    <div class="card" style="padding:22px">
      <div class="badge">Launch Plan</div>
      <div id="launch" style="margin-top:14px" class="small">Launch plan will appear here.</div>
    </div>

    <div class="card" style="padding:22px">
      <div class="badge">Marketing Pack</div>
      <div id="marketing" style="margin-top:14px" class="small">Marketing pack will appear here.</div>
    </div>
  </div>
</div>

<script>
let batchIdeas = [];

function h(v) {
  return String(v ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function setStatus(msg) {
  const el = document.getElementById("status");
  if (el) el.textContent = msg || "";
}

function renderList(items) {
  if (!items || !items.length) return "<div class='small'>None</div>";
  return items.map(x => "<div class='list-item'>" + h(x) + "</div>").join("");
}

function renderIdea(data) {
  if (!data) return;

  document.getElementById("name").value = data.name || "";
  document.getElementById("symbol").value = data.symbol || "";
  document.getElementById("theme").value = data.theme || "ai";
  document.getElementById("narrative").value = data.story || data.narrative || "";
  document.getElementById("tagline").value = data.tagline || "";
  document.getElementById("tweet").value = (data.marketing && data.marketing.tweet) || data.tweet || "";

  const plan = data.plan || {};
  document.getElementById("supply").value = plan.supply || data.supply || 1000000000;
  document.getElementById("creator").value = plan.creator || data.creator_allocation || 4;
  document.getElementById("liquidity").value = plan.liquidity || data.liquidity || 1500;

  const score = (data.score ?? "");
  const rating = data.rating_label || data.label || "";

  document.getElementById("concept").innerHTML =
    "<div><b>" + h(data.name || "") + "</b> (" + h(data.symbol || "") + ")</div>" +
    "<div style='margin-top:8px'><span class='badge'>" + h(data.theme || "") + "</span>" +
    (rating ? " <span class='badge'>" + h(rating) + (score !== "" ? " - " + h(score) + "/30" : "") + "</span>" : "") +
    "</div>" +
    "<div style='margin-top:12px'>" + h(data.story || data.narrative || "") + "</div>" +
    (data.tagline ? "<div style='margin-top:12px'><b>Tagline:</b> " + h(data.tagline) + "</div>" : "");

  document.getElementById("launch").innerHTML =
    "<div class='list'>" +
      "<div class='list-item'><b>Supply:</b> " + h(plan.supply || data.supply || "") + "</div>" +
      "<div class='list-item'><b>Creator:</b> " + h(plan.creator || data.creator_allocation || "") + "%</div>" +
      "<div class='list-item'><b>Liquidity:</b> $" + h(plan.liquidity || data.liquidity || "") + "</div>" +
    "</div>" +
    "<div style='margin-top:12px'><b>Launch Steps</b></div>" +
    "<div class='list' style='margin-top:10px'>" + renderList(data.launch_steps || []) + "</div>";

  const m = data.marketing || {};
  document.getElementById("marketing").innerHTML =
    "<div><b>Tweet</b></div><pre>" + h(m.tweet || "") + "</pre>" +
    "<div style='margin-top:12px'><b>Thread</b></div><pre>" + h((m.thread || []).join("\\n")) + "</pre>" +
    "<div style='margin-top:12px'><b>Telegram</b></div><pre>" + h(m.telegram || "") + "</pre>" +
    "<div style='margin-top:12px'><b>Reddit Title</b></div><pre>" + h(m.reddit_title || "") + "</pre>" +
    "<div style='margin-top:12px'><b>Logo Prompt</b></div><pre>" + h(m.logo_prompt || "") + "</pre>" +
    "<div style='margin-top:12px'><b>Meme Prompt</b></div><pre>" + h(m.meme_prompt || "") + "</pre>";

  setStatus("Idea loaded.");
}

function bindBatchClicks() {
  const batchEl = document.getElementById("batch");
  batchEl.onclick = (e) => {
    const card = e.target.closest(".ideacard");
    if (!card) return;
    const idx = Number(card.dataset.idx);
    const idea = batchIdeas[idx];
    if (!idea) return;
    renderIdea(idea);
  };
}

async function generateSingle() {
  try {
    setStatus("Generating idea...");
    const theme = document.getElementById("theme").value;
    const res = await fetch("/api/generate?theme=" + encodeURIComponent(theme));
    const data = await res.json();

    if (!res.ok) {
      throw new Error(data.detail || "Generate failed");
    }

    renderIdea(data);
    document.getElementById("batch").innerHTML = "";
    batchIdeas = [];
    setStatus("Single idea ready.");
  } catch (err) {
    setStatus(err.message || "Generate failed");
    alert(err.message || "Generate failed");
  }
}

async function generateBatch() {
  try {
    setStatus("Generating batch...");

    const theme = document.getElementById("theme").value;
    const res = await fetch("/api/generate/batch?theme=" + encodeURIComponent(theme));
    const data = await res.json();

    if (!res.ok) {
      throw new Error(data.detail || "Batch generate failed");
    }

    batchIdeas = Array.isArray(data.ideas) ? data.ideas : [];

    document.getElementById("batch").innerHTML = batchIdeas.map((idea, idx) =>
      "<div class='card ideacard hover-lift' style='padding:14px;cursor:pointer' data-idx='" + idx + "'>" +
        "<div><b>" + idea.name + "</b> (" + idea.symbol + ")</div>" +
        "<div style='margin-top:6px' class='small'>" + idea.theme + "</div>" +
      "</div>"
    ).join("");

    if (!batchIdeas.length) {
      throw new Error("No ideas returned.");
    }

    bindBatchClicks();
    renderIdea(batchIdeas[0]);

    setStatus("Batch ready.");
  } catch (err) {
    setStatus(err.message || "Batch generator failed.");
    alert(err.message || "Batch generator failed.");
  }
}

async function saveIdea() {
  try {
    const payload = {
      name: document.getElementById("name").value.trim(),
      symbol: document.getElementById("symbol").value.trim(),
      theme: document.getElementById("theme").value,
      supply: Number(document.getElementById("supply").value || 0),
      creator_allocation: Number(document.getElementById("creator").value || 0),
      liquidity: Number(document.getElementById("liquidity").value || 0),
      narrative: document.getElementById("narrative").value.trim(),
      tagline: document.getElementById("tagline").value.trim(),
      tweet: document.getElementById("tweet").value.trim()
    };

    const res = await fetch("/api/coins", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload)
    });

    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || "Save failed");
    }

    setStatus("Idea saved.");
    alert("Idea saved.");
  } catch (err) {
    setStatus(err.message || "Save failed");
    alert(err.message || "Save failed");
  }
}

document.getElementById("btn-generate-single").onclick = generateSingle;
document.getElementById("btn-generate-batch").onclick = generateBatch;
document.getElementById("btn-save").onclick = saveIdea;
</script>
"""
    body = body.replace("__STATUS_LINE__", esc(status_line))
    return page("/create", "Toolkit", body, user)


@app.get("/coins", response_class=HTMLResponse)
def dashboard(session_token: Optional[str] = Cookie(default=None)):
    user = get_current_user(session_token)
    if not user:
        return RedirectResponse("/login", 303)

    coins = load_coins()

    avg_score = round(sum(c.get("score", 0) for c in coins) / len(coins), 1) if coins else 0
    top_rating = max((c.get("rating_label", "EARLY") for c in coins), default="-")

    stats_html = f"""
<div style='display:grid;grid-template-columns:repeat(3,1fr);gap:16px;margin-bottom:20px'>
  <div class='card' style='padding:18px'>
    <div class='muted'>Saved Ideas</div>
    <div style='font-size:32px;font-weight:900'>{len(coins)}</div>
  </div>
  <div class='card' style='padding:18px'>
    <div class='muted'>Average Score</div>
    <div style='font-size:32px;font-weight:900'>{avg_score}</div>
  </div>
  <div class='card' style='padding:18px'>
    <div class='muted'>Top Rating</div>
    <div style='font-size:32px;font-weight:900'>{esc(top_rating)}</div>
  </div>
</div>
"""

    rows = [] 
    for c in reversed(coins):
        width = max(0, min(100, int(c.get("score", 0)) * 4))
        rows.append(
            f"""
<div class='card hover-lift' style='padding:20px'>
  <div style='display:flex;justify-content:space-between;gap:12px;align-items:flex-start'>
    <div>
      <div style='font-size:24px;font-weight:900'>{esc(c.get('name',''))} <span style='color:#d0d0d0'>({esc(c.get('symbol',''))})</span></div>
      <div class='muted' style='margin-top:6px'>{esc(c.get('theme',''))} - {esc(c.get('rating_label','EARLY'))} - score {esc(c.get('score',0))}/30</div>
    </div>
    <div class='badge'>{esc(c.get('status','draft'))}</div>
  </div>

  <div style='height:14px;background:#1b1c1f;border-radius:999px;overflow:hidden;border:1px solid #45464d;margin:16px 0'>
    <div style='height:100%;width:{width}%;background:linear-gradient(90deg,#d5d5d5,#22c55e)'></div>
  </div>

  <div class='muted' style='font-size:12px;text-transform:uppercase;letter-spacing:.08em'>Narrative</div>
  <div style='margin-top:8px;line-height:1.6'>{esc(c.get('narrative',''))}</div>

  <div style='display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-top:16px'>
    <div class='list-item'><span class='muted' style='display:block;font-size:12px;margin-bottom:6px'>Supply</span><b>{esc(c.get('supply','-'))}</b></div>
    <div class='list-item'><span class='muted' style='display:block;font-size:12px;margin-bottom:6px'>Creator</span><b>{esc(c.get('creator_allocation','-'))}%</b></div>
    <div class='list-item'><span class='muted' style='display:block;font-size:12px;margin-bottom:6px'>Liquidity</span><b>${esc(c.get('liquidity','-'))}</b></div>
    <div class='list-item'><span class='muted' style='display:block;font-size:12px;margin-bottom:6px'>Theme</span><b>{esc(c.get('theme','-'))}</b></div>
  </div>

  <div style='display:flex;gap:10px;flex-wrap:wrap;margin-top:16px'>
    <a class='btn' href='/coin/{esc(c["id"])}'>Open Detail</a>
    <a class='btn' href='/api/export/{esc(c["id"])}' target='_blank'>TXT Export</a>
    <a class='btn' href='/api/export-json/{esc(c["id"])}' target='_blank'>JSON Export</a>
    <form method='post' action='/delete/{esc(c["id"])}' onsubmit="return confirm('Delete this coin?')">
      <button class='btn' style='background:linear-gradient(135deg,#b91c1c,#ef4444);border:none' type='submit'>Delete</button>
    </form>
  </div>
</div>
"""
        )

    body = f"""
{stats_html}

<div style='display:grid;grid-template-columns:repeat(2,1fr);gap:16px'>
  {''.join(rows) if rows else '<div class="card" style="padding:30px;color:#b7b7b7">No saved coins yet. Go to the toolkit and save one.</div>'}
</div>
"""
    return page("/coins", "Saved Ideas Dashboard", body, user)

@app.get("/coins", response_class=HTMLResponse)
def dashboard(session_token: Optional[str] = Cookie(default=None)):
    user = get_current_user(session_token)
    if not user:
        return RedirectResponse("/login", 303)

    coins = load_coins()
    rows = []

    avg_score = round(sum(c.get("score", 0) for c in coins) / len(coins), 1) if coins else 0
    top_rating = max((c.get("rating_label", "EARLY") for c in coins), default="-")

    stats_html = f"""
<div style='display:grid;grid-template-columns:repeat(3,1fr);gap:16px;margin-bottom:20px'>
  <div class='card' style='padding:18px'>
    <div class='muted'>Saved Ideas</div>
    <div style='font-size:32px;font-weight:900'>{len(coins)}</div>
  </div>
  <div class='card' style='padding:18px'>
    <div class='muted'>Average Score</div>
    <div style='font-size:32px;font-weight:900'>{avg_score}</div>
  </div>
  <div class='card' style='padding:18px'>
    <div class='muted'>Top Rating</div>
    <div style='font-size:32px;font-weight:900'>{esc(top_rating)}</div>
  </div>
</div>
"""

    for c in reversed(coins):
        width = max(0, min(100, int(c.get("score", 0)) * 4))
        rows.append(
            f"""
<div class='card hover-lift' style='padding:20px'>
  <div style='display:flex;justify-content:space-between;gap:12px;align-items:flex-start'>
    <div>
      <div style='font-size:24px;font-weight:900'>{esc(c.get('name',''))} <span style='color:#d0d0d0'>({esc(c.get('symbol',''))})</span></div>
      <div class='muted' style='margin-top:6px'>{esc(c.get('theme',''))} - {esc(c.get('rating_label','EARLY'))} - score {esc(c.get('score',0))}/30</div>
    </div>
    <div class='badge'>{esc(c.get('status','draft'))}</div>
  </div>

  <div style='height:14px;background:#1b1c1f;border-radius:999px;overflow:hidden;border:1px solid #45464d;margin:16px 0'>
    <div style='height:100%;width:{width}%;background:linear-gradient(90deg,#d5d5d5,#22c55e)'></div>
  </div>

  <div class='muted' style='font-size:12px;text-transform:uppercase;letter-spacing:.08em'>Narrative</div>
  <div style='margin-top:8px;line-height:1.6'>{esc(c.get('narrative',''))}</div>

  <div style='display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin-top:16px'>
    <div class='list-item'><span class='muted' style='display:block;font-size:12px;margin-bottom:6px'>Supply</span><b>{esc(c.get('supply','-'))}</b></div>
    <div class='list-item'><span class='muted' style='display:block;font-size:12px;margin-bottom:6px'>Creator</span><b>{esc(c.get('creator_allocation','-'))}%</b></div>
    <div class='list-item'><span class='muted' style='display:block;font-size:12px;margin-bottom:6px'>Liquidity</span><b>${esc(c.get('liquidity','-'))}</b></div>
    <div class='list-item'><span class='muted' style='display:block;font-size:12px;margin-bottom:6px'>Theme</span><b>{esc(c.get('theme','-'))}</b></div>
  </div>

  <div style='display:flex;gap:10px;flex-wrap:wrap;margin-top:16px'>
    <a class='btn' href='/coin/{esc(c["id"])}'>Open Detail</a>
    <a class='btn' href='/api/export/{esc(c["id"])}' target='_blank'>TXT Export</a>
    <a class='btn' href='/api/export-json/{esc(c["id"])}' target='_blank'>JSON Export</a>
    <form method='post' action='/delete/{esc(c["id"])}' onsubmit="return confirm('Delete this coin?')">
      <button class='btn' style='background:linear-gradient(135deg,#b91c1c,#ef4444);border:none' type='submit'>Delete</button>
    </form>
  </div>
</div>
"""
        )

    body = f"""
{stats_html}

<div style='display:grid;grid-template-columns:repeat(2,1fr);gap:16px'>
  {''.join(rows) if rows else '<div class="card" style="padding:30px;color:#b7b7b7">No saved coins yet. Go to the toolkit and save one.</div>'}
</div>
"""
    return page("/coins", "Saved Ideas Dashboard", body, user)

@app.get("/coin/{coin_id}", response_class=HTMLResponse)
def coin_detail(coin_id: str, session_token: Optional[str] = Cookie(default=None)):
    user = require_user(session_token)
    c = get_coin_or_404(coin_id)
    export_text_js = build_export_text(c).replace("\\", "\\\\").replace("`", "\\`")

    body = f"""
<div class='card hover-lift' style='padding:20px;margin-bottom:16px'>
  <div style='display:flex;justify-content:space-between;gap:12px;align-items:flex-start'>
    <div>
      <div style='font-size:30px;font-weight:900'>{esc(c['name'])} <span style='color:#d0d0d0'>({esc(c['symbol'])})</span></div>
      <div class='muted' style='margin-top:6px'>{esc(c['theme'])} - {esc(c.get('rating_label','EARLY'))} - score {esc(c.get('score',0))}/30</div>
    </div>
    <div class='badge'>{esc(c.get('status','draft'))}</div>
  </div>

  <div style='display:flex;gap:10px;flex-wrap:wrap;margin-top:16px'>
    <a class='btn' href='/api/export/{esc(c["id"])}' target='_blank'>TXT Export</a>
    <a class='btn' href='/api/export-json/{esc(c["id"])}' target='_blank'>JSON Export</a>
    <button class='btn' onclick='copyKit()'>Copy Full Launch Kit</button>
  </div>
</div>

<div style='display:grid;grid-template-columns:1fr 1fr;gap:16px'>
  <div class='card hover-lift' style='padding:20px'>
    <h3>Concept</h3>
    <div class='list'>
      <div class='list-item'><b>Narrative:</b> {esc(c.get('narrative',''))}</div>
      <div class='list-item'><b>Tagline:</b> {esc(c.get('tagline',''))}</div>
      <div class='list-item'><b>Supply:</b> {esc(c.get('supply'))}</div>
      <div class='list-item'><b>Creator Allocation:</b> {esc(c.get('creator_allocation'))}%</div>
      <div class='list-item'><b>Liquidity:</b> ${esc(c.get('liquidity'))}</div>
    </div>
  </div>

  <div class='card hover-lift' style='padding:20px'>
    <h3>Score Breakdown</h3>
    <div class='list'>
      {''.join(f"<div class='list-item'><b>{esc(k.replace('_',' ').title())}:</b> {esc(v)}</div>" for k,v in c.get('score_breakdown',{}).items())}
    </div>

    <h3 style='margin-top:16px'>Warnings</h3>
    <div class='list'>
      {''.join(f"<div class='list-item' style='border-color:#6a5321;background:#40331a'>{esc(w)}</div>" for w in c.get('score_warnings',[])) or "<div class='list-item'>No warnings.</div>"}
    </div>
  </div>

  <div class='card hover-lift' style='padding:20px'>
    <h3>Launch Steps</h3>
    <div class='list'>
      {''.join(f"<div class='list-item'>{esc(s)}</div>" for s in c.get('launch_steps',[]))}
    </div>

    <h3 style='margin-top:16px'>Launch Simulator</h3>
    <div class='list'>
      <div class='list-item'><b>Attention Score:</b> {esc(c.get('simulator',{}).get('attention_score'))}</div>
      <div class='list-item'><b>Virality Score:</b> {esc(c.get('simulator',{}).get('virality_score'))}</div>
      <div class='list-item'><b>Trust Score:</b> {esc(c.get('simulator',{}).get('trust_score'))}</div>
      <div class='list-item'><b>Best Style:</b> {esc(c.get('simulator',{}).get('best_style'))}</div>
      <div class='list-item'><b>Best Launch Window:</b> {esc(c.get('simulator',{}).get('best_launch_window'))}</div>
    </div>
  </div>

  <div class='card hover-lift' style='padding:20px'>
    <h3>Marketing Pack</h3>
    <pre>{esc(c.get('marketing',{}).get('tweet',''))}</pre>
    <h3>Thread</h3>
    <pre>{esc(chr(10).join(c.get('marketing',{}).get('thread',[])))}</pre>
    <h3>Telegram Shill</h3>
    <pre>{esc(c.get('marketing',{}).get('telegram',''))}</pre>
    <h3>Reddit Title</h3>
    <pre>{esc(c.get('marketing',{}).get('reddit_title',''))}</pre>
    <h3>Logo Prompt</h3>
    <pre>{esc(c.get('marketing',{}).get('logo_prompt',''))}</pre>
    <h3>Meme Prompt</h3>
    <pre>{esc(c.get('marketing',{}).get('meme_prompt',''))}</pre>
  </div>
</div>

<script>
const exportText = `{export_text_js}`;
function copyKit() {{
  navigator.clipboard.writeText(exportText);
}}
</script>
"""
    return page("/coins", f"{c['name']} - Coin Detail", body, user)


@app.post("/delete/{coin_id}")
def delete_page(coin_id: str, session_token: Optional[str] = Cookie(default=None)):
    require_user(session_token)
    api_delete_coin(coin_id, session_token)
    return RedirectResponse("/coins", 303)


@app.get("/admin", response_class=HTMLResponse)
def admin_page(session_token: Optional[str] = Cookie(default=None)):
    admin = require_admin(session_token)

    conn = db()
    users = conn.execute("SELECT * FROM users ORDER BY created_at DESC").fetchall()
    emails = conn.execute("SELECT * FROM email_logs ORDER BY created_at DESC LIMIT 30").fetchall()
    conn.close()

    user_rows = "".join(
        f"""
<tr>
  <td>{esc(u['email'])}</td>
  <td>{esc(u['plan'])}</td>
  <td>{'Yes' if u['plan_active'] else 'No'}</td>
  <td>{'Yes' if u['is_admin'] else 'No'}</td>
  <td>
    <form method='post' action='/admin/plan' style='display:flex;gap:8px;flex-wrap:wrap'>
      <input type='hidden' name='user_id' value='{u['id']}'>
      <select name='plan'>
        <option {'selected' if u['plan']=='free' else ''}>free</option>
        <option {'selected' if u['plan']=='pro' else ''}>pro</option>
        <option {'selected' if u['plan']=='creator' else ''}>creator</option>
        <option {'selected' if u['plan']=='lifetime' else ''}>lifetime</option>
      </select>
      <select name='active'>
        <option value='1' {'selected' if u['plan_active'] else ''}>active</option>
        <option value='0' {'selected' if not u['plan_active'] else ''}>inactive</option>
      </select>
      <button class='btn' type='submit'>Update</button>
    </form>
  </td>
</tr>
"""
        for u in users
    )

    email_rows = "".join(
        f"""
<tr>
  <td>{esc(e['email'])}</td>
  <td>{esc(e['subject'])}</td>
  <td>{esc(e['status'])}</td>
  <td>{time.strftime('%Y-%m-%d %H:%M', time.localtime(e['created_at']))}</td>
</tr>
"""
        for e in emails
    )

    body = f"""
<div class='card' style='padding:24px'>
  <div class='badge'>ADMIN</div>
  <h2 style='margin:16px 0 8px'>Users</h2>
  <div style='overflow:auto'>
    <table>
      <tr>
        <th>Email</th>
        <th>Plan</th>
        <th>Active</th>
        <th>Admin</th>
        <th>Update</th>
      </tr>
      {user_rows}
    </table>
  </div>
</div>

<div class='card' style='padding:24px;margin-top:18px'>
  <h2 style='margin:0 0 14px'>Recent Email Logs</h2>
  <div style='overflow:auto'>
    <table>
      <tr>
        <th>Email</th>
        <th>Subject</th>
        <th>Status</th>
        <th>Created</th>
      </tr>
      {email_rows}
    </table>
  </div>
</div>
"""
    return page("/admin", "Admin", body, admin)


@app.post("/admin/plan")
def admin_update_plan(
    user_id: int = Form(...),
    plan: str = Form(...),
    active: int = Form(...),
    session_token: Optional[str] = Cookie(default=None),
):
    require_admin(session_token)
    plan = plan.strip().lower()

    if plan not in PLAN_RANK:
        raise HTTPException(status_code=400, detail="Invalid plan")

    conn = db()
    user = conn.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
    if not user:
        conn.close()
        raise HTTPException(status_code=404, detail="User not found")

    conn.execute(
        "UPDATE users SET plan=?, plan_active=?, updated_at=? WHERE id=?",
        (plan, 1 if str(active) == "1" else 0, int(time.time()), user_id),
    )
    conn.commit()
    conn.close()

    send_email_log(user_id, user["email"], "Coinbuddy plan updated", f"Your plan is now {plan.title()}.")
    return RedirectResponse("/admin", 303)
