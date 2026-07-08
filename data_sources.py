"""
data_sources.py — ринкові та новинні джерела для NASDAQ100 Signal Bot.

Пріоритет джерел (за дослідженням 2026):
  1. FRED API (api.stlouisfed.org) — 10Y yield, реальна дохідність, VIX — БЕЗКОШТОВНО
  2. BLS API (api.bls.gov) — CPI, PPI, NFP — БЕЗКОШТОВНО
  3. Yahoo Finance (yfinance) — NQ, QQQ, SOX, NVDA, VIX — без ключа
  4. Finnhub — новини, котирування — 60 req/хв безкоштовно
  5. Google News RSS — без ключа, без лімітів
  6. SEC EDGAR RSS — earnings 8-K, без ключа, 10 req/сек

Кожна функція: (status, data)
  "ok" / "free" / "no_key" / "error"
"""
import logging
import requests
import config

log = logging.getLogger("data_sources")

_HTTP_TIMEOUT = 12
_session = requests.Session()
_session.headers.update({"User-Agent": "Nasdaq100SignalBot/1.0 contact@example.com"})


def _safe_get(url, params=None, headers=None, timeout=_HTTP_TIMEOUT):
    try:
        r = _session.get(url, params=params, headers=headers, timeout=timeout)
        if r.status_code == 200:
            return r
        log.warning("HTTP %s для %s", r.status_code, url)
        return None
    except Exception as e:
        log.warning("Помилка запиту %s: %s", url, e)
        return None


# ═════════════════════════════════════════════════════════════════════════════
# РИНКОВІ ДАНІ
# ═════════════════════════════════════════════════════════════════════════════

def fetch_yfinance_quotes() -> tuple[str, dict]:
    """
    Yahoo Finance (yfinance) — БЕЗ ключа.
    Повертає {name: {price, change_pct_5m, status}}.
    Тікери: NQ (NASDAQ100 ф'ючерс), QQQ, SOX, VIX, US10Y, DXY, NVDA, NIKKEI...
    """
    try:
        import yfinance as yf
    except ImportError:
        return "error", {"error": "yfinance не встановлено"}

    out = {}
    try:
        tickers_str = " ".join(config.TICKERS.values())
        data = yf.download(
            tickers=tickers_str, period="1d", interval="5m",
            progress=False, group_by="ticker", threads=True,
        )
        for name, symbol in config.TICKERS.items():
            try:
                df = data[symbol] if symbol in data.columns.get_level_values(0) else None
                if df is None or df.empty:
                    out[name] = {"price": None, "change_pct_5m": None, "status": "no_data"}
                    continue
                closes = df["Close"].dropna()
                if len(closes) == 0:
                    out[name] = {"price": None, "change_pct_5m": None, "status": "no_data"}
                    continue
                last = float(closes.iloc[-1])
                change_5m = None
                if len(closes) >= 2:
                    prev = float(closes.iloc[-2])
                    if prev:
                        change_5m = round((last - prev) / prev * 100, 4)
                out[name] = {"price": round(last, 4), "change_pct_5m": change_5m, "status": "ok"}
            except Exception as e:
                out[name] = {"price": None, "change_pct_5m": None, "status": f"error: {e}"}
        return "free", out
    except Exception as e:
        log.error("yfinance batch error: %s", e)
        return "error", {"error": str(e)}


def fetch_fred_series(series_id: str = "DGS10") -> tuple[str, dict]:
    """
    FRED API (api.stlouisfed.org) — БЕЗКОШТОВНО, 120 req/хв.
    Найважливіші серії для NDX:
      DGS10   — 10-річна дохідність Treasury (ГОЛОВНИЙ індикатор)
      DFII10  — Реальна 10-річна дохідність (TIPS)
      T10YIE  — Breakeven інфляція 10Y
      VIXCLS  — VIX (закриття)
      DCOILBRENTEU — Нафта Brent
      FEDFUNDS — Ефективна ставка ФРС
    """
    if not config.FRED_API_KEY:
        return "no_key", {}
    r = _safe_get(
        "https://api.stlouisfed.org/fred/series/observations",
        params={
            "series_id": series_id, "api_key": config.FRED_API_KEY,
            "file_type": "json", "sort_order": "desc", "limit": 5,
        },
    )
    if not r:
        return "error", {}
    try:
        obs = r.json().get("observations", [])
        # Беремо останнє не-порожнє значення
        for o in obs:
            if o.get("value") and o["value"] != ".":
                return "ok", {"series_id": series_id, "date": o["date"],
                               "value": float(o["value"])}
        return "error", {"error": "no valid value"}
    except Exception as e:
        return "error", {"error": str(e)}


