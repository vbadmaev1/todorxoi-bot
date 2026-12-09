"""Разовые преобразования худума и монгольской кириллицы."""

import asyncio
from html import escape

from aiogram import F, Router
from aiogram.filters import Command, CommandObject
from aiogram.types import BufferedInputFile, CallbackQuery, Message

from core import MAX_INPUT_CHARS
from core.hudum import get_converter
from core.hudum_reading import (
    Reading,
    hudum_to_latin,
    khalkha_to_hudum,
    require_hudum,
)

from .. import keyboards, texts
from ..formatting import MESSAGE_LIMIT
from ..storage import Storage

router = Router(name="hudum")


def from_hudum(text: str) -> str:
    return get_converter().convert(text, "todo")


def _command_text(message: Message, command: CommandObject) -> str:
    reply = message.reply_to_message
    return (command.args or (reply.text if reply else "") or "").strip()


async def _check_length(message: Message, text: str) -> bool:
    if len(text) <= MAX_INPUT_CHARS:
        return True
    await message.answer(texts.HUDUM_TOO_LONG.format(limit=MAX_INPUT_CHARS))
    return False


async def _send(message: Message, title: str, result: str, filename: str,
                *, latin: str = "", note: str = "", markup=None) -> None:
    blocks = [title, f"<code>{escape(result)}</code>"]
    document = result
    if latin:
        label = texts.HUDUM_LATIN_TITLE
        blocks.extend((label, f"<code>{escape(latin)}</code>"))
        document += f"\n\n{label}\n{latin}"
    if note:
        blocks.append(note)
    reply = "\n".join(blocks)
    if len(reply) <= MESSAGE_LIMIT:
        await message.answer(reply, reply_markup=markup)
    else:
        await message.answer_document(
            BufferedInputFile(document.encode("utf-8"), filename=filename),
            caption="\n".join(part for part in (title, note) if part),
            reply_markup=markup,
        )


def _note(reading: Reading) -> str:
    messages = []
    if reading.unresolved:
        messages.append(texts.HUDUM_UNRESOLVED.format(n=reading.unresolved))
    if reading.ambiguous:
        messages.append(texts.HUDUM_AMBIGUOUS.format(n=reading.ambiguous))
    return "\n".join(messages)


async def _store_hudum(message: Message, storage: Storage, target: str, input_text: str,
                       hudum: str, *, todo: str | None = None) -> int:
    user = message.from_user
    return await storage.save_request(
        user_id=user.id if user else None,
        username=user.username if user else None,
        chat_id=message.chat.id,
        input_text=input_text,
        source_script="khalkha" if target == "khalkha_to_hudum" else "hudum",
        target=target,
        hudum=hudum,
        todo=todo,
        ok=True,
    )


@router.message(Command("from_hudum"))
async def cmd_from_hudum(message: Message, command: CommandObject, storage: Storage) -> None:
    await answer_from_hudum(message, _command_text(message, command), storage)


async def answer_from_hudum(message: Message, text: str, storage: Storage,
                            *, detected: bool = False) -> None:
    if not await _check_length(message, text):
        return
    try:
        result = await asyncio.to_thread(from_hudum, text)
    except ValueError:
        await message.answer(texts.FROM_HUDUM_USAGE)
        return
    request_id = await _store_hudum(message, storage, "from_hudum", text, text, todo=result)
    title = texts.INLINE_TODO_TITLE
    if detected:
        title = f"{texts.HUDUM_DETECTED}\n{title}"
    latin = hudum_to_latin(text)
    await _send(message, title, result, "todo.txt", latin=latin,
                markup=keyboards.hudum_readings_keyboard(request_id))


async def _read_latin(message: Message, text: str) -> None:
    if not await _check_length(message, text):
        return
    try:
        require_hudum(text)
    except ValueError as exc:
        await message.answer(str(exc))
        return
    await _send(message, texts.HUDUM_LATIN_TITLE, hudum_to_latin(text), "latin.txt")


@router.message(Command("hudum_latin"))
async def cmd_read_hudum(message: Message, command: CommandObject) -> None:
    await _read_latin(message, _command_text(message, command))


@router.message(Command("khalkha_to_hudum"))
async def cmd_khalkha_to_hudum(message: Message, command: CommandObject, storage: Storage) -> None:
    text = _command_text(message, command)
    if not await _check_length(message, text):
        return
    try:
        reading = await asyncio.to_thread(khalkha_to_hudum, text)
    except ValueError as exc:
        await message.answer(str(exc))
        return
    except RuntimeError as exc:
        await message.answer(str(exc))
        return
    if reading.text == text and reading.unresolved:
        await _send(message, texts.HUDUM_UNRECOGNIZED_KHALKHA, reading.text, "khalkha.txt",
                    note=_note(reading))
        return
    request_id = await _store_hudum(message, storage, "khalkha_to_hudum", text, reading.text)
    await _send(message, texts.HUDUM_TITLE, reading.text, "hudum.txt",
                note=_note(reading), markup=keyboards.hudum_readings_keyboard(request_id))


@router.callback_query(F.data.startswith(f"{keyboards.CB_HUDUM_READING}:"))
async def read_hudum_result(callback: CallbackQuery, storage: Storage) -> None:
    try:
        _, target, raw_id = callback.data.split(":", 2)
        request_id = int(raw_id)
    except ValueError:
        await callback.answer()
        return
    if target in ("khalkha", "kalmyk"):
        await callback.answer(texts.HUDUM_READING_DISABLED, show_alert=True)
        return
    if target != "latin" or not isinstance(callback.message, Message):
        await callback.answer()
        return
    row = await storage.get_request(request_id)
    if not row or row.get("chat_id") != callback.message.chat.id or not row.get("hudum"):
        await callback.answer(texts.UNKNOWN_REQUEST, show_alert=True)
        return
    await callback.answer()
    await _read_latin(callback.message, row["hudum"])
