# -*- coding: utf-8 -*-
"""Обработка текста в выбранном режиме.

Тяжёлая часть (модель + рендер) уезжает в поток через asyncio.to_thread,
иначе один длинный запрос подвесил бы всех остальных пользователей.
"""

import asyncio
import json
import logging
import re

from aiogram import F, Router
from aiogram.enums import ChatAction
from aiogram.exceptions import TelegramBadRequest, TelegramRetryAfter
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import BufferedInputFile, CallbackQuery, Message

import core
from core.translit_todo import SCRIPT_HUDUM

from .. import context, formatting, keyboards, texts
from ..config import Config
from ..state import MODES, get_mode
from ..storage import Storage
from .hudum import answer_from_hudum
from .settings import load_fix_letters, load_options, load_punctuation, load_show_time

log = logging.getLogger(__name__)
router = Router(name="translate")

# соотношение сторон, после которого Telegram уже не примет картинку как фото
_PHOTO_MAX_RATIO = 19


async def handle_text(
    message: Message,
    text: str,
    target: str,
    storage: Storage,
    config: Config,
    user=None,
) -> None:
    """Общая точка: посчитать, записать в БД, ответить с кнопками.

    user передаётся явно, когда запрос пришёл нажатием inline-кнопки:
    у message в этом случае from_user — сам бот, а не человек."""
    if target == "context":
        sender = user or message.from_user
        body, keyboard = await asyncio.to_thread(context.response, text, sender.id if sender else 0)
        await message.answer(body, reply_markup=keyboard)
        return

    action = ChatAction.UPLOAD_PHOTO if target == core.TARGET_IMAGE else ChatAction.TYPING
    await message.bot.send_chat_action(message.chat.id, action)

    user = user or message.from_user
    base = {
        "user_id": user.id if user else None,
        "username": user.username if user else None,
        "chat_id": message.chat.id,
        "target": target,
        "input_text": text,
    }

    options = None
    if target == core.TARGET_IMAGE and user:
        options = await load_options(storage, user.id)
    fix_letters = bool(user) and await load_fix_letters(storage, user.id)
    punctuation = (
        await load_punctuation(storage, user.id) if user else core.DEFAULT_PUNCT
    )

    try:
        res = await asyncio.to_thread(
            core.process, text, target, options, fix_letters, punctuation
        )
    except core.PipelineError as exc:
        await storage.save_request(ok=False, error=str(exc), **base)
        await message.answer(f"⚠️ {exc}")
        return
    except Exception:
        log.exception("сбой обработки: target=%s text=%r", target, text[:80])
        await storage.save_request(ok=False, error="internal", **base)
        await message.answer(texts.ERROR_GENERIC)
        return

    request_id = await storage.save_request(
        source_script=res.source_script,
        translit=res.translit,
        todo=res.todo,
        hudum=res.hudum,
        cyrillic=res.cyrillic,
        elapsed_ms=res.elapsed_ms,
        steps=res.steps_ms,
        ok=True,
        letters=_letters_log(res, fix_letters),
        **base,
    )

    with_feedback = target != core.TARGET_TRANSLIT or config.feedback_on_translit
    markup = keyboards.result_keyboard(request_id, target, with_feedback, with_readings=bool(res.hudum))

    show_time = await load_show_time(storage, user.id) if user else True
    if target == core.TARGET_IMAGE:
        await _send_image(message, res, markup, show_time)
    else:
        reply = formatting.render_result(res, show_time)
        if target == core.TARGET_HUDUM and len(reply) > formatting.MESSAGE_LIMIT:
            await message.answer_document(
                BufferedInputFile(res.text_output.encode("utf-8"), filename="hudum.txt"),
                caption=texts.HUDUM_TITLE,
                reply_markup=markup,
            )
        else:
            await message.answer(reply, reply_markup=markup)


def _letters_log(res, enabled: bool):
    """Что записать в БД про калмыцкие буквы: по этим записям потом
    калибруются пороги core/fix_letters.py на настоящих запросах."""
    if res.target == core.TARGET_FIX:
        # исправленный текст нужен кнопкам «→ Транслитерация» и т.д.
        return {"enabled": True, "flag": res.letters_flag, "fixes": res.letter_fixes,
                "text": res.fixed_text}
    if not (res.letters_flag or res.letter_fixes):
        return None
    return {"enabled": enabled, "flag": res.letters_flag, "fixes": res.letter_fixes}


