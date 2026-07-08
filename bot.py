"""
bot.py — Telegram-хендлери та автономний цикл NASDAQ100 Signal Bot (BingX Futures).
Архітектура та кнопки — ідентичні CHINA50 Signal Bot.
Змінено: тікери, джерела, логіка сигналів, формати повідомлень.
"""
import logging
from datetime import datetime, timezone

from telegram import Update
from telegram.ext import (
    Application, CommandHandler, CallbackQueryHandler,
    MessageHandler, ContextTypes, filters,
)

import config
import state as state_module
import calendar_events as cal
import data_sources as ds
import signal_engine as se
import analyzer
import agent as agent_module
import formatting as fmt
import keyboards as kb
import health_server
import runtime_log

log = logging.getLogger("bot")

sm = state_module.StateManager()
_LAST_QUOTES: dict = {}
_LAST_NEWS: list = []


def _is_quiet_hours(now: datetime = None) -> bool:
    """Тихі години: коли NASDAQ закритий (21:00–09:00 UTC)."""
    if not config.QUIET_HOURS or "-" not in config.QUIET_HOURS:
        return False
    if now is None:
        now = datetime.now(timezone.utc)
    try:
        start_s, end_s = config.QUIET_HOURS.split("-")
        hm = now.strftime("%H:%M")
        # Обробка діапазону що перетинає північ (21:00–09:00)
        if start_s > end_s:
            return hm >= start_s or hm <= end_s
        return start_s <= hm <= end_s
    except Exception:
        return False


# ─────────────────────────────────────────────────────────────────────────────
# Команди
# ─────────────────────────────────────────────────────────────────────────────

