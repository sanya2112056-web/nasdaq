"""
calendar_events.py — детермінований календар US макроподій для NASDAQ100.
Працює БЕЗ ключа. Часи — UTC.

Ключові події (за дослідженням 2026):
  1. CPI (Consumer Price Index) — ~12-е число, 12:30 UTC (8:30 ET)
  2. PPI (Producer Price Index) — ~11-е число, 12:30 UTC
  3. PCE (Personal Consumption Expenditures) — ~кінець місяця, 12:30 UTC
  4. NFP (Non-Farm Payrolls) — перша п'ятниця місяця, 12:30 UTC  ← НАЙВАЖЛИВІШЕ
  5. FOMC рішення — кожні ~6 тижнів, 18:00 UTC (потім прес-конф 18:30 UTC)
  6. ISM Services PMI — ~3-й день місяця, 14:00 UTC
  7. JOLTS — ~8-ме число, 14:00 UTC
  8. Earnings сезон (квартальний): NVIDIA, Apple, Microsoft, Meta, Alphabet
"""
import calendar as _cal
from datetime import datetime, timezone, timedelta
from dataclasses import dataclass


@dataclass
class MacroEvent:
    name: str
    description: str
    when_utc: datetime
    importance: str   # "CRITICAL" | "HIGH" | "MEDIUM"
    direction_hint: str = ""  # "hawkish_risk" | "dovish_boost" | "neutral"


def _safe_date(year: int, month: int, day: int, hour: int, minute: int) -> datetime:
    last_day = _cal.monthrange(year, month)[1]
    day = min(day, last_day)
    return datetime(year, month, day, hour, minute, tzinfo=timezone.utc)


def _first_friday(year: int, month: int) -> int:
    """Перша п'ятниця місяця."""
    d = datetime(year, month, 1)
    while d.weekday() != 4:  # 4 = Friday
        d += timedelta(days=1)
    return d.day


def _first_weekday(year: int, month: int, weekday: int = 0) -> int:
    """Перший заданий день тижня (0=Mon, 2=Wed, 3=Thu)."""
    d = datetime(year, month, 1)
    while d.weekday() != weekday:
        d += timedelta(days=1)
    return d.day


def _last_business_day(year: int, month: int) -> int:
    last_day = _cal.monthrange(year, month)[1]
    d = datetime(year, month, last_day)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d.day


# ── FOMC schedule 2026 (приблизний — оновлюй з federalreserve.gov) ─────────
# Засідання FOMC: ~кожні 6 тижнів, рішення о 18:00 UTC
FOMC_DATES_2026 = [
    (1, 29), (3, 18), (5, 7), (6, 17), (7, 29), (9, 16), (10, 28), (12, 9),
]

# ── Earnings даті топ-компонент (ПРИБЛИЗНІ, оновлюй перед сезоном) ───────────
# Q1 сезон: квітень-травень; Q2: липень-серпень; Q3: жовтень-листопад; Q4: лютий
EARNINGS_2026 = {
    # (місяць, день): (тікер, назва, важливість)
    (2, 5):  ("NVDA", "NVIDIA Q4 Earnings", "CRITICAL"),
    (4, 24): ("MSFT", "Microsoft Q3 Earnings", "HIGH"),
    (4, 25): ("META", "Meta Q1 Earnings", "HIGH"),
    (4, 30): ("AAPL", "Apple Q2 Earnings", "HIGH"),
    (5, 2):  ("AMZN", "Amazon Q1 Earnings", "HIGH"),
    (5, 7):  ("GOOGL", "Alphabet Q1 Earnings", "HIGH"),
    (5, 20): ("NVDA", "NVIDIA Q1 FY2027 Earnings", "CRITICAL"),
    (6, 3):  ("AVGO", "Broadcom Q2 Earnings", "CRITICAL"),
    (7, 25): ("MSFT", "Microsoft Q4 Earnings", "HIGH"),
    (7, 29): ("META", "Meta Q2 Earnings", "HIGH"),
    (7, 31): ("AAPL", "Apple Q3 Earnings", "HIGH"),
    (8, 7):  ("AMZN", "Amazon Q2 Earnings", "HIGH"),
    (8, 19): ("NVDA", "NVIDIA Q2 FY2027 Earnings", "CRITICAL"),
}