async def _send_image(message: Message, res, markup, show_time: bool = True) -> None:
    """Отправляет листы картинки по порядку.

    Длинный текст в одну картинку не влезает — рендер режет его на листы
    (см. render_todo_pages). Шлём их отдельными сообщениями, подписывая
    «лист N из M»: альбомом нельзя, к альбому не прицепишь кнопки, а
    подпись у него общая. Кнопки 👍/👎 — под последним листом, они
    относятся ко всему ответу.
    """
    total = len(res.pages)
    for number, (buf, size) in enumerate(res.pages, start=1):
        last = number == total
        photo = BufferedInputFile(
            buf.getvalue(),
            filename=f"todo_bichig_{number}.png" if total > 1 else "todo_bichig.png",
        )
        caption = formatting.render_caption(
            res, page=number, pages=total, show_time=show_time
        )
        w, h = size or (0, 0)
        too_thin = h and (max(w, h) / max(1, min(w, h))) > _PHOTO_MAX_RATIO
        # Прозрачный фон обязан уехать документом: фото Telegram пережимает в
        # JPEG, а там прозрачности нет — она станет чёрным прямоугольником,
        # то есть ровно то, ради чего человек её включал, и потеряется.
        # Очень вытянутую картинку Telegram как фото просто не примет.
        send = (
            message.answer_document
            if (res.transparent or too_thin)
            else message.answer_photo
        )
        kwargs = {"caption": caption, "reply_markup": markup if last else None}
        try:
            await _send_patiently(send, photo, **kwargs)
        except TelegramBadRequest as exc:
            if send is message.answer_document:
                raise
            # фото Telegram иногда не принимает (размеры, вес) — файлом примет
            log.warning("фото не отправилось (%s) — шлю файлом", exc)
            await _send_patiently(message.answer_document, photo, **kwargs)


async def _send_patiently(send, *args, **kwargs):
    """Отправка с оглядкой на ограничение частоты.

    Десяток картинок подряд Telegram может притормозить и ответить «подожди
    столько-то секунд». Ждём и повторяем — иначе человек получит половину
    листов и решит, что остальные потерялись."""
    try:
        return await send(*args, **kwargs)
    except TelegramRetryAfter as exc:
        await asyncio.sleep(exc.retry_after + 1)
        return await send(*args, **kwargs)


@router.message(StateFilter(None), F.text.startswith("/"))
async def unknown_command(message: Message) -> None:
    await message.answer(texts.UNKNOWN_COMMAND)


@router.message(StateFilter(None), F.text)
async def any_text(
    message: Message, state: FSMContext, storage: Storage, config: Config
) -> None:
    """Худум переводим в тодо, для остального действует выбранный режим."""
    if core.detect_script(message.text) == SCRIPT_HUDUM:
        await answer_from_hudum(message, message.text, storage, detected=True)
        return
    mode = await get_mode(state, storage)
    await handle_text(message, message.text, mode, storage, config)


@router.message(StateFilter(None), ~F.text)
async def non_text(message: Message) -> None:
    # фото и картинки файлом сюда не доходят — их забирает роутер ocr
    await message.answer(texts.NON_TEXT)


@router.callback_query(F.data.startswith("ctx:"))
async def context_page(callback: CallbackQuery) -> None:
    match = re.fullmatch(r"ctx:(\d{1,20}):(\d{1,9})(?::([0-4]))?", callback.data or "")
    message = callback.message
    if not match or not isinstance(message, Message) or not (message.text or "").startswith("🔎 "):
        await callback.answer("Повторите поиск через /context")
        return
    if int(match[1]) != callback.from_user.id:
        await callback.answer("Это чужой поиск. Начните свой через /context")
        return
    await callback.answer()
    query = message.text.splitlines()[0].removeprefix("🔎 ")
    body, keyboard = await asyncio.to_thread(
        context.response, query, callback.from_user.id, int(match[2]), correct=False,
        detail=int(match[3]) if match[3] is not None else None)
    try:
        await message.edit_text(body, reply_markup=keyboard)
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc).lower():
            raise


@router.callback_query(F.data.startswith(f"{keyboards.CB_CONVERT}:"))
async def convert_further(
    callback: CallbackQuery, storage: Storage, config: Config
) -> None:
    """Кнопки преобразования под готовым ответом."""
    try:
        _, target, raw_id = callback.data.split(":", 2)
        request_id = int(raw_id)
    except ValueError:
        await callback.answer()
        return

    if target not in MODES:
        await callback.answer()
        return

    row = await storage.get_request(request_id)
    if not row:
        await callback.answer(texts.UNKNOWN_REQUEST, show_alert=True)
        return

    text = _source_text(row, target)
    if not text:
        await callback.answer(texts.UNKNOWN_REQUEST, show_alert=True)
        return

    await callback.answer()
    await handle_text(callback.message, text, target, storage, config, user=callback.from_user)


def _source_text(row: dict, target: str) -> str:
    """Использует исправленную кириллицу или уже полученный тодо, если есть."""
    if target == core.TARGET_HUDUM:
        if row.get("todo"):
            return row["todo"]
        if row.get("target") == "ocr":
            return ""
    if row.get("target") == core.TARGET_FIX and row.get("letters_json"):
        try:
            return json.loads(row["letters_json"]).get("text") or row["input_text"]
        except ValueError:
            pass
    return row["input_text"]


@router.callback_query(F.data == "noop")
async def noop(callback: CallbackQuery) -> None:
    await callback.answer()
