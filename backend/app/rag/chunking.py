"""Recursive chunking (D4): split at paragraphs, then sentences, then words."""

import re

CHARACTERS_PER_TOKEN = 4  # A common estimate for English. Other languages can differ.

PARAGRAPH_END = re.compile(r"\n\s*\n")
SENTENCE_END = re.compile(r"(?<=[.!?])\s+|\n")
WORD_END = re.compile(r"\s+")


def split_text(text: str, max_tokens: int, overlap_tokens: int) -> list[str]:
    """Returns chunks of at most `max_tokens`. Each one after the first starts with up to
    `overlap_tokens` from the end of the one before."""
    max_length = max_tokens * CHARACTERS_PER_TOKEN
    overlap = overlap_tokens * CHARACTERS_PER_TOKEN

    text = text.strip()
    if len(text) <= max_length:
        return [text] if text else []

    # Leave room for the overlap, so that adding it can't push a chunk over the limit.
    max_new_length = max_length - overlap
    chunks = []
    start = end = 0
    for piece in _split(text, max_new_length, [PARAGRAPH_END, SENTENCE_END, WORD_END]):
        if end + len(piece) - start > max_new_length:
            chunks.append(text[_overlap_start(text, start, overlap) : end].strip())
            start = end
        end += len(piece)
    chunks.append(text[_overlap_start(text, start, overlap) : end].strip())
    return [chunk for chunk in chunks if chunk]


def _split(text: str, max_length: int, separators: list[re.Pattern]) -> list[str]:
    """Returns pieces that join back into exactly `text`, using the first separator that makes them fit."""
    if len(text) <= max_length:
        return [text]
    if not separators:  # One very long word, or a language written without spaces.
        return [text[i : i + max_length] for i in range(0, len(text), max_length)]

    pieces = []
    start = 0
    for end in [match.end() for match in separators[0].finditer(text)] + [len(text)]:
        pieces += _split(text[start:end], max_length, separators[1:])
        start = end
    return pieces


def _overlap_start(text: str, start: int, overlap: int) -> int:
    """Moves `start` back by up to `overlap`, to the start of a sentence if possible, or else of a word."""
    earliest = max(0, start - overlap)
    if earliest in (0, start):
        return earliest
    for separator in (SENTENCE_END, WORD_END):
        match = separator.search(text, earliest, start)
        if match and match.end() < start:
            return match.end()
    return earliest
