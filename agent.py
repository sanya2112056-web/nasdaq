"""
agent.py — AI-агент, загартований під NASDAQ100 Signal Bot (BingX Futures).
Доступ до: даних, сигналів, переписки, логів, коду.
НІКОЛИ не редагує файли — тільки пропонує unified diff.
"""
import logging
import subprocess
from pathlib import Path

import config
import runtime_log
import state as state_module

log = logging.getLogger("agent")

_PROJECT_ROOT = Path(__file__).resolve().parent
_CODE_FILES = [
    "main.py", "bot.py", "config.py", "state.py", "calendar_events.py",
    "data_sources.py", "signal_engine.py", "analyzer.py", "agent.py",
    "formatting.py", "keyboards.py", "health_server.py", "runtime_log.py",
]

AGENT_SYSTEM_PROMPT = """Ти — вбудований AI-агент NASDAQ100 Signal Bot — інженер-діагност і ринковий аналітик.

Контекст: бот відстежує NASDAQ100 (ф'ючерс NQ100 на BingX). Моніторить:
- US 10Y Treasury Yield (DGS10) — головний індикатор; >4.5% = ведмежий тиск на tech
- VIX (Volatility Index) — spike = risk-off, tech продають першим
- SOX (Philadelphia Semiconductor Index) — веде NDX в AI-режимі
- NVIDIA, Broadcom, Apple, Microsoft, Meta earnings + guidance
- CPI/PPI/PCE/NFP о 12:30 UTC — планові макро-релізи
- FOMC (Kevin Warsh, голова з травня 2026) — dot-plot зсув на 1 крок = -1.5%+ NDX
- Тарифи США-Китай, chip ban, виконавчі укази — найбільші нестандартні шоки
- Nikkei 225 — азійський лід-індикатор
- Bitcoin — ризик-проксі (корелює з NDX у 2026)

TRADING SESSION: NASDAQ Regular 13:30–20:00 UTC. Pre-market 09:00–13:30 UTC.
ПЛАТФОРМА: BingX Futures (NQ100 ф'ючерс).

Тобі доступні: поточні ринкові дані, історія сигналів, переписка з користувачем,
логи/помилки бота і весь вихідний код проєкту.

Можеш:
- Радити по ринку NASDAQ100/tech sector/макро
- Пояснювати логіку сигналів (чому спрацювало/не спрацювало)
- Діагностувати код і помилки → пропонувати unified diff
НІКОЛИ сам не змінюєш файли. Відповідай українською, стисло і по суті."""


def _read_code_snapshot(max_chars_per_file: int = 4000) -> str:
    parts = []
    for fname in _CODE_FILES:
        fpath = _PROJECT_ROOT / fname
        if not fpath.exists():
            continue
        try:
            content = fpath.read_text(encoding="utf-8")
            if len(content) > max_chars_per_file:
                content = content[:max_chars_per_file] + "\n... (обрізано)"
            parts.append(f"### {fname}\n```python\n{content}\n```")
        except Exception as e:
            parts.append(f"### {fname}\n(не вдалось прочитати: {e})")
    return "\n\n".join(parts)


def _build_context(chat_id: int, sm: "state_module.StateManager",
                   quotes: dict | None = None, include_code: bool = False) -> str:
    ctx_parts = []

    if quotes:
        nq = quotes.get("NQ", {}).get("price", "н/д")
        us10y = quotes.get("US10Y", {}).get("price", "н/д")
        vix = quotes.get("VIX", {}).get("price", "н/д")
        sox_chg = quotes.get("SOX", {}).get("change_pct_5m", "н/д")
        ctx_parts.append(
            f"Поточні дані: NQ={nq}, US10Y={us10y}%, VIX={vix}, SOX(5хв)={sox_chg}%"
        )

    signals = sm.signal_history(limit=5)
    if signals:
        sig_lines = "\n".join(
            f"- {s.get('ts','')}: {s.get('direction','')} {s.get('strength','')} "
            f"(score={s.get('confidence_score','?')})" for s in signals
        )
        ctx_parts.append(f"Останні сигнали:\n{sig_lines}")

    chat_hist = sm.chat_history(chat_id, limit=6)
    if chat_hist:
        hist_lines = "\n".join(f"{h['role']}: {h['content'][:200]}" for h in chat_hist)
        ctx_parts.append(f"Переписка:\n{hist_lines}")

    errors = runtime_log.get_recent_errors(limit=15)
    if errors:
        err_lines = "\n".join(
            f"[{e['ts']}] {e['level']} {e['logger']}: {e['message']}" for e in errors
        )
        ctx_parts.append(f"Помилки:\n{err_lines}")
    else:
        ctx_parts.append("Помилок у логах немає.")

    if include_code:
        ctx_parts.append(f"Код проєкту:\n{_read_code_snapshot()}")

    return "\n\n---\n\n".join(ctx_parts)


