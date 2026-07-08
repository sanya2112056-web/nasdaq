"""
signal_engine.py — тверді правила/пороги для NASDAQ100 Signal Bot.

Драйвери NASDAQ100 (дослідження 2026):
  1. 10Y Treasury Yield (US10Y) — ГОЛОВНИЙ макро-індикатор
     >4.5% = структурний ведмежий тиск; стрибок +0.05 бп за сесію = SHORT
  2. VIX — рівень і швидкість зміни
     VIX spike +2%+ за 5 хв = risk-off сигнал
  3. SOX (напівпровідники) — веде NDX при AI/chips рухах
  4. Наближення макро-подій (CPI, NFP, FOMC, Earnings)
  5. NQ ф'ючерс і QQQ — підтвердження руху
  6. Новинний скринінг (тарифи США-Китай, ФРС, AI-chips)

Архітектура: правила → рішення; OpenAI → тільки формулювання.
"""
import logging
from dataclasses import dataclass, field
from datetime import datetime, timezone

import config
import calendar_events as cal

log = logging.getLogger("signal_engine")


@dataclass
class Signal:
    direction: str          # "LONG" | "SHORT"
    strength: str           # "HIGH" | "MEDIUM"
    expected_move_pct: tuple  # (low%, high%)
    eta_minutes: tuple        # (low, high хвилин)
    trigger_text: str
    logic_text: str
    drivers: list = field(default_factory=list)
    confidence_score: float = 0.0


# ── Ключові слова новинного скринінгу ─────────────────────────────────────────
# BEARISH для NDX:
BEARISH_NEWS_KW = [
    # ФРС / ставки
    "rate hike", "hawkish", "higher for longer", "tighten", "restrictive",
    "hotter than expected", "inflation surprise", "beats expectations cpi",
    # Тарифи / геополітика
    "tariff", "trade war", "export control", "chip ban", "sanction",
    "section 301", "section 232", "entity list", "blacklist",
    # Ринок / ризик
    "sell-off", "selloff", "crash", "circuit breaker", "recession",
    "stagflation", "debt ceiling", "shutdown", "downgrade",
    # AI/Tech специфічно
    "guidance miss", "disappoints", "guidance cut", "below estimates",
    "revenue miss", "cuts outlook",
]
# BULLISH для NDX:
BULLISH_NEWS_KW = [
    # ФРС / ставки
    "rate cut", "dovish", "pivot", "easing", "disinflation",
    "cools", "lower than expected inflation", "below expectations cpi",
    "pause rate", "hold rates",
    # Торгівля
    "trade deal", "tariff pause", "tariff exemption", "ceasefire trade",
    # AI/Tech
    "record revenue", "beats estimates", "raises guidance", "strong demand",
    "ai spending surge", "capex increase", "partnership ai",
    # Ринок / ризик
    "risk-on", "rally", "buy the dip",
]

# Ключові слова ДУЖЕ СИЛЬНИХ сигналів (підвищений множник)
CRITICAL_BEARISH_KW = [
    "fomc rate hike", "emergency rate", "tariff 125%", "tariff 145%",
    "chip export ban", "broadcom guidance", "nvidia guide down",
]
CRITICAL_BULLISH_KW = [
    "fomc rate cut surprise", "tariff eliminated", "trade deal signed",
    "ai revenue record", "nvidia guidance beats",
]


def _news_bias(news_items: list[dict]) -> tuple[float, list[str]]:
    """Скринінг заголовків. Повертає (bias, matched_titles)."""
    bias = 0.0
    matched = []
    for it in news_items[:50]:
        title = (it.get("title") or "").lower()

        # Критичні сигнали — подвійна вага
        for kw in CRITICAL_BEARISH_KW:
            if kw in title:
                bias -= 2.0
                matched.append(f"🔴 [CRITICAL] {it.get('title', '')}")
                break
        for kw in CRITICAL_BULLISH_KW:
            if kw in title:
                bias += 2.0
                matched.append(f"🟢 [CRITICAL] {it.get('title', '')}")
                break

        # Звичайні сигнали
        for kw in BEARISH_NEWS_KW:
            if kw in title:
                bias -= 1.0
                matched.append(it.get("title", ""))
                break
        for kw in BULLISH_NEWS_KW:
            if kw in title:
                bias += 1.0
                matched.append(it.get("title", ""))
                break

    return bias, matched[:6]


