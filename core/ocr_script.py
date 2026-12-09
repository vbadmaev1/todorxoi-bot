"""Choose between the two OCR models on the same sample of columns."""

from functools import lru_cache
import gzip
import json
import logging
import re
from statistics import mean

from .broken_words import CharLM, get_freq
from .hudum import MODEL_DIR
from .translit_todo import translit_to_todo

log = logging.getLogger(__name__)

_SAMPLE_COLUMNS = 3
_LETTERS = re.compile(r"[\u1820-\u185c]+")
_SELECTORS = str.maketrans("", "", "\u180b\u180c\u180d\u180e\u180f")
# Тодо может уверенно прочесть худум как набор похожих букв. Оценка
# типичных сочетаний помогает отличить такое прочтение от настоящего тодо.
_LANGUAGE_WEIGHT = 0.10
_CLOSE_SCORES = 0.035


@lru_cache(maxsize=1)
def _language_models() -> dict:
    try:
        with gzip.open(MODEL_DIR / "lexicon.json.gz", "rt", encoding="utf-8") as handle:
            pairs = json.load(handle)["pairs"]
        todo = {word for text in get_freq() for word in _words(translit_to_todo(text))}
        hudum = {word for _, text in pairs for word in _words(text)}
    except (OSError, ValueError, KeyError) as exc:
        log.warning("Словари автоопределения OCR недоступны: %s", exc)
        return {}
    return {"todo": CharLM(todo, order=3), "hudum": CharLM(hudum, order=3)}


def _words(text):
    return _LETTERS.findall(text.translate(_SELECTORS))


def _score(reading, language):
    texts, _, probabilities = reading
    letters = [
        p
        for text, scores in zip(texts, probabilities)
        for char, p in zip(text, scores)
        if "\u1820" <= char <= "\u185c"
    ]
    if len(letters) < 2:
        return None
    confidence = mean(letters)
    if language is None:
        return confidence
    words = _words(" ".join(texts))
    language_score = sum(language.logp(word) for word in words) / sum(len(word) + 1 for word in words)
    return confidence + _LANGUAGE_WEIGHT * language_score


def choose_script(columns, models):
    """Return a script, an ambiguity flag and an optional full model reading."""
    if len(models) == 1:
        return next(iter(models)), True, None
    full = len(columns) <= _SAMPLE_COLUMNS
    sample = columns if full else sorted(columns, key=lambda col: col.height, reverse=True)[:_SAMPLE_COLUMNS]
    languages = _language_models()
    readings = {script: model.read(sample, char_probs=True) for script, model in models.items()}
    todo = _score(readings["todo"], languages.get("todo"))
    hudum = _score(readings["hudum"], languages.get("hudum"))
    if todo is None or hudum is None:
        script = "hudum" if hudum is not None else "todo"
        uncertain = todo is None and hudum is None
    else:
        script = "hudum" if hudum > todo else "todo"
        uncertain = abs(hudum - todo) < _CLOSE_SCORES
    return script, uncertain, readings[script] if full else None
