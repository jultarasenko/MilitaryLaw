"""Bot command registration and setup."""

from __future__ import annotations

import logging

from telegram.ext import Application, CallbackQueryHandler, CommandHandler, filters

from militarylaw_bot.bot.command_stats import handle_stats
from militarylaw_bot.bot.handlers import handle_outdated_button
from militarylaw_bot.bot.unified_conversation import build_unified_conversation

logger = logging.getLogger(__name__)


def register_commands(application: Application) -> None:
    """Register all bot commands and handlers."""
    logger.info("Registering bot commands...")

    # Unified conversation (all topics, menu, /start, /vidstrochka, /prydatnist)
    application.add_handler(build_unified_conversation())
    logger.info("✅ Unified conversation")

    # Inline buttons left in chats by earlier versions (Відстрочка and Придатність)
    application.add_handler(CallbackQueryHandler(handle_outdated_button))

    # Commands
    application.add_handler(
        CommandHandler("stats", handle_stats, filters=filters.UpdateType.MESSAGE)
    )
    logger.info("✅ Commands registered")

    logger.info("✅ All handlers registered")