def fetch_fred_macro_snapshot() -> tuple[str, dict]:
    """
    Забирає кілька ключових FRED серій за один прохід.
    Повертає {series_name: {date, value}}.
    """
    if not config.FRED_API_KEY:
        return "no_key", {}
    result = {}
    for name, series_id in config.FRED_SERIES.items():
        status, data = fetch_fred_series(series_id)
        if status == "ok":
            result[name] = data
        else:
            result[name] = {"date": None, "value": None}
    return "ok", result


def fetch_finnhub_quote(symbol: str = "NVDA") -> tuple[str, dict]:
    """Finnhub — US stocks real-time, 60 req/хв безкоштовно."""
    if not config.FINNHUB_API_KEY:
        return "no_key", {}
    r = _safe_get(
        "https://finnhub.io/api/v1/quote",
        params={"symbol": symbol, "token": config.FINNHUB_API_KEY},
    )
    if not r:
        return "error", {}
    try:
        return "ok", r.json()
    except Exception as e:
        return "error", {"error": str(e)}


def fetch_alphavantage_quote(symbol: str = "QQQ") -> tuple[str, dict]:
    """Alpha Vantage — 25 req/день на free tier."""
    if not config.ALPHAVANTAGE_API_KEY:
        return "no_key", {}
    r = _safe_get(
        "https://www.alphavantage.co/query",
        params={"function": "GLOBAL_QUOTE", "symbol": symbol,
                "apikey": config.ALPHAVANTAGE_API_KEY},
    )
    if not r:
        return "error", {}
    try:
        data = r.json()
        if "Global Quote" not in data:
            return "error", {"error": "no data / rate limited"}
        return "ok", data["Global Quote"]
    except Exception as e:
        return "error", {"error": str(e)}


def fetch_twelvedata_quote(symbol: str = "QQQ") -> tuple[str, dict]:
    """Twelve Data — 800 req/день free."""
    if not config.TWELVEDATA_API_KEY:
        return "no_key", {}
    r = _safe_get(
        "https://api.twelvedata.com/quote",
        params={"symbol": symbol, "apikey": config.TWELVEDATA_API_KEY},
    )
    if not r:
        return "error", {}
    try:
        data = r.json()
        if "code" in data and data.get("code") != 200:
            return "error", data
        return "ok", data
    except Exception as e:
        return "error", {"error": str(e)}


# ═════════════════════════════════════════════════════════════════════════════
# НОВИННІ ДЖЕРЕЛА
# ═════════════════════════════════════════════════════════════════════════════

# Ключові запити для NASDAQ100-релевантних новин
_NDX_QUERIES = [
    "NASDAQ technology stocks",
    "Federal Reserve interest rates",
    "NVIDIA AI chips earnings",
    "US tariffs tech",
    "US CPI inflation Fed",
]


def fetch_google_news_rss() -> tuple[str, list[dict]]:
    """Google News RSS — БЕЗ ключа, без лімітів."""
    try:
        import feedparser
    except ImportError:
        return "error", []

    items = []
    for q in _NDX_QUERIES:
        url = f"https://news.google.com/rss/search?q={requests.utils.quote(q)}&hl=en-US&gl=US&ceid=US:en"
        try:
            feed = feedparser.parse(url)
            for e in feed.entries[:8]:
                items.append({
                    "title": e.get("title", ""),
                    "link": e.get("link", ""),
                    "published": e.get("published", ""),
                    "source": "Google News",
                    "query": q,
                })
        except Exception as e:
            log.warning("Google News RSS '%s' помилка: %s", q, e)

    seen, dedup = set(), []
    for it in items:
        key = it["title"].strip().lower()[:90]
        if key and key not in seen:
            seen.add(key)
            dedup.append(it)
    return "free", dedup


