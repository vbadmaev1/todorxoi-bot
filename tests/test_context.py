import sqlite3
import unittest
from contextlib import closing
from unittest.mock import patch

from bot.context import answer, response
from core.context_search import Example, Meaning, Page, _examples, search, search_page, words
from tools.build_context import SCHEMA


class ContextSearch(unittest.TestCase):
    def test_phrase_or_components(self):
        translations, _ = search("Улан һол")
        self.assertEqual(len(translations), 1)
        self.assertIn("Тодаева", translations[0].source)
        translations, examples = search("«СӘН  КҮН»")
        self.assertEqual([x.word for x in translations], ["сән", "күн"])
        self.assertTrue(examples)
        self.assertFalse(examples[0].variant)
        for example in examples:
            if not example.variant:
                self.assertEqual(words(example.text[example.start:example.end]), ["сән", "күн"])
            self.assertTrue(example.source)

    def test_corpus_and_dictionary(self):
        self.assertIn("волк", answer("чон"))
        self.assertIn("возможная основа", answer("цагт"))
        self.assertIn("время", answer("цагт"))
        self.assertIn("нет примеров", answer("җҗҗҗҗ"))
        self.assertNotIn("→ би ", answer("би"))

    def test_translation_without_source_labels(self):
        for query in ("чон", "сән күн", "цагт", "улан һол"):
            translation, examples = answer(query).split("<b>В текстах</b>")
            for meaning in search(query)[0]:
                self.assertNotIn(meaning.source, translation)
            self.assertIn("<i>— ", examples)

    def test_automatic_letters(self):
        for typed, expected in (("кюн", "күн"), ("Сян кюн", "Сән күн"),
                                ("сән кюн", "сән күн"), ("Джангр", "Җаңһр"),
                                ("hазр", "һазр"), ("бяядл", "бәәдл")):
            with self.subTest(typed=typed):
                meanings, examples = search(typed)
                self.assertEqual([m.word for m in meanings], expected.lower().split())
                self.assertTrue(examples)
                self.assertEqual(answer(typed), answer(expected))

    def test_respect_automatic_detector(self):
        # /fix would force гар → һар here. The automatic detector leaves it alone.
        meanings, _ = search("сән гар")
        self.assertEqual(list(dict.fromkeys(m.word for m in meanings)), ["сән", "гар"])

    def test_missing_correction_dictionary(self):
        with patch("core.fix_letters.fix_text", side_effect=FileNotFoundError), \
                self.assertLogs("core.context_search", "ERROR"):
            self.assertIn("волк", answer("чон"))

    def test_invalid_queries(self):
        for text in ("", "???", "123", "test", "гер <b>", "а " * 7, "а" * 121):
            with self.subTest(text=text), self.assertRaises(ValueError):
                search(text)

    def test_source_rotation_and_press_last(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO forms VALUES ('герин','гер')")
            for word, title, press in (("гер", "газета", 1), ("герин", "В", 0),
                                       ("гер", "А", 0), ("гер", "А", 0),
                                       ("гер", "Б", 0), ("гергн", "Г", 0)):
                root = "гер" if word == "герин" else word
                db.execute("INSERT INTO quotes VALUES (?,?,?,?,?,?,?)",
                           (word, root, word, title, "", press, 0))
            rows = _examples(db, ["гер"], 10)
            self.assertEqual([x.source for x in rows], ["А", "Б", "А", "В", "газета"])
            self.assertTrue(rows[3].variant)
            self.assertFalse(rows[-1].variant)

    def test_escaped_output(self):
        with patch("bot.context.search_page", return_value=Page("гер",
                [Meaning("гер", "", "<дом>", "А & Б")],
                [Example("«Гер» & <…>", "А & Б", 1, 4, False)], 1, 1, 0, 1)):
            html = answer("гер")
        self.assertIn("«<b>Гер</b>» &amp; &lt;…&gt;", html)
        self.assertIn("&lt;дом&gt;", html)
        self.assertIn("А &amp; Б", html)


    def test_pagination(self):
        _, expected = search("сән күн")
        first = search_page("сян кюн")
        self.assertGreater(first.pages, 1)
        self.assertEqual(first.total, len(expected))
        self.assertEqual(first.query, "сән күн")
        actual = []
        for i in range(first.pages):
            with patch("core.fix_letters.fix_text", side_effect=AssertionError):
                page = search_page(first.query, i, correct=False)
            actual.extend(page.examples)
        self.assertEqual(actual, expected)
        self.assertEqual(len(set(x.text for x in actual)), len(expected))
        last = search_page("сән күн", 999999)
        self.assertEqual(last.number, first.pages - 1)
        _, buttons = response("сән күн", 42, last.number)
        self.assertTrue(all(int(b.callback_data.split(":")[-1]) < last.number
                            for b in buttons.inline_keyboard[0]))
        self.assertIsNone(response("җҗҗҗҗ", 42)[1])
        self.assertIsNone(response("?", 42)[1])

    def test_long_navigation(self):
        _, buttons = response("чон", 42, 10)
        self.assertEqual([b.callback_data for b in buttons.inline_keyboard[0]],
                         ["ctx:42:0", "ctx:42:9", "ctx:42:11", "ctx:42:20"])