def get_month_events(year: int, month: int) -> list[MacroEvent]:
    """Повертає всі US макро-події для заданого місяця."""
    events = []

    # ── NFP (Non-Farm Payrolls) — НАЙВАЖЛИВІША подія ──────────────────────────
    nfp_day = _first_friday(year, month)
    events.append(MacroEvent(
        name="NFP (Non-Farm Payrolls)",
        description=(
            "Кількість нових робочих місць у несільськогосподарському секторі. "
            "Сильний NFP (+ставки вгору) → SHORT для NDX; слабкий (ФРС пом'якшить) → LONG. "
            "Виходить о 8:30 ET (12:30 UTC) кожну першу п'ятницю місяця."
        ),
        when_utc=_safe_date(year, month, nfp_day, 12, 30),
        importance="CRITICAL",
        direction_hint="hawkish_risk",
    ))

    # ── CPI (~12-е число) ────────────────────────────────────────────────────
    events.append(MacroEvent(
        name="US CPI (Consumer Price Index)",
        description=(
            "Індекс споживчих цін — найпотужніший плановий тригер для NDX. "
            "Core CPI вище прогнозу на 0.1% = SHORT (ФРС тримає/підвищує ставку). "
            "Нижче прогнозу = LONG. 8:30 ET (12:30 UTC), ~12-е число."
        ),
        when_utc=_safe_date(year, month, 12, 12, 30),
        importance="CRITICAL",
        direction_hint="hawkish_risk",
    ))

    # ── PPI (~11-е число) ────────────────────────────────────────────────────
    events.append(MacroEvent(
        name="US PPI (Producer Price Index)",
        description=(
            "Індекс цін виробників — випереджає CPI, особливо core PPI. "
            "8:30 ET (12:30 UTC), ~11-е число."
        ),
        when_utc=_safe_date(year, month, 11, 12, 30),
        importance="HIGH",
        direction_hint="hawkish_risk",
    ))

    # ── ISM Services PMI (~3-й день місяця) ─────────────────────────────────
    events.append(MacroEvent(
        name="ISM Services PMI",
        description=(
            "Індекс ділової активності у секторі послуг США — часто сильніший тригер "
            "ніж Manufacturing PMI. Вище 55 = перегрів → SHORT; нижче 50 = уповільнення → LONG. "
            "14:00 UTC (10:00 ET), ~3-й робочий день."
        ),
        when_utc=_safe_date(year, month, 4, 14, 0),
        importance="HIGH",
        direction_hint="neutral",
    ))

    # ── JOLTS (~8-ме число) ──────────────────────────────────────────────────
    events.append(MacroEvent(
        name="US JOLTS (Job Openings)",
        description=(
            "Кількість відкритих вакансій — ФРС уважно стежить. "
            "14:00 UTC (10:00 ET), ~8-ме число."
        ),
        when_utc=_safe_date(year, month, 8, 14, 0),
        importance="MEDIUM",
        direction_hint="hawkish_risk",
    ))

    # ── PCE (~кінець місяця) ─────────────────────────────────────────────────
    pce_day = _last_business_day(year, month) - 2
    pce_day = max(pce_day, 25)
    events.append(MacroEvent(
        name="US PCE (Personal Consumption Expenditures)",
        description=(
            "Улюблений показник інфляції ФРС. Core PCE вище 2.5% = яструбиний ризик. "
            "12:30 UTC (8:30 ET), кінець місяця."
        ),
        when_utc=_safe_date(year, month, pce_day, 12, 30),
        importance="HIGH",
        direction_hint="hawkish_risk",
    ))

    # ── GDP (квартальний — Advance: перший місяць після кварталу) ────────────
    if month in (1, 4, 7, 10):
        events.append(MacroEvent(
            name="US GDP Advance Estimate",
            description=(
                "Перша оцінка ВВП США за квартал. Слабкий ВВП + висока інфляція (стагфляція) "
                "= найгірший сценарій для NDX. 12:30 UTC, ~25–30 число."
            ),
            when_utc=_safe_date(year, month, 28, 12, 30),
            importance="HIGH",
            direction_hint="neutral",
        ))

    # ── FOMC ─────────────────────────────────────────────────────────────────
    for fm, fd in FOMC_DATES_2026:
        if fm == month:
            events.append(MacroEvent(
                name="FOMC Rate Decision + Press Conference",
                description=(
                    "Рішення ФРС по ставці + прес-конференція голови (Warsh у 2026). "
                    "Dot-plot зсув на 1 крок вгору = −1.5%+ NDX. "
                    "18:00 UTC (14:00 ET) рішення; 18:30 UTC прес-конф."
                ),
                when_utc=_safe_date(year, month, fd, 18, 0),
                importance="CRITICAL",
                direction_hint="hawkish_risk",
            ))

    # ── Earnings ─────────────────────────────────────────────────────────────
    for (em, ed), (ticker, name, imp) in EARNINGS_2026.items():
        if em == month:
            events.append(MacroEvent(
                name=f"{ticker} Earnings: {name}",
                description=(
                    f"{ticker} квартальний звіт після закриття ринку (~20:00+ UTC). "
                    f"Guidance (прогноз) важливіший за EPS/Revenue beat. "
                    f"NVIDIA/Broadcom: дельта AI-guidance vs консенсус дає ±5%+ NDX."
                ),
                when_utc=_safe_date(year, month, ed, 20, 0),
                importance=imp,
                direction_hint="neutral",
            ))

    return events


