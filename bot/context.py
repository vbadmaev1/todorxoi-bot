"""HTML for /context. Escape both dictionary entries and corpus excerpts."""
from html import escape

from core.context_search import search, words
from core.fix_letters import normalize_lookalikes


def _short(text, size):
    if len(text) <= size:
        return text
    head = text[:size].rsplit(" ", 1)[0].rstrip(",;")
    return head + "…"


def answer(text):
    try:
        meanings, examples = search(text)
    except ValueError as exc:
        return str(exc)

    split = len(words(normalize_lookalikes(text))) > 1 and " " not in meanings[0].word
    heading = "Перевод по словам" if split else "Перевод"
    if " " in meanings[0].word:
        heading = "Перевод в «Джангаре»"
    lines = [f"<b>{heading}</b>"]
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
    if not examples:
        lines.append("В подборке нет примеров. Попробуйте другую форму или одно слово.")
    for i, example in enumerate(examples, 1):
        a, b = example.start, example.end
        quote = (escape(example.text[:a]) + "<b>" + escape(example.text[a:b])
                 + "</b>" + escape(example.text[b:]))
        tag = "<i>Другая форма</i> · " if example.variant else ""
        lines.append(f"{i}. {tag}{quote}\n<i>— {escape(example.source)}</i>")
    return "\n".join(lines)
