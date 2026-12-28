"""СЗЧ: every path through the questions, run through the real handlers with a fake Telegram."""

from __future__ import annotations

import asyncio
import itertools
import re
from dataclasses import dataclass, field
from types import SimpleNamespace

import pytest
from telegram import InlineKeyboardMarkup, ReplyKeyboardMarkup
from tg_html import html_errors

from militarylaw_bot.bot import command_szch as szch
from militarylaw_bot.bot import texts
from militarylaw_bot.bot.global_session import get_session

_chat_ids = itertools.count(1000)
_STEP = re.compile(r"<b>Крок (\d+)(?: з (\d+))?\. ")


@dataclass
class FakeMessage:
    text: str = ""
    sent: list[dict] = field(default_factory=list)

    async def reply_text(self, text, reply_markup=None, **kwargs):
        self.sent.append({"text": text, "markup": reply_markup, **kwargs})


async def _no_op(*args, **kwargs):
    return None


@dataclass
class Run:
    answers: list[str]
    sent: list[dict]
    step: str

    @property
    def messages(self) -> list[str]:
        return [m["text"] for m in self.sent]

    @property
    def all_text(self) -> str:
        return "\n\n".join(self.messages)

    def answered(self, option: str) -> bool:
        return option in self.answers


def run(answers: list[str]) -> Run:
    """Start СЗЧ and answer the questions in order; return what the bot sent."""
    message = FakeMessage()
    chat_id = next(_chat_ids)
    update = SimpleNamespace(message=message, effective_chat=SimpleNamespace(id=chat_id))
    context = SimpleNamespace(bot=SimpleNamespace(send_chat_action=_no_op))

    async def go() -> None:
        await szch.start_szch(update, context)
        for answer in answers:
            message.text = answer
            await szch.handle_szch_answer(update, context)

    asyncio.run(go())
    return Run(answers, message.sent, get_session(chat_id).step)


def all_paths() -> list[Run]:
    """Every complete path: try each button of each question the bot asks."""
    done, todo = [], [[]]
    while todo:
        answers = todo.pop()
        result = run(answers)
        if result.step == szch.RESULT_STEP:
            done.append(result)
            continue
        _, options = szch._QUESTIONS[result.step]
        todo.extend(answers + [option] for option in options)
    return done


PATHS = all_paths()
FIRST = [p for p in PATHS if p.answered(szch.FIRST_TIME)]
NOT_FIRST = [p for p in PATHS if p.answered(szch.NOT_FIRST_TIME)]


def path_id(p: Run) -> str:
    return " / ".join(p.answers)


def last_paragraph(text: str) -> str:
    """Steps get "Крок N." in their title, so texts are found by their last paragraph."""
    return text.split("\n\n")[-1]


def is_question(message: str) -> bool:
    return texts.CHOOSE_ANSWER in message


def is_step(message: str) -> bool:
    return _STEP.search(message) is not None


# --- The tree ---


def test_tree_has_every_combination_of_answers():
    # ЄРДР (2) × [not first: formation (3) × date (2) + first: unit (2) × formation (3) × date (2)]
    assert len(PATHS) == 2 * (3 * 2 + 2 * 3 * 2)


def test_question_order_for_a_first_szch():
    sent = run([szch.ERDR_KNOWN, szch.FIRST_TIME, szch.YES, szch.NGU]).messages
    questions = [m for m in sent if is_question(m)]
    assert "в ЄРДР" in questions[0]
    assert texts.SZCH_FIRST_TIME_QUESTION.split("\n")[0][1:] in questions[1]
    assert texts.SZCH_SELF_PLACEMENT_QUESTION.split("\n")[0] in questions[2]
    assert texts.SZCH_FORMATION_QUESTION.split("\n")[0][1:] in questions[3]
    assert texts.SZCH_DATE_QUESTION.split("\n")[0] in questions[4]


@pytest.mark.parametrize("path", NOT_FIRST, ids=path_id)
def test_repeated_szch_is_not_asked_about_finding_a_unit(path):
    assert texts.SZCH_SELF_PLACEMENT_QUESTION not in path.messages
    assert len(path.answers) == 4  # ЄРДР, first?, formation, date


def test_wrong_answer_repeats_the_question():
    result = run([szch.ERDR_KNOWN, "щось інше"])
    assert result.step == "szch_first_time"
    assert result.messages[-1].startswith(texts.INVALID_CHOICE)
    assert run([szch.ERDR_KNOWN, "щось інше", szch.FIRST_TIME]).step == "szch_self_placement"


def test_text_on_the_result_screen_asks_for_a_button():
    path = PATHS[0]
    again = run([*path.answers, "дякую"])
    assert again.step == szch.RESULT_STEP
    assert len(again.sent) == len(path.sent) + 1
    reply = again.sent[-1]
    assert reply["text"].startswith(texts.INVALID_CHOICE)
    assert isinstance(reply["markup"], ReplyKeyboardMarkup)


# --- Every message ---


@pytest.mark.parametrize("path", PATHS, ids=path_id)
def test_every_message_is_accepted_by_telegram(path):
    for i, message in enumerate(path.messages):
        assert html_errors(message) == [], f"message {i + 1}: {message[:60]!r}"


