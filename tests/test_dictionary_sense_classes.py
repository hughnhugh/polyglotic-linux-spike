import hashlib
import json
import sqlite3
from dataclasses import replace
from pathlib import Path

import pytest
from tools.dictionaries.packs import Built, records_for
from tools.dictionaries.reviewed_classes import apply_reviews
from tools.dictionaries.sense_classes import jm, legacy_wikt

from polyglotic_desktop.adapters.sqlite_dictionary import (
    SqliteDictionary,
    write_dictionary,
)
from polyglotic_desktop.core.lexicon.chinese import entry_from_record
from polyglotic_desktop.ports.dictionary import EntryRecord
from polyglotic_desktop.ports.word_classes import WordClass

NOUN = WordClass.NOUN
VERB = WordClass.VERB
ADVERB = WordClass.ADVERB


def test_optional_sense_classes_follow_all_lookup_routes(tmp_path: Path) -> None:
    path = tmp_path / "test.sqlite"
    entry = EntryRecord(
        "dict:1",
        "guarantee",
        "",
        "",
        ("(verb) to promise", "(law) an assurance", "other", "pending"),
        sense_classes=((VERB,), (NOUN, VERB), (), None),
        sense_prefixes=(7, 0, 0, 0),
    )
    other = EntryRecord("dict:2", "guarantee", "", "", ("a promise",))
    write_dictionary(
        path,
        {},
        [entry, other],
        {"guarantee": [other.entry_id, entry.entry_id]},
        {"promise": [entry.entry_id]},
        merged={"dict:old": entry.entry_id},
    )
    file = SqliteDictionary(path)
    assert file.records("guarantee") == [other, entry]
    assert file.records_by_meaning("promise", 1) == [entry]
    assert file.record("dict:old") == entry
    assert [
        (sense.gloss, sense.classes) for sense in entry_from_record(entry).senses
    ] == [
        ("to promise", (VERB,)),
        ("(law) an assurance", (NOUN, VERB)),
        ("other", ()),
        ("pending", None),
    ]
    file.close()

    for extension in (None, "2", "1"):
        with sqlite3.connect(path) as db:
            db.execute("DELETE FROM info WHERE key = 'sense_classes_version'")
            if extension is not None:
                db.execute(
                    "INSERT INTO info VALUES ('sense_classes_version', ?)", (extension,)
                )
            if extension == "1":
                db.execute("DROP TABLE sense_classes")
        file = SqliteDictionary(path)
        assert file.records("guarantee") == [
            other,
            replace(entry, sense_classes=(), sense_prefixes=()),
        ]
        file.close()


def test_the_schema_refuses_classes_for_nonexistent_glosses(tmp_path: Path) -> None:
    entry = EntryRecord(
        "dict:1", "test", "", "", ("to test",), sense_classes=((VERB,), (NOUN,))
    )
    with pytest.raises(ValueError, match="classes must follow"):
        write_dictionary(tmp_path / "bad.sqlite", {}, [entry], {})


def test_native_variant_owns_its_class_order_and_fallback_keeps_its_source() -> None:
    entry = EntryRecord(
        "dict:1",
        "garantía",
        "",
        "",
        ("an assurance", "to promise"),
        sense_classes=((NOUN,), (VERB,)),
    )
    built = Built(
        [entry],
        {},
        {},
        {entry.entry_id: ("保证", "担保")},
        {},
        {},
        {entry.entry_id: ((VERB,), (NOUN,))},
    )
    assert records_for(built, "en") == [entry]
    assert records_for(built, "zh") == [
        replace(entry, meanings=("保证", "担保"), sense_classes=((VERB,), (NOUN,)))
    ]
    assert records_for(replace(built, zh={}), "zh") == [entry]
    assert records_for(replace(built, zh_classes={}), "zh")[0].sense_classes == ()
    assert legacy_wikt(("(noun) (law) an assurance", "(law) protection"), "noun") == (
        ((NOUN,), None),
        (7, 0),
    )
    assert jm(("vs", "n-adv")) == (NOUN, ADVERB)
    assert jm(("v5r", "vt")) == (VERB,)
    assert jm(("n", "exp")) is None