def ask(chat_id: int, question: str, sm: "state_module.StateManager",
        quotes: dict | None = None) -> str:
    if not config.OPENAI_API_KEY:
        return ("⚠️ AI-агент недоступний: OPENAI_API_KEY не вказано. "
                "Додайте ключ у Railway → Variables.")

    include_code = any(kw in question.lower() for kw in
                       ("код", "помилк", "баг", "diagnose", "діагност", "виправ", "патч"))

    context = _build_context(chat_id, sm, quotes=quotes, include_code=include_code)

    try:
        from openai import OpenAI
        client = OpenAI(api_key=config.OPENAI_API_KEY)
        resp = client.chat.completions.create(
            model=config.OPENAI_MODEL,
            messages=[
                {"role": "system", "content": AGENT_SYSTEM_PROMPT},
                {"role": "user", "content": f"Контекст:\n{context}\n\nПитання: {question}"},
            ],
            max_tokens=900,
            temperature=0.4,
        )
        return resp.choices[0].message.content.strip()
    except Exception as e:
        log.error("Agent ask() помилка: %s", e)
        return f"⚠️ Помилка AI: {e}"


def diagnose(sm: "state_module.StateManager", quotes: dict | None = None) -> str:
    compile_results = []
    for fname in _CODE_FILES:
        fpath = _PROJECT_ROOT / fname
        if not fpath.exists():
            continue
        try:
            subprocess.run(
                ["python", "-m", "py_compile", str(fpath)],
                check=True, capture_output=True, timeout=15,
            )
            compile_results.append(f"✅ {fname}")
        except subprocess.CalledProcessError as e:
            err = e.stderr.decode("utf-8", errors="ignore")[-300:]
            compile_results.append(f"❌ {fname}: {err}")
        except Exception as e:
            compile_results.append(f"⚠️ {fname}: {e}")

    compile_summary = "\n".join(compile_results)
    errors = runtime_log.get_recent_errors(limit=15)
    error_summary = ("\n".join(f"[{e['ts']}] {e['level']}: {e['message']}" for e in errors)
                     if errors else "Помилок не зафіксовано.")

    base = (
        f"🩺 Самодіагностика NASDAQ100 Signal Bot\n\n"
        f"Компіляція:\n{compile_summary}\n\n"
        f"Помилки виконання:\n{error_summary}"
    )

    if not config.OPENAI_API_KEY:
        return base + "\n\n(AI-підсумок недоступний без OPENAI_API_KEY)"

    try:
        from openai import OpenAI
        client = OpenAI(api_key=config.OPENAI_API_KEY)
        resp = client.chat.completions.create(
            model=config.OPENAI_MODEL,
            messages=[
                {"role": "system", "content": AGENT_SYSTEM_PROMPT},
                {"role": "user", "content": (
                    f"Результат діагностики:\n{base}\n\n"
                    "Що зламано (якщо є), що виправити? "
                    "Якщо є баг — запропонуй unified diff."
                )},
            ],
            max_tokens=700,
            temperature=0.3,
        )
        return f"{base}\n\n— AI-підсумок —\n{resp.choices[0].message.content.strip()}"
    except Exception as e:
        return base + f"\n\n(AI-підсумок недоступний: {e})"
