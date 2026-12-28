"""Every ВЛК screen must be accepted by Telegram, split into messages the way the bot sends it."""

import pytest
from tg_html import html_errors

from militarylaw_bot.bot import command_prydatnist as pryd
from militarylaw_bot.bot.utils import get_db_path
from militarylaw_bot.domain.suitability import SuitabilityDB

DB = SuitabilityDB(get_db_path())
ARTICLES = [a.number for g in DB.get_groups() for a in DB.get_articles_by_group(g.number)]
QUERIES = ["астма середньої тяжкості", "гіпертонія 2 стадії", "рак", "ЧМТ", "хорея", "щитовидка"]


def assert_sendable(text: str, where: str) -> None:
    """The screen, split like the bot does, gives only valid Telegram messages."""
    chunks = pryd._split_message(text)
    assert chunks, where
    for i, chunk in enumerate(chunks):
        assert html_errors(chunk) == [], f"{where}, message {i + 1}"


def letters(number: str) -> list[str | None]:
    return [p.point_letter for p in DB.get_article_points(number)]


def test_menu_screens():
    assert_sendable(pryd._screen_search_method({})[0], "search method")
    assert_sendable(pryd._screen_keyword_input({})[0], "keyword input")
    assert_sendable(pryd._screen_groups({})[0], "groups")


@pytest.mark.parametrize("group", [g.number for g in DB.get_groups()])
def test_group_screen(group):
    assert_sendable(pryd._screen_articles({"group_number": group})[0], f"group {group}")


@pytest.mark.parametrize("number", ARTICLES)
def test_article_point_and_result_screens(number):
    assert_sendable(
        pryd._screen_article({"article_number": number, "point_letter": None})[0],
        f"article {number}",
    )
    for letter in letters(number):
        answers = {"article_number": number, "point_letter": letter}
        if letter is not None:
            assert_sendable(pryd._screen_point(answers)[0], f"article {number}{letter}")
        assert_sendable(pryd._screen_result(answers)[0], f"result {number}{letter or ''}")


@pytest.mark.parametrize("query", QUERIES)
def test_screens_opened_from_a_search(query):
    """Screens with the matched words underlined and the "why this point" hints."""
    found = [a.number for a in DB.search_by_keyword(query)]
    search = {"search_keyword": query, "search_articles": found}
    assert_sendable(pryd._screen_search_results(search)[0], f"results for {query!r}")
    for number in found:
        answers = {**search, "article_number": number, "point_letter": None}
        assert_sendable(pryd._screen_article(answers)[0], f"{query!r}: article {number}")
        for letter in DB.best_points(query, number):
            hit = {**answers, "point_letter": letter, "search_hit": letter}
            assert_sendable(pryd._screen_point(hit)[0], f"{query!r}: {number}{letter}")


def test_result_shows_the_conclusion_disclaimer_and_source():
    text, _ = pryd._screen_result({"article_number": "47", "point_letter": "б"})
    conclusion = DB.get_article_points("47")[1].conclusion
    assert conclusion.split("\n")[0] in text
    assert "zakon.rada.gov.ua" in text


def test_article_without_points_shows_its_description():
    number = next(n for n in ARTICLES if letters(n) == [None])
    description = DB.get_article_points(number)[0].description
    text, _ = pryd._screen_article({"article_number": number, "point_letter": None})
    assert description.split("\n")[0][:40] in text


# --- Splitting long screens ---


def test_long_text_is_split_between_paragraphs():
    text = "\n\n".join(f"Абзац {i} " + "слово " * 200 for i in range(10))
    chunks = pryd._split_message(text)
    assert len(chunks) > 1
    assert "\n\n".join(chunks) == text
    for chunk in chunks:
        assert len(chunk) <= pryd._MAX_MESSAGE_LENGTH


def test_tag_open_across_a_split_is_closed_and_reopened():
    text = "<i>" + "\n\n".join("слово " * 300 for _ in range(5)) + "</i>"
    chunks = pryd._split_message(text)
    assert len(chunks) > 1
    for chunk in chunks:
        assert html_errors(chunk) == []
        assert chunk.startswith("<i>") and chunk.endswith("</i>")


def test_one_overlong_line_is_cut_hard():
    chunks = pryd._split_message("а" * 9000)
    assert [len(c) for c in chunks] == [4000, 4000, 1000]
