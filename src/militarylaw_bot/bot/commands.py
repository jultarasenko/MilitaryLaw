"""Bot command registration and setup."""

from __future__ import annotations

import logging

from telegram.ext import Application, CommandHandler, filters

from militarylaw_bot.bot.command_stats import handle_stats
from militarylaw_bot.bot.unified_conversation import build_unified_conversation

logger = logging.getLogger(__name__)


def register_commands(application: Application) -> None:
    """Register all bot commands and handlers."""
    logger.info("Registering bot commands...")

    # Unified conversation (all topics, menu, /start, /vidstrochka, /prydatnist,
    # inline buttons from earlier versions)
    application.add_handler(build_unified_conversation())
    logger.info("✅ Unified conversation")

    # Commands
    application.add_handler(
        CommandHandler("stats", handle_stats, filters=filters.UpdateType.MESSAGE)
    )
    logger.info("✅ Commands registered")

    logger.info("✅ All handlers registered")
