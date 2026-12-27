"""СЗЧ (самовільне залишення частини) command implementation.

Flow (questions in this order; the first step is shown right after the ЄРДР answer):
    ЄРДР known? → 📨 first step → first SZCH?
    not first → formation → when was SZCH? → steps 2–4
    first → will you find a military unit yourself?
        yes → 📨 step 2 (commander consent) → formation → when was SZCH? → step 3
        no → formation
            ЗСУ → 📨 step 2 (ВСП info) → when was SZCH? → step 3
            НГУ / ДПСУ → when was SZCH? → step 2

Every text that differs by SZCH date or by formation is shown only for the user's answer:
the questions come first, then only the relevant paragraphs.

Information screens are sent on the way forward, right before the next question.
Every information or result message is a numbered step: the number goes into its title
("Крок 2 з 3. …"), and the first step has the plan header above it.
"""

from __future__ import annotations

import logging

from telegram import LinkPreviewOptions, Update
from telegram.constants import ChatAction
from telegram.ext import ContextTypes

from militarylaw_bot.bot import texts
from militarylaw_bot.bot.global_session import CommandType, get_session
from militarylaw_bot.bot.handlers import track_stats
from militarylaw_bot.bot.unified_keyboards import (
    build_options_keyboard,
    reply_final,
    result_actions,
)

logger = logging.getLogger(__name__)

FIRST_TIME = "Так, уперше"
NOT_FIRST_TIME = "Ні, не вперше"
ERDR_KNOWN = "Так, відомі"
ERDR_UNKNOWN = "Ні, не відомі"
YES = "Так"
NO = "Ні"
ZSU = "Збройні Сили України"
NGU = "Національна гвардія України"
DPSU = "Державна прикордонна служба України"
BEFORE_MAY_2025 = "До 10 травня 2025 року"
AFTER_MAY_2025 = "10 травня 2025 року або пізніше"

# Question screens: step -> (text, answer buttons)
_QUESTIONS = {
    "szch_erdr": (texts.SZCH_START_QUESTION, [ERDR_KNOWN, ERDR_UNKNOWN]),
    "szch_first_time": (texts.SZCH_FIRST_TIME_QUESTION, [FIRST_TIME, NOT_FIRST_TIME]),
    "szch_self_placement": (texts.SZCH_SELF_PLACEMENT_QUESTION, [YES, NO]),
    "szch_formation": (texts.SZCH_FORMATION_QUESTION, [ZSU, NGU, DPSU]),
    "szch_date": (texts.SZCH_DATE_QUESTION, [BEFORE_MAY_2025, AFTER_MAY_2025]),
}
RESULT_STEP = "szch_result"

# Links (the ДБР form) would otherwise get a large preview card in the middle of the text
_NO_PREVIEW = LinkPreviewOptions(is_disabled=True)


async def _send(update: Update, text: str, keyboard=None) -> None:
    await update.message.reply_text(
        text, reply_markup=keyboard, parse_mode="HTML", link_preview_options=_NO_PREVIEW
    )


async def render_szch_step(
    update: Update, context: ContextTypes.DEFAULT_TYPE, step: str, info: tuple[str, ...] = ()
) -> str:
    """Show a question screen, after the information screens leading to it (forward moves only).

    A question that comes right after a step says why the bot asks; one that follows
    another question does not.
    """
    text, options = _QUESTIONS[step]
    if info:
        text = texts.szch_ask_next(text)
    await context.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)
    for part in info:
        await _send(update, part)
    await _send(update, text, build_options_keyboard(options))
    return step


