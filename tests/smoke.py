# -*- coding: utf-8 -*-
"""
Прогон бота «на сухую», без подключения к Telegram: подменяем сессию
Bot API заглушкой и скармливаем диспетчеру настоящие Update. Проверяем,
что хэндлеры вообще подхватываются, порядок роутеров не перепутан и
кнопки/состояния отрабатывают.

Запуск (токен не нужен, сеть тоже):

    python -m tests.smoke

Никаких внешних зависимостей, кроме тех, что и так нужны боту.
"""

import asyncio
import io
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ.setdefault("BOT_TOKEN", "123456:TEST")
os.environ.setdefault("ADMIN_IDS", "5")
os.environ.setdefault("WARMUP", "false")

from aiogram import Bot, Dispatcher  # noqa: E402
from aiogram.client.default import DefaultBotProperties  # noqa: E402
from aiogram.client.session.base import BaseSession  # noqa: E402
from aiogram.enums import ParseMode  # noqa: E402
from aiogram.fsm.storage.memory import MemoryStorage, SimpleEventIsolation  # noqa: E402
from aiogram.types import (  # noqa: E402
    CallbackQuery,
    Chat,
    Document,
    File,
    InlineQuery,
    Message,
    PhotoSize,
    Update,
    User,
)

from bot import formatting  # noqa: E402
from bot.config import Config  # noqa: E402
from bot.handlers import build_router  # noqa: E402
from bot.storage import Storage  # noqa: E402

USER = User(id=5, is_bot=False, first_name="Тест", username="tester")
CHAT = Chat(id=5, type="private")


class FakeSession(BaseSession):
    """Ничего никуда не шлёт — только записывает, что бот собирался отправить."""

    def __init__(self):
        super().__init__()
        self.calls = []
        self.files = {}   # file_id -> байты: то, что «лежит на серверах Telegram»

    async def close(self):
        pass

    async def make_request(self, bot, method, timeout=None):
        name = type(method).__name__
        self.calls.append((name, method))
        if name in ("SendMessage", "SendPhoto", "SendDocument"):
            return Message(
                message_id=1000 + len(self.calls),
                date=datetime.now(timezone.utc),
                chat=CHAT,
                from_user=User(id=7, is_bot=True, first_name="bot", username="b"),
                text=getattr(method, "text", None),
                caption=getattr(method, "caption", None),
            )
        if name == "GetMe":
            return User(id=7, is_bot=True, first_name="bot", username="testbot")
        if name == "GetFile":
            data = self.files[method.file_id]
            return File(file_id=method.file_id, file_unique_id=method.file_id,
                        file_size=len(data), file_path=f"photos/{method.file_id}")
        return True

    async def stream_content(self, url, *args, **kwargs):
        # бот скачивает файл по ссылке .../photos/<file_id>
        yield self.files[url.rsplit("/", 1)[-1]]

    def last(self, kind=None):
        for name, method in reversed(self.calls):
            if kind is None or name == kind:
                return name, method
        return None, None


_uid = [0]


def _next_id():
    _uid[0] += 1
    return _uid[0]


def msg(text):
    return Update(
        update_id=_next_id(),
        message=Message(
            message_id=_next_id(),
            date=datetime.now(timezone.utc),
            chat=CHAT,
            from_user=USER,
            text=text,
        ),
    )


def photo_message(file_id, data, caption=None):
    return Message(
        message_id=_next_id(),
        date=datetime.now(timezone.utc),
        chat=CHAT,
        from_user=USER,
        caption=caption,
        photo=[PhotoSize(file_id=file_id, file_unique_id=file_id, width=800,
                         height=600, file_size=len(data))],
    )


def doc_msg(file_id, file_name, mime_type):
    return Update(
        update_id=_next_id(),
        message=Message(
            message_id=_next_id(),
            date=datetime.now(timezone.utc),
            chat=CHAT,
            from_user=USER,
            document=Document(file_id=file_id, file_unique_id=file_id,
                              file_name=file_name, mime_type=mime_type, file_size=100),
        ),
    )


def cb(data, message_id=1001, text="—"):
    return Update(
        update_id=_next_id(),
        callback_query=CallbackQuery(
            id=str(_next_id()),
            from_user=USER,
            chat_instance="x",
            data=data,
            message=Message(
                message_id=message_id,
                date=datetime.now(timezone.utc),
                chat=CHAT,
                from_user=User(id=7, is_bot=True, first_name="bot", username="b"),
                text=text,
            ),
        ),
    )


def max_request_id(storage):
    with storage._lock:
        return storage._conn.execute("SELECT MAX(id) FROM requests").fetchone()[0]


def check(condition, label):
    mark = "OK " if condition else "FAIL"
    print(f"  [{mark}] {label}")
    if not condition:
        check.failed += 1


check.failed = 0


