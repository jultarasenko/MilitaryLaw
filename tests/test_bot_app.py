"""The whole bot (build_application) run offline: updates in, recorded Telegram requests out.

Covers what the per-topic tests can't: the conversation tree, navigation between topics,
commands, edited messages, old inline buttons, restarts, statistics failures and the
migration of the previous version's users.
"""

from __future__ import annotations

import asyncio
import itertools
import json
import pickle
import sqlite3
import sys
import time
import types
from collections import defaultdict
from pathlib import Path

import pytest
from telegram import InlineKeyboardMarkup, ReplyKeyboardMarkup, Update
from telegram.error import BadRequest
from telegram.ext import ExtBot

from militarylaw_bot.bot import global_session, handlers, texts
from militarylaw_bot.bot.app import build_application
from militarylaw_bot.bot.command_prydatnist import KEYWORD_BUTTON
from militarylaw_bot.bot.global_session import bind_chat_data
from militarylaw_bot.bot.unified_keyboards import RESULT_READY_NOTE, VIDSTROCHKA_BUTTON
from militarylaw_bot.config import Settings
from militarylaw_bot.db.migrate_users_json import MARKER_NAME, MigrationError

ROOT = Path(__file__).parent.parent
CHAT_ID = 4242

# Answers that lead to the number questions: contract after 2022 for a fixed term,
# not extended, КМУ №768 for 6 months, then the number of combat periods
TO_COMBAT_PERIODS = [
    VIDSTROCHKA_BUTTON,
    "Ні, після 24.02.2022 р.",
    "Так, на певний строк",
    "Ні, не було",
    "Згідно Постанови КМУ №768 від 12.06.2026 р. (мотиваційний)",
    "Від 6 міс.",
]


class FakeBot(ExtBot):
    """Answers every Bot API request locally and records it."""

    def __init__(self) -> None:
        super().__init__(token="123456:TEST")
        self._requests: list[tuple[str, dict]] = []
        self._message_ids = itertools.count(1)

    @property
    def requests(self) -> list[tuple[str, dict]]:
        return self._requests

    async def _do_post(self, endpoint, data, **kwargs):
        self._requests.append((endpoint, data))
        if endpoint == "getMe":
            return {"id": 1, "is_bot": True, "first_name": "Bot", "username": "VijskovePravoBot"}
        if endpoint == "sendMessage":
            return {
                "message_id": next(self._message_ids),
                "date": int(time.time()),
                "chat": {"id": data["chat_id"], "type": "private"},
                "text": data["text"],
            }
        return True


