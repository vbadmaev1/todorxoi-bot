from contextlib import closing
import sqlite3
import unittest

from core.context_search import INDEX, _examples, search
from tools.build_context import SCHEMA
from tools.expand_context import eligible


class BookSearch(unittest.TestCase):
    def test_quality_filter(self):
        for text in ("ЧОН ЧИКТӘ ШАРҺНЬ Чон чиктә шарһнь Чолун хаалһар делснә.",
                     "Тер өдр ик хур болен бәәнә.", "Буурл һалзн мөрн Күсл ."):
            self.assertFalse(eligible(text))
        self.assertTrue(eligible("Тер өдр ик хур болсн бәәнә."))

    def test_search_new_books(self):
        with closing(sqlite3.connect(INDEX)) as db:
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