async def main():
    tmp = Path(tempfile.mkdtemp(prefix="todorxoi-smoke-"))
    config = Config.from_env()
    config.db_path = tmp / "db.sqlite3"
    config.jsonl_path = tmp / "events.jsonl"
    config.validate()

    storage = Storage(config.db_path, config.jsonl_path)
    storage.connect()

    session = FakeSession()
    bot = Bot(
        token="123456:TEST",
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dp = Dispatcher(storage=MemoryStorage(), events_isolation=SimpleEventIsolation())
    dp["storage"] = storage
    dp["config"] = config
    dp.include_router(build_router())

    print("\n0. Окружение")
    from core.todo_image import SHAPING_ENGINE, SHAPING_OK, shaping_status

    check(SHAPING_OK, f"буквы тодо бичиг соединяются — {shaping_status()}")
    check(
        SHAPING_ENGINE == "harfbuzz",
        "используется HarfBuzz напрямую (не зависит от сборки Pillow)",
    )

    print("\n1. Команды и меню")
    await dp.feed_update(bot, msg("/start"))
    _, m = session.last("SendMessage")
    check(m and "Тодо Бичик бот" in m.text, "/start отвечает приветствием")
    check("t.me/todorxoi_uzuq" in m.text, "в /start есть ссылка на канал")
    menu = [button.text for row in m.reply_markup.keyboard for button in row]
    check("ᠬ Худум бичик" in menu, "режим худум есть в главном меню")

    await dp.feed_update(bot, msg("/help"))
    _, m = session.last("SendMessage")
    check("Как пользоваться" in m.text, "/help описывает логику")

    check("🔎 Слово в контексте" in menu and "/context" in m.text, "поиск в меню и помощи")
    await dp.feed_update(bot, msg("🔎 Слово в контексте"))
    _, m = session.last("SendMessage")
    check("сән күн" in m.text, "кнопка поиска показывает пример")
    await dp.feed_update(bot, msg("чон"))
    _, m = session.last("SendMessage")
    check("волк" in m.text and m.text.count("<i>— ") == 5, "поиск по следующему сообщению")
    expand = m.reply_markup.inline_keyboard[-1][0]
    await dp.feed_update(bot, cb(expand.callback_data, text="🔎 чон\nПеревод"))
    _, detail = session.last("EditMessageText")
    check("Пример 1 из" in detail.text and "<b>чон</b>" in detail.text and
          "<i>— " in detail.text, "раскрытие примера с окружением и источником")
    await dp.feed_update(bot, cb(detail.reply_markup.inline_keyboard[0][0].callback_data,
                                 text="🔎 чон\nПример 1"))
    _, restored = session.last("EditMessageText")
    check(restored.text == m.text, "возврат из контекста к списку примеров")
    forward = m.reply_markup.inline_keyboard[0][0]
    await dp.feed_update(bot, cb(forward.callback_data, text="🔎 чон\nПеревод"))
    _, second = session.last("EditMessageText")
    check("Страница 2 из" in second.text and "\n6. " in second.text and second.message_id == 1001,
          "переход к следующим примерам в том же сообщении")
    back = second.reply_markup.inline_keyboard[0][0]
    await dp.feed_update(bot, cb(back.callback_data, text="🔎 чон\nПеревод"))
    _, first = session.last("EditMessageText")
    check(first.text == m.text, "возврат к первой странице")
    await dp.feed_update(bot, cb("ctx:99:2", text="🔎 чон"))
    _, denied = session.last("AnswerCallbackQuery")
    check("чужой" in denied.text, "чужие страницы не переключаются")
    await dp.feed_update(bot, msg("/context сән күн"))
    _, m = session.last("SendMessage")
    check("по словам" in m.text and "<b>сән күн</b>" in m.text.lower(), "поиск фразы")
    expected = m.text
    for query in ("/context сян кюн", "сян кюн"):
        await dp.feed_update(bot, msg(query))
        _, m = session.last("SendMessage")
        check(m.text == expected, f"автоматическое восстановление букв в поиске: {query}")
    await dp.feed_update(bot, msg("/translit"))

    # /jangar: без JANGAR_URL — «не подключено»; с адресом — кнопка мини-приложения, «/jangar 5» — сразу песнь
    await dp.feed_update(bot, msg("/jangar"))
    _, m = session.last("SendMessage")
    check("не подключено" in m.text, "/jangar без JANGAR_URL: приложение не подключено")
    config.jangar_url = "https://example.org/jangar/"
    await dp.feed_update(bot, msg("/jangar 5"))
    _, m = session.last("SendMessage")
    btn = m.reply_markup.inline_keyboard[0][0] if m.reply_markup else None
    check(btn is not None and btn.web_app is not None and btn.web_app.url == "https://example.org/jangar/?ch=5",
          "/jangar 5: кнопка мини-приложения на пятую песнь")
    config.jangar_url = ""

    await dp.feed_update(bot, msg("/mode"))
    _, m = session.last("SendMessage")
    check("Транслитерация" in m.text, "/mode показывает режим по умолчанию")

    # у кого клавиатура не обновилась, кнопка присылает старую подпись
    await dp.feed_update(bot, msg("ᡐ Тодо бичиг"))
    _, m = session.last("SendMessage")
    check("Тодо бичик" in m.text, "старая кнопка «Тодо бичиг» включает режим todo")
    await dp.feed_update(bot, msg("/translit"))

    print("\n2. Транслитерация (п.1)")
    await dp.feed_update(bot, msg("Хальмг улс"))
    _, m = session.last("SendMessage")
    check("Транслитерация" in m.text, "кириллица обработана в режиме translit")
    check("⏱" in m.text, "в ответе есть время работы")
    check(m.reply_markup is not None, "под ответом есть кнопки")

    print("\n3. Тодо бичиг (п.2)")
    await dp.feed_update(bot, msg("/todo хальмг улс"))
    _, m = session.last("SendMessage")
    check("Тодо бичик" in m.text, "команда с текстом сразу обработана")
    check(any("᠀" <= ch <= "᢯" for ch in m.text), "в ответе есть тодо бичиг")
    buttons = [b.text for row in m.reply_markup.inline_keyboard for b in row]
    check("👍" in buttons and "👎" in buttons, "есть кнопки 👍/👎")

    print("\n4. Картинка (п.3)")
    await dp.feed_update(bot, msg("/image хальмг улс"))
    name, m = session.last()
    check(name in ("SendPhoto", "SendDocument"), f"пришла картинка ({name})")
    check("⏱" in (m.caption or ""), "в подписи к картинке есть время работы")

    print("\n4a. Дефис: составное слово vs суффикс")
    from core.transliterate import _translit_token

    for word in ("келн-мелн", "көвүн-күүкн", "эк-эцк"):
        got, src = _translit_token(word)
        check(src == "split" and " " in got,
              f"составное слово разобрано по частям: {word} -> {got}")
    # «мелн» — эхо-слово, в словаре его нет: часть должна уйти в модель,
    # а не тянуть за собой весь токен
    check(_translit_token("келн-мелн")[0].split()[1] not in ("", "мелн"),
          "незнакомая часть составного слова переведена моделью")
    suffix, src_s = _translit_token("һазр-ән")
    check(src_s == "model",
          f"короткий суффикс через дефис НЕ разобран: һазр-ән -> {suffix}")
    plain, src_p = _translit_token("хальмг")
    check(src_p == "dict", f"обычное слово берётся из словаря: хальмг -> {plain}")

    from core.translit_todo import todo_to_translit, translit_to_todo

    check("\u202f" not in translit_to_todo(_translit_token("келн-мелн")[0]),
          "в составном слове широкий пробел, а не узкий неразрывный")
    check("\u202f" in translit_to_todo("γazar-yēn"),
          "у суффикса, наоборот, узкий неразрывный пробел")

    print("\n4a1. x/k не склеиваются с соседней буквой в диграф")
    check(translit_to_todo("bolxu") == "\u184b\u1846\u182f\u184d\u1847",
          f"bolxu -> {translit_to_todo('bolxu')} (ждём ᡋᡆᠯᡍᡇ, а не ᡋᡆᡀᡇ)")
    check("\u1840" not in translit_to_todo("ādoulxu"),
          "ᡀ (lh) больше не возникает там, где её нет")
    check("\u1857" not in translit_to_todo("angxāraq"),
          "ᡗ (gh) больше не возникает там, где её нет")

    print("\n4a2. Правило či -> ᡔᡅ")
    check(translit_to_todo("či") == "\u1854\u1845",
          "č перед краткой i пишется через ᡔ (U+1854)")
    check("\u1854" in translit_to_todo("arčīxu"),
          "č перед долгой ī — тоже через ᡔ")
    check("\u1852" in translit_to_todo("čōno") and "\u1854" not in translit_to_todo("čōno"),
          "перед другими гласными č остаётся ᡒ (U+1852)")
    check(todo_to_translit(translit_to_todo("abči")) == "abči",
          "обратно ᡔᡅ разворачивается в či")

    print("\n4a2a. Три записи ǰ: ᠴ перед i, ᡚ в начале перед a/o/u, иначе ᡓ")
    import core
    from core.translit_todo import normalize_j

    check(core.process("Җаңһр", "todo").todo == "\u185a\u1820\u184a\u184e\u1820\u1837",
          "Җаңһр -> ᡚᠠᡊᡎᠠᠷ")
    check(translit_to_todo("ǰil") == "\u1834\u1845\u182f", "ǰi пишется ᠴᡅ")
    check(translit_to_todo("xalīlγaǰi").endswith("\u1834\u1845"), "ǰi в конце слова — тоже ᠴᡅ")
    check(translit_to_todo("ǰī").startswith("\u1834\u1845"), "и перед долгой ī")
    check(translit_to_todo("ǰolō").startswith("\u185a"), "ǰo в начале слова — ᡚ")
    check(translit_to_todo("aǰa") == "\u1820\u1853\u1820", "внутри слова ǰa — обычная ᡓ")
    check(translit_to_todo("āǰa") == "\u1820\u1843\u1853\u1820",
          "и после долгой гласной ǰ не считается начальной")
    check(translit_to_todo("ǰe").startswith("\u1853"), "перед передней гласной — ᡓ")
    check(translit_to_todo("adǰi") == "\u1820\u1851\u1834\u1845",
          "dǰi не схлопывается в ᡜ (dz)")
    for w in ("ǰangγar", "ǰil", "ǰabǰi", "adǰi", "ǰāxan", "zaγas"):
        check(todo_to_translit(translit_to_todo(w)) == w, f"{w}: туда и обратно без потерь")
    check(normalize_j("\u1853\u1820 \u1820\u1853\u1845 \u1820\u1853\u1820")
          == "\u185a\u1820 \u1820\u1834\u1845 \u1820\u1853\u1820",
          "готовый юникод (с фото) приводится к тем же правилам")

    print("\n4a3. Буква k перед задней гласной, тире, знаки препинания")
    check(translit_to_todo("karou") == "\u1857\u1820\u1837\u1846\u1847",
          f"karou -> {translit_to_todo('karou')} (ждём ᡗᠠᠷᡆᡇ с TODO KA)")
    check("\u1857" not in translit_to_todo("kelen"),
          "перед передней гласной k остаётся ᡍ")
    check("\ufe31" in translit_to_todo("xalimaq — ulus"),
          "тире заменяется на вертикальное U+FE31")
    check("\u202f" in translit_to_todo("γazar-yēn"),
          "дефис внутри слова по-прежнему узкий неразрывный пробел")

    from core.punctuation import (
        PUNCT_ALL,
        PUNCT_FRAME,
        PUNCT_OFF,
        add_punctuation,
        apply_punctuation,
    )

    src = translit_to_todo("xalimaq ulus, eke! ecege — ulus.")
    off = apply_punctuation(src, PUNCT_OFF)
    check(not set(off) & set("︐︒︕︖︱᠀᠂᠃᠅"), f"без знаков — только слова: {off}")
    check("  " not in off, "на месте знаков не остаётся двойных пробелов")
    framed = apply_punctuation(src, PUNCT_FRAME)
    check(framed.startswith("\u1800") and framed.endswith("\u1805")
          and not set(framed[1:-1]) & set("︐︒︕︖︱᠂᠃"),
          f"только бирга и четыре точки: {framed}")
    full = apply_punctuation(src, PUNCT_ALL)
    check(full.startswith("\u1800") and "\u1802" in full and full.endswith("\u1805"),
          f"все знаки: {full}")
    check(apply_punctuation(translit_to_todo("eke"), PUNCT_ALL).endswith("\u1805"),
          "четыре точки ставятся и без точки в конце")
    check(apply_punctuation("\u1820\u1803\n\u1845\u1803\n", PUNCT_ALL)
          == "\u1800\u1820\u1803\n\u1845\u1805\n",
          "в несколько строк: бирга в первой, четыре точки в последней непустой")

    plain_short = add_punctuation(translit_to_todo("eke. ecege."), frame=False)
    check("\u1800" not in plain_short and "\u1805" not in plain_short,
          "без обрамления нет ни бирги, ни четырёх точек")
    check("\u1803" in plain_short, "а обычная точка на месте")

    marked = add_punctuation(translit_to_todo("xalimaq ulus, eke. ecege."))
    check(marked.startswith("\u1800"), "в начале текста стоит бирга")
    check("\u1802" in marked, "запятая заменена на ᠂")
    check("\u1803" in marked, "точка внутри текста — ᠃")
    check(marked.rstrip().endswith("\u1805"), "в конце текста — четыре точки ᠅")
    q = add_punctuation(translit_to_todo("yayu?"))
    check(q.rstrip().endswith("\ufe16\u1805"),
          "после вопросительного знака четыре точки добавляются, знак остаётся")

    print("\n4a4. Семейство шрифтов с кириллической записью")
    import core
    from core import ImageOptions
    from core.clear_script import FONT_FILES, available, font_path, translit_to_font
    from core.pipeline import FONTS

    check(available(), "файлы всех шрифтов семейства на месте")
    check(len(FONTS) == len(FONT_FILES) + 1,
          f"в настройках доступны все шрифты: {FONTS}")
    check(translit_to_font("xalimaq") == "ХалимаЩ",
          f"правила дают запись для шрифта: {translit_to_font('xalimaq')}")
    # долгое «a» на конце слова: после некруглой согласной — один глиф «Ә»
    # (крючок вправо); после круглых (b, k перед твёрдой гласной) хвост
    # влево, «а»+«Ьә»; ī, ē и «ā» после гласной не меняются
    check(translit_to_font("bag\u0101") == "БаГӘ",
          f"конечное ā после некруглой: {translit_to_font('bagā')}")
    check(translit_to_font("b\u0101") == "БаЬә" and translit_to_font("balb\u0101") == "БалБаЬә",
          "ā после b — хвост влево")
    check(translit_to_font("tak\u0101") == "та_ЖаЬә",
          f"ā после k — хвост влево: {translit_to_font('takā')}")
    check(translit_to_font("bag\u012b") == "БаГыьә" and translit_to_font("bag\u0113") == "БаГЭь",
          "ī и ē на конце не тронуты")
    # запись у семейства общая, поэтому каждый шрифт должен нарисовать её
    for key in FONTS:
        r = core.process("хальмг", "image", ImageOptions(font=key))
        check(bool(r.image_size) and r.image_size[0] > 0,
              f"картинка шрифтом {key}: {r.image_size}")

    # Подгонка записи под начертание: отрезок стержня там, где буквы
    # наезжают друг на друга, и двойной пробел между словами.
    from core.clear_script import SPINE_MARK, WORD_SPACE, fit_to_font, gaps_for
    rec = translit_to_font("teyimü")
    check(rec == "тэйимю", f"тиим -> {rec}")
    for key in FONT_FILES:
        fitted = fit_to_font(rec, key)
        check(SPINE_MARK in fitted, f"{key}: стержень удлинён — {fitted}")
        check(gaps_for(key), f"{key}: таблица пар загрузилась")
    spaced = fit_to_font(translit_to_font("eke ecege"), "clear")
    check(WORD_SPACE in spaced and "  " in spaced,
          f"слова разведены двойным пробелом: {spaced}")
    check(fit_to_font(rec, "universal") == rec.replace(" ", WORD_SPACE),
          "для неизвестного шрифта запись не ломается")

    # знаки препинания должны доезжать и до кириллической записи
    marked = add_punctuation(translit_to_font("eke, ecege. \u0101bu?"))
    check(marked.startswith("\u1800"), "бирга ставится и в этой записи")
    check("\u1802" in marked and "\u1803" in marked
          and marked.rstrip().endswith("\u1805"),
          "запятая, точка и четыре точки — тоже")
    # fontTools нужен только инструментам из tools/, боту он не нужен —
    # поэтому проверка мягкая
    try:
        from fontTools.ttLib import TTFont as _TTFont

        from tools.add_marks_to_fonts import MARKS as _MARKS

        _drawn = set(_MARKS.values())
        for key in FONT_FILES:
            ft = _TTFont(str(font_path(key)))
            cmap, glyf, hm = ft.getBestCmap(), ft["glyf"], ft["hmtx"]
            check(all(cp in cmap for cp in _MARKS),
                  f"{key}: все дорисованные глифы на месте")
            # Знак не должен налезать на хвост предыдущей буквы. Пробела в
            # тексте нет: отступ заложен слева от чернил самого глифа, и он
            # обязан перекрывать самый большой вынос чернил букв за шаг.
            overhang = max(glyf[g].xMax - hm[g][0]
                           for g in ft.getGlyphOrder()
                           if g not in _drawn and glyf[g].numberOfContours > 0)
            for cp, title in ((0x1802, "запятой"), (0x1803, "точки"),
                              (0xFE16, "вопроса")):
                lsb = glyf[cmap[cp]].xMin
                check(lsb > overhang,
                      f"{key}: отступ у {title} {lsb} больше выноса {overhang}")
    except ImportError:
        print("  [--] fontTools не установлен, проверку глифов пропускаю")

    print("\n4a5. Регистр кириллицы не меняет результат")
    for pair in (("Җирһл", "җирһл"), ("Хальмг улс", "хальмг улс")):
        big, small = (core.process(w, "todo").todo for w in pair)
        check(big == small, f"{pair[0]} и {pair[1]} -> {big}")

    print("\n4a6. Длинный текст — несколько картинок по порядку")
    from core import MAX_INPUT_CHARS

    check(MAX_INPUT_CHARS == 10000, f"лимит входа: {MAX_INPUT_CHARS}")
    long_text = ("Хальмг улс мана һазр деер бәәнә. Эн бичг ут болх, учрн "
                 "биргиг болн дөрвн цегиг зөвәр ут бичгт тәвнәвидн. " * 40)
    long_text = long_text[:MAX_INPUT_CHARS]
    res = core.process(long_text, "image")
    check(len(res.pages) > 1, f"текст разложен на листы: {len(res.pages)}")
    check(not res.pages_dropped, "все листы поместились")
    check(res.image is res.pages[0][0], "res.image — первый лист")
    # ширина каждого листа в пределах допустимого, высота одинаковая
    from core.todo_image import MAX_SIDE

    widths = [size[0] for _buf, size in res.pages]
    heights = {size[1] for _buf, size in res.pages}
    check(max(widths) <= MAX_SIDE, f"ширина листа не больше {MAX_SIDE}: {max(widths)}")
    check(len(heights) == 1, f"высота у всех листов одна: {heights}")

    before = len(session.calls)
    await dp.feed_update(bot, msg(long_text))
    sent = session.calls[before:]
    photos = [m for name, m in sent if name in ("SendPhoto", "SendDocument")]
    check(len(photos) == len(res.pages),
          f"отправлено столько же сообщений, сколько листов: {len(photos)}")
    check(f"картинка 1 из {len(photos)}" in (photos[0].caption or ""),
          f"первый лист подписан: {(photos[0].caption or '')[:60]}")
    check(f"картинка {len(photos)} из {len(photos)}" in (photos[-1].caption or ""),
          "последний лист подписан")
    check(photos[-1].reply_markup and not photos[0].reply_markup,
          "кнопки 👍/👎 — только под последним листом")

    # короткому тексту номера не нужны
    await dp.feed_update(bot, msg("хальмг"))
    _name, m = session.last()
    check("из" not in (m.caption or "").split("\n")[0],
          f"одна картинка — без нумерации: {(m.caption or '').split(chr(10))[0]}")

    print("\n4b. Настройки картинки")
    await dp.feed_update(bot, msg("/settings"))
    _, m = session.last("SendMessage")
    check("Цвет текста" in m.text and "Исправлять: <b>не трогать</b>" in m.text,
          "/settings показывает текущие настройки, исправление букв выключено")

    await dp.feed_update(bot, cb("set:set:bg:transparent"))
    saved = await storage.get_settings(USER.id)
    check(saved.get("bg") == "transparent", "прозрачный фон сохранён в БД")

    await dp.feed_update(bot, cb("set:set:fg:red"))
    await dp.feed_update(bot, msg("/image хальмг"))
    name, m = session.last()
    check(name == "SendDocument", f"с прозрачным фоном картинка ушла файлом ({name})")

    await dp.feed_update(bot, cb("set:set:bg:red"))  # фон = цвет текста
    await dp.feed_update(bot, msg("/image хальмг"))
    name, m = session.last()
    check("совпал с фоном" in (m.caption or ""), "про откат по цветам сказано в подписи")
    check(name == "SendPhoto", "после отката фон непрозрачный — снова фото")

    await dp.feed_update(bot, cb("set:reset:-"))
    saved = await storage.get_settings(USER.id)
    check(not saved, "сброс настроек очищает запись")

    print("\n4b1. Знаки препинания в /settings")
    await dp.feed_update(bot, msg("/settings"))
    _, m = session.last("SendMessage")
    check("Ставить: <b>не ставить</b>" in m.text, "по умолчанию знаки не ставятся")
    marks = set("︐︒︕︖᠀᠂᠃᠅")
    await dp.feed_update(bot, msg("/todo Хальмг улс, мана улс."))
    _, m = session.last("SendMessage")
    check(not set(m.text) & marks, "в /todo нет ни одного знака тодо бичиг")

    await dp.feed_update(bot, cb("set:pick:punctuation"))
    _, m = session.last()
    buttons = [b.callback_data for row in m.reply_markup.inline_keyboard for b in row]
    check("set:set:punctuation:frame" in buttons, "выбор из трёх режимов")
    await dp.feed_update(bot, cb("set:set:punctuation:all"))
    saved = await storage.get_settings(USER.id)
    check(saved.get("punctuation") == "all", "режим «все» сохранён в БД")
    await dp.feed_update(bot, msg("/todo Хальмг улс, мана улс."))
    _, m = session.last("SendMessage")
    check("᠀" in m.text and "᠂" in m.text and "᠅" in m.text,
          "«все»: бирга, запятая и четыре точки")

    await dp.feed_update(bot, cb("set:set:punctuation:frame"))
    await dp.feed_update(bot, msg("/todo Хальмг улс, мана улс."))
    _, m = session.last("SendMessage")
    check("᠀" in m.text and "᠅" in m.text and "᠂" not in m.text,
          "«только начало и конец»: без запятой")
    await dp.feed_update(bot, msg("/image Хальмг улс, мана улс."))
    with storage._lock:
        row = storage._conn.execute("SELECT todo FROM requests ORDER BY id DESC LIMIT 1").fetchone()
    check(row["todo"].startswith("᠀") and row["todo"].endswith("᠅"),
          "и картинка рисуется по той же настройке")

    await dp.feed_update(bot, cb("set:set:punctuation:nonsense"))
    saved = await storage.get_settings(USER.id)
    check(saved.get("punctuation") == "frame", "мусорное значение не сохраняется")
    await dp.feed_update(bot, cb("set:reset:-"))

    print("\n4c. Текст без калмыцких букв")
    from core.fix_letters import fix_text

    for wrong, right in [
        ("Сян бяянт!", "Сән бәәнт!"),
        ("Та сяяняр хальмгаhар келнят", "Та сәәнәр хальмгаһар келнәт"),
        ("Увлэс эрул менд hарвт", "Үвләс эрүл менд һарвт"),
        ("Асхн тёвкнюн болтха!", "Асхн төвкнүн болтха!"),
        ("Хальмг Тангч", "Хальмг Таңһч"),
    ]:
        got = fix_text(wrong).text
        check(got == right, f"{wrong} -> {got}")
    for ok_text in [
        "Хальмг улс",
        "Сул цаган шатр наадҗ давулдмн.",   # цаган — настоящее слово, не цаһан
        "Цаһан сарар йөрәҗәнәв!",
        "Привет, как дела? Это обычный русский текст.",
    ]:
        r = fix_text(ok_text)
        check(r.text == ok_text and not r.detection.flag, f"не тронут: {ok_text}")

    await dp.feed_update(bot, msg("/translit Сян бяянт, мана энкр бичкдуд"))
    _, m = session.last("SendMessage")
    check("/settings" in m.text and "Вернул" not in m.text,
          "исправление выключено: только подсказка про /settings")

    await dp.feed_update(bot, cb("set:toggle:fix_letters"))
    saved = await storage.get_settings(USER.id)
    check(saved.get("fix_letters") == "on", "исправление букв включается в /settings")

    await dp.feed_update(bot, msg("Сян бяянт, мана энкр бичкдуд"))
    _, m = session.last("SendMessage")
    check("Вернул калмыцкие буквы" in m.text and "бяянт → бәәнт" in m.text,
          "исправление включено: в ответе видно, что поменялось")
    row = await storage.get_request(max_request_id(storage))
    check('"enabled": true' in (row["letters_json"] or ""), "исправления записаны в БД")

    await dp.feed_update(bot, msg("Хальмг улс"))
    _, m = session.last("SendMessage")
    check("Вернул" not in m.text and "/settings" not in m.text,
          "правильный текст — без исправлений и подсказок")

    await dp.feed_update(bot, cb("set:toggle:fix_letters"))
    saved = await storage.get_settings(USER.id)
    check(saved.get("fix_letters") == "off", "и выключается обратно")
    await dp.feed_update(bot, cb("set:reset:-"))

    print("\n4c'. Время работы под ответом")
    await dp.feed_update(bot, msg("/settings"))
    _, m = session.last("SendMessage")
    buttons = [b.text for row in m.reply_markup.inline_keyboard for b in row]
    check(any("Время работы: показывать" in b for b in buttons),
          "по умолчанию время показывается, кнопка есть в /settings")
    await dp.feed_update(bot, cb("set:toggle:show_time"))
    saved = await storage.get_settings(USER.id)
    check(saved.get("show_time") == "off", "время работы выключается в /settings")
    await dp.feed_update(bot, msg("/todo хальмг улс"))
    _, m = session.last("SendMessage")
    check("⏱" not in m.text, "выключено: в ответе нет времени")
    await dp.feed_update(bot, msg("/image хальмг улс"))
    _, m = session.last()
    check("⏱" not in (m.caption or ""), "выключено: и под картинкой нет")
    await dp.feed_update(bot, cb("set:reset:-"))
    await dp.feed_update(bot, msg("/translit хальмг улс"))
    _, m = session.last("SendMessage")
    check("⏱" in m.text, "после сброса время снова показывается")

    print("\n4d. Режим /fix — исправление калмыцкого текста")
    for wrong, right in [
        ("дугарна бяядл", "дуһарна бәәдл"),       # основа дуһар + окончание -на
        ("Та гергтявт?", "Та гергтәвт?"),
        ("Тер дугарна гиҗ келв.", "Тер дуһарна гиҗ келв."),  # явная проверка
    ]:
        got = fix_text(wrong, force=True).text
        check(got == right, f"/fix: {wrong} -> {got}")

    await dp.feed_update(bot, msg("/fix Сян бяянт, мана энкр бичкдуд"))
    _, m = session.last("SendMessage")
    check("Сән бәәнт, мана эңкр бичкдүд" in m.text and "бяянт → бәәнт" in m.text,
          "/fix возвращает исправленный текст и список правок")
    buttons = [b.callback_data for row in m.reply_markup.inline_keyboard for b in row]
    check(any(b.startswith("conv:translit:") for b in buttons)
          and any(b.startswith("conv:image:") for b in buttons),
          "под исправленным текстом — кнопки перевода дальше")
    fix_id = max_request_id(storage)

    await dp.feed_update(bot, cb(f"conv:translit:{fix_id}"))
    _, m = session.last("SendMessage")
    row = await storage.get_request(max_request_id(storage))
    check(row["target"] == "translit" and row["input_text"] == "Сән бәәнт, мана эңкр бичкдүд",
          "«→ Транслитерация» переводит уже исправленный текст")

    await dp.feed_update(bot, msg("/fix Хальмг Таңһч"))
    _, m = session.last("SendMessage")
    check("Ошибок не нашёл" in m.text, "/fix на правильном тексте: ошибок нет")

    await dp.feed_update(bot, msg("/fix xalimaq"))
    _, m = session.last("SendMessage")
    check("кириллицей" in m.text, "/fix на латинице — понятный отказ")
    await dp.feed_update(bot, msg("/translit"))

    print("\n4d.1. Худум бичик и inline-режим")
    await dp.feed_update(bot, msg("ᠬ Худум бичик"))
    _, answer = session.last("SendMessage")
    check("Худум бичик" in answer.text and "Пришлите текст" in answer.text,
          "кнопка включает режим худум")
    for payload in ("гер", "ger", "ᡎᡄᠷ"):
        await dp.feed_update(bot, msg(payload))
        _, answer = session.last("SendMessage")
        check("<code>ᠭᠡᠷ</code>" in answer.text, f"{payload} → ᠭᠡᠷ в режиме худум")

    hudum_id = max_request_id(storage)
    row = await storage.get_request(hudum_id)
    check(row["target"] == "hudum" and row["hudum"] == "ᠭᠡᠷ", "результат худум сохраняется")
    await dp.feed_update(bot, cb(f"fb:up:{hudum_id}"))
    export = (await storage.export_csv()).decode("utf-8-sig")
    check("bot_hudum" in export and "ᠭᠡᠷ" in export, "оценку худум можно выгрузить с результатом")

    await dp.fsm.get_context(bot=bot, chat_id=CHAT.id, user_id=USER.id).clear()
    storage.close()
    storage.connect()
    await dp.feed_update(bot, msg("/mode"))
    _, answer = session.last("SendMessage")
    check("Худум бичик" in answer.text, "/mode читает выбранный режим из SQLite после перезапуска")
    await dp.feed_update(bot, msg("гер"))
    _, answer = session.last("SendMessage")
    check("<code>ᠭᠡᠷ</code>" in answer.text, "обычный текст после перезапуска идёт в худум")

    await dp.feed_update(bot, msg("/todo гер"))
    _, answer = session.last("SendMessage")
    todo_id = max_request_id(storage)
    buttons = [btn.callback_data for row in answer.reply_markup.inline_keyboard for btn in row]
    check(f"conv:hudum:{todo_id}" in buttons, "из результата тодо можно перейти в худум")
    await dp.feed_update(bot, cb(f"conv:hudum:{todo_id}"))
    _, answer = session.last("SendMessage")
    check("<code>ᠭᠡᠷ</code>" in answer.text, "кнопка под тодо использует готовое написание")
    await dp.feed_update(bot, msg("/mode"))
    _, answer = session.last("SendMessage")
    check("Тодо бичик" in answer.text, "разовая конвертация не меняет выбранный режим")

    await dp.feed_update(bot, msg("/hudum гер"))
    _, answer = session.last("SendMessage")
    check("<code>ᠭᠡᠷ</code>" in answer.text, "/hudum с текстом меняет режим и обрабатывает текст")
    await dp.feed_update(bot, msg("ᠭᠡᠷ"))
    _, answer = session.last("SendMessage")
    check("Входной текст — худум бичик." in answer.text
          and "<code>ᡎᡄᠷ</code>" in answer.text,
          "обычный текст худум автоматически перекладывается в тодо")
    await dp.feed_update(bot, msg("/mode"))
    _, answer = session.last("SendMessage")
    check("Худум бичик" in answer.text, "вход худум не меняет выбранный режим")
    from core import detect_script

    check(detect_script("ᠰᠠᠷ") == "todo"
          and detect_script("ᠭᠡᠷ᠂") == "hudum"
          and detect_script("гер ᠂") == "cyrillic",
          "детектор отличает буквы худум от общих букв и знаков")
    await dp.feed_update(bot, msg("/from_hudum ᠭᠡᠷ"))
    _, answer = session.last("SendMessage")
    check("<code>ᡎᡄᠷ</code>" in answer.text and "<code>ger</code>" in answer.text,
          "/from_hudum показывает тодо и латинское чтение")
    hudum_id = max_request_id(storage)
    reading_buttons = [b.callback_data for row in answer.reply_markup.inline_keyboard for b in row]
    check(reading_buttons == [f"hudum_read:latin:{hudum_id}"], "под текстом худума только кнопка латиницы")
    for old_target in ("khalkha", "kalmyk"):
        await dp.feed_update(bot, cb(f"hudum_read:{old_target}:{hudum_id}"))
        _, callback_answer = session.last("AnswerCallbackQuery")
        check("отключено" in callback_answer.text, f"прежняя кнопка {old_target} отключена")
    await dp.feed_update(bot, msg("/hudum_latin ᠮᠣᠩᠭᠣᠯ ᠪᠢᠴᠢᠭ ᠬᠦᠮᠦᠨ"))
    _, answer = session.last("SendMessage")
    check("<code>mongγol bičig kümün</code>" in answer.text,
          "латиница худума различает чтение q/k и γ/g")
    for old_command in ("hudum_khalkha", "hudum_kalmyk"):
        await dp.feed_update(bot, msg(f"/{old_command} ᠬᠦᠮᠦᠨ"))
        _, answer = session.last("SendMessage")
        check("Не знаю такой команды" in answer.text, f"команда /{old_command} отключена")
    await dp.feed_update(bot, msg("/khalkha_to_hudum Хүн хотоос ирсэн."))
    _, answer = session.last("SendMessage")
    check("<code>ᠬᠦᠮᠦᠨ ᠬᠣᠲᠠ\u180eᠠᠴᠠ ᠢᠷᠡᠭᠰᠡᠨ.</code>" in answer.text,
          "монгольская кириллица преобразуется в худум с суффиксами")
    await dp.feed_update(bot, msg("/khalkha_to_hudum фжфжффы"))
    _, answer = session.last("SendMessage")
    check("<code>фжфжффы</code>" in answer.text and answer.reply_markup is None,
          "неизвестное монгольское слово сохраняется без угадывания по буквам")
    await dp.feed_update(bot, msg("/translit"))
    check("inline_query" in dp.resolve_used_update_types(),
          "polling получает inline-запросы")
    for raw, expected in (
        ("нюдн", [("fix", "нүдн"), ("todo", "ᠨᡅᡑᡉᠨ"), ("hudum", "ᠨᠢᠳᠦ")]),
        ("<нюдн & кюн!>", [
            ("fix", "<нүдн & күн!>"), ("todo", "ᠨᡅᡑᡉᠨ ᡍᡉᡏᡉᠨ"), ("hudum", "ᠨᠢᠳᠦ ᠬᠥᠮᠦᠨ"),
        ]),
        ("нүдн", [("fix", "нүдн"), ("todo", "ᠨᡅᡑᡉᠨ"), ("hudum", "ᠨᠢᠳᠦ")]),
        ("   ", []),
        ("???", []),
        ("ger", [("todo", "ᡎᡄᠷ"), ("hudum", "ᠭᠡᠷ")]),
        ("ᡎᡄᠷ", [("hudum", "ᠭᠡᠷ")]),
        ("ᠭᠡᠷ", [("todo", "ᡎᡄᠷ")]),
    ):
        query = InlineQuery(id=str(_next_id()), from_user=USER, query=raw,
                            offset="", chat_type="group")
        await dp.feed_update(bot, Update(update_id=_next_id(), inline_query=query))
        name, answer = session.last()
        check(name == "AnswerInlineQuery" and answer.inline_query_id == query.id,
              f"inline: ответ в меню результатов для {raw!r}")
        results = answer.results if name == "AnswerInlineQuery" else []
        outputs = [(item.id, item.input_message_content.message_text) for item in results]
        check(outputs == expected
              and all(item.input_message_content.parse_mode is None for item in results),
              f"inline: варианты для {raw!r} в ожидаемом порядке и без разметки")

    print("\n4e. Тодо бичиг и латиница -> кириллица")
    from core import segmenter
    from core.to_cyrillic import to_cyrillic

    check(segmenter.segment("oron du takil") == [["oron", "du"], ["takil"]],
          "сегментатор: oron du — одно кириллическое слово, takil — отдельное")
    check(to_cyrillic("kele bēr") == "Келәр", f"kele bēr -> {to_cyrillic('kele bēr')}")
    check(to_cyrillic("üge igi") == to_cyrillic("ügeyigi") == "Үгиг",
          "üge igi и ügeyigi — одно и то же слово үгиг")
    check(to_cyrillic("kele-bēr") == to_cyrillic("kele bēr"),
          "дефис на входе — то же, что пробел")
    await dp.feed_update(bot, msg(translit_to_todo("xalimaq ulus")))
    _, m = session.last("SendMessage")
    check("Кириллица" in m.text and "Хальмг улс" in m.text,
          "тодо бичиг в режиме транслитерации: и транслитерация, и кириллица")
    row = await storage.get_request(max_request_id(storage))
    check(row["cyrillic"] == "Хальмг улс", "кириллица записана в базу")
    await dp.feed_update(bot, msg("xalimaq ulus"))
    _, m = session.last("SendMessage")
    check("Кириллица" in m.text and "Хальмг улс" in m.text and "Транслитерация:" not in m.text,
          "латиница: в ответе кириллица, без повтора транслитерации")

    print("\n5. Фидбэк: 👍")
    up_before = (await storage.stats())["up"]
    row = await storage.get_request(1)
    await dp.feed_update(bot, cb(f"fb:up:{row['id']}"))
    stats = await storage.stats()
    check(stats["up"] == up_before + 1, "палец вверх записан в базу")

    print("\n6. Фидбэк: 👎 и исправление")
    await dp.feed_update(bot, cb("fb:down:2"))
    _, m = session.last("SendMessage")
    check("правильный ответ" in m.text, "после 👎 бот просит правильный вариант")

    await dp.feed_update(bot, msg("xalimaq ulus"))
    _, m = session.last("SendMessage")
    check("исправление сохранил" in m.text, "исправление принято")
    stats = await storage.stats()
    check(stats["corrections"] == 1, "исправление лежит в базе")
    check(stats["down"] == 1, "минус записан")

    print("\n7. Исправление не перехватывает обычный текст дальше")
    await dp.feed_update(bot, msg("хальмг"))
    # режим на этот момент — «картинка» (его включили в п.4), поэтому
    # смотрим на последний вызов любого типа, а не только SendMessage
    name, m = session.last()
    body = getattr(m, "text", None) or getattr(m, "caption", None) or ""
    check("⏱" in body, f"следующее сообщение снова идёт в перевод ({name})")

    print("\n8. /cancel")
    await dp.feed_update(bot, cb("fb:down:1"))
    await dp.feed_update(bot, msg("/cancel"))
    _, m = session.last("SendMessage")
    check("Минус записан" in m.text, "/cancel выходит из ожидания исправления")

    print("\n9. Кнопка «→ Картинка» под готовым ответом")
    before = len(session.calls)
    await dp.feed_update(bot, cb("conv:image:1"))
    name, m = session.last()
    check(name in ("SendPhoto", "SendDocument"), "кнопка конвертации отдала картинку")
    check(len(session.calls) > before, "запрос действительно обработан")

    print("\n10. Админские команды")
    await dp.feed_update(bot, msg("/stats"))
    _, m = session.last("SendMessage")
    check("Статистика" in m.text, "/stats доступен админу")
    name, _ = None, None
    await dp.feed_update(bot, msg("/export corrections"))
    name, m = session.last()
    check(name == "SendDocument", "/export отдаёт CSV файлом")

    print("\n11. Мусор на входе")
    await dp.feed_update(bot, msg("12345"))
    _, m = session.last("SendMessage")
    check("Не удалось распознать" in m.text, "непонятный текст — понятная ошибка")

    await dp.feed_update(bot, msg("/nosuchcommand"))
    _, m = session.last("SendMessage")
    check("Не знаю такой команды" in m.text, "неизвестная команда не уходит в перевод")

    # тире в начале реплики: со всеми знаками строка начиналась с пробела,
    # и перенос по словам отдавал HarfBuzz пустую строку — картинка падала
    await dp.feed_update(bot, cb("set:set:punctuation:all"))
    await dp.feed_update(bot, msg("/image — Мендвт!\n— Сән, сән."))
    name, m = session.last()
    check(name in ("SendPhoto", "SendDocument"), "тире в начале реплики: картинка рисуется")
    from core import shaper
    from core.todo_image import DEFAULT_TODO_FONT
    check(shaper.fit_to_font("ᠠ🙂 € … ᠠ", DEFAULT_TODO_FONT) == "ᠠ   ᠁ ᠠ",
          "символов, которых нет в шрифте, на картинке нет: не квадратики")
    await dp.feed_update(bot, cb("set:reset:-"))
    # по умолчанию знаки снимаются — от «᠀᠀᠀» не остаётся ничего
    await dp.feed_update(bot, msg("/image ᠀᠀᠀"))
    _, m = session.last("SendMessage")
    check("Нечего нарисовать" in m.text, "одни знаки препинания — понятный отказ")

    # что бы ни упало после обработки (например, отправка в Telegram),
    # человек получает ответ, а не тишину
    real_render = formatting.render_result

    def broken_render(*args, **kwargs):
        raise RuntimeError("сбой для проверки")

    formatting.render_result = broken_render
    try:
        await dp.feed_update(bot, msg("/translit хальмг улс"))
    except RuntimeError:
        pass
    finally:
        formatting.render_result = real_render
    _, m = session.last("SendMessage")
    check("Что-то пошло не так" in m.text, "сбой вне обработки текста — бот всё равно отвечает")

    print("\n12. Фото → текст")
    await _check_ocr(dp, bot, session, storage)

    storage.close()
    await bot.session.close()

    print()
    if check.failed:
        print(f"❌ провалено проверок: {check.failed}")
        sys.exit(1)
    print("✅ все проверки прошли")


async def _check_ocr(dp, bot, session, storage):
    import difflib

    from PIL import Image

    import core
    from core import ocr

    try:
        ocr.warmup()
    except ocr.OcrUnavailable as exc:
        check(False, f"распознавание фото доступно ({exc})")
        return

    # фото — картинка, которую рисует сам бот: круговой тест текст -> фото -> текст
    sample = core.process("Һурвн сарин туршарт иим эрт босад йовхла, ноха хуцад", "image")
    png = sample.pages[0][0].getvalue()
    session.files["ph1"] = png
    before = len(session.calls)
    await dp.feed_update(bot, Update(update_id=_next_id(), message=photo_message("ph1", png)))
    sent = [name for name, _ in session.calls[before:]]
    name, m = session.last()
    body = getattr(m, "caption", None) or getattr(m, "text", None) or ""
    check("GetFile" in sent, "бот скачал присланное фото")
    check("SendPhoto" in sent or "SendDocument" in sent, "пришла картинка с рамками столбцов")
    check("Транслитерация" in body and "Тодо бичик" in body, "в ответе транслитерация и тодо бичиг")
    buttons = [b.text for row in m.reply_markup.inline_keyboard for b in row] if m.reply_markup else []
    check("👍" in buttons, "под ответом есть 👍/👎")

    with storage._lock:
        row = dict(storage._conn.execute("SELECT * FROM requests ORDER BY id DESC LIMIT 1").fetchone())
    check(row["target"] == "ocr" and row["input_text"] == "photo:ph1", "запрос записан в базу как ocr с file_id")
    check("→ Худум бичик" in buttons, "под распознанным фото есть переход в худум")
    await dp.feed_update(bot, cb(f"conv:hudum:{row['id']}"))
    converted = await storage.get_request(max_request_id(storage))
    check(converted["input_text"] == row["todo"] and bool(converted["hudum"]),
          "переход в худум использует текст с фото")
    # по умолчанию знаков нет ни на картинке, ни в распознанном тексте
    got = (row["todo"] or "").replace("\n", " ")
    ratio = difflib.SequenceMatcher(None, sample.todo, got).ratio()
    check(ratio > 0.95, f"распознанный текст совпадает с нарисованным ({ratio:.1%})")

    from core.shaper import render_line
    from core.todo_image import DEFAULT_TODO_FONT

    hudum_text = "ᠮᠣᠩᠭᠣᠯ ᠪᠢᠴᠢᠭ ᠰᠤᠷᠬᠤ"
    hudum_image = render_line(hudum_text, DEFAULT_TODO_FONT, 48,
                              (0, 0, 0, 255), (255, 255, 255, 255))
    buffer = io.BytesIO()
    hudum_image.transpose(Image.Transpose.ROTATE_270).save(buffer, "PNG")
    hudum_photo = buffer.getvalue()
    session.files["hudum_photo"] = hudum_photo
    await dp.feed_update(bot, Update(update_id=_next_id(), message=photo_message("hudum_photo", hudum_photo)))
    _, m = session.last()
    row = await storage.get_request(max_request_id(storage))
    check(row["input_text"] == "photo:hudum_photo" and bool(row["hudum"]) and row["todo"] is None,
          "автоопределение распознаёт и сохраняет худум с обычного фото")
    buttons = [b.text for row in m.reply_markup.inline_keyboard for b in row] if m.reply_markup else []
    check("→ Худум бичик" not in buttons, "под худумом не предлагается переход в худум")
    body = getattr(m, "caption", None) or getattr(m, "text", None) or ""
    check("Латиница худума" in body and "→ Латиница худума" in buttons
          and "→ Халхасская кириллица" not in buttons and "→ По-калмыцки" not in buttons,
          "в ответе на худум OCR сохранена только кнопка латиницы")
    await dp.feed_update(bot, cb(f"hudum_read:latin:{row['id']}"))
    _, answer = session.last("SendMessage")
    check("Латиница худума" in answer.text and "mongγol" in answer.text,
          "кнопка под фото читает сохранённый результат OCR")

    framed = ocr.recognize(png, overlay=False, punctuation="frame")
    check(framed.todo.startswith("\u1800") and framed.todo.endswith("\u1805"),
          "распознанное фото: бирга и четыре точки по настройке")
    check("\u1800" not in framed.translit and framed.translit.endswith("."),
          "в транслитерации бирги нет, четыре точки — точка")
    # бирга в начале текста читается как «и» — отбрасывается, но только одиночная ᡅ перед пробелом
    check(ocr.drop_leading_birga(["ᡅ ᠠᠯ", "ᡅ ᠠ"]) == ["ᠠᠯ", "ᡅ ᠠ"], "бирга: одиночная «и» в начале первого столбца снята")
    check(ocr.drop_leading_birga(["ᡅ\u1843 ᠠ"]) == ["ᡅ\u1843 ᠠ"] and ocr.drop_leading_birga(["ᡅᠠ"]) == ["ᡅᠠ"],
          "бирга: долгое «ī» и слово на «и» не трогаются")
    # потолок по пикселям — по заголовку, до распаковки: маленький файл с огромным разрешением
    huge = io.BytesIO()
    Image.new("1", (8000, 8000)).save(huge, format="PNG")
    try:
        ocr.open_image(huge.getvalue())
        rejected = False
    except ocr.OcrError as exc:
        rejected = "слишком большое разрешение" in str(exc)
    check(len(huge.getvalue()) < 1024 * 1024 and rejected, "картинка в 64 Мп отклонена по заголовку, файл при этом маленький")
    # форматы: только PNG/JPEG/WebP (EPS при чтении зовёт Ghostscript, остальное — лишние разборщики)
    def _opens(fmt):
        b = io.BytesIO()
        Image.new("RGB", (32, 32), "white").save(b, format=fmt)
        try:
            ocr.check_image_size(b.getvalue())
            return True
        except ocr.OcrError:
            return False
    check(all(_opens(f) for f in ("PNG", "JPEG", "WEBP")), "форматы PNG/JPEG/WebP проходят проверку")
    check(not any(_opens(f) for f in ("BMP", "GIF", "TIFF", "ICO", "PPM", "PCX", "TGA", "SGI", "DDS")),
          "остальные форматы (BMP, GIF, TIFF и др.) отклоняются по заголовку")
    check_eps = b"%!PS-Adobe-3.0 EPSF-3.0\n%%BoundingBox: 0 0 100 100\n%%EndComments\nshowpage\n"
    try:
        ocr.check_image_size(check_eps)
        eps_rejected = False
    except ocr.OcrError:
        eps_rejected = True
    check(eps_rejected, "EPS отклоняется до чтения (Ghostscript не вызывается)")
    check(ocr.to_translit("ᡍᡄᠯᡄ\u202fᡋᡄᡃᠷ") == "kele bēr",
          "в транслитерации распознанного текста узкий пробел — пробел, не дефис")
    from PIL import Image as _Image, ImageDraw as _Draw
    for rot in (180, 90):
        buf = io.BytesIO(); _Image.open(io.BytesIO(png)).rotate(rot, expand=True).save(buf, "PNG")
        got = ocr.recognize(buf.getvalue(), overlay=False).todo.replace("\n", " ")
        ratio = difflib.SequenceMatcher(None, sample.todo, got).ratio()
        check(ratio > 0.95, f"фото, повёрнутое на {rot}°, читается после поворота ({ratio:.1%})")
    # Песенник: над текстом песни ряды цифровых нот — они не должны попасть в текст
    text_im = _Image.open(io.BytesIO(png)).convert("RGB")
    digit_h = max(24, text_im.width // 40)
    score = _Image.new("RGB", (text_im.width, digit_h * 12), "white")
    d = _Draw.Draw(score)
    for k in range(3):
        y = digit_h + k * 4 * digit_h
        for j, ch in enumerate("5536023235650613"):
            d.text((digit_h // 2 + j * text_im.width // 17, y), ch, fill="black", font=ocr._font(digit_h))
    song = _Image.new("RGB", (text_im.width, score.height + text_im.height), "white")
    song.paste(score, (0, 0)); song.paste(text_im, (0, score.height))
    buf = io.BytesIO(); song.save(buf, "PNG")
    got = ocr.recognize(buf.getvalue(), overlay=False).todo.replace("\n", " ")
    ratio = difflib.SequenceMatcher(None, sample.todo, got).ratio()
    check(ratio > 0.95, f"страница песенника: ноты над текстом в текст не попадают ({ratio:.1%})")
    check(ocr._margin_columns([(0, 0, 30, 400), (40, 0, 70, 380), (80, 0, 110, 420), (90, 600, 100, 620)])
          == [False, False, False, True], "короткий «столбец» ниже всего текста (номер страницы) отбрасывается")
    # Плакат: слева белый текст на синем, справа синий на светлом — одна полярность на весь кадр читала половину
    import numpy as np
    _a, _b = core.process("Һурвн сарин сар", "image"), core.process("хойр жилин эргцд", "image")
    _A = np.asarray(_Image.open(_a.pages[0][0]).convert("L"), dtype=float) / 255
    _B = np.asarray(_Image.open(_b.pages[0][0]).convert("L"), dtype=float) / 255
    _h = max(_A.shape[0], _B.shape[0])
    _A, _B = (np.pad(X, ((0, _h - X.shape[0]), (0, 0)), constant_values=1) for X in (_A, _B))
    _blue, _light = np.array([60, 90, 200.]), np.array([225, 230, 245.])
    _poster = np.concatenate([(1 - _A)[..., None] * 255 + _A[..., None] * _blue,
                              _B[..., None] * _light + (1 - _B)[..., None] * _blue], 1).astype(np.uint8)
    buf = io.BytesIO(); _Image.fromarray(_poster).save(buf, "PNG")
    got = ocr.recognize(buf.getvalue(), overlay=False).todo.replace("\n", " ")
    ratio = difflib.SequenceMatcher(None, _a.todo + " " + _b.todo, got).ratio()
    check(ratio > 0.9, f"плакат с текстом двух полярностей читается целиком ({ratio:.1%})")
    check(len(framed.cyrillic_columns) == len(framed.columns) and framed.cyrillic.strip(),
          "распознанное фото: кириллица по строке на столбец")
    from core.broken_words import join_broken_words
    from core.translit_todo import translit_to_todo as _t2t
    from core.translit_todo import normalize_yi

    check(ocr.to_translit(normalize_yi(_t2t("xoišidu baixu züil dalai ügei"))) == "xoyišidu bayixu züyil dalai ügei",
          "дифтонг внутри слова пишется через y (xoišidu -> xoyišidu), в конце слова — нет (dalai)")
    check(ocr.to_translit(normalize_yi(_t2t("üge-in ken-igi tere-yigi inu"))) == "üge yin ken yigi tere yigi inu",
          "отдельное окончание in, igi -> yin, yigi; inu не трогается")
    from core.translit_todo import fix_misreads
    check(ocr.to_translit(fix_misreads("ᠯᡇᡎᡃᠠ ᡑᠠᠷᡃᠠ ᠨᡇᡐᡇᡎᡅᡅᠠ") + " " + _t2t("γaria")) == "luγā darā nutugiyin γaria",
          "долгота после согласной переносится за гласную (dar:a -> darā), -iia -> -iyin")
    check(ocr.to_translit(fix_misreads(_t2t("bürotaln bosu bülēn bolǰi büli zorigiyn"))) == "borotala bosu bülēn bolǰi büli zorigiyn",
          "конечная n после согласной -> a; o/ü после b по остальным гласным слова, при равенстве — как прочитано")
    _junk = _t2t("bi q ger-tü l ü dm-ni")
    check(ocr.to_translit(ocr.tidy(_junk)) == "bi ger tü ü ni",
          "«слова» без гласной (мусор от скобок, цифр, латиницы) убираются, короткие слова остаются")
    import numpy as _np
    from core.page_layout import split_stacked

    def _col(x, *spans):                     # столбец из кусков (y0, y1) толщиной 40 px
        return [((slice(y0, y1), slice(x, x + 40)), _np.ones((y1 - y0, 40), bool)) for y0, y1 in spans]
    full = _col(0, (0, 1000))
    a1, a2 = _col(50, (0, 400), (700, 1000)), _col(100, (0, 450), (680, 1000))
    order = [(c[0][0][1].start, c[0][0][0].start) for c in split_stacked([full, a1, a2], 1)]
    check(order == [(0, 0), (50, 0), (100, 0), (50, 700), (100, 680)],
          "два блока друг над другом: сначала верхний слева направо, потом нижний; сплошной столбец не режется")
    check(ocr.to_translit(join_broken_words(_t2t("örgöǰi-kü ged-eq"))) == "örgöǰikü gedeq",
          "разрыв пера внутри слова склеивается: örgöǰi kü -> örgöǰikü, ged eq -> gedeq")
    check(ocr.to_translit(join_broken_words(_t2t("erdeni-dü nutuq tu"))) == "erdeni dü nutuq tu",
          "настоящие отдельные слова не склеиваются: erdeni dü, nutuq tu")
    def _tight(t):   # как будто у каждого узкого пробела на картинке нет просвета
        return [ch == "\u202f" for ch in t]
    broken = _t2t("köüked-iain d-uu kelled-eq")
    check(ocr.to_translit(join_broken_words(broken, _tight(broken))) == "köükediain duu kelledeq",
          "отрыв пера без слитного слова в корпусе: köüked iain, d uu, kelled eq склеиваются")
    check(ocr.to_translit(join_broken_words(broken)) == "köüked iain d uu kelled eq",
          "...но только если на картинке в этом месте нет просвета")
    middle = _t2t("mori-d-ēn bi-d-ü mend-ü")
    check(ocr.to_translit(join_broken_words(middle, _tight(middle))) == "mori dēn bi dü mendü",
          "обрывок посередине уходит к частотному слову (mori dēn, не morid ēn); mend ü -> mendü")
    rare = _t2t("dobuyin-ni kele-bēr")
    check(ocr.to_translit(join_broken_words(rare, _tight(rare))) == "dobuyin ni kele bēr",
          "редкая основа перед частым суффиксом не склеивается и без просвета")
    longs = _t2t("baqta-:qsan tālarxa-:d")
    check(ocr.to_translit(join_broken_words(longs)) == "baqtāqsan tālarxād",
          "пробел перед знаком долготы убирается всегда: baqta :qsan -> baqtāqsan")
    faint = _t2t("kü-ndüdkel dömü-rgeǰi dobuyin-ni kele-bēr")
    check(ocr.to_translit(join_broken_words(faint, [False] * len(faint))) == "kündüdkel dömürgeǰi dobuyin ni kele bēr",
          "узкий пробел с просветом (бледный штрих на мелком скане) склеивается с бóльшим запасом языковой модели")
    check(ocr.to_translit(fix_misreads(_t2t("barixu büii?"))) == "barixu büi?", "«?!», прочитанное как i: büii? -> büi?")
    check(ocr._junk_column("ᠷᡆᡆᡏᠯ ᡆᡆ", [0.5, 0.7, 0.6, 0.9, 0.4, 0.3, 0.6, 0.7])
          and not ocr._junk_column("ᠷᡆᡆᡏᠯ ᡆᡆ", [0.99, 0.7, 0.6, 0.99, 0.95, 1.0, 0.98, 0.97]),
          "столбец, где модель почти ни в чём не уверена (край книги, корешок, размытое), отбрасывается")
    _kept = [(0, 0, 30, 400), (40, 0, 70, 380), (80, 0, 110, 420)]
    _unread = ocr._unreadable_boxes(
        ["ᡍᡆ ᠷᠠ", "ᡍᡆ ᠷᠠ", "ᡍᡆ ᠷᠠ", "ᡆᠯᡅᠨ ᡏᡆᡅ ᠴᡆᠷᡆ", "ᡆᠯᡅᠨ ᡏᡆᡅ ᠴᡆᠷᡆ", "ᠷᡆᠷ"],
        _kept + [(120, 0, 148, 390), (-40, 0, 300, 1200), (160, 0, 170, 20)],
        [True, True, True, False, False, False])
    check(_unread == [(120, 0, 148, 390)],
          "размытым считается отброшенный столбец размером с соседние, а не край книги или номер страницы")
    check([formatting.columns_word(n) for n in (1, 2, 5, 11, 22)]
          == ["1 столбец", "2 столбца", "5 столбцов", "11 столбцов", "22 столбца"], "склонение «столбец»")
    _res = ocr.OcrResult(columns=["ᡍᡆ"], translit_columns=["xo"], unreadable=2)
    check("Не разобрал 2 столбца" in formatting.render_ocr(_res, False)[-1],
          "в ответе говорится, сколько столбцов размыто и не попало в текст")

    # Цвет: раньше картинка переводилась в серое, а фоном считалось «то, что
    # темнее 128 по краю». Жёлтое на оранжевом давало ореолы вместо букв,
    # чёрное на синем — перевёрнутую маску, красное на зелёном — пустоту.
    failed = []
    for fg, bg in (("yellow", "orange"), ("black", "blue"), ("red", "green"),
                   ("white", "black"), ("black", "transparent")):
        pic = core.process("Һурвн сарин туршарт иим эрт босад", "image", core.ImageOptions(fg=fg, bg=bg))
        try:
            r = ocr.recognize(pic.pages[0][0].getvalue(), overlay=False)
            got = r.todo.replace("\n", " ")
        except ocr.OcrError:
            got = ""
        if difflib.SequenceMatcher(None, pic.todo, got).ratio() < 0.95:
            failed.append(f"{fg} на {bg}")
    check(not failed, "цветные картинки и прозрачный фон читаются" + (f" (не прочитались: {failed})" if failed else ""))

    # Надпись на предмете: светлая табличка посреди тёмной пёстрой ткани. Без
    # поиска таблички фон шёл за чернила, а сама табличка — за стол вокруг
    # страницы, и надпись пропадала вместе с ней.
    from PIL import Image
    import numpy as np
    pic = core.process("Һурвн сарин", "image")
    plate = Image.open(pic.pages[0][0]).convert("RGB")
    rng = np.random.default_rng(0)
    cloth = (rng.random((plate.height * 3, plate.width * 5)) < 0.5) * 90 + 20
    photo = Image.fromarray(np.repeat(cloth[..., None], 3, 2).astype(np.uint8))
    photo.paste(plate, (2 * plate.width, plate.height))
    buf = io.BytesIO(); photo.save(buf, "PNG")
    try:
        got = ocr.recognize(buf.getvalue(), overlay=False).todo.replace("\n", " ")
    except ocr.OcrError:
        got = ""
    ratio = difflib.SequenceMatcher(None, pic.todo, got).ratio()
    check(ratio > 0.95, f"табличка на пёстром фоне читается без обрезки ({ratio:.1%})")

    before = len(session.calls)
    reply = Message(message_id=_next_id(), date=datetime.now(timezone.utc), chat=CHAT,
                    from_user=USER, text="/ocr", reply_to_message=photo_message("ph1", png))
    await dp.feed_update(bot, Update(update_id=_next_id(), message=reply))
    check(any(n == "GetFile" for n, _ in session.calls[before:]), "/ocr ответом на фото распознаёт его")

    await dp.feed_update(bot, msg("/ocr"))
    _, m = session.last("SendMessage")
    check("Фото → текст" in m.text, "/ocr без фото объясняет, что прислать")

    check("Определяю письмо на фото автоматически" in m.text, "OCR по умолчанию определяет письмо")

    from unittest.mock import patch

    await dp.feed_update(bot, cb("set:pick:ocr_script"))
    _, menu = session.last("EditMessageText")
    buttons = {btn.callback_data: btn.text for row in menu.reply_markup.inline_keyboard for btn in row}
    check(buttons.get("set:set:ocr_script:auto") == "Автоматически ✓"
          and buttons.get("set:set:ocr_script:todo") == "Тодо бичик"
          and buttons.get("set:set:ocr_script:hudum") == "Худум бичик", "в /settings можно выбрать письмо на фото")
    await dp.feed_update(bot, cb("set:set:ocr_script:hudum"))
    await dp.feed_update(bot, msg("/ocr"))
    _, m = session.last("SendMessage")
    check("Сейчас распознаю <b>Худум бичик</b>" in m.text, "/ocr показывает выбранный худум")

    short_hudum = (["ᠮᠣᠩᠭᠣᠯ"], 0.96, 6, {"angle": 0, "flip_gain": -0.5})
    with patch("core.ocr._read_page", return_value=short_hudum) as read_page:
        result = ocr.recognize(png, overlay=False, script="hudum")
    check(read_page.call_count == 1 and result.hudum == "ᠮᠣᠩᠭᠣᠯ",
          "короткая надпись худум с уверенной ориентацией читается за один проход")

    with patch("core.ocr._read_page", side_effect=[None, None, short_hudum, None]):
        result = ocr.recognize(png, overlay=False, script="hudum")
    check(result.hudum == "ᠮᠣᠩᠭᠣᠯ" and "поворот" in result.steps_ms,
          "короткая надпись худум принимается и после поворота")

    mock_result = ocr.OcrResult(columns=["ᠮᠣᠩᠭᠣᠯ"], translit_columns=[], script="hudum")
    with patch("core.ocr.recognize", return_value=mock_result) as recognize:
        await dp.feed_update(bot, Update(update_id=_next_id(), message=photo_message("ph1", png)))
    _, m = session.last("SendMessage")
    row = await storage.get_request(max_request_id(storage))
    check(recognize.call_args.kwargs.get("script") == "hudum"
          and "Худум бичик:" in m.text and "ᠮᠣᠩᠭᠣᠯ" in m.text
          and row["hudum"] == "ᠮᠣᠩᠭᠣᠯ" and row["todo"] is None,
          "обычное фото отправляется в худум OCR и ответ сохраняется как худум")
    await dp.feed_update(bot, cb("set:set:ocr_script:todo"))
    with patch("core.ocr.recognize", return_value=ocr.OcrResult(columns=["ᡐᡆᡑᡆ"], translit_columns=[])) as recognize:
        await dp.feed_update(bot, Update(update_id=_next_id(), message=photo_message("ph1", png)))
    check(recognize.call_args.kwargs.get("script") == "todo", "ручное тодо имеет приоритет над автоопределением")

    await dp.feed_update(bot, cb("set:reset:-"))
    await dp.feed_update(bot, msg("/ocr"))
    _, m = session.last("SendMessage")
    check("Определяю письмо на фото автоматически" in m.text, "сброс настроек возвращает автоопределение")

    unsure = ocr.OcrResult(columns=["ᠮᠣᠩᠭᠣᠯ"], translit_columns=[], script="hudum", script_uncertain=True)
    with patch("core.ocr.recognize", return_value=unsure) as recognize:
        await dp.feed_update(bot, Update(update_id=_next_id(), message=photo_message("ph1", png)))
    _, m = session.last("SendMessage")
    check(recognize.call_args.kwargs.get("script") == "auto" and "Письмо определено неуверенно" in m.text,
          "автоопределение предупреждает о неоднозначном выборе письма")

    await dp.feed_update(bot, doc_msg("d1", "book.pdf", "application/pdf"))
    _, m = session.last("SendMessage")
    check("PDF" in m.text, "PDF — понятный отказ")

    blank = Image.new("L", (800, 600), 255)
    buf = io.BytesIO()
    blank.save(buf, "PNG")
    session.files["ph2"] = buf.getvalue()
    await dp.feed_update(bot, Update(update_id=_next_id(), message=photo_message("ph2", buf.getvalue())))
    _, m = session.last("SendMessage")
    check("Не нашёл" in m.text or "Не разобрал" in m.text, "пустая картинка — понятная ошибка")


    print("\nРусский текст в калмыцком боте")
    from core import language_check

    for phrase, kind in [
        ("Как дела?", "russian"),
        ("Моя семья в Элисте, сейчас я учусь в Москве", "russian"),
        ("Александр", "name"),
        ("Хальмг келн", "kalmyk"),
        ("Мини нерн Бадм, би арвхн тавн настав", "kalmyk"),
        ("Бадмин Үкрчә", "kalmyk"),
        ("сяян хяяхч", "kalmyk"),
    ]:
        got = language_check.check(phrase).kind
        check(got == kind, f"«{phrase}» -> {kind} (получилось {got})")

    await dp.feed_update(bot, msg("/translit"))
    await dp.feed_update(bot, msg("Привет, как дела?"))
    _, m = session.last("SendMessage")
    check("не на калмыцком языке" in m.text and "kergtya.org" in m.text and "@halmg_mt_bot" in m.text,
          "русская фраза: в ответе предупреждение, сайт и @halmg_mt_bot")
    check("privet" in m.text, "русская фраза читается правилами, а не калмыцкой моделью")
    await dp.feed_update(bot, msg("Джамал"))
    _, m = session.last("SendMessage")
    check("ǰamal" in m.text, "Джамал -> ǰamal")
    import core as _core
    r = _core.process("Привет, как дела?", _core.TARGET_IMAGE, _core.ImageOptions(font="clear"))
    check(r.font_switched and r.pages, "русский текст + шрифт Оргаева: картинка классическим шрифтом")
    r = _core.process("хальмг келн", _core.TARGET_IMAGE, _core.ImageOptions(font="clear"))
    check(not r.font_switched, "калмыцкий текст: шрифт Оргаева остаётся")
    await dp.feed_update(bot, msg("Хальмг улс"))
    _, m = session.last("SendMessage")
    check("не на калмыцком языке" not in m.text, "калмыцкий текст: предупреждения нет")


if __name__ == "__main__":
    asyncio.run(main())