def fetch_fed_rss() -> tuple[str, list[dict]]:
    """
    Federal Reserve RSS — ОФІЦІЙНО, без ключа, майже real-time.
    Прес-релізи, промови (speeches), testimonies.
    """
    try:
        import feedparser
    except ImportError:
        return "error", []

    items = []
    fed_feeds = {
        "Fed Press Releases": "https://www.federalreserve.gov/feeds/press_all.xml",
        "Fed Speeches": "https://www.federalreserve.gov/feeds/speeches.xml",
    }
    for name, url in fed_feeds.items():
        try:
            feed = feedparser.parse(url)
            for e in feed.entries[:5]:
                items.append({
                    "title": e.get("title", ""),
                    "link": e.get("link", ""),
                    "published": e.get("published", ""),
                    "source": name,
                })
        except Exception as ex:
            log.warning("Fed RSS '%s' помилка: %s", name, ex)
    return "free", items


def fetch_whitehouse_rss() -> tuple[str, list[dict]]:
    """
    WhiteHouse.gov / Federal Register RSS — виконавчі укази, тарифи.
    Тарифні анонси — одні з найбільших тригерів NDX у 2026.
    """
    try:
        import feedparser
    except ImportError:
        return "error", []

    items = []
    feeds = {
        "Federal Register Exec Orders": (
            "https://www.federalregister.gov/api/v1/documents.rss?"
            "conditions[type][]=PRESDOCU&conditions[presidential_document_type][]=executive_order"
        ),
        "Federal Register All Recent": (
            "https://www.federalregister.gov/documents/current.rss"
        ),
    }
    for name, url in feeds.items():
        try:
            feed = feedparser.parse(url)
            for e in feed.entries[:5]:
                items.append({
                    "title": e.get("title", ""),
                    "link": e.get("link", ""),
                    "published": e.get("published", ""),
                    "source": name,
                })
        except Exception as ex:
            log.warning("WhiteHouse/FedRegister RSS '%s' помилка: %s", name, ex)
    return "free", items


def fetch_sec_edgar_rss() -> tuple[str, list[dict]]:
    """
    SEC EDGAR Latest Filings RSS — 8-K (earnings) в реальному часі.
    Без ключа, 10 req/сек ліміт. Earnings NVIDIA/Apple/Microsoft виходять тут першими.
    """
    try:
        import feedparser
    except ImportError:
        return "error", []

    items = []
    # Latest 8-K filings (earnings, major events)
    url = "https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K&dateb=&owner=include&count=20&search_text=&output=atom"
    try:
        feed = feedparser.parse(url)
        # Відфільтровуємо топ-компоненти NDX
        ndx_tickers = {"nvda", "aapl", "msft", "meta", "amzn", "googl", "goog",
                       "avgo", "tsla", "amd", "intc", "mu", "qcom"}
        for e in feed.entries[:20]:
            title = e.get("title", "").lower()
            if any(t in title for t in ndx_tickers):
                items.append({
                    "title": e.get("title", ""),
                    "link": e.get("link", ""),
                    "published": e.get("published", ""),
                    "source": "SEC EDGAR 8-K",
                })
    except Exception as ex:
        log.warning("SEC EDGAR RSS помилка: %s", ex)
    return "free", items


def fetch_newsapi() -> tuple[str, list[dict]]:
    """NewsAPI.org — dev-only, 24h delay на free. Використовувати тільки як backup."""
    if not config.NEWS_API_KEY:
        return "no_key", []
    r = _safe_get(
        "https://newsapi.org/v2/everything",
        params={"q": "NASDAQ Federal Reserve interest rates tariff AI",
                "language": "en", "sortBy": "publishedAt",
                "pageSize": 10, "apiKey": config.NEWS_API_KEY},
    )
    if not r:
        return "error", []
    try:
        data = r.json()
        if data.get("status") != "ok":
            return "error", []
        return "ok", [{"title": a["title"], "link": a["url"],
                       "source": a["source"]["name"],
                       "published": a.get("publishedAt", "")}
                      for a in data.get("articles", [])]
    except Exception:
        return "error", []


def fetch_gnews() -> tuple[str, list[dict]]:
    """GNews.io — 100 req/день free."""
    if not config.GNEWS_API_KEY:
        return "no_key", []
    r = _safe_get(
        "https://gnews.io/api/v4/search",
        params={"q": "NASDAQ Federal Reserve AI chips tariff",
                "lang": "en", "max": 10, "apikey": config.GNEWS_API_KEY},
    )
    if not r:
        return "error", []
    try:
        data = r.json()
        return "ok", [{"title": a["title"], "link": a["url"],
                       "source": a.get("source", {}).get("name", "GNews"),
                       "published": a.get("publishedAt", "")}
                      for a in data.get("articles", [])]
    except Exception:
        return "error", []