def evaluate(quotes: dict, news_items: list[dict],
             now: datetime = None) -> Signal | None:
    """
    Головна функція рішення.
    Повертає Signal або None (тоді бот шле 'пульс').
    """
    if now is None:
        now = datetime.now(timezone.utc)

    score = 0.0
    drivers = []
    trigger_parts = []

    # ── 1. US 10Y Treasury Yield — НАЙВАЖЛИВІШИЙ ІНДИКАТОР ───────────────────
    us10y = quotes.get("US10Y", {})
    y10_val = us10y.get("price")
    y10_chg = us10y.get("change_pct_5m")

    if y10_val is not None:
        # Структурний тиск: 10Y вище 4.5% = ведмежий фон для NDX
        if y10_val > config.THR_US10Y_LEVEL:
            score -= 0.8
            drivers.append(f"US10Y={y10_val:.2f}% (вище {config.THR_US10Y_LEVEL}%)")
            trigger_parts.append(f"10Y yield {y10_val:.2f}% > порогу {config.THR_US10Y_LEVEL}%")

    if y10_chg is not None and abs(y10_chg) > 0.01:
        # Рух дохідностей сьогодні
        direction_bias = -1 if y10_chg > 0 else 1  # yield up = stocks down
        magnitude = min(abs(y10_chg) / 0.1, 3.0)
        score += direction_bias * magnitude * 0.8
        drivers.append("US10Y move")
        arrow = "↑" if y10_chg > 0 else "↓"
        trigger_parts.append(f"10Y {arrow}{abs(y10_chg):.3f}% за сесію")

    # ── 2. VIX — рівень і стрибок ───────────────────────────────────────────
    vix = quotes.get("VIX", {})
    vix_val = vix.get("price")
    vix_chg = vix.get("change_pct_5m")

    if vix_val is not None and vix_val > config.THR_VIX_LEVEL:
        score -= 0.6
        drivers.append(f"VIX={vix_val:.1f} (risk-off)")
        trigger_parts.append(f"VIX {vix_val:.1f} > {config.THR_VIX_LEVEL}")

    if vix_chg is not None and vix_chg >= config.THR_VIX_SPIKE:
        # VIX spike — сильний ведмежий сигнал
        score -= min(vix_chg / config.THR_VIX_SPIKE, 3.0) * 1.2
        drivers.append("VIX spike")
        trigger_parts.append(f"VIX ↑{vix_chg:.1f}% за 5хв")

    # ── 3. NQ ф'ючерс (головний тікер) ───────────────────────────────────────
    nq = quotes.get("NQ", {})
    nq_chg = nq.get("change_pct_5m")
    if nq_chg is not None and abs(nq_chg) >= config.THR_NQ_MOVE_PCT:
        direction_bias = 1 if nq_chg > 0 else -1
        score += direction_bias * min(abs(nq_chg) / config.THR_NQ_MOVE_PCT, 3.0) * 1.2
        drivers.append("NQ futures")
        arrow = "↑" if nq_chg > 0 else "↓"
        trigger_parts.append(f"NQ {arrow}{abs(nq_chg):.2f}% за 5хв")

    # ── 4. SOX (напівпровідники) — веде NDX в AI-режимі ───────────────────────
    sox = quotes.get("SOX", {})
    sox_chg = sox.get("change_pct_5m")
    if sox_chg is not None and abs(sox_chg) >= config.THR_PROXY_MOVE_PCT:
        direction_bias = 1 if sox_chg > 0 else -1
        score += direction_bias * min(abs(sox_chg) / config.THR_PROXY_MOVE_PCT, 2.5)
        drivers.append("SOX semiconductors")
        arrow = "↑" if sox_chg > 0 else "↓"
        trigger_parts.append(f"SOX {arrow}{abs(sox_chg):.2f}% за 5хв")

    # ── 5. QQQ ETF — підтвердження ────────────────────────────────────────────
    qqq = quotes.get("QQQ", {})
    qqq_chg = qqq.get("change_pct_5m")
    if qqq_chg is not None and abs(qqq_chg) >= config.THR_PROXY_MOVE_PCT:
        direction_bias = 1 if qqq_chg > 0 else -1
        score += direction_bias * min(abs(qqq_chg) / config.THR_PROXY_MOVE_PCT, 2.0) * 0.8
        drivers.append("QQQ ETF")

    # ── 6. NVIDIA — найважливіша компонента (9%+ ваги) ──────────────────────
    nvda = quotes.get("NVDA", {})
    nvda_chg = nvda.get("change_pct_5m")
    if nvda_chg is not None and abs(nvda_chg) >= 1.0:
        direction_bias = 1 if nvda_chg > 0 else -1
        score += direction_bias * min(abs(nvda_chg) / 1.0, 2.0) * 0.9
        drivers.append("NVDA")
        arrow = "↑" if nvda_chg > 0 else "↓"
        trigger_parts.append(f"NVDA {arrow}{abs(nvda_chg):.1f}%")

    # ── 7. Nikkei — азійський лід-індикатор ──────────────────────────────────
    nikkei = quotes.get("NIKKEI", {})
    nk_chg = nikkei.get("change_pct_5m")
    if nk_chg is not None and abs(nk_chg) >= 0.8:
        direction_bias = 1 if nk_chg > 0 else -1
        score += direction_bias * 0.5
        drivers.append("Nikkei lead")

    # ── 8. Наближення критичних макро-подій ───────────────────────────────────
    near_events = cal.events_within_minutes(now=now, minutes=config.THR_EVENT_LOOKAHEAD_MIN)
    if near_events:
        ev = near_events[0]
        mins_left = int((ev.when_utc - now).total_seconds() / 60)
        drivers.append(ev.name)
        trigger_parts.append(f"через {mins_left} хв: {ev.name}")
        # Підсилюємо існуючий сигнал (не створюємо нуль → сигнал)
        multiplier = {"CRITICAL": 1.5, "HIGH": 1.25, "MEDIUM": 1.1}.get(ev.importance, 1.0)
        if abs(score) > 0:
            score *= multiplier

    # ── 9. Новинний скринінг ─────────────────────────────────────────────────
    news_bias, matched_news = _news_bias(news_items)
    if news_bias != 0:
        score += news_bias
        if matched_news:
            drivers.append("Новини (ФРС/тарифи/earnings)")
            trigger_parts.append(matched_news[0][:80])

    # ── РЕАЛЬНА ДОХІДНІСТЬ (FRED REAL10Y) — другорядний структурний ──────────
    real10y = quotes.get("REAL10Y", {})
    r10_val = real10y.get("price")
    if r10_val is not None and r10_val > 2.0:
        # Реальна дохідність вище 2% = сильний тиск на high-P/E tech
        score -= 0.4
        drivers.append(f"REAL10Y={r10_val:.2f}% (висока реальна ставка)")

    # ── РІШЕННЯ ───────────────────────────────────────────────────────────────
    abs_score = abs(score)
    if abs_score < 1.0:
        return None

    direction = "LONG" if score > 0 else "SHORT"
    strength = "HIGH" if abs_score >= config.THR_HIGH_STRENGTH * 2 else "MEDIUM"

    if strength == "HIGH":
        move_range = (0.8, 1.8)
        eta_range = (5, 30)
    else:
        move_range = (0.4, 0.9)
        eta_range = (15, 60)

    trigger_text = "; ".join(trigger_parts) if trigger_parts else "комбінація проксі-сигналів"

    logic_parts = []
    if "US10Y move" in drivers or any("US10Y" in d for d in drivers):
        logic_parts.append("дохідність Treasury — провідний індикатор ставки дисконтування tech")
    if "VIX spike" in drivers or any("VIX" in d for d in drivers):
        logic_parts.append("VIX spike = відхід від ризику, tech продають першим")
    if "SOX semiconductors" in drivers:
        logic_parts.append("напівпровідники ведуть NDX в AI-режимі 2026")
    if "NVDA" in drivers:
        logic_parts.append("NVIDIA (9%+ ваги) задає тон усьому сектору")
    if near_events:
        logic_parts.append(f"наближення {near_events[0].name} підвищує волатильність")
    if "Новини (ФРС/тарифи/earnings)" in drivers:
        logic_parts.append("новинний каталізатор підтверджує напрямок")

    logic_text = "; ".join(logic_parts) if logic_parts else "комбінований технічний сигнал"

    return Signal(
        direction=direction,
        strength=strength,
        expected_move_pct=move_range,
        eta_minutes=eta_range,
        trigger_text=trigger_text,
        logic_text=logic_text,
        drivers=drivers,
        confidence_score=round(abs_score, 2),
    )


