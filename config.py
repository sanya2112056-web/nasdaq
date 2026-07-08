"""
config.py — конфігурація NASDAQ100 Signal Bot (BingX ф'ючерси).
Усі ключі читаються з env (Railway → Variables). Дефолти безпечні.
"""
import os


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, str(default)))
    except (TypeError, ValueError):
        return default


# ── Core (обов'язкові) ────────────────────────────────────────────────────────
TELEGRAM_BOT_TOKEN = _env("TELEGRAM_BOT_TOKEN")
ADMIN_CHAT_ID      = _env("ADMIN_CHAT_ID")   # опційно, для watchdog-алертів

OPENAI_API_KEY = _env("OPENAI_API_KEY")
OPENAI_MODEL   = _env("OPENAI_MODEL", "gpt-4o-mini")

# ── Ринкові / макро джерела ───────────────────────────────────────────────────
FRED_API_KEY         = _env("FRED_API_KEY")          # api.stlouisfed.org — БЕЗКОШТОВНО
FINNHUB_API_KEY      = _env("FINNHUB_API_KEY")        # finnhub.io — БЕЗКОШТОВНО (60 req/хв)
ALPHAVANTAGE_API_KEY = _env("ALPHAVANTAGE_API_KEY")   # alphavantage.co — 25 req/день
TWELVEDATA_API_KEY   = _env("TWELVEDATA_API_KEY")     # twelvedata.com — 800 req/день

# ── Новинні джерела ───────────────────────────────────────────────────────────
NEWS_API_KEY      = _env("NEWS_API_KEY")       # NewsAPI.org (dev only, 24h delay)
GNEWS_API_KEY     = _env("GNEWS_API_KEY")       # GNews.io — 100/день
NEWSDATA_API_KEY  = _env("NEWSDATA_API_KEY")    # NewsData.io — 200/день
MARKETAUX_API_KEY = _env("MARKETAUX_API_KEY")   # Marketaux — фінансові новини
GUARDIAN_API_KEY  = _env("GUARDIAN_API_KEY")    # The Guardian — 5000/день (найкраще!)
NYTIMES_API_KEY   = _env("NYTIMES_API_KEY")     # NYTimes
CURRENTS_API_KEY  = _env("CURRENTS_API_KEY")    # Currents API

# ── Параметри роботи бота ─────────────────────────────────────────────────────
MARKET_POLL_SEC    = max(_env_int("MARKET_POLL_SEC", 120), 60)
NEWS_POLL_SEC      = max(_env_int("NEWS_POLL_SEC", 900), 300)    # 15 хв
PULSE_INTERVAL_SEC = _env_int("PULSE_INTERVAL_SEC", 3600)        # щогодини

# Тихі години UTC (коли NASDAQ закритий: 21:00-13:30 UTC)
# За замовчуванням тихо коли ринок закритий, але сильні сигнали шлються завжди
QUIET_HOURS = _env("QUIET_HOURS", "21:00-13:30")

PORT = _env_int("PORT", 8080)

# ── Тікери-проксі (Yahoo Finance, без ключа) ──────────────────────────────────
TICKERS = {
    # Головний актив
    "NQ":      "NQ=F",        # NASDAQ100 ф'ючерс — ГОЛОВНИЙ тікер
    "QQQ":     "QQQ",         # QQQ ETF — проксі NASDAQ100
    # Провідні індикатори (leading indicators)
    "US10Y":   "^TNX",        # 10Y Treasury Yield — НАЙВАЖЛИВІШИЙ мак-індикатор
    "VIX":     "^VIX",        # Індекс волатильності (страху) — лід-індикатор
    "DXY":     "DX-Y.NYB",   # Dollar Index — кореляція з tech
    # Суміжні ринки — сигнали напрямку
    "SPY":     "SPY",         # S&P500 ETF — ширший ринок
    "SOX":     "^SOX",        # Індекс напівпровідників Philadelphia — AI/chips лід
    "ES":      "ES=F",        # S&P500 ф'ючерс — ніч/pre-market
    # AI/Chips — топ-важелі NDX
    "NVDA":    "NVDA",        # NVIDIA — найважливіша компонента
    "AAPL":    "AAPL",        # Apple
    "MSFT":    "MSFT",        # Microsoft
    # Азія — pre-market лід
    "NIKKEI":  "^N225",       # Nikkei 225 — азійський лід
    # Крипто — ризик-проксі
    "BTC":     "BTC-USD",     # Bitcoin — корелює з NDX
}

# ── Серії FRED (Federal Reserve — БЕЗКОШТОВНО) ────────────────────────────────
FRED_SERIES = {
    "US10Y":     "DGS10",     # 10-річна дохідність Treasury
    "REAL10Y":   "DFII10",    # Реальна 10-річна дохідність (TIPS)
    "BREAKEVEN": "T10YIE",    # Breakeven інфляція 10Y
    "VIX_FRED":  "VIXCLS",    # VIX (закриття)
    "BRENT":     "DCOILBRENTEU",  # Нафта Brent (впливає через інфляцію)
    "FEDFUNDS":  "FEDFUNDS",  # Ефективна ставка ФРС
}

# ── Пороги сигналів (THR_*) ────────────────────────────────────────────────────
THR_NQ_MOVE_PCT      = _env_float("THR_NQ_MOVE_PCT", 0.4)     # % руху NQ за 5хв
THR_PROXY_MOVE_PCT   = _env_float("THR_PROXY_MOVE_PCT", 0.5)  # % руху SOX/QQQ за 5хв
THR_VIX_LEVEL        = _env_float("THR_VIX_LEVEL", 20.0)      # VIX вище = risk-off режим
THR_VIX_SPIKE        = _env_float("THR_VIX_SPIKE", 2.0)       # % стрибок VIX за 5хв
THR_US10Y_LEVEL      = _env_float("THR_US10Y_LEVEL", 4.5)     # 10Y вище = тиск на tech
THR_US10Y_MOVE       = _env_float("THR_US10Y_MOVE", 0.05)     # пунктів руху 10Y за сесію
THR_HIGH_STRENGTH    = _env_float("THR_HIGH_STRENGTH", 0.9)   # поріг для 🔥 HIGH
THR_EVENT_LOOKAHEAD_MIN = _env_int("THR_EVENT_LOOKAHEAD_MIN", 45)  # вікно "назріває", хв

# ── Торгова сесія NASDAQ (UTC) ────────────────────────────────────────────────
# Pre-market: 09:00–13:30 UTC (5:00–9:30 ET)
# Regular: 13:30–20:00 UTC (9:30–16:00 ET)
# After-hours: 20:00–01:00 UTC
NASDAQ_SESSIONS_UTC = [
    ("09:00", "20:00"),   # Pre-market + Regular (де є рух)
]
REGULAR_SESSION_UTC = ("13:30", "20:00")

# ── Файл стану ────────────────────────────────────────────────────────────────
STATE_PATH = _env("STATE_PATH", "data/state.json")

# ── Версія ────────────────────────────────────────────────────────────────────
BOT_VERSION = "1.0.0"
