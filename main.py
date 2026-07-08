"""
main.py — точка входу NASDAQ100 Signal Bot (BingX Futures).
"""
import logging
import sys

logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
log = logging.getLogger("main")


def main():
    import config
    if not config.TELEGRAM_BOT_TOKEN:
        log.error(
            "TELEGRAM_BOT_TOKEN не вказано! "
            "Додайте у Railway → Variables або у .env."
        )
        sys.exit(1)
    import bot
    bot.run()


if __name__ == "__main__":
    main()
