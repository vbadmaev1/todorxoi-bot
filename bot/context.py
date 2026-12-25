"""HTML for /context. Escape both dictionary entries and corpus excerpts."""
from html import escape

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from core.context_search import PAGE_SIZE, search_page


def _short(text, size):
    if len(text) <= size:
        return text
    head = text[:size].rsplit(" ", 1)[0].rstrip(",;")
    return head + "…"


def _keyboard(page, owner):
    buttons = []
    if page.number >= 10:
        buttons.append(("−10", page.number - 10))
    if page.number:
        buttons.append(("‹ Назад", page.number - 1))
    if page.number + 1 < page.pages:
        buttons.append(("Дальше ›", page.number + 1))
    if page.number + 10 < page.pages:
        buttons.append(("+10", page.number + 10))
    if buttons:
        return InlineKeyboardMarkup(inline_keyboard=[[
            InlineKeyboardButton(text=label, callback_data=f"ctx:{owner}:{number}")
            for label, number in buttons
        ]])


def response(text, owner, number=0, *, correct=True):
    try:
        page = search_page(text, number, correct=correct)
    except ValueError as exc:
        return str(exc), None

    meanings, examples = page.meanings, page.examples
    split = " " in page.query and " " not in meanings[0].word
    heading = "Перевод по словам" if split else "Перевод"
    if " " in meanings[0].word:
        heading = "Перевод в «Джангаре»"
    # Telegram returns this first line as plain text on callbacks. Keeping the
    # corrected query here allows pagination after a restart without storing queries.
    lines = [f"🔎 <b>{escape(page.query)}</b>", f"<b>{heading}</b>"]
    for item in meanings:
        label = f"<b>{escape(item.word)}</b>"
        if item.base:
            label += f" → {escape(item.base)} (возможная основа)"
        if item.translation:
            gloss = escape(_short(item.translation, 90 if split else 240))
            lines.append(f"{label} — {gloss}")
        else:
            lines.append(f"{label} — перевода нет")

    lines.append("\n<b>В текстах</b>")
    if examples:
        lines.append(f"Цитат — {page.total} · Источников — {page.sources}")
    if not examples:
        lines.append("В подборке нет примеров. Попробуйте другую форму или одно слово.")
    for i, example in enumerate(examples, page.number * PAGE_SIZE + 1):
        a, b = example.start, example.end
        quote = (escape(example.text[:a]) + "<b>" + escape(example.text[a:b])
                 + "</b>" + escape(example.text[b:]))
        tag = "<i>Другая форма</i> · " if example.variant else ""
        lines.append(f"{i}. {tag}{quote}\n<i>— {escape(example.source)}</i>")
    if page.pages > 1:
        lines.append(f"\nСтраница {page.number + 1} из {page.pages}")
    return "\n".join(lines), _keyboard(page, owner)


def answer(text):
    return response(text, 0)[0]
