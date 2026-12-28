"""ВЛК search and data, against the real military_medicine.db."""

import pytest

from militarylaw_bot.bot.utils import get_db_path
from militarylaw_bot.domain.suitability import (
    SuitabilityDB,
    normalize_text,
    query_terms,
    word_matches_query,
)

CONCLUSION_STARTS = ("Придатні", "Непридатні", "Тимчасово", "Потребують")


@pytest.fixture(scope="module")
def db() -> SuitabilityDB:
    return SuitabilityDB(get_db_path())


def numbers(db: SuitabilityDB, query: str) -> list[str]:
    return [a.number for a in db.search_by_keyword(query)]


# --- Search ---


@pytest.mark.parametrize("query", ["хорея", "сірінгомієлія"])
def test_finds_diseases_named_only_in_the_explanations(db, query):
    # These names are in Додаток 2, not in the article titles
    assert "21" in numbers(db, query)


@pytest.mark.parametrize("query", ["Астма", "АСТМА", "астми", "бронхіальна астма"])
def test_search_ignores_case_and_word_endings(db, query):
    assert numbers(db, query) == numbers(db, "астма")


def test_search_understands_severity_and_opens_the_matching_point(db):
    assert numbers(db, "астма середньої тяжкості") == ["47"]
    assert db.best_points("астма середньої тяжкості", "47") == ["б"]


def test_search_understands_stage_given_as_a_digit(db):
    found = numbers(db, "гіпертонія 2 стадії")
    assert found[0] == "39"
    assert "II" in db.found_synonyms("гіпертонія 2 стадії", found)


@pytest.mark.parametrize(
    ("query", "article", "synonym"),
    [
        ("рак", "8", "злоякісні"),
        ("щитовидка", "13", "щитоподібна"),
        ("лейкемія", "9", "лейкоз"),
        ("ЧМТ", "75", "черепно"),
        ("ВСД", "21", "вегетативна"),
    ],
)
def test_everyday_names_find_articles_through_synonyms(db, query, article, synonym):
    found = numbers(db, query)
    assert article in found
    assert synonym in db.found_synonyms(query, found)


def test_short_query_does_not_match_inside_another_word():
    assert not word_matches_query("характер", query_terms("рак"))
    assert word_matches_query("раку", query_terms("рак"))


def test_similar_disease_names_do_not_match_each_other(db):
    assert not word_matches_query("склеродермія", query_terms("склероз"))
    assert word_matches_query("склерозу", query_terms("склероз"))
    assert "58" not in numbers(db, "склероз")  # склеродермія


def test_unknown_query_finds_nothing(db):
    assert numbers(db, "xyzqwe") == []


def test_normalize_text_lowercases_and_unifies_apostrophes():
    assert normalize_text("Ім’я ХОРЕЯ") == "ім'я хорея"
    assert normalize_text(None) == ""


# --- Data ---


def test_every_article_is_in_exactly_one_group(db):
    in_groups = [a.number for g in db.get_groups() for a in db.get_articles_by_group(g.number)]
    assert len(in_groups) == len(set(in_groups))
    for number in in_groups:
        assert db.get_article(number) is not None


def test_every_group_has_articles(db):
    for group in db.get_groups():
        assert db.get_articles_by_group(group.number), group.roman_numeral


def test_articles_are_sorted_by_number_not_as_text(db):
    for group in db.get_groups():
        found = [a.number for a in db.get_articles_by_group(group.number)]
        assert found == sorted(found, key=lambda n: (int(n.split("-")[0]), n))


def test_every_article_has_points_with_a_conclusion(db):
    for group in db.get_groups():
        for article in db.get_articles_by_group(group.number):
            points = db.get_article_points(article.number)
            assert points, article.number
            for point in points:
                assert point.conclusion.startswith(CONCLUSION_STARTS), (
                    article.number, point.point_letter, point.conclusion[:40]
                )


def test_unknown_article_is_none(db):
    assert db.get_article("999") is None