@pytest.mark.parametrize("path", PATHS, ids=path_id)
def test_steps_are_numbered_in_order_with_the_right_total(path):
    steps = [_STEP.search(m) for m in path.messages if is_step(m)]
    numbers = [int(s.group(1)) for s in steps]
    assert numbers == list(range(1, len(steps) + 1))
    # The first step has no total yet; the others name the real number of steps
    assert steps[0].group(2) is None
    assert {int(s.group(2)) for s in steps[1:]} <= {len(steps)}


@pytest.mark.parametrize("path", PATHS, ids=path_id)
def test_only_the_first_step_has_the_plan_header(path):
    steps = [m for m in path.messages if is_step(m)]
    assert steps[0].startswith(texts.SZCH_PLAN_HEADER)
    assert all(texts.SZCH_PLAN_HEADER not in m for m in steps[1:])


@pytest.mark.parametrize("path", PATHS, ids=path_id)
def test_only_a_question_right_after_a_step_says_why_the_bot_asks(path):
    messages = path.messages
    for i, message in enumerate(messages):
        if not is_question(message):
            continue
        after_step = i > 0 and is_step(messages[i - 1])
        assert message.startswith(texts.SZCH_ASK_NEXT) == after_step, message[:60]


@pytest.mark.parametrize("path", PATHS, ids=path_id)
def test_result_ends_with_contacts_and_the_consultation_button(path):
    final = path.sent[-1]
    assert final["text"].startswith(texts.SZCH_FINAL_NOTE)
    assert isinstance(final["markup"], InlineKeyboardMarkup)
    # The navigation keyboard comes with the message just before it
    assert isinstance(path.sent[-2]["markup"], ReplyKeyboardMarkup)


# --- Only the texts for the user's answers ---

FORMATION_TEXTS = {
    szch.ZSU: [
        texts.SZCH_FINAL_NOTE_ZSU,
        texts.SZCH_NOT_FIRST_TIME_WHERE_ZSU,
        texts.SZCH_ZSU_VSP_INFO,
        texts.SZCH_ZSU_BEFORE_MAY_RESULT,
        texts.SZCH_ZSU_AFTER_MAY_RESULT,
    ],
    szch.NGU: [
        texts.SZCH_FINAL_NOTE_NGU,
        texts.SZCH_NOT_FIRST_TIME_WHERE_NGU,
        texts.SZCH_NGU_RESULT,
    ],
    szch.DPSU: [
        texts.SZCH_FINAL_NOTE_DPSU,
        texts.SZCH_NOT_FIRST_TIME_WHERE_DPSU,
        texts.SZCH_DPSU_RESULT,
    ],
}
DATE_TEXTS = {
    szch.BEFORE_MAY_2025: [
        texts.SZCH_SELF_BEFORE_MAY_RESULT,
        texts.SZCH_ZSU_BEFORE_MAY_RESULT,
        texts.SZCH_NGU_DPSU_BEFORE_MAY,
        texts.SZCH_NOT_FIRST_TIME_BEFORE_MAY,
    ],
    szch.AFTER_MAY_2025: [
        texts.SZCH_SELF_AFTER_MAY_RESULT,
        texts.SZCH_ZSU_AFTER_MAY_RESULT,
        texts.SZCH_NGU_DPSU_AFTER_MAY,
        texts.SZCH_NOT_FIRST_TIME_AFTER_MAY,
    ],
}


def shown(path: Run, text: str) -> bool:
    return last_paragraph(text) in path.all_text


@pytest.mark.parametrize("path", PATHS, ids=path_id)
def test_only_the_users_formation_is_described(path):
    chosen = next(f for f in FORMATION_TEXTS if path.answered(f))
    assert shown(path, FORMATION_TEXTS[chosen][0])  # its contacts
    for other, other_texts in FORMATION_TEXTS.items():
        if other != chosen:
            assert not any(shown(path, t) for t in other_texts), other


@pytest.mark.parametrize("path", PATHS, ids=path_id)
def test_only_the_users_date_is_described(path):
    chosen = next(d for d in DATE_TEXTS if path.answered(d))
    other = next(d for d in DATE_TEXTS if d != chosen)
    assert sum(shown(path, t) for t in DATE_TEXTS[chosen]) == 1
    assert not any(shown(path, t) for t in DATE_TEXTS[other])


@pytest.mark.parametrize("path", PATHS, ids=path_id)
def test_first_step_matches_the_erdr_answer(path):
    known = path.answered(szch.ERDR_KNOWN)
    assert shown(path, texts.SZCH_ERDR_KNOWN_INFO) == known
    assert shown(path, texts.SZCH_ERDR_UNKNOWN_INFO) != known


@pytest.mark.parametrize("path", FIRST, ids=path_id)
def test_commander_consent_only_for_a_unit_found_yourself(path):
    assert shown(path, texts.SZCH_COMMANDER_CONSENT_INFO) == path.answered(szch.YES)


@pytest.mark.parametrize("path", NOT_FIRST, ids=path_id)
def test_repeated_szch_gets_the_lawyer_steps(path):
    for part in texts.SZCH_NOT_FIRST_TIME_RESULT:
        assert shown(path, part)
    assert not shown(path, texts.SZCH_COMMANDER_CONSENT_INFO)