def is_brewing(quotes: dict, now: datetime = None) -> tuple[bool, str]:
    """
    Перевіряє чи 'назріває' сигнал:
    - Критична подія через THR_EVENT_LOOKAHEAD_MIN хв
    - VIX наближається до порогу (80–99%)
    - NQ/SOX на межі порогу
    """
    if now is None:
        now = datetime.now(timezone.utc)

    # Наближення критичних подій
    near = cal.events_within_minutes(now=now, minutes=config.THR_EVENT_LOOKAHEAD_MIN)
    if near:
        ev = near[0]
        mins = int((ev.when_utc - now).total_seconds() / 60)
        if ev.importance in ("CRITICAL", "HIGH"):
            return True, f"⏰ {ev.importance}: {ev.name} через {mins} хв"

    # VIX на підйомі
    vix = quotes.get("VIX", {})
    vix_chg = vix.get("change_pct_5m")
    if vix_chg is not None and 0.7 * config.THR_VIX_SPIKE <= vix_chg < config.THR_VIX_SPIKE:
        return True, f"VIX росте: {vix_chg:+.1f}% (поріг {config.THR_VIX_SPIKE:.1f}%)"

    # NQ наближається до порогу
    nq = quotes.get("NQ", {})
    nq_chg = nq.get("change_pct_5m")
    if nq_chg is not None and 0.7 * config.THR_NQ_MOVE_PCT <= abs(nq_chg) < config.THR_NQ_MOVE_PCT:
        return True, f"NQ наближається до порогу: {nq_chg:+.2f}% (поріг {config.THR_NQ_MOVE_PCT:.2f}%)"

    # 10Y yield рухається
    us10y = quotes.get("US10Y", {})
    y10_chg = us10y.get("change_pct_5m")
    if y10_chg is not None and abs(y10_chg) > 0.005:
        arrow = "↑" if y10_chg > 0 else "↓"
        return True, f"10Y yield {arrow}{abs(y10_chg):.3f}% — ринок переоцінює ставки"

    return False, ""
