from contextlib import closing
import sqlite3
import unittest

from core.context_search import INDEX, _examples, open_index, search, search_page
from tools.build_context import SCHEMA
from tools.expand_context import eligible
from tools.pack_context import adjacent
from bot.context import response, _quote
from core.context_search import Example


class BookSearch(unittest.TestCase):
    def test_quality_filter(self):
        for text in ("ЧОН ЧИКТӘ ШАРҺНЬ Чон чиктә шарһнь Чолун хаалһар делснә.",
                     "Тер өдр ик хур болен бәәнә.", "Буурл һалзн мөрн Күсл ."):
            self.assertFalse(eligible(text))
        self.assertTrue(eligible("Тер өдр ик хур болсн бәәнә."))

    def test_search_new_books(self):
        with open_index(INDEX) as db:
            schemas = [name for _, name, _ in db.execute("PRAGMA database_list")]
            sql = " UNION ALL ".join(f"SELECT surface FROM {name}.quotes" for name in schemas)
            count, distinct = db.execute(
                f"SELECT count(*), count(DISTINCT surface) FROM ({sql})").fetchone()
            self.assertGreater(count, 525000)
            self.assertEqual(count, distinct)
            n, unique = db.execute("SELECT count(*),count(DISTINCT surface) FROM quotes").fetchone()
            self.assertEqual(n, unique)
            self.assertGreater(db.execute(
                "SELECT count(*) FROM quotes WHERE location LIKE 'PDF,%'").fetchone()[0], 1000)
        for word in ("чон", "ээҗ", "цаһан сар", "һазр", "сән күн", "болсн"):
            with self.subTest(word=word):
                _, examples = search(word)
                self.assertTrue(examples)
                for x in examples:
                    self.assertTrue(x.source)
                    if not x.variant:
                        self.assertEqual(x.text[x.start:x.end].lower(), word)

    def test_exact_and_inflected_phrases(self):
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(SCHEMA)
            db.execute("INSERT INTO forms VALUES ('герин','гер')")
            for form, press in (("герин", 0), ("гер", 1), ("гер", 0)):
                db.execute("INSERT INTO quotes VALUES (?,?,?,?,?,?,?)",
                           ("шин "+form, "шин гер", "Шин "+form, "Книга", "с. 1", press, 0))
            hits = _examples(db, ["шин", "гер"], 3)
            self.assertEqual([x.variant for x in hits], [False, True, False])
            self.assertEqual(hits[1].text[hits[1].start:hits[1].end], "Шин герин")

    def test_adjacent_fragments(self):
        item = ("book", 1, 3, "pdf", "PDF, с. 1")
        self.assertTrue(adjacent(item, ("book", 1, 4, "pdf", "PDF, с. 1")))
        for other in (("other", 1, 4, "pdf", ""), ("book", 1, 5, "pdf", ""),
                      ("book", 2, 0, "pdf", "")):
            self.assertFalse(adjacent(item, other))
        self.assertFalse(adjacent(("p", 1, 0, "Пословицы", "№ 1"),
                                  ("p", 1, 1, "Пословицы", "№ 2")))

    def test_detail_and_return(self):
        page = search_page("чон", 1)
        item = next(x for x in page.examples if x.before and x.after)
        detail, keyboard = response("чон", 5, 1, detail=page.examples.index(item))
        self.assertIn(item.before, detail)
        self.assertIn(item.after, detail)
        self.assertIn(item.source, detail)
        self.assertEqual(keyboard.inline_keyboard[0][0].callback_data, "ctx:5:1")

    def test_long_context(self):
        for size in (0, 100, 300):
            body = "гер " * size + "чон" + " гер" * (300-size)
            hit = Example(body, "книга", size*4, size*4+3, False)
            compact = _quote(hit, compact=True)
            self.assertIn("<b>чон</b>", compact)
            self.assertLess(len(compact), 175)
            self.assertEqual(_quote(hit), body.replace("чон", "<b>чон</b>"))
