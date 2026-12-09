# -*- coding: utf-8 -*-
"""
Точка входа. Запуск:  python -m bot.main

Режим — long polling: не нужен ни домен, ни сертификат, бот сам ходит за
апдейтами. Для хостинга этого достаточно; если когда-нибудь понадобится
webhook, менять придётся только эту функцию, хэндлеры останутся как есть.
"""

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage, SimpleEventIsolation
from aiogram.types import BotCommand, MenuButtonWebApp, WebAppInfo

from . import texts
from .config import Config
from .handlers import build_router
from .storage import Storage

log = logging.getLogger("todorxoi")

COMMANDS = [
    BotCommand(command=name, description=description)
    for name, description in texts.COMMANDS.items()
]


def setup_logging(level: str) -> None:
    logging.basicConfig(
        level=getattr(logging, level, logging.INFO),
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        stream=sys.stdout,
    )
    logging.getLogger("aiogram.event").setLevel(logging.WARNING)


async def _warmup() -> None:
    """Прогреваем модель заранее: иначе первый же пользователь будет ждать
    загрузку чекпойнта (несколько секунд) прямо в чате."""
    from core.transliterate import model_info, warmup

    try:
        await asyncio.to_thread(warmup)
        log.info("модель прогрета: %s", model_info())
    except Exception:
        log.exception("прогрев модели не удался — бот продолжит работу")

    # словарь для текста без калмыцких букв (~35 МБ, ~1 с на загрузку)
    from core import fix_letters

    try:
        fixer = await asyncio.to_thread(fix_letters.get_fixer)
        log.info("словарь калмыцких букв готов: %d слов", len(fixer.freq))
    except Exception:
        log.exception("словарь калмыцких букв не загрузился — бот продолжит работу")

    # тодо бичиг/транслитерация -> кириллица: сегментатор и обратная модель
    from core import to_cyrillic

    try:
        info = await asyncio.to_thread(to_cyrillic.warmup)
        log.info("перевод в кириллицу готов: %s", info)
    except Exception:
        log.exception("модели кириллицы не загрузились — ответы будут без кириллицы")

    # Распознавание фото — отдельная модель и отдельные зависимости
    # (onnxruntime, scipy). Если их нет, бот работает, фото не читает.
    from core import ocr

    try:
        info = await asyncio.to_thread(ocr.warmup)
        log.info("распознавание фото готово: %s", info)
    except ocr.OcrUnavailable as exc:
        log.warning("распознавание фото недоступно: %s — текстовые режимы работают", exc)
    except Exception:
        log.exception("прогрев распознавания фото не удался — бот продолжит работу")


def _check_shaping() -> None:
    """Монгольское письмо курсивное: формы букв выбирает движок раскладки
    (HarfBuzz через Raqm). Без Raqm Pillow молча рисует изолированные формы —
    картинка выходит нечитаемой. Проверяем на старте, а не когда первый
    пользователь получит несвязный набор букв."""
    from core.todo_image import SHAPING_OK, shaping_status

    if SHAPING_OK:
        log.info("рендер картинок: %s", shaping_status())
    else:
        log.warning("КАРТИНКИ БУДУТ НЕПРАВИЛЬНЫМИ: %s", shaping_status())
        log.warning(
            "Починить: pip install -r requirements.txt — нужны uharfbuzz и "
            "freetype-py, они не зависят от сборки Pillow и работают в любом "
            "окружении. До починки бот рисует картинки, но помечает их "
            "предупреждением; STRICT_SHAPING=1 выключает такой рендер совсем. "
            "Режимы /translit и /todo не затронуты."
        )


async def main() -> None:
    config = Config.from_env()
    setup_logging(config.log_level)
    config.validate()
    _check_shaping()

    storage = Storage(config.db_path, config.jsonl_path)
    storage.connect()

    bot = Bot(
        token=config.bot_token,
        # превью ссылки на канал под /start и /help — лишняя карточка на пол-экрана
        default=DefaultBotProperties(
            parse_mode=ParseMode.HTML, link_preview_is_disabled=True
        ),
    )
    dp = Dispatcher(storage=MemoryStorage(), events_isolation=SimpleEventIsolation())
    dp["storage"] = storage
    dp["config"] = config
    dp.include_router(build_router())

    if config.warmup:
        await _warmup()

    # мини-приложение «Джангар»: страницу раздаёт сам бот (хостинг выставляет порт наружу по https)
    from . import webapp

    web_runner = await webapp.start(config.webapp_port) if config.webapp_port else None

    await bot.set_my_commands(COMMANDS)
    if config.jangar_url and config.jangar_menu_button:
        # кнопка рядом с полем ввода открывает «Джангар»; команды остаются в меню «/»
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(text=texts.BTN_JANGAR_MENU, web_app=WebAppInfo(url=config.jangar_url))
        )
    me = await bot.get_me()
    log.info("бот запущен: @%s", me.username)

    try:
        # старые накопившиеся апдейты после долгого простоя не нужны
        await bot.delete_webhook(drop_pending_updates=True)
        await dp.start_polling(bot)
    finally:
        if web_runner:
            await web_runner.cleanup()
        storage.close()
        await bot.session.close()
        log.info("бот остановлен")


def run() -> None:
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        pass


if __name__ == "__main__":
    run()