def fetch_newsdata() -> tuple[str, list[dict]]:
    """NewsData.io — 200 credits/день free."""
    if not config.NEWSDATA_API_KEY:
        return "no_key", []
    r = _safe_get(
        "https://newsdata.io/api/1/news",
        params={"apikey": config.NEWSDATA_API_KEY,
                "q": "NASDAQ Federal Reserve", "language": "en"},
    )
    if not r:
        return "error", []
    try:
        data = r.json()
        return "ok", [{"title": a["title"], "link": a.get("link", ""),
                       "source": a.get("source_id", "NewsData"),
                       "published": a.get("pubDate", "")}
                      for a in data.get("results", []) or []]
    except Exception:
        return "error", []


def fetch_marketaux() -> tuple[str, list[dict]]:
    """Marketaux — фінансові новини з тікер-тегами."""
    if not config.MARKETAUX_API_KEY:
        return "no_key", []
    r = _safe_get(
        "https://api.marketaux.com/v1/news/all",
        params={"symbols": "NVDA,QQQ,AAPL,MSFT,META",
                "filter_entities": "true",
                "language": "en",
                "api_token": config.MARKETAUX_API_KEY, "limit": 10},
    )
    if not r:
        return "error", []
    try:
        data = r.json()
        return "ok", [{"title": a["title"], "link": a.get("url", ""),
                       "source": a.get("source", "Marketaux"),
                       "published": a.get("published_at", "")}
                      for a in data.get("data", [])]
    except Exception:
        return "error", []


def fetch_guardian() -> tuple[str, list[dict]]:
    """The Guardian — 5000 req/день FREE, найкращий по ліміту серед платних."""
    if not config.GUARDIAN_API_KEY:
        return "no_key", []
    r = _safe_get(
        "https://content.guardianapis.com/search",
        params={"q": "Federal Reserve NASDAQ technology tariff",
                "api-key": config.GUARDIAN_API_KEY,
                "page-size": 10, "section": "business"},
    )
    if not r:
        return "error", []
    try:
        data = r.json()
        results = data.get("response", {}).get("results", [])
        return "ok", [{"title": a["webTitle"], "link": a.get("webUrl", ""),
                       "source": "The Guardian",
                       "published": a.get("webPublicationDate", "")}
                      for a in results]
    except Exception:
        return "error", []


def fetch_nytimes() -> tuple[str, list[dict]]:
    """NYTimes API — фінансові та технологічні новини."""
    if not config.NYTIMES_API_KEY:
        return "no_key", []
    r = _safe_get(
        "https://api.nytimes.com/svc/search/v2/articlesearch.json",
        params={"q": "Federal Reserve NASDAQ technology",
                "api-key": config.NYTIMES_API_KEY},
    )
    if not r:
        return "error", []
    try:
        data = r.json()
        docs = data.get("response", {}).get("docs", [])
        return "ok", [{"title": d.get("headline", {}).get("main", ""),
                       "link": d.get("web_url", ""), "source": "NYTimes",
                       "published": d.get("pub_date", "")} for d in docs]
    except Exception:
        return "error", []


def fetch_currents() -> tuple[str, list[dict]]:
    """Currents API."""
    if not config.CURRENTS_API_KEY:
        return "no_key", []
    r = _safe_get(
        "https://api.currentsapi.services/v1/search",
        params={"keywords": "NASDAQ Federal Reserve technology",
                "language": "en", "apiKey": config.CURRENTS_API_KEY},
    )
    if not r:
        return "error", []
    try:
        data = r.json()
        return "ok", [{"title": a["title"], "link": a.get("url", ""),
                       "source": "Currents API", "published": a.get("published", "")}
                      for a in data.get("news", [])]
    except Exception:
        return "error", []


def fetch_finnhub_news() -> tuple[str, list[dict]]:
    """Finnhub news — general category, фільтруємо tech/macro."""
    if not config.FINNHUB_API_KEY:
        return "no_key", []
    r = _safe_get(
        "https://finnhub.io/api/v1/news",
        params={"category": "general", "token": config.FINNHUB_API_KEY},
    )
    if not r:
        return "error", []
    try:
        data = r.json()
        ndx_kw = {"nasdaq", "fed ", "federal reserve", "nvidia", "apple", "microsoft",
                  "tariff", "inflation", "interest rate", "ai ", "chip", "semiconductor"}
        out = [{"title": a["headline"], "link": a.get("url", ""),
               "source": a.get("source", "Finnhub"), "published": ""}
               for a in data
               if any(kw in a.get("headline", "").lower() for kw in ndx_kw)]
        return "ok", out[:12]
    except Exception:
        return "error", []


