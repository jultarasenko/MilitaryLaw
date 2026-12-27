"""Core handlers for bot commands."""

from __future__ import annotations

import logging

from telegram import Update
from telegram.constants import ChatAction
from telegram.error import TelegramError
from telegram.ext import ContextTypes

from militarylaw_bot.bot import texts
from militarylaw_bot.bot.global_session import get_session
from militarylaw_bot.bot.unified_keyboards import build_main_menu_keyboard
from militarylaw_bot.db import StatisticsTracker

logger = logging.getLogger(__name__)

_stats_tracker: StatisticsTracker | None = None


def set_stats_tracker(stats_tracker: StatisticsTracker) -> None:
    """Set the global statistics tracker."""
    global _stats_tracker
    _stats_tracker = stats_tracker


def track_stats(user_id: int, command: str, action: str, step: str | None = None) -> None:
    """Track user statistics. A failed write is only logged: the user still gets their answer."""
    if _stats_tracker is None:
        return
    try:
        _stats_tracker.track_action(user_id, command, action, step)
    except Exception:
        logger.exception(f"Could not record statistics: {command} {action}")


async def show_menu_for_outdated_button(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> None:
    """Show the main menu after a tap on an inline button left by an earlier version of the bot.

    The bot has no inline buttons with callbacks any more (the consultation button is a link),
    so every callback query comes from an old message.
    """
    try:
        await update.callback_query.answer(texts.OUTDATED_BUTTON)
    except TelegramError as error:
        # For example, the tap was made while the bot was down and is too old to answer
        logger.warning(f"Could not answer an outdated button: {error}")

    chat_id = update.effective_chat.id
    get_session(chat_id).reset_to_menu()
    # Not a reply through the old message: Telegram may no longer give access to it
    await context.bot.send_message(
        chat_id,
        texts.WELCOME,
        reply_markup=build_main_menu_keyboard(),
        parse_mode="HTML",
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Handle /start command - show welcome message and main menu."""
    # Reset global session
    chat_id = update.effective_chat.id
    session = get_session(chat_id)
    session.reset_to_menu()

    # Send WELCOME message with command menu
    await context.bot.send_chat_action(chat_id, ChatAction.TYPING)
    await update.message.reply_text(
        texts.WELCOME,
        reply_markup=build_main_menu_keyboard(),
        parse_mode="HTML"
    )
