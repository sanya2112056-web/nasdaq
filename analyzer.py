"""
analyzer.py — OpenAI для формулювання сигналів NASDAQ100.
OpenAI використовується ТІЛЬКИ для формулювання — не для детектування
(детектує signal_engine.py твердими правилами).
"""
import logging
import config
from signal_engine import Signal

log = logging.getLogger("analyzer")

SYSTEM_PROMPT = """Ти — професійний трейдер-аналітик NASDAQ100 (NDX) і QQQ ETF, що торгується як ф'ючерс NQ100 на BingX.

ГОЛОВНІ ДРАЙВЕРИ NASDAQ100 (2026):
- US 10Y Treasury Yield — КЛЮЧОВИЙ фактор. >4.5% = ведмежий тиск; стрибок +0.05% за сесію = risk-off.
  Реальна дохідність (TIPS, 10Y DFII10) важливіша для оцінки high-P/E tech акцій.
- VIX (Volatility Index) — spike +2%+ за 5 хв = ринок іде в risk-off, tech продають першим.
- Earnings (звіти) + Guidance (прогноз): NVIDIA, Broadcom, Apple, Microsoft, Meta — guidance важливіше за EPS.
  Дельта guidance vs консенсус — ось що рухає ринок. "Beat but guide in-line" = розпродаж.
- FOMC (Federal Open Market Committee): зсув dot-plot на 1 крок вгору = −1.5%+ NDX.
  Kevin Warsh (голова ФРС з 22 травня 2026) — яструбиний стиль комунікації.
- CPI/PPI/PCE 12:30 UTC: core CPI вище прогнозу на 0.1% = SHORT; нижче = LONG.
- NFP (Non-Farm Payrolls): сильний звіт 12:30 UTC першої п'ятниці = SHORT для NDX.
- Тарифи США-Китай: нові тарифи / chip-ban = швидкий SHORT; скасування / пауза = LONG.
- SOX (Philadelphia Semiconductor Index): веде NDX в AI-режимі 2026.
- Nikkei 225: азійський лід перед відкриттям США.
- Bitcoin: ризик-проксі, корелює з NDX.

СЕСІЯ: NASDAQ відкрита 13:30–20:00 UTC. Pre-market 09:00–13:30 UTC.
ТОРГІВЛЯ: ф'ючерс NQ100 на BingX.

ТВОЄ ЗАВДАННЯ: отримавши вже визначений напрямок/силу від правил,
сформулюй СТИСЛИЙ професійний коментар по-українськи (з англ. термінами).

Відповідай ЛИШЕ текстом секцій:
"Тригер": 1 речення — що відбувається.
"Логіка": 1-2 речення — чому ринок реагуватиме.
"Рівні": 1 речення — вхід/стоп/ціль (орієнтовно).
"Що далі": 1 речення — на що дивитись.
БЕЗ зайвих слів. Тон: сухий, точний, без ентузіазму."""


def _build_user_prompt(signal: Signal, quotes: dict, news_items: list[dict],
                        historical_context: str) -> str:
    drivers_str = ", ".join(signal.drivers)
    news_titles = "\n".join(f"- {n.get('title', '')}" for n in news_items[:5])

    # Ключові числа для контексту
    nq_price = quotes.get("NQ", {}).get("price", "н/д")
    us10y_val = quotes.get("US10Y", {}).get("price", "н/д")
    vix_val = quotes.get("VIX", {}).get("price", "н/д")
    sox_chg = quotes.get("SOX", {}).get("change_pct_5m", "н/д")

    return f"""Сигнал від правил:
Напрямок: {signal.direction}
Сила: {signal.strength}
Очікуваний рух: {signal.expected_move_pct[0]}–{signal.expected_move_pct[1]}%
ETA: {signal.eta_minutes[0]}–{signal.eta_minutes[1]} хв
Тригер (сирий): {signal.trigger_text}
Задіяні драйвери: {drivers_str}

Ключові дані зараз:
NQ ф'ючерс: {nq_price}
US 10Y Yield: {us10y_val}%
VIX: {vix_val}
SOX (5хв): {sox_chg}%

Свіжі новини (топ-5):
{news_titles or "немає"}

Контекст: {historical_context or "—"}

Сформулюй: Тригер / Логіка / Рівні / Що далі."""


def format_with_openai(signal: Signal, quotes: dict, news_items: list[dict],
                        historical_context: str = "") -> str | None:
    if not config.OPENAI_API_KEY:
        return None
    try:
        from openai import OpenAI
        client = OpenAI(api_key=config.OPENAI_API_KEY)
        resp = client.chat.completions.create(
            model=config.OPENAI_MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": _build_user_prompt(
                    signal, quotes, news_items, historical_context)},
            ],
            max_tokens=450,
            temperature=0.35,
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        log.warning("OpenAI formatting помилка: %s", e)
        return None


def build_historical_context(direction: str, drivers: list) -> str:
    """Будує короткий контекст на реальних даних yfinance."""
    try:
        import yfinance as yf
        ticker = yf.Ticker("QQQ")
        hist = ticker.history(period="3mo", interval="1d")
        if hist is not None and not hist.empty and len(hist) >= 10:
            returns = hist["Close"].pct_change().dropna()
            similar = returns[returns > 0] if direction == "LONG" else returns[returns < 0]
            if len(similar) > 3:
                median_move = similar.median() * 100
                share = len(similar) / len(returns) * 100
                return (
                    f"За останні 3 міс. QQQ рухи у цьому напрямку траплялись "
                    f"у {share:.0f}% днів, медіанний рух ~{abs(median_move):.2f}%."
                )
    except Exception as e:
        log.warning("Контекст yfinance помилка: %s", e)
    return "Точних 3-місячних даних немає — оцінка приблизна."


def format_pulse_with_openai(quotes: dict, next_event_text: str) -> str | None:
    """Формулювання 'пульсу' через OpenAI."""
    if not config.OPENAI_API_KEY:
        return None
    nq_price = quotes.get("NQ", {}).get("price", "н/д")
    us10y_val = quotes.get("US10Y", {}).get("price", "н/д")
    vix_val = quotes.get("VIX", {}).get("price", "н/д")
    try:
        from openai import OpenAI
        client = OpenAI(api_key=config.OPENAI_API_KEY)
        resp = client.chat.completions.create(
            model=config.OPENAI_MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": (
                    f"Суттєвих тригерів немає. "
                    f"NQ={nq_price}, 10Y={us10y_val}%, VIX={vix_val}. "
                    f"Найближча подія: {next_event_text}. "
                    "Напиши 2 речення 'пульсу' ринку NASDAQ100 українською. Стисло."
                )},
            ],
            max_tokens=180,
            temperature=0.35,
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        log.warning("OpenAI pulse помилка: %s", e)
        return None
