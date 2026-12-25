"""HTML for /context. Escape both dictionary entries and corpus excerpts."""
from html import escape

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from core.context_search import PAGE_SIZE, search_page


def _short(text, size):
    if len(text) <= size:
        return text
    head = text[:size].rsplit(" ", 1)[0].rstrip(",;")
    return head + "…"


def _expandable(example):
    return example.before or example.after or len(example.text) > 160


def _quote(example, compact=False):
    a, b = example.start, example.end
    left, right = 0, len(example.text)
    if compact and right > 160:
        width = max(160, b-a)
        left = max(0, min(a-(width-(b-a))//2, right-width))
        right = left + width
        if left:
            left = example.text.find(" ", left, a) + 1 or a
        if right < len(example.text):
            right = max(b, example.text.rfind(" ", b, right))
    return (("…" if left else "") + escape(example.text[left:a])
            + "<b>" + escape(example.text[a:b]) + "</b>"
            + escape(example.text[b:right]) + ("…" if right < len(example.text) else ""))


def _detail(page, index, owner):
    item = page.examples[index]
    number = page.number * PAGE_SIZE + index + 1
    lines = [f"🔎 <b>{escape(page.query)}</b>", f"<b>Пример {number} из {page.total}</b>"]
    if item.before:
        lines.append(escape(item.before))
    lines.append(_quote(item))
    if item.after:
        lines.append(escape(item.after))
    lines.append(f"<i>— {escape(item.source)}</i>")
    back = InlineKeyboardButton(text=f"‹ К странице {page.number + 1}",
                                callback_data=f"ctx:{owner}:{page.number}")
    return "\n\n".join(lines), InlineKeyboardMarkup(inline_keyboard=[[back]])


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
    rows = []
    if buttons:
        rows.append([InlineKeyboardButton(text=label, callback_data=f"ctx:{owner}:{number}")
                     for label, number in buttons])
    details = [
        InlineKeyboardButton(text=f"📖 {page.number * PAGE_SIZE + i + 1}",
                             callback_data=f"ctx:{owner}:{page.number}:{i}")
        for i, example in enumerate(page.examples) if _expandable(example)
    ]
    if details:
        rows.append(details)
    if rows:
        return InlineKeyboardMarkup(inline_keyboard=rows)


def response(text, owner, number=0, *, correct=True, detail=None):
    try:
        page = search_page(text, number, correct=correct)
    except ValueError as exc:
        return str(exc), None

    meanings, examples = page.meanings, page.examples
    if detail is not None and 0 <= detail < len(examples):
        return _detail(page, detail, owner)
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
        quote = _quote(example, compact=True)
        tag = "<i>Другая форма</i> · " if example.variant else ""
        lines.append(f"{i}. {tag}{quote}\n<i>— {escape(example.source)}</i>")
    if page.pages > 1:
        lines.append(f"\nСтраница {page.number + 1} из {page.pages}")
    if any(_expandable(x) for x in examples):
        lines.append("📖 Нажмите номер, чтобы раскрыть пример и доступный контекст.")
    return "\n".join(lines), _keyboard(page, owner)


def answer(text):
    return response(text, 0)[0]