async def start_szch(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    """Start SZCH from the main menu."""
    chat_id = update.effective_chat.id
    session = get_session(chat_id)
    session.answers.clear()
    session.push_history()
    session.current_command = CommandType.SZCH
    session.step = "szch_erdr"
    track_stats(chat_id, "szch", "started")
    return await render_szch_step(update, context, session.step)


def _by_formation(answers: dict, zsu: str, ngu: str, dpsu: str) -> str:
    return {ZSU: zsu, NGU: ngu, DPSU: dpsu}[answers["szch_formation"]]


async def _send_result(
    update: Update, context: ContextTypes.DEFAULT_TYPE, answers: dict, parts: tuple[str, ...]
) -> str:
    """Send the result steps, ending with the closing screen for the formation and its keyboard."""
    await context.bot.send_chat_action(update.effective_chat.id, ChatAction.TYPING)
    # The last step brings the reply keyboard; the closing screen carries the
    # consultation button (one message can't have both)
    for i, part in enumerate(parts):
        await _send(update, part, result_actions() if i == len(parts) - 1 else None)
    contacts = _by_formation(
        answers, texts.SZCH_FINAL_NOTE_ZSU, texts.SZCH_FINAL_NOTE_NGU, texts.SZCH_FINAL_NOTE_DPSU
    )
    await reply_final(
        update.message,
        f"{texts.SZCH_FINAL_NOTE}\n\n{contacts}{texts.CLOSING_NOTE}",
        None if parts else result_actions(),
        link_preview_options=_NO_PREVIEW,
    )
    return RESULT_STEP


def _erdr_step(answers: dict) -> str:
    """The first step on every path: the criminal case number. It has no total."""
    if answers["szch_erdr"] == ERDR_KNOWN:
        body = texts.SZCH_ERDR_KNOWN_INFO
    else:
        body = texts.SZCH_ERDR_UNKNOWN_INFO
    return texts.szch_step(1, None, body)


def _not_first_time_result(answers: dict) -> tuple[str, ...]:
    """Steps 2–4 for a repeated SZCH; step 4 is only for the user's formation and SZCH date."""
    before = answers["szch_date"] == BEFORE_MAY_2025
    where = "\n\n".join((
        texts.SZCH_NOT_FIRST_TIME_WHERE_TITLE,
        _by_formation(
            answers,
            texts.SZCH_NOT_FIRST_TIME_WHERE_ZSU,
            texts.SZCH_NOT_FIRST_TIME_WHERE_NGU,
            texts.SZCH_NOT_FIRST_TIME_WHERE_DPSU,
        ),
        texts.SZCH_NOT_FIRST_TIME_BEFORE_MAY if before else texts.SZCH_NOT_FIRST_TIME_AFTER_MAY,
        texts.SZCH_NOT_FIRST_TIME_WARNING,
    ))
    parts = (*texts.SZCH_NOT_FIRST_TIME_RESULT, where)
    total = 1 + len(parts)
    steps = []
    for number, body in enumerate(parts, start=2):
        steps.append(texts.szch_step(number, total, body))
    return tuple(steps)


def _date_result(answers: dict) -> tuple[str, ...]:
    """The result steps sent after the date question, for every path."""
    if answers["szch_first_time"] == NOT_FIRST_TIME:
        return _not_first_time_result(answers)
    before = answers["szch_date"] == BEFORE_MAY_2025
    if answers.get("szch_self_placement") == YES:
        body = texts.SZCH_SELF_BEFORE_MAY_RESULT if before else texts.SZCH_SELF_AFTER_MAY_RESULT
        return (texts.szch_step(3, 3, body),)
    if answers["szch_formation"] == ZSU:
        body = texts.SZCH_ZSU_BEFORE_MAY_RESULT if before else texts.SZCH_ZSU_AFTER_MAY_RESULT
        return (texts.szch_step(3, 3, body),)
    # НГУ / ДПСУ: the formation paragraph plus the paragraph for the date
    if answers["szch_formation"] == NGU:
        body = texts.SZCH_NGU_RESULT
    else:
        body = texts.SZCH_DPSU_RESULT
    date_paragraph = texts.SZCH_NGU_DPSU_BEFORE_MAY if before else texts.SZCH_NGU_DPSU_AFTER_MAY
    return (texts.szch_step(2, 2, f"{body}\n\n{date_paragraph}"),)


def _next(answers: dict, step: str) -> tuple[str, tuple[str, ...]]:
    """Where an answer leads: (next question step or RESULT_STEP, step messages to send first)."""
    answer = answers[step]
    if step == "szch_erdr":
        return "szch_first_time", (_erdr_step(answers),)
    if step == "szch_first_time":
        if answer == NOT_FIRST_TIME:
            return "szch_formation", ()
        return "szch_self_placement", ()
    if step == "szch_self_placement":
        if answer == YES:
            return "szch_formation", (
                texts.szch_step(2, 3, texts.SZCH_COMMANDER_CONSENT_INFO),
            )
        return "szch_formation", ()
    if step == "szch_formation":
        first_unit_search_no = (
            answers["szch_first_time"] == FIRST_TIME and answers["szch_self_placement"] == NO
        )
        if first_unit_search_no and answer == ZSU:
            return "szch_date", (
                texts.szch_step(2, 3, texts.SZCH_ZSU_VSP_INFO),
            )
        return "szch_date", ()
    # szch_date
    return RESULT_STEP, _date_result(answers)


async def handle_szch_answer(update: Update, context: ContextTypes.DEFAULT_TYPE) -> str:
    """Handle an answer on any SZCH question screen."""
    session = get_session(update.effective_chat.id)
    step = session.step
    if step not in _QUESTIONS:
        # Result screen: only the navigation buttons do something
        await _send(update, texts.INVALID_CHOICE, result_actions())
        return step

    text = update.message.text.strip()
    _, options = _QUESTIONS[step]
    if text not in options:
        await _send(update, texts.INVALID_CHOICE, build_options_keyboard(options))
        return step

    session.push_history()
    session.answers[step] = text
    next_step, messages = _next(session.answers, step)
    session.step = next_step
    if next_step == RESULT_STEP:
        return await _send_result(update, context, session.answers, messages)
    return await render_szch_step(update, context, next_step, messages)
