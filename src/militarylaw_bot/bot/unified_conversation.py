"""Unified conversation handler - single tree for all commands with integrated navigation."""

from __future__ import annotations

import logging
import warnings

from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import (
    CallbackQueryHandler,
    CommandHandler,
    ConversationHandler,
    MessageHandler,
    ContextTypes,
    filters,
)
from telegram.warnings import PTBUserWarning

logger = logging.getLogger(__name__)

from militarylaw_bot.bot import handlers, texts
from militarylaw_bot.bot.handlers import track_stats
from militarylaw_bot.db.statistics import TRACKED_COMMANDS
from militarylaw_bot.bot.global_session import CommandType, get_session
from militarylaw_bot.bot.unified_keyboards import (
    PRYDATNIST_BUTTON,
    PRYDATNIST_LEGACY_BUTTONS,
    VIDSTROCHKA_BUTTON,
    VIDSTROCHKA_LEGACY_BUTTONS,
    build_main_menu_keyboard,
)
from militarylaw_bot.bot.command_vidstrochka import (
    render_contract_result,
    start_vidstrochka,
    handle_vidstrochka_gate_2022,
    handle_vidstrochka_contract_status,
    handle_vidstrochka_contract_extension,
    handle_vidstrochka_contract_type,
    handle_vidstrochka_contract_term_768,
    handle_vidstrochka_age_at_signing,
    handle_vidstrochka_contract_term,
    handle_vidstrochka_discharged_before_768,
    handle_vidstrochka_combat_periods,
    handle_vidstrochka_service_since_2022,
    handle_vidstrochka_service_before_2022,
    handle_vidstrochka_result,
)
from militarylaw_bot.bot.command_szch import (
    handle_szch_answer,
    render_szch_step,
    start_szch,
)
from militarylaw_bot.bot.command_prydatnist import (
    PRYDATNIST_STATES,
    handle_prydatnist_step,
    render_prydatnist_step,
    start_prydatnist,
)

# Only new messages: an edited message has no update.message, and an answer the bot has
# already acted on can't be taken back by editing it
_NEW_MESSAGE = filters.UpdateType.MESSAGE
_TEXT_INPUT = _NEW_MESSAGE & filters.TEXT & ~filters.COMMAND