def test_a_pending_draft_needs_review_and_the_exact_frozen_sense(
    tmp_path: Path,
) -> None:
    path = tmp_path / "cedict.sqlite"
    entry = EntryRecord(
        "cedict:1", "保证", "保證", "bao3 zheng4", ("to promise", "an assurance")
    )
    write_dictionary(path, {"language": "zh", "meanings_language": "en"}, [entry], {})
    review = {
        "language": "zh",
        "gloss_language": "en",
        "entry_id": entry.entry_id,
        "headword": entry.headword,
        "reading": entry.reading,
        "ordinal": 0,
        "gloss": entry.meanings[0],
        "source_ref": "CC-CEDICT",
        "pack_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "gloss_sha256": hashlib.sha256(entry.meanings[0].encode()).hexdigest(),
        "classes": ["verb"],
        "human_reviewed": False,
    }
    draft = path.with_suffix(".json")
    moved = replace(entry, meanings=("an assurance", "to promise"))
    draft.write_text(json.dumps([review]), encoding="utf-8")
    assert apply_reviews([moved], tmp_path, "cedict", "zh", "en") == ([moved], {}, 0)

    review.update(human_reviewed=True, reviewer="Lexical reviewer")
    draft.write_text(json.dumps([review]), encoding="utf-8")
    records, provenance, count = apply_reviews([moved], tmp_path, "cedict", "zh", "en")
    assert records[0].sense_classes == (None, (VERB,))
    assert "sense_classes_review" in provenance and count == 1

    ambiguous = replace(moved, meanings=("to promise", "to promise"))
    records, _, count = apply_reviews([ambiguous], tmp_path, "cedict", "zh", "en")
    assert records == [ambiguous] and count == 0


def test_optional_sense_dialects_round_trip_and_stay_optional(tmp_path: Path) -> None:
    path = tmp_path / "dialects.sqlite"
    msa = EntryRecord(
        "wiktar:1",
        "مش",
        "",
        "mašš",
        ("(verb) to suck marrow",),
        sense_classes=((VERB,),),
        sense_prefixes=(7,),
    )
    egy = EntryRecord(
        "wiktar:2",
        "مش",
        "",
        "miš",
        ("(particle) not",),
        sense_classes=((WordClass.PARTICLE,),),
        sense_prefixes=(11,),
        sense_dialects=("arz",),
    )
    write_dictionary(path, {}, [msa, egy], {"مش": [msa.entry_id, egy.entry_id]})
    file = SqliteDictionary(path)
    try:
        records = file.records("مش")
        assert [r.sense_dialects for r in records] == [(), ("arz",)]
        senses = [s for r in records for s in entry_from_record(r).senses]
        assert [(s.gloss, s.dialect) for s in senses] == [
            ("to suck marrow", ""),
            ("not", "arz"),
        ]
    finally:
        file.close()

    with sqlite3.connect(path) as db:
        db.execute("DROP TABLE sense_dialects")
    file = SqliteDictionary(path)
    try:
        assert [r.sense_dialects for r in file.records("مش")] == [(), ()]
    finally:
        file.close()

    bad = replace(egy, sense_dialects=("arz", "ajp"))
    with pytest.raises(ValueError, match="dialects must follow"):
        write_dictionary(tmp_path / "bad_dialects.sqlite", {}, [bad], {})


def _capture_lookup_queries(file: SqliteDictionary, action: object) -> list[str]:
    """SQL statements executed on `file`'s connection while running `action`."""
    executed: list[str] = []
    assert callable(action)
    with file._connections.reading() as db:
        db.set_trace_callback(executed.append)
        try:
            action()
        finally:
            db.set_trace_callback(None)
    return executed