class Chat:
    """One user talking to a running bot."""

    def __init__(self, app, bot: FakeBot) -> None:
        self.app, self.bot = app, bot
        self._ids = itertools.count(1)

    def _message(self, text: str) -> dict:
        message = {
            "message_id": next(self._ids),
            "date": int(time.time()),
            "chat": {"id": CHAT_ID, "type": "private"},
            "from": {"id": CHAT_ID, "is_bot": False, "first_name": "Test"},
            "text": text,
        }
        if text.startswith("/"):
            message["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text)}]
        return message

    async def _process(self, update: dict) -> list[str]:
        before = len(self.bot.requests)
        update = Update.de_json({"update_id": next(self._ids), **update}, self.bot)
        await self.app.process_update(update)
        new = self.bot.requests[before:]
        replies = [data["text"] for endpoint, data in new if endpoint == "sendMessage"]
        assert texts.SOMETHING_WENT_WRONG not in replies, "the bot hit an error"
        return replies

    async def send(self, *answers: str) -> list[str]:
        """Send messages one after another; return the texts of the bot's replies to the last."""
        replies: list[str] = []
        for answer in answers:
            replies = await self._process({"message": self._message(answer)})
        return replies

    async def edit(self, text: str) -> list[str]:
        message = {**self._message(text), "edit_date": int(time.time())}
        return await self._process({"edited_message": message})

    async def tap_inline(self, data: str) -> list[tuple[str, dict]]:
        before = len(self.bot.requests)
        bot_user = {"id": 1, "is_bot": True, "first_name": "Bot"}
        message = {**self._message("old message"), "from": bot_user}
        await self._process({
            "callback_query": {
                "id": "77",
                "from": {"id": CHAT_ID, "is_bot": False, "first_name": "Test"},
                "chat_instance": "x",
                "data": data,
                "message": message,
            }
        })
        return self.bot.requests[before:]


@pytest.fixture
def folder(tmp_path):
    """Data folder of one bot installation; the old volume is a subfolder."""
    (tmp_path / "legacy").mkdir()
    yield tmp_path
    # Don't leave the other tests writing into this folder
    handlers.set_stats_tracker(None)
    bind_chat_data(defaultdict(dict))


def settings_for(folder: Path) -> Settings:
    return Settings(
        bot_token="123456:TEST",
        persistence_path=str(folder / "bot_state.pickle"),
        webhook_url=None,
        webhook_port=8443,
        webhook_path="/militarylaw/webhook",
        webhook_secret=None,
        admin_chat_ids=[1],
        stats_secret_key="test-key",
    )


def build(folder: Path):
    bot = FakeBot()
    app = build_application(
        settings_for(folder),
        stats_db_path=folder / "statistics.db",
        legacy_data_dir=folder / "legacy",
        bot=bot,
    )
    return app, Chat(app, bot)


def talk(folder: Path, scenario) -> None:
    """Start the bot, run scenario(chat), stop the bot (which saves its state)."""
    async def go():
        app, chat = build(folder)
        async with app:
            await scenario(chat)

    asyncio.run(go())


# --- Navigation ---


def test_back_from_contract_choice_shows_the_result_again(folder):
    async def scenario(chat):
        assert await chat.send("/start", VIDSTROCHKA_BUTTON, "Тільки планую укласти контракт") == [
            texts.PLANNING_CONTRACT_DISCLAIMER
        ]
        assert await chat.send("📋 Обрати контракт") == [texts.ASK_CONTRACT_TYPE]
        assert await chat.send("← Назад") == [texts.PLANNING_CONTRACT_DISCLAIMER]
        assert await chat.send("← Назад") == [texts.ASK_GATE_2022]
        assert await chat.send("← Назад") == [texts.WELCOME]

    talk(folder, scenario)


def test_contract_choice_after_back_starts_over(folder):
    async def scenario(chat):
        await chat.send("/start", VIDSTROCHKA_BUTTON, "Так, до 24.02.2022 р.", "📋 Обрати контракт")
        assert await chat.send("← Назад") == [texts.NO_2022_CONTRACT]
        assert await chat.send("📋 Обрати контракт") == [texts.ASK_CONTRACT_TYPE]

    talk(folder, scenario)


def test_back_at_the_main_menu_shows_the_menu(folder):
    async def scenario(chat):
        await chat.send("/start")
        assert await chat.send("← Назад") == [texts.WELCOME]

    talk(folder, scenario)


def test_vidstrochka_command_starts_the_deferral_questions(folder):
    async def scenario(chat):
        assert await chat.send("/vidstrochka") == [texts.ASK_GATE_2022]

    talk(folder, scenario)


def test_vidstrochka_command_in_another_topic_leads_back_to_the_menu(folder):
    async def scenario(chat):
        await chat.send("/start", "СЗЧ")
        assert await chat.send("/vidstrochka") == [texts.ASK_GATE_2022]
        assert await chat.send("← Назад") == [texts.WELCOME]

    talk(folder, scenario)


def test_text_before_start_opens_the_menu(folder):
    async def scenario(chat):
        assert await chat.send(VIDSTROCHKA_BUTTON) == [texts.ASK_GATE_2022]

    talk(folder, scenario)


# --- Old inline buttons and edited messages ---


def _assert_menu_shown(requests) -> None:
    assert [endpoint for endpoint, _ in requests] == ["answerCallbackQuery", "sendMessage"]
    assert requests[0][1]["text"] == texts.OUTDATED_BUTTON
    message = requests[1][1]
    assert message["text"] == texts.WELCOME
    assert isinstance(message["reply_markup"], ReplyKeyboardMarkup)


@pytest.mark.parametrize("data", ["go_back", "gate_2022_before", "contract_768", "pryd_article_5"])
def test_old_inline_buttons_show_the_menu(folder, data):
    async def scenario(chat):
        _assert_menu_shown(await chat.tap_inline(data))
        assert await chat.send(VIDSTROCHKA_BUTTON) == [texts.ASK_GATE_2022]

    talk(folder, scenario)


def test_old_inline_button_in_the_middle_of_a_topic_leads_to_the_menu(folder):
    async def scenario(chat):
        await chat.send("/start", *TO_COMBAT_PERIODS)
        _assert_menu_shown(await chat.tap_inline("go_back"))
        # The menu is what the bot listens to now, not the number question
        assert await chat.send(VIDSTROCHKA_BUTTON) == [texts.ASK_GATE_2022]
        assert await chat.send("← Назад") == [texts.WELCOME]

    talk(folder, scenario)


def test_menu_is_shown_when_the_tap_is_too_old_to_answer(folder, monkeypatch):
    async def too_old(*args, **kwargs):
        raise BadRequest("Query is too old and response timeout expired or query id is invalid")

    monkeypatch.setattr(FakeBot, "answer_callback_query", too_old)

    async def scenario(chat):
        requests = await chat.tap_inline("go_back")
        assert [data["text"] for _, data in requests] == [texts.WELCOME]

    talk(folder, scenario)


def test_outdated_button_text_fits_a_telegram_pop_up():
    assert len(texts.OUTDATED_BUTTON) <= 200


def test_edited_message_is_ignored(folder):
    async def scenario(chat):
        await chat.send("/start", *TO_COMBAT_PERIODS)
        assert await chat.edit("5") == []
        replies = await chat.send("3")
        assert replies[-1] == texts.REGISTRATION_QUESTION

    talk(folder, scenario)


def test_edited_command_is_ignored(folder):
    async def scenario(chat):
        await chat.send("/start", VIDSTROCHKA_BUTTON)
        assert await chat.edit("/start") == []
        # Still on the first deferral question
        assert await chat.send("Ні, після 24.02.2022 р.") == [texts.ASK_CONTRACT_STATUS]

    talk(folder, scenario)


# --- Numbers ---


@pytest.mark.parametrize("typed", ["²", "три", "-1", "2.5", "1 2", ""])
def test_input_that_is_not_a_number_asks_for_digits(folder, typed):
    async def scenario(chat):
        await chat.send("/start", *TO_COMBAT_PERIODS)
        assert await chat.send(typed or " ") == [texts.INVALID_NUMBER]

    talk(folder, scenario)


def test_too_big_number_is_refused(folder):
    async def scenario(chat):
        await chat.send("/start", *TO_COMBAT_PERIODS)
        [reply] = await chat.send("999999")
        assert "Максимум 100" in reply
        assert reply.endswith(texts.TYPE_NUMBER)
        # The question stays open: a usable number gives the result
        replies = await chat.send("100")
        assert replies[-1] == texts.REGISTRATION_QUESTION

    talk(folder, scenario)


def test_number_gives_the_deferral(folder):
    async def scenario(chat):
        await chat.send("/start", *TO_COMBAT_PERIODS)
        replies = await chat.send("3")
        # 6 months fixed + 3 months for each of 3 combat periods
        assert "15" in "".join(replies)
        assert replies[-1] == texts.REGISTRATION_QUESTION

    talk(folder, scenario)


# --- Final message ---


def test_result_is_preceded_by_a_note_with_the_navigation_buttons(folder):
    """One message can't have both a reply keyboard and an inline button.

    So a short note brings the navigation buttons, and the result itself, which goes last
    and is the one the user sees, carries the consultation button.
    """
    async def scenario(chat):
        await chat.send(
            "/start",
            VIDSTROCHKA_BUTTON,
            "Ні, після 24.02.2022 р.",
            "Так, на певний строк",
            "Ні, не було",
            "Згідно Постанови КМУ №153 від 11.02.2025 р. (18-24)",
            "Більше 1 року",
        )
        before = len(chat.bot.requests)
        await chat.send("Так, до 16.06.2026 р.")
        sent = [data for endpoint, data in chat.bot.requests[before:] if endpoint == "sendMessage"]
        assert [m["text"] for m in sent] == [
            RESULT_READY_NOTE,
            texts.with_closing_note(texts.NO_DEFERRAL),
        ]
        assert isinstance(sent[0]["reply_markup"], ReplyKeyboardMarkup)
        assert isinstance(sent[1]["reply_markup"], InlineKeyboardMarkup)

    talk(folder, scenario)


# --- Restarts ---


def test_conversation_continues_after_a_restart(folder):
    async def before_restart(chat):
        await chat.send("/start", VIDSTROCHKA_BUTTON, "Ні, після 24.02.2022 р.")

    async def after_restart(chat):
        assert await chat.send("Так, на певний строк") == [texts.ASK_CONTRACT_EXTENSION]
        assert await chat.send("← Назад") == [texts.ASK_CONTRACT_STATUS]
        assert await chat.send("← Назад") == [texts.ASK_GATE_2022]

    talk(folder, before_restart)
    talk(folder, after_restart)


# --- Inactive users ---


@pytest.fixture
def clock(monkeypatch):
    """Lets a test move time forward: clock["hours"] += 25."""
    offset = {"hours": 0}
    monkeypatch.setattr(global_session, "_now", lambda: time.time() + offset["hours"] * 3600)
    return offset


@pytest.mark.parametrize("answer", ["Так, на певний строк", "← Назад", "щось"])
def test_user_is_told_to_start_over_after_a_day_away(folder, clock, answer):
    async def scenario(chat):
        await chat.send("/start", VIDSTROCHKA_BUTTON, "Ні, після 24.02.2022 р.")
        clock["hours"] += 25
        assert await chat.send(answer) == [texts.SESSION_EXPIRED]
        # Told once, and the menu works
        assert await chat.send(VIDSTROCHKA_BUTTON) == [texts.ASK_GATE_2022]

    talk(folder, scenario)


def test_day_is_counted_from_the_last_answer(folder, clock):
    async def scenario(chat):
        await chat.send("/start", VIDSTROCHKA_BUTTON)
        clock["hours"] += 20
        assert await chat.send("Ні, після 24.02.2022 р.") == [texts.ASK_CONTRACT_STATUS]
        clock["hours"] += 20
        assert await chat.send("Так, на певний строк") == [texts.ASK_CONTRACT_EXTENSION]

    talk(folder, scenario)


def test_no_notice_without_unfinished_answers_or_for_commands(folder, clock):
    async def scenario(chat):
        await chat.send("/start")
        clock["hours"] += 25
        assert await chat.send(VIDSTROCHKA_BUTTON) == [texts.ASK_GATE_2022]
        clock["hours"] += 25
        assert await chat.send("/start") == [texts.WELCOME]
        assert await chat.send(VIDSTROCHKA_BUTTON) == [texts.ASK_GATE_2022]
        clock["hours"] += 25
        _assert_menu_shown(await chat.tap_inline("go_back"))

    talk(folder, scenario)


def test_inactive_answers_are_deleted_from_the_state_file(folder, clock):
    state = folder / "bot_state.pickle"
    query = "астма".encode()

    async def ask(chat):
        await chat.send("/prydatnist", KEYWORD_BUTTON, "астма")

    async def clean_up(chat):
        await chat.app.post_init(chat.app)
        await asyncio.sleep(0)
        await chat.app.post_stop(chat.app)

    async def come_back(chat):
        assert await chat.send("← Назад") == [texts.SESSION_EXPIRED]

    talk(folder, ask)
    assert query in state.read_bytes()
    clock["hours"] += 23
    talk(folder, clean_up)
    assert query in state.read_bytes()
    clock["hours"] += 2
    talk(folder, clean_up)
    saved = state.read_bytes()
    assert query not in saved
    assert b"prydatnist" not in saved
    # The notice still comes, also after another restart
    talk(folder, come_back)


def test_only_the_owner_can_read_the_state_file(folder):
    state = folder / "bot_state.pickle"

    async def scenario(chat):
        await chat.send("/start")

    talk(folder, scenario)
    assert state.stat().st_mode & 0o777 == 0o600
    state.chmod(0o644)
    talk(folder, scenario)
    assert state.stat().st_mode & 0o777 == 0o600


class _OldSession:
    """Stands in for militarylaw_bot.bot.session.Session of the previous version."""


def _write_state_of_the_previous_version(path: Path) -> None:
    module = types.ModuleType("militarylaw_bot.bot.session")
    module.Session = _OldSession
    _OldSession.__module__ = module.__name__
    _OldSession.__qualname__ = "Session"
    sys.modules[module.__name__] = module
    try:
        data = {
            "user_data": {CHAT_ID: {"session": _OldSession()}},
            "chat_data": {},
            "bot_data": {},
            "callback_data": None,
            "conversations": {},
        }
        path.write_bytes(pickle.dumps(data))
    finally:
        del sys.modules[module.__name__]


@pytest.mark.parametrize("old_state", ["previous version", "not a pickle"])
def test_unreadable_state_file_is_set_aside(folder, old_state):
    state = folder / "bot_state.pickle"
    if old_state == "previous version":
        _write_state_of_the_previous_version(state)
    else:
        state.write_bytes(b"not a pickle")

    async def scenario(chat):
        assert await chat.send("/start") == [texts.WELCOME]

    talk(folder, scenario)
    assert len(list(folder.glob("bot_state.pickle.unreadable-*"))) == 1
    # The new state file is readable on the next start
    talk(folder, scenario)
    assert len(list(folder.glob("bot_state.pickle.unreadable-*"))) == 1


# --- Statistics ---


def test_failed_statistics_write_does_not_reach_the_user(folder):
    def locked(*args, **kwargs):
        raise sqlite3.OperationalError("database is locked")

    async def scenario(chat):
        tracker = handlers._stats_tracker
        tracker.track_user = locked
        tracker.track_action = locked
        assert await chat.send("/start") == [texts.WELCOME]
        assert await chat.send(VIDSTROCHKA_BUTTON) == [texts.ASK_GATE_2022]
        assert (await chat.send("СЗЧ", "← Назад", "← Назад")) == [texts.WELCOME]

    talk(folder, scenario)


# --- Users of the previous version ---


def _users_json(folder: Path, user_ids: list[int]) -> Path:
    path = folder / "users.json"
    path.write_text(json.dumps({"user_ids": user_ids}))
    return path


def _start(folder: Path):
    async def scenario(chat):
        await chat.send("/start")

    talk(folder, scenario)
    return handlers._stats_tracker


def test_users_from_the_old_volume_are_imported_once(folder):
    old = _users_json(folder / "legacy", [11, 12, 13])
    tracker = _start(folder)
    assert all(tracker.has_user(uid) for uid in (11, 12, 13))
    assert (folder / MARKER_NAME).exists()
    # The old volume is mounted read-only: its file stays
    assert old.exists()

    # A later start doesn't import again, even if the file changed
    _users_json(folder / "legacy", [14])
    tracker = _start(folder)
    assert not tracker.has_user(14)


def test_users_json_in_the_data_folder_is_imported_and_deleted(folder):
    path = _users_json(folder, [21, 22])
    tracker = _start(folder)
    assert tracker.has_user(21) and tracker.has_user(22)
    assert not path.exists()
    assert (folder / MARKER_NAME).exists()


def test_no_users_json_leaves_nothing_marked(folder):
    _start(folder)
    assert not (folder / MARKER_NAME).exists()


def test_failed_import_keeps_the_file_and_the_bot_still_starts(folder, monkeypatch):
    path = _users_json(folder, [31])
    monkeypatch.setattr(
        "militarylaw_bot.db.statistics.StatisticsTracker.has_user", lambda *args: False
    )
    _start(folder)
    assert path.exists()
    assert not (folder / MARKER_NAME).exists()


def test_failed_import_raises(folder, monkeypatch):
    from militarylaw_bot.db.migrate_users_json import migrate_users_json
    from militarylaw_bot.db.statistics import StatisticsTracker

    _users_json(folder, [41])
    tracker = StatisticsTracker(folder / "statistics.db", "test-key")
    monkeypatch.setattr(tracker, "has_user", lambda uid: False)
    with pytest.raises(MigrationError):
        migrate_users_json(tracker, folder, folder / "legacy")


# --- Deploy files ---


def test_compose_mounts_the_old_volume_where_the_bot_looks():
    from militarylaw_bot.db.migrate_users_json import LEGACY_DATA_DIR

    compose = (ROOT / "docker-compose.yml").read_text()
    assert f"- bot-data:{LEGACY_DATA_DIR}:ro" in compose
    assert "- ./data:/app/data" in compose


def test_rebuild_script_leaves_other_docker_projects_alone():
    script = (ROOT / "rebuild.sh").read_text()
    assert "prune" not in script
    assert "down" not in script