# ═════════════════════════════════════════════════════════════════════════════
# АГРЕГАТОРИ
# ═════════════════════════════════════════════════════════════════════════════

NEWS_FETCHERS = {
    "Google News (NASDAQ)":  fetch_google_news_rss,
    "Federal Reserve RSS":   fetch_fed_rss,
    "White House / FedReg":  fetch_whitehouse_rss,
    "SEC EDGAR 8-K":         fetch_sec_edgar_rss,
    "Finnhub News":          fetch_finnhub_news,
    "The Guardian":          fetch_guardian,
    "Marketaux":             fetch_marketaux,
    "GNews.io":              fetch_gnews,
    "NewsData.io":           fetch_newsdata,
    "NYTimes":               fetch_nytimes,
    "Currents API":          fetch_currents,
    "NewsAPI.org":           fetch_newsapi,
}

MARKET_FETCHERS = {
    "Yahoo Finance (yfinance)": fetch_yfinance_quotes,
    "FRED (St. Louis Fed)":     fetch_fred_macro_snapshot,
    "Finnhub Quote":            fetch_finnhub_quote,
    "Alpha Vantage":            fetch_alphavantage_quote,
    "Twelve Data":              fetch_twelvedata_quote,
}

FREE_SOURCES = {
    "Google News (NASDAQ)", "Federal Reserve RSS",
    "White House / FedReg", "SEC EDGAR 8-K", "Yahoo Finance (yfinance)",
}


def fetch_all_news() -> tuple[list[dict], dict[str, str]]:
    """Збирає новини з усіх джерел. Повертає (items, status_map)."""
    items: list[dict] = []
    status_map: dict[str, str] = {}
    for name, fn in NEWS_FETCHERS.items():
        try:
            status, data = fn()
        except Exception as e:
            log.error("Джерело '%s' впало: %s", name, e)
            status, data = "error", []
        status_map[name] = status
        if isinstance(data, list):
            items.extend(data)

    # Дедуплікація
    seen, dedup = set(), []
    for it in items:
        key = it.get("title", "").strip().lower()[:90]
        if key and key not in seen:
            seen.add(key)
            dedup.append(it)
    return dedup, status_map


def fetch_market_snapshot() -> tuple[dict, dict[str, str]]:
    """Yahoo Finance + FRED snapshot для поточного стану ринку."""
    status_map = {}
    status, quotes = fetch_yfinance_quotes()
    status_map["Yahoo Finance (yfinance)"] = status

    # FRED — дохідності та VIX (важливіше ніж для CHINA50!)
    if config.FRED_API_KEY:
        fred_status, fred_data = fetch_fred_macro_snapshot()
        status_map["FRED (St. Louis Fed)"] = fred_status
        if fred_status == "ok":
            # Додаємо FRED дані до quotes для signal_engine
            for name, val in fred_data.items():
                if val.get("value") is not None:
                    quotes[name] = {
                        "price": val["value"],
                        "change_pct_5m": None,
                        "status": "ok",
                        "source": "FRED",
                        "date": val.get("date"),
                    }
    else:
        status_map["FRED (St. Louis Fed)"] = "no_key"

    status_map["Finnhub Quote"]  = "no_key" if not config.FINNHUB_API_KEY else "ok"
    status_map["Alpha Vantage"]  = "no_key" if not config.ALPHAVANTAGE_API_KEY else "ok"
    status_map["Twelve Data"]    = "no_key" if not config.TWELVEDATA_API_KEY else "ok"
    return quotes, status_map


def check_all_sources() -> dict[str, str]:
    """Повна перевірка для /status."""
    status_map = {}
    status_map["Telegram Bot"] = "ok" if config.TELEGRAM_BOT_TOKEN else "no_key"
    status_map["OpenAI (Claude/GPT)"] = "ok" if config.OPENAI_API_KEY else "no_key"
    _, m_status = fetch_market_snapshot()
    status_map.update(m_status)
    for name, fn in NEWS_FETCHERS.items():
        try:
            s, _ = fn()
        except Exception:
            s = "error"
        status_map[name] = s
    status_map["Календар подій (вбудований)"] = "free"
    return status_map