def test_lookup_queries_use_indexes_and_avoid_extra_round_trips(
    tmp_path: Path,
) -> None:
    """Each lookup route fetches entry + word classes + prefixes + dialects +
    traditional glosses in a single indexed query (never scanning entries or
    word-class tables), and empty lemmas/form_readings tables execute no SQL."""
    path = tmp_path / "indexed.sqlite"
    first = EntryRecord(
        "dict:1",
        "guarantee",
        "",
        "gærənˈtiː",
        ("(verb) to promise", "(law) an assurance", "other", "pending"),
        frequency_rank=120,
        levels=(("cefr", 2),),
        sense_classes=((VERB,), (NOUN, VERB), (), None),
        sense_prefixes=(7, 0, 0, 0),
        sense_dialects=("", "arz", "", ""),
    )
    second = EntryRecord(
        "dict:2",
        "guarantee",
        "",
        "",
        ("(noun) a pledge",),
        frequency_rank=450,
        sense_classes=((NOUN,),),
        sense_prefixes=(7,),
    )
    write_dictionary(
        path,
        {"dictionary": "test"},
        [first, second],
        {"guarantee": [second.entry_id, first.entry_id]},
        meaning_words={"promise": [first.entry_id, second.entry_id]},
        lemmas={"guaranteed": "guarantee"},
        merged={"dict:old": first.entry_id},
        form_readings={"guaranteed": "gærənˈtiːd"},
        traditional_glosses={
            first.entry_id: (
                "(verb) to promise",
                "(law) an assurance",
                "other",
                "pending",
            )
        },
    )
    file = SqliteDictionary(path, traditional_glosses=True)
    try:
        # 1. Single-query structure per lookup route (fails on pre-fix multi-query code)
        by_form = _capture_lookup_queries(file, lambda: file.records("guarantee"))
        by_id = _capture_lookup_queries(file, lambda: file.record("dict:1"))
        by_merged = _capture_lookup_queries(file, lambda: file.record("dict:old"))
        by_meaning = _capture_lookup_queries(
            file, lambda: file.records_by_meaning("promise", 5)
        )
        by_lemma = _capture_lookup_queries(file, lambda: file.lemma("guaranteed"))
        by_reading = _capture_lookup_queries(
            file, lambda: file.form_reading("guaranteed")
        )
        assert len(by_form) == 1, by_form
        assert len(by_id) == 1, by_id
        assert len(by_merged) == 3, by_merged  # miss + merged + follow
        assert len(by_meaning) == 2, by_meaning  # meaning_words + entries batch
        assert len(by_lemma) == 1, by_lemma
        assert len(by_reading) == 1, by_reading

        # 2. Every executed lookup query uses index/PK searches, never a table scan
        all_queries = by_form + by_id + by_merged + by_meaning + by_lemma + by_reading
        with file._connections.reading() as db:
            for sql in all_queries:
                plan = [
                    detail
                    for _, _, _, detail in db.execute(f"EXPLAIN QUERY PLAN {sql}")
                ]
                assert plan, sql
                assert not any("SCAN" in step for step in plan), (sql, plan)
                assert any("SEARCH" in step for step in plan), (sql, plan)

        # 3. Exact result parity across all lookup routes (entries, order, classes)
        assert file.records("guarantee") == [second, first]
        assert file.record("dict:1") == first
        assert file.record("dict:old") == first
        assert file.records_by_meaning("promise", 5) == [first, second]
        assert file.lemma("guaranteed") == "guarantee"
        assert file.form_reading("guaranteed") == "gærənˈtiːd"
    finally:
        file.close()

    # Empty lemmas/form_readings tables skip SQLite altogether while open,
    # and still raise ProgrammingError once closed.
    no_lemmas_path = tmp_path / "no_lemmas.sqlite"
    write_dictionary(
        no_lemmas_path,
        {"dictionary": "test"},
        [first],
        {"guarantee": [first.entry_id]},
    )
    plain = SqliteDictionary(no_lemmas_path)
    try:
        assert _capture_lookup_queries(plain, lambda: plain.lemma("guarantee")) == []
        assert (
            _capture_lookup_queries(plain, lambda: plain.form_reading("guarantee"))
            == []
        )
    finally:
        plain.close()
    with pytest.raises(sqlite3.ProgrammingError):
        plain.lemma("guarantee")
    with pytest.raises(sqlite3.ProgrammingError):
        plain.form_reading("guarantee")