def upcoming_events(now: datetime = None, lookahead_days: int = 14) -> list[MacroEvent]:
    if now is None:
        now = datetime.now(timezone.utc)
    events = []
    for offset in (0, 1):
        y, m = now.year, now.month + offset
        if m > 12:
            y += 1
            m -= 12
        events.extend(get_month_events(y, m))
    cutoff = now + timedelta(days=lookahead_days)
    return sorted([e for e in events if now <= e.when_utc <= cutoff],
                  key=lambda e: e.when_utc)


def next_event(now: datetime = None) -> MacroEvent | None:
    ev = upcoming_events(now=now, lookahead_days=60)
    return ev[0] if ev else None


def events_within_minutes(now: datetime = None, minutes: int = 45) -> list[MacroEvent]:
    if now is None:
        now = datetime.now(timezone.utc)
    cutoff = now + timedelta(minutes=minutes)
    return [e for e in upcoming_events(now=now, lookahead_days=2) if now <= e.when_utc <= cutoff]


def is_market_open(now: datetime = None) -> bool:
    """Чи відкрита основна сесія NASDAQ (13:30–20:00 UTC, Mon–Fri)."""
    if now is None:
        now = datetime.now(timezone.utc)
    if now.weekday() >= 5:
        return False
    hm = now.strftime("%H:%M")
    start, end = "13:30", "20:00"
    return start <= hm <= end


def is_premarket(now: datetime = None) -> bool:
    """Pre-market (09:00–13:30 UTC) — є рухи, але менша ліквідність."""
    if now is None:
        now = datetime.now(timezone.utc)
    if now.weekday() >= 5:
        return False
    hm = now.strftime("%H:%M")
    return "09:00" <= hm < "13:30"


def is_afterhours(now: datetime = None) -> bool:
    """After-hours (20:00–01:00 UTC) — earnings виходять тут."""
    if now is None:
        now = datetime.now(timezone.utc)
    if now.weekday() >= 5:
        return False
    hm = now.strftime("%H:%M")
    return "20:00" <= hm or hm < "01:00"
