"""
formatting.py — форматування повідомлень NASDAQ100 Signal Bot.
Напрямок: стрілки ↑/↓. Сила: 🔥/⚡. БЕЗ смайликів напрямку.
"""
from datetime import datetime, timezone
import config
from signal_engine import Signal


def _now_hm() -> str:
    return datetime.now(timezone.utc).strftime("%H:%M")


def _now_full() -> str:
    return datetime.now(timezone.utc).strftime("%d.%m.%Y %H:%M UTC")


def _arrow(direction: str) -> str:
    return "↑" if direction == "LONG" else "↓"


def _strength_emoji(strength: str) -> str:
    return "🔥" if strength == "HIGH" else "⚡"


def _session_label(now: datetime = None) -> str:
    if now is None:
        now = datetime.now(timezone.utc)
    hm = now.strftime("%H:%M")
    if "13:30" <= hm <= "20:00":
        return "🟢 Regular Session"
    elif "09:00" <= hm < "13:30":
        return "🟡 Pre-market"
    elif "20:00" <= hm or hm < "01:00":
        return "🌙 After-hours"
    return "⚫ Ринок закритий"


def format_signal_message(signal: Signal, ai_text: str | None,
                           source_tag: str = "openai") -> str:
    arrow = _arrow(signal.direction)
    strength_e = _strength_emoji(signal.strength)
    lo, hi = signal.expected_move_pct
    eta_lo, eta_hi = signal.eta_minutes
    session = _session_label()

    summary = (
        f"{arrow} {signal.direction} · {strength_e} {signal.strength} · "
        f"рух ~{lo}–{hi}% · старт ~{eta_lo}–{eta_hi} хв"
    )

    if ai_text:
        body = ai_text
    else:
        body = (
            f"Тригер: {signal.trigger_text}\n"
            f"Логіка: {signal.logic_text}\n"
            f"Рівні: вхід — ринок, стоп — за останнім свінг-екстремумом.\n"
            f"Що далі: стежити за US10Y yield та VIX для підтвердження."
        )

    return (
        f"📊 *NASDAQ100 SIGNAL* | {session}\n"
        f"📅 {_now_full()}\n"
        f"━━━━━━━━━━━━━━━━━━━━\n"
        f"{summary}\n\n"
        f"{body}\n\n"
        f"Джерело: {source_tag} · {_now_hm()} UTC · "
        "не фін. порада, ф'ючерси з плечем = ризик"
    )


def format_pulse_message(quotes: dict, next_event_text: str,
                          ai_text: str | None = None) -> str:
    session = _session_label()
    header = f"📊 Пульс NASDAQ100 | {session} | суттєвих тригерів немає"

    key_lines = []
    display = [
        ("NQ",     "NQ100 ф'ючерс"),
        ("QQQ",    "QQQ ETF"),
        ("US10Y",  "10Y Yield %"),
        ("VIX",    "VIX"),
        ("SOX",    "SOX (чипи)"),
        ("DXY",    "DXY долар"),
    ]
    for key, label in display:
        q = quotes.get(key, {})
        price = q.get("price")
        chg = q.get("change_pct_5m")
        if price is not None:
            chg_str = f"{chg:+.2f}%" if chg is not None else "—"
            key_lines.append(f"  {label}: {price} ({chg_str})")

    body = ai_text or "Ринок у боковику, значущих відхилень немає."

    return (
        f"{header}\n\n"
        f"{body}\n\n"
        f"Ключові дані:\n" + "\n".join(key_lines or ["  дані недоступні"]) + "\n\n"
        f"Найближча подія: {next_event_text}\n\n"
        f"{_now_hm()} UTC"
    )


def format_brewing_message(reason: str) -> str:
    return (
        f"⚠️ *Назріває сигнал NASDAQ100*\n\n"
        f"{reason}\n\n"
        f"{_now_hm()} UTC · стежте за наступним апдейтом"
    )