async def handle_menu_selection(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    """Handle main menu selection - route to appropriate command."""
    # Logs never contain chat IDs or message texts: in ВЛК the texts are diagnoses
    text = update.message.text.strip() if update.message else None

    if text == VIDSTROCHKA_BUTTON or text in VIDSTROCHKA_LEGACY_BUTTONS:
        return await start_vidstrochka(update, context)

    elif text == "СЗЧ":
        return await start_szch(update, context)

    elif text == PRYDATNIST_BUTTON or text in PRYDATNIST_LEGACY_BUTTONS:
        return await start_prydatnist(update, context)

    else:
        logger.info("Unknown menu option, returning 'menu'")
        await update.message.reply_text(
            texts.INVALID_MENU_CHOICE,
            reply_markup=build_main_menu_keyboard(),
            parse_mode="HTML",
        )
        return "menu"


async def _universal_back_handler(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> str:
    """Universal handler for back/menu buttons - works at any level of tree."""
    chat_id = update.effective_chat.id
    session = get_session(chat_id)
    text = update.message.text.strip()

    if text == "← Назад":
        logger.debug(f"Back from step {session.step}")
        if session.pop_history():
            step = session.step
            command = session.current_command

            if step == "menu":
                return await _reset_to_menu(update, context)

            if command == CommandType.VIDSTROCHKA:
                return await _dispatch_vidstrochka(update, context, session)
            elif command == CommandType.SZCH:
                return await _dispatch_szch(update, context, session)
            elif command == CommandType.PRYDATNIST:
                return await render_prydatnist_step(update, context, session)

        # Nothing to go back to (the main menu, or a session lost on restart): show the menu
        logger.debug(f"No history to go back to from step {session.step}")
        return await _reset_to_menu(update, context)

    if text == "↑ Меню":
        return await _reset_to_menu(update, context)

    return None


async def _dispatch_vidstrochka(
    update: Update, context: ContextTypes.DEFAULT_TYPE, session
) -> str:
    """Re-render vidstrochka step from history."""
    from militarylaw_bot.bot.unified_keyboards import (
        vidstrochka_gate_2022,
        vidstrochka_contract_status,
        vidstrochka_contract_extension,
        vidstrochka_contract_type,
        vidstrochka_contract_term_768,
        vidstrochka_age_at_signing,
        vidstrochka_contract_term,
        text_input_keyboard,
    )

    chat_id = update.effective_chat.id
    step = session.step

    await context.bot.send_chat_action(chat_id, ChatAction.TYPING)

    if step == "vidstrochka_gate_2022":
        await update.message.reply_text(
            texts.ASK_GATE_2022,
            reply_markup=vidstrochka_gate_2022(),
            parse_mode="HTML",
        )
    elif step == "vidstrochka_contract_status":
        await update.message.reply_text(
            texts.ASK_CONTRACT_STATUS,
            reply_markup=vidstrochka_contract_status(),
            parse_mode="HTML",
        )
    elif step == "vidstrochka_contract_extension":
        await update.message.reply_text(
            texts.ASK_CONTRACT_EXTENSION,
            reply_markup=vidstrochka_contract_extension(),
            parse_mode="HTML",
        )
    elif step == "vidstrochka_contract_type":
        await update.message.reply_text(
            texts.ASK_CONTRACT_TYPE,
            reply_markup=vidstrochka_contract_type(),
            parse_mode="HTML",
        )
    elif step == "vidstrochka_contract_term_768":
        await update.message.reply_text(
            texts.ASK_CONTRACT_TERM,
            reply_markup=vidstrochka_contract_term_768(),
            parse_mode="HTML",
        )
    elif step == "vidstrochka_age_at_signing":
        await update.message.reply_text(
            texts.ASK_AGE_AT_SIGNING,
            reply_markup=vidstrochka_age_at_signing(),
            parse_mode="HTML",
        )
    elif step == "vidstrochka_contract_term":
        await update.message.reply_text(
            texts.ASK_CONTRACT_TERM,
            reply_markup=vidstrochka_contract_term(),
            parse_mode="HTML",
        )
    elif step == "vidstrochka_discharged_before_768":
        from militarylaw_bot.bot.unified_keyboards import vidstrochka_discharged_before_768
        await update.message.reply_text(
            texts.ASK_DISCHARGED_BEFORE_768,
            reply_markup=vidstrochka_discharged_before_768(),
            parse_mode="HTML",
        )
    elif step == "vidstrochka_combat_periods":
        await update.message.reply_text(
            texts.COMBAT_UNITS_PROMPT,
            reply_markup=text_input_keyboard(),
            parse_mode="HTML",
        )
    elif step == "vidstrochka_service_since_2022":
        await update.message.reply_text(
            texts.SERVICE_SINCE_2022_PROMPT,
            reply_markup=text_input_keyboard(),
            parse_mode="HTML",
        )
    elif step == "vidstrochka_service_before_2022":
        await update.message.reply_text(
            texts.SERVICE_BEFORE_2022_PROMPT,
            reply_markup=text_input_keyboard(),
            parse_mode="HTML",
        )
    elif step == "vidstrochka_result":
        # Only "📋 Обрати контракт" puts a result into history: show that result again
        state = await render_contract_result(update, context, session)
        if state is None:
            return await _reset_to_menu(update, context)
        return state

    return step


async def _dispatch_szch(
    update: Update, context: ContextTypes.DEFAULT_TYPE, session
) -> str:
    """Re-render SZCH step from history - just show the screen, don't process input."""
    # Results are never pushed to history, so the restored step is always a question
    return await render_szch_step(update, context, session.step)


async def _check_navigation_and_dispatch(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> str:
    """Check for navigation buttons and re-dispatch if needed."""
    # Check navigation first
    nav_result = await _universal_back_handler(update, context)
    if nav_result is not None:
        return nav_result

    # Not navigation - handler will process normally
    return None


# Wrapper handlers that check navigation first
async def _vidstrochka_gate_2022_wrapper(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> str:
    nav = await _check_navigation_and_dispatch(update, context)
    if nav is not None:
        return nav
    return await handle_vidstrochka_gate_2022(update, context)


async def _vidstrochka_contract_status_wrapper(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> str:
    nav = await _check_navigation_and_dispatch(update, context)
    if nav is not None:
        return nav
    return await handle_vidstrochka_contract_status(update, context)


async def _vidstrochka_contract_extension_wrapper(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> str:
    nav = await _check_navigation_and_dispatch(update, context)
    if nav is not None:
        return nav
    return await handle_vidstrochka_contract_extension(update, context)


async def _vidstrochka_contract_type_wrapper(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> str:
    nav = await _check_navigation_and_dispatch(update, context)
    if nav is not None:
        return nav
    return await handle_vidstrochka_contract_type(update, context)


async def _vidstrochka_contract_term_768_wrapper(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> str:
    nav = await _check_navigation_and_dispatch(update, context)
    if nav is not None:
        return nav
    return await handle_vidstrochka_contract_term_768(update, context)


async def _vidstrochka_age_at_signing_wrapper(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> str:
    nav = await _check_navigation_and_dispatch(update, context)
    if nav is not None:
        return nav
    return await handle_vidstrochka_age_at_signing(update, context)


async def _vidstrochka_contract_term_wrapper(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> str:
    nav = await _check_navigation_and_dispatch(update, context)
    if nav is not None:
        return nav
    return await handle_vidstrochka_contract_term(update, context)


async def _vidstrochka_discharged_before_768_wrapper(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> str:
    nav = await _check_navigation_and_dispatch(update, context)
    if nav is not None:
        return nav
    return await handle_vidstrochka_discharged_before_768(update, context)


async def _vidstrochka_combat_periods_wrapper(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> str:
    nav = await _check_navigation_and_dispatch(update, context)
    if nav is not None:
        return nav
    return await handle_vidstrochka_combat_periods(update, context)


async def _vidstrochka_service_since_2022_wrapper(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> str:
    nav = await _check_navigation_and_dispatch(update, context)
    if nav is not None:
        return nav
    return await handle_vidstrochka_service_since_2022(update, context)


async def _vidstrochka_service_before_2022_wrapper(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> str:
    nav = await _check_navigation_and_dispatch(update, context)
    if nav is not None:
        return nav
    return await handle_vidstrochka_service_before_2022(update, context)


async def _vidstrochka_result_wrapper(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> str:
    nav = await _check_navigation_and_dispatch(update, context)
    if nav is not None:
        return nav
    return await handle_vidstrochka_result(update, context)


# SZCH wrapper (all SZCH states)
async def _szch_wrapper(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> str:
    nav = await _check_navigation_and_dispatch(update, context)
    if nav is not None:
        return nav
    return await handle_szch_answer(update, context)


async def _prydatnist_wrapper(
    update: Update, context: ContextTypes.DEFAULT_TYPE
) -> str:
    """Wrapper for all prydatnist states - check navigation first."""
    nav = await _check_navigation_and_dispatch(update, context)
    if nav is not None:
        return nav
    return await handle_prydatnist_step(update, context)


async def _start_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    """Handle /start command - entry point to conversation."""
    await handlers.start(update, context)
    return "menu"


async def _outdated_button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    """Handle an inline button from an earlier version - show the menu, whatever the step."""
    await handlers.show_menu_for_outdated_button(update, context)
    return "menu"


async def _menu_wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    """Wrapper for menu state handler."""
    nav = await _check_navigation_and_dispatch(update, context)
    if nav is not None:
        return nav
    return await handle_menu_selection(update, context)


async def _enter_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    """Enter menu state from entry point."""
    return await _menu_wrapper(update, context)


async def _reset_to_menu(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    """Reset session and show menu (for ↑ Меню button)."""
    chat_id = update.effective_chat.id
    session = get_session(chat_id)
    session.reset_to_menu()

    await context.bot.send_chat_action(chat_id, ChatAction.TYPING)
    await update.message.reply_text(
        texts.WELCOME,
        reply_markup=build_main_menu_keyboard(),
        parse_mode="HTML",
    )
    return "menu"


def _command_of(state) -> str | None:
    """Map a conversation state like "szch_first_time" to its command, if tracked."""
    if not isinstance(state, str):
        return None
    command = state.split("_", 1)[0]
    return command if command in TRACKED_COMMANDS else None


async def _tell_session_expired(update: Update) -> str:
    """Tell a user who was away too long that their answers are deleted, and show the menu."""
    await update.message.reply_text(
        texts.SESSION_EXPIRED,
        reply_markup=build_main_menu_keyboard(),
        parse_mode="HTML",
    )
    return "menu"


def end_conversations(conversation: ConversationHandler, chat_ids: set[int]) -> None:
    """Forget which question these chats were on (its name tells the topic).

    python-telegram-bot has no public way to do this without an update from the user.
    """
    for key in [key for key in conversation._conversations if key[0] in chat_ids]:
        conversation._update_state(ConversationHandler.END, key)


def _track_progress(state: str | None, callback):
    """Wrap a callback: check for inactivity, record back presses and completions.

    A completion is moving onto a result screen.
    """
    async def wrapper(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
        chat_id = update.effective_chat.id
        had_expired = get_session(chat_id).touch()
        # Commands and old inline buttons start afresh anyway, so they just work
        if had_expired and update.message and not update.message.text.startswith("/"):
            return await _tell_session_expired(update)

        command = _command_of(state)
        if command and update.message and (update.message.text or "").strip() == "← Назад":
            track_stats(chat_id, command, "back_button", step=state)

        new_state = await callback(update, context)

        new_command = _command_of(new_state)
        if new_command and new_state != state and new_state == f"{new_command}_result":
            track_stats(chat_id, new_command, "completion")
        return new_state
    return wrapper


def _start_handlers() -> list:
    """What works from anywhere: commands, old inline buttons, and text outside a conversation."""
    return [
        CommandHandler("start", _start_handler, filters=_NEW_MESSAGE),
        CommandHandler("vidstrochka", start_vidstrochka, filters=_NEW_MESSAGE),
        CommandHandler("prydatnist", start_prydatnist, filters=_NEW_MESSAGE),
        CallbackQueryHandler(_outdated_button_handler),
        MessageHandler(_TEXT_INPUT, _enter_menu),
    ]


def build_unified_conversation() -> ConversationHandler:
    """Build unified single-tree conversation for all commands."""
    # Old inline buttons are handled the same in every message, so per_message isn't needed
    warnings.filterwarnings(
        "ignore", message=".*CallbackQueryHandler.*", category=PTBUserWarning
    )
    conversation = ConversationHandler(
        name="unified_conversation",
        # The state survives restarts together with the session (both in the pickle file)
        persistent=True,
        entry_points=_start_handlers(),
        states={
            # Main menu (initial state after /start)
            "menu": [
                MessageHandler(_TEXT_INPUT, _menu_wrapper),
            ],
            # Vidstrochka states (integrated in single tree)
            "vidstrochka_gate_2022": [MessageHandler(_TEXT_INPUT, _vidstrochka_gate_2022_wrapper)],
            "vidstrochka_contract_status": [MessageHandler(_TEXT_INPUT, _vidstrochka_contract_status_wrapper)],
            "vidstrochka_contract_extension": [MessageHandler(_TEXT_INPUT, _vidstrochka_contract_extension_wrapper)],
            "vidstrochka_contract_type": [MessageHandler(_TEXT_INPUT, _vidstrochka_contract_type_wrapper)],
            "vidstrochka_contract_term_768": [MessageHandler(_TEXT_INPUT, _vidstrochka_contract_term_768_wrapper)],
            "vidstrochka_age_at_signing": [MessageHandler(_TEXT_INPUT, _vidstrochka_age_at_signing_wrapper)],
            "vidstrochka_contract_term": [MessageHandler(_TEXT_INPUT, _vidstrochka_contract_term_wrapper)],
            "vidstrochka_discharged_before_768": [MessageHandler(_TEXT_INPUT, _vidstrochka_discharged_before_768_wrapper)],
            "vidstrochka_combat_periods": [MessageHandler(_TEXT_INPUT, _vidstrochka_combat_periods_wrapper)],
            "vidstrochka_service_since_2022": [MessageHandler(_TEXT_INPUT, _vidstrochka_service_since_2022_wrapper)],
            "vidstrochka_service_before_2022": [MessageHandler(_TEXT_INPUT, _vidstrochka_service_before_2022_wrapper)],
            "vidstrochka_result": [MessageHandler(_TEXT_INPUT, _vidstrochka_result_wrapper)],
            # SZCH states (integrated in single tree)
            "szch_first_time": [MessageHandler(_TEXT_INPUT, _szch_wrapper)],
            "szch_erdr": [MessageHandler(_TEXT_INPUT, _szch_wrapper)],
            "szch_self_placement": [MessageHandler(_TEXT_INPUT, _szch_wrapper)],
            "szch_formation": [MessageHandler(_TEXT_INPUT, _szch_wrapper)],
            "szch_date": [MessageHandler(_TEXT_INPUT, _szch_wrapper)],
            "szch_result": [MessageHandler(_TEXT_INPUT, _szch_wrapper)],
            # Prydatnist states (integrated in single tree)
            **{
                state: [MessageHandler(_TEXT_INPUT, _prydatnist_wrapper)]
                for state in PRYDATNIST_STATES
            },
        },
        fallbacks=_start_handlers(),
    )
    for state, state_handlers in conversation.states.items():
        for handler in state_handlers:
            handler.callback = _track_progress(state, handler.callback)
    for handler in [*conversation.entry_points, *conversation.fallbacks]:
        handler.callback = _track_progress(None, handler.callback)
    return conversation