async def cmd_start(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    is_new = sm.add_subscriber(chat_id)
    text = fmt.format_start_message()
    if is_new:
        text += f"\n\n✅ Підписано на автосигнали ({sm.subscriber_count()} підписників)."
    await update.message.reply_text(
        text, parse_mode="Markdown",
        reply_markup=kb.main_menu(is_muted=sm.is_muted(chat_id)),
    )


async def cmd_menu(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    await update.message.reply_text(
        "📋 Головне меню:",
        reply_markup=kb.main_menu(is_muted=sm.is_muted(chat_id)),
    )


async def cmd_help(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    await update.effective_message.reply_text(
        fmt.format_help_message(), parse_mode="Markdown")


async def cmd_status(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = await update.effective_message.reply_text("🔍 Перевіряю всі джерела...")
    status_map = ds.check_all_sources()
    text = fmt.format_status_message(status_map, sm.stats(), sm.subscriber_count())
    await msg.edit_text(text, parse_mode="Markdown")


async def cmd_data(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = await update.effective_message.reply_text("📈 Збираю ринкові дані...")
    quotes, _ = ds.fetch_market_snapshot()
    global _LAST_QUOTES
    _LAST_QUOTES = quotes

    display = [
        ("NQ",     "NQ100 ф'ючерс"),
        ("QQQ",    "QQQ ETF"),
        ("US10Y",  "10Y Yield %"),
        ("REAL10Y","Real Yield % (TIPS)"),
        ("VIX",    "VIX"),
        ("SOX",    "SOX Semiconductors"),
        ("NVDA",   "NVIDIA"),
        ("DXY",    "Dollar Index"),
        ("NIKKEI", "Nikkei 225"),
        ("BTC",    "Bitcoin"),
        ("BRENT",  "Brent (FRED)"),
    ]
    lines = ["📈 *Поточні ринкові дані (NASDAQ100):*\n"]
    for key, label in display:
        q = quotes.get(key, {})
        price = q.get("price")
        chg = q.get("change_pct_5m")
        source = q.get("source", "")
        if price is not None:
            chg_str = f"{chg:+.2f}%" if chg is not None else "—"
            src_str = f" [{source}]" if source else ""
            lines.append(f"  {label}: {price} ({chg_str}){src_str}")
        else:
            lines.append(f"  {label}: н/д")
    await msg.edit_text("\n".join(lines), parse_mode="Markdown")


async def cmd_news(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = await update.effective_message.reply_text("📰 Збираю новини...")
    items, _ = ds.fetch_all_news()
    global _LAST_NEWS
    _LAST_NEWS = items
    if not items:
        await msg.edit_text("ℹ️ Новин не знайдено.")
        return
    lines = ["📰 *Останні NASDAQ100-релевантні новини:*\n"]
    for i, it in enumerate(items[:8], 1):
        lines.append(f"{i}. {it.get('title', '')} ({it.get('source', '')})")
    await msg.edit_text("\n".join(lines), parse_mode="Markdown")


async def cmd_events(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    events = cal.upcoming_events(lookahead_days=30)
    if not events:
        await update.effective_message.reply_text("ℹ️ Найближчих подій не знайдено.")
        return
    imp_icons = {"CRITICAL": "🔴", "HIGH": "🟡", "MEDIUM": "⚪"}
    lines = ["🗓 *Найближчі макро-події США (UTC):*\n"]
    for e in events[:12]:
        icon = imp_icons.get(e.importance, "⚪")
        lines.append(f"{icon} {e.when_utc.strftime('%d.%m %H:%M')} — {e.name}")
    await update.effective_message.reply_text("\n".join(lines), parse_mode="Markdown")


async def cmd_history(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    hist = sm.signal_history(limit=10)
    if not hist:
        await update.effective_message.reply_text("ℹ️ Історія сигналів порожня.")
        return
    lines = ["📜 *Останні сигнали NASDAQ100:*\n"]
    for s in reversed(hist):
        arrow = "↑" if s.get("direction") == "LONG" else "↓"
        lines.append(f"{arrow} {s.get('direction','')} {s.get('strength','')} — {s.get('ts','')}")
    await update.effective_message.reply_text("\n".join(lines), parse_mode="Markdown")


async def cmd_agent(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    question = " ".join(ctx.args) if ctx.args else None
    if not question:
        await update.effective_message.reply_text(
            "Напиши питання: /agent чому ринок падає?")
        return
    sm.add_chat_message(chat_id, "user", question)
    msg = await update.effective_message.reply_text("🤖 Думаю...")
    answer = agent_module.ask(chat_id, question, sm, quotes=_LAST_QUOTES)
    sm.add_chat_message(chat_id, "assistant", answer)
    await msg.edit_text(answer)


async def cmd_diagnose(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = await update.effective_message.reply_text("🩺 Самодіагностика...")
    report = agent_module.diagnose(sm, quotes=_LAST_QUOTES)
    if len(report) > 3900:
        report = report[:3900] + "\n... (обрізано)"
    await msg.edit_text(report)


async def cmd_settings(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    auto_news = sm.get_setting("auto_news", True)
    min_strength = sm.get_setting("min_strength", "MEDIUM")
    await update.effective_message.reply_text(
        "⚙️ Налаштування:",
        reply_markup=kb.settings_menu(auto_news, min_strength),
    )


async def cmd_subscribe(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    is_new = sm.add_subscriber(chat_id)
    sm.mute(chat_id, muted=False)
    await update.effective_message.reply_text(
        "✅ Підписку оформлено." if is_new else "✅ Вже підписаний.")


async def cmd_unsubscribe(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    removed = sm.remove_subscriber(chat_id)
    await update.effective_message.reply_text(
        "✅ Відписано від автосигналів." if removed else "ℹ️ Не був підписаний.")


async def cmd_signal(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    msg = await update.effective_message.reply_text("🔍 Аналізую NASDAQ100...")
    quotes, _ = ds.fetch_market_snapshot()
    items, _ = ds.fetch_all_news()
    global _LAST_QUOTES, _LAST_NEWS
    _LAST_QUOTES, _LAST_NEWS = quotes, items

    signal = se.evaluate(quotes, items)
    if signal:
        hist_ctx = analyzer.build_historical_context(signal.direction, signal.drivers)
        ai_text = analyzer.format_with_openai(signal, quotes, items, hist_ctx)
        source_tag = "openai" if ai_text else "rules-only"
        text = fmt.format_signal_message(signal, ai_text, source_tag)
        await msg.edit_text(text, parse_mode="Markdown")
    else:
        ev = cal.next_event()
        ev_text = f"{ev.name} ({ev.when_utc.strftime('%d.%m %H:%M')} UTC)" if ev else "немає"
        text = fmt.format_pulse_message(quotes, ev_text)
        await msg.edit_text(text)


async def on_free_text(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    chat_id = update.effective_chat.id
    text = update.effective_message.text
    if not text or text.startswith("/"):
        return
    sm.add_chat_message(chat_id, "user", text)
    msg = await update.effective_message.reply_text("🤖 Думаю...")
    answer = agent_module.ask(chat_id, text, sm, quotes=_LAST_QUOTES)
    sm.add_chat_message(chat_id, "assistant", answer)
    await msg.edit_text(answer)


# ─────────────────────────────────────────────────────────────────────────────
# Inline кнопки
# ─────────────────────────────────────────────────────────────────────────────

async def on_button(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
    q = update.callback_query
    await q.answer()
    chat_id = update.effective_chat.id
    data = q.data

    if data == "status":
        status_map = ds.check_all_sources()
        text = fmt.format_status_message(status_map, sm.stats(), sm.subscriber_count())
        await q.edit_message_text(text, parse_mode="Markdown", reply_markup=kb.back_button())

    elif data == "check_now":
        await q.edit_message_text("🔍 Перевіряю NASDAQ100...")
        quotes, _ = ds.fetch_market_snapshot()
        items, _ = ds.fetch_all_news()
        global _LAST_QUOTES, _LAST_NEWS
        _LAST_QUOTES, _LAST_NEWS = quotes, items
        signal = se.evaluate(quotes, items)
        if signal:
            hist_ctx = analyzer.build_historical_context(signal.direction, signal.drivers)
            ai_text = analyzer.format_with_openai(signal, quotes, items, hist_ctx)
            source_tag = "openai" if ai_text else "rules-only"
            text = fmt.format_signal_message(signal, ai_text, source_tag)
            sm.add_signal({"direction": signal.direction, "strength": signal.strength,
                           "confidence_score": signal.confidence_score})
        else:
            ev = cal.next_event()
            ev_text = f"{ev.name} ({ev.when_utc.strftime('%d.%m %H:%M')} UTC)" if ev else "немає"
            text = fmt.format_pulse_message(quotes, ev_text)
        await q.edit_message_text(text, parse_mode="Markdown", reply_markup=kb.back_button())

    elif data == "data":
        quotes, _ = ds.fetch_market_snapshot()
        _LAST_QUOTES.update(quotes)
        display = [("NQ","NQ100 ф'ючерс"),("QQQ","QQQ ETF"),("US10Y","10Y Yield %"),
                   ("VIX","VIX"),("SOX","SOX"),("NVDA","NVIDIA"),("DXY","DXY"),("BTC","Bitcoin")]
        lines = ["📈 *Ринкові дані NASDAQ100:*\n"]
        for key, label in display:
            qd = quotes.get(key, {})
            price = qd.get("price")
            chg = qd.get("change_pct_5m")
            if price is not None:
                chg_str = f"{chg:+.2f}%" if chg is not None else "—"
                lines.append(f"  {label}: {price} ({chg_str})")
            else:
                lines.append(f"  {label}: н/д")
        await q.edit_message_text("\n".join(lines), parse_mode="Markdown",
                                  reply_markup=kb.back_button())

    elif data == "news":
        items, _ = ds.fetch_all_news()
        if not items:
            text = "ℹ️ Новин не знайдено."
        else:
            lines = ["📰 *Останні новини NASDAQ100:*\n"]
            for i, it in enumerate(items[:8], 1):
                lines.append(f"{i}. {it.get('title','')} ({it.get('source','')})")
            text = "\n".join(lines)
        await q.edit_message_text(text, parse_mode="Markdown", reply_markup=kb.back_button())

    elif data == "events":
        events = cal.upcoming_events(lookahead_days=30)
        if not events:
            text = "ℹ️ Подій не знайдено."
        else:
            imp_icons = {"CRITICAL": "🔴", "HIGH": "🟡", "MEDIUM": "⚪"}
            lines = ["🗓 *Найближчі макро-події США:*\n"]
            for e in events[:12]:
                icon = imp_icons.get(e.importance, "⚪")
                lines.append(f"{icon} {e.when_utc.strftime('%d.%m %H:%M')} — {e.name}")
            text = "\n".join(lines)
        await q.edit_message_text(text, parse_mode="Markdown", reply_markup=kb.back_button())

    elif data == "history":
        hist = sm.signal_history(limit=10)
        if not hist:
            text = "ℹ️ Історія порожня."
        else:
            lines = ["📜 *Останні сигнали:*\n"]
            for s in reversed(hist):
                arrow = "↑" if s.get("direction") == "LONG" else "↓"
                lines.append(f"{arrow} {s.get('direction','')} {s.get('strength','')} — {s.get('ts','')}")
            text = "\n".join(lines)
        await q.edit_message_text(text, parse_mode="Markdown", reply_markup=kb.back_button())

    elif data == "agent_prompt":
        await q.edit_message_text(
            "🤖 Напиши питання: /agent <питання>\nАбо просто текст у чат.",
            reply_markup=kb.back_button())

    elif data == "diagnose":
        await q.edit_message_text("🩺 Самодіагностика...")
        report = agent_module.diagnose(sm, quotes=_LAST_QUOTES)
        if len(report) > 3900:
            report = report[:3900] + "\n... (обрізано)"
        await q.edit_message_text(report, reply_markup=kb.back_button())

    elif data == "settings":
        auto_news = sm.get_setting("auto_news", True)
        min_strength = sm.get_setting("min_strength", "MEDIUM")
        await q.edit_message_text("⚙️ Налаштування:",
                                  reply_markup=kb.settings_menu(auto_news, min_strength))

    elif data == "toggle_auto_news":
        cur = sm.get_setting("auto_news", True)
        sm.set_setting("auto_news", not cur)
        await q.edit_message_text("⚙️ Налаштування:",
                                  reply_markup=kb.settings_menu(
                                      sm.get_setting("auto_news", True),
                                      sm.get_setting("min_strength", "MEDIUM")))

    elif data == "toggle_min_strength":
        cur = sm.get_setting("min_strength", "MEDIUM")
        sm.set_setting("min_strength", "HIGH" if cur == "MEDIUM" else "MEDIUM")
        await q.edit_message_text("⚙️ Налаштування:",
                                  reply_markup=kb.settings_menu(
                                      sm.get_setting("auto_news", True),
                                      sm.get_setting("min_strength", "MEDIUM")))

    elif data == "toggle_mute":
        sm.mute(chat_id, muted=True)
        await q.edit_message_text("🔕 Пульси вимкнено.",
                                  reply_markup=kb.main_menu(is_muted=True))

    elif data == "unmute":
        sm.mute(chat_id, muted=False)
        await q.edit_message_text("🔔 Сигнали увімкнено.",
                                  reply_markup=kb.main_menu(is_muted=False))

    elif data == "help":
        await q.edit_message_text(fmt.format_help_message(), parse_mode="Markdown",
                                  reply_markup=kb.back_button())

    elif data == "back_to_menu":
        await q.edit_message_text("📋 Головне меню:",
                                  reply_markup=kb.main_menu(is_muted=sm.is_muted(chat_id)))


# ─────────────────────────────────────────────────────────────────────────────
# Автономний цикл
# ─────────────────────────────────────────────────────────────────────────────

_news_cache_ts = None


async def market_cycle(ctx: ContextTypes.DEFAULT_TYPE):
    """Головний цикл кожні MARKET_POLL_SEC секунд."""
    global _LAST_QUOTES, _LAST_NEWS, _news_cache_ts

    try:
        quotes, _ = ds.fetch_market_snapshot()
        _LAST_QUOTES = quotes
    except Exception as e:
        log.error("market_cycle: помилка котирувань: %s", e)
        quotes = _LAST_QUOTES

    import time
    now_ts = time.time()
    if _news_cache_ts is None or (now_ts - _news_cache_ts) >= config.NEWS_POLL_SEC:
        try:
            items, _ = ds.fetch_all_news()
            _LAST_NEWS = items
            _news_cache_ts = now_ts
        except Exception as e:
            log.error("market_cycle: помилка новин: %s", e)

    sm.bump_cycle()
    stats = sm.stats()
    health_server.update_health(status="ok", cycles=stats["cycles"],
                                last_cycle_utc=stats["last_cycle_utc"])

    try:
        signal = se.evaluate(quotes, _LAST_NEWS)
    except Exception as e:
        log.error("market_cycle: signal_engine впав: %s", e)
        signal = None

    targets = sm.pulse_targets()
    if not targets:
        return

    if signal:
        try:
            hist_ctx = analyzer.build_historical_context(signal.direction, signal.drivers)
            ai_text = analyzer.format_with_openai(signal, quotes, _LAST_NEWS, hist_ctx)
        except Exception as e:
            log.warning("analyzer впав: %s", e)
            ai_text = None
        source_tag = "openai" if ai_text else "rules-only"
        text = fmt.format_signal_message(signal, ai_text, source_tag)
        sm.add_signal({"direction": signal.direction, "strength": signal.strength,
                       "confidence_score": signal.confidence_score})
        for chat_id in targets:
            try:
                await ctx.bot.send_message(chat_id, text, parse_mode="Markdown")
            except Exception as e:
                log.warning("Надсилання chat_id=%s: %s", chat_id, e)
        log.info("Сигнал: %s %s → %d підписникам", signal.direction, signal.strength, len(targets))
        return

    # "Назріває"
    try:
        brewing, reason = se.is_brewing(quotes)
    except Exception as e:
        log.warning("is_brewing помилка: %s", e)
        brewing, reason = False, ""

    if brewing:
        text = fmt.format_brewing_message(reason)
        for chat_id in targets:
            try:
                await ctx.bot.send_message(chat_id, text, parse_mode="Markdown")
            except Exception as e:
                log.warning("'Назріває' chat_id=%s: %s", chat_id, e)
        log.info("'Назріває': %s", reason)


async def pulse_cycle(ctx: ContextTypes.DEFAULT_TYPE):
    """
    Щогодинний пульс — тільки коли:
    1. Не тихі години (ринок активний)
    2. Дані завантажились
    3. Є підписники
    """
    if _is_quiet_hours():
        log.info("Тихі години — пульс пропущено")
        return

    targets = sm.pulse_targets()
    if not targets:
        return

    quotes = _LAST_QUOTES or ds.fetch_market_snapshot()[0]
    nq_price = quotes.get("NQ", {}).get("price")

    # Пульс лише якщо дані є
    if nq_price is None:
        log.info("Пульс пропущено — дані недоступні")
        return

    ev = cal.next_event()
    ev_text = f"{ev.name} ({ev.when_utc.strftime('%d.%m %H:%M')} UTC)" if ev else "немає"

    try:
        ai_text = analyzer.format_pulse_with_openai(quotes, ev_text)
    except Exception as e:
        log.warning("Pulse AI помилка: %s", e)
        ai_text = None

    text = fmt.format_pulse_message(quotes, ev_text, ai_text)
    for chat_id in targets:
        try:
            await ctx.bot.send_message(chat_id, text)
        except Exception as e:
            log.warning("Пульс chat_id=%s: %s", chat_id, e)
    log.info("Пульс надіслано %d підписникам", len(targets))


async def watchdog_wrapper(coro_fn, ctx, name: str):
    try:
        await coro_fn(ctx)
    except Exception as e:
        log.error("Watchdog: '%s' впав: %s", name, e, exc_info=True)
        if config.ADMIN_CHAT_ID:
            try:
                await ctx.bot.send_message(
                    config.ADMIN_CHAT_ID, f"⚠️ Watchdog: '{name}': {e}")
            except Exception:
                pass


async def _market_cycle_safe(ctx):
    await watchdog_wrapper(market_cycle, ctx, "market_cycle")


async def _pulse_cycle_safe(ctx):
    await watchdog_wrapper(pulse_cycle, ctx, "pulse_cycle")


# ─────────────────────────────────────────────────────────────────────────────
# Збірка і запуск
# ─────────────────────────────────────────────────────────────────────────────

def build_application() -> Application:
    if not config.TELEGRAM_BOT_TOKEN:
        raise RuntimeError("TELEGRAM_BOT_TOKEN не вказано")

    app = Application.builder().token(config.TELEGRAM_BOT_TOKEN).build()

    for cmd, handler in [
        ("start", cmd_start), ("menu", cmd_menu), ("help", cmd_help),
        ("status", cmd_status), ("check", cmd_status),
        ("data", cmd_data), ("news", cmd_news), ("events", cmd_events),
        ("signal", cmd_signal),
        ("agent", cmd_agent), ("diagnose", cmd_diagnose),
        ("settings", cmd_settings),
        ("subscribe", cmd_subscribe), ("unsubscribe", cmd_unsubscribe),
        ("history", cmd_history),
    ]:
        app.add_handler(CommandHandler(cmd, handler))

    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_free_text))

    jq = app.job_queue
    jq.run_repeating(_market_cycle_safe, interval=config.MARKET_POLL_SEC, first=30)
    jq.run_repeating(_pulse_cycle_safe, interval=config.PULSE_INTERVAL_SEC,
                     first=config.PULSE_INTERVAL_SEC)
    return app


def run():
    runtime_log.install()
    health_server.start_in_background()
    app = build_application()
    log.info(
        "NASDAQ100 Signal Bot | poll=%ds | pulse=%ds | quiet=%s",
        config.MARKET_POLL_SEC, config.PULSE_INTERVAL_SEC,
        config.QUIET_HOURS or "вимкнено",
    )
    app.run_polling(allowed_updates=Update.ALL_TYPES)