def format_status_message(status_map: dict[str, str], stats: dict,
                           subscriber_count: int) -> str:
    icons = {"ok": "✅", "free": "🆓", "no_key": "⛔", "error": "⚠️"}

    def line(name: str) -> str:
        st = status_map.get(name, "error")
        suffix = " — ключ не доданий" if st == "no_key" else ""
        return f"{icons.get(st, '⚠️')} {name}{suffix}"

    core = ["Telegram Bot", "OpenAI (Claude/GPT)"]
    market = ["Yahoo Finance (yfinance)", "FRED (St. Louis Fed)", "Finnhub Quote",
               "Alpha Vantage", "Twelve Data"]
    news = ["Google News (NASDAQ)", "Federal Reserve RSS", "White House / FedReg",
            "SEC EDGAR 8-K", "Finnhub News", "The Guardian", "Marketaux",
            "GNews.io", "NewsData.io", "NYTimes", "Currents API", "NewsAPI.org"]

    lines = ["🩺 *Перевірка API / джерел*\n"]
    lines.append("Обов'язкові (core):")
    lines.extend(line(n) for n in core)
    lines.append("\n📈 Ринкові / макро:")
    lines.extend(line(n) for n in market)
    lines.append("\n📰 Новинні джерела:")
    lines.extend(line(n) for n in news)
    lines.append("\n🗓 Календар подій (вбудований) — активний")
    lines.append("\n✅ працює · 🆓 без ключа · ⛔ ключ не додано · ⚠️ помилка")
    lines.append("\n— — —")

    cycles = stats.get("cycles", 0)
    last_cycle = stats.get("last_cycle_utc", "—")
    lines.append(
        f"📡 Читання: так · 🔁 циклів: {cycles} · "
        f"🕒 останній: {last_cycle} · 👥 підписників: {subscriber_count}"
    )
    return "\n".join(lines)


def format_start_message() -> str:
    return (
        "🤖 *NASDAQ100 Signal Bot (BingX Futures)*\n\n"
        "Автономний бот сигналів по NASDAQ100 (NQ100 ф'ючерс на BingX).\n\n"
        "Що відстежую:\n"
        "• US 10Y Treasury Yield — головний макро-індикатор\n"
        "• VIX — рівень і стрибки (risk-off)\n"
        "• NQ ф'ючерс, QQQ, SOX (напівпровідники)\n"
        "• NVIDIA/Apple/Microsoft — топ-компоненти\n"
        "• Nikkei 225 — азійський лід\n"
        "• CPI, PPI, PCE, NFP, FOMC — планові релізи\n"
        "• Тарифи США-Китай, chip ban, виконавчі укази\n"
        "• Earnings + Guidance топ-компаній\n\n"
        f"🔄 Автосканування кожні {config.MARKET_POLL_SEC // 60} хв\n"
        "📅 Моніторинг планових подій: CPI, NFP, FOMC та earnings\n"
        "🤖 AI-агент відповідає на будь-які питання в чаті\n\n"
        "🔑 Ключі додавай у Railway → Variables.\n"
        "Перевірити стан → кнопка «🩺 Перевірка API».\n\n"
        "⚠️ Не фінансова порада. Ф'ючерси з плечем = високий ризик."
    )


def format_help_message() -> str:
    return (
        "❓ *Довідка — NASDAQ100 Signal Bot*\n\n"
        "/start — підписатись, побачити опис\n"
        "/menu — головне меню\n"
        "/status — перевірка всіх API/джерел\n"
        "/check — те саме\n"
        "/data — поточні ринкові дані\n"
        "/news — останні новини\n"
        "/events — найближчі макро-події (CPI, NFP, FOMC...)\n"
        "/agent <питання> — AI-агент\n"
        "/diagnose — самодіагностика\n"
        "/settings — налаштування\n"
        "/subscribe — підписатись\n"
        "/unsubscribe — відписатись\n"
        "/help — ця довідка\n\n"
        "Просто напиши будь-що — AI-агент відповість."
    )
