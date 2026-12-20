import pytest

from app.rag.chunking import CHARACTERS_PER_TOKEN, split_text


def words(text: str) -> list[str]:
    return text.split()


def test_short_text_stays_whole():
    text = "First line.\n\nSecond paragraph."
    assert split_text(f"  {text}\n", max_tokens=500, overlap_tokens=50) == [text]


def test_text_exactly_at_the_limit_stays_whole():
    text = "a" * 10 * CHARACTERS_PER_TOKEN
    assert split_text(text, max_tokens=10, overlap_tokens=2) == [text]


@pytest.mark.parametrize("text", ["", "  \n\n "])
def test_empty_text_has_no_chunks(text: str):
    assert split_text(text, max_tokens=10, overlap_tokens=2) == []


def test_splits_at_paragraphs_first():
    paragraphs = ["One short sentence. And another one.", "A new topic here. With two sentences."]
    assert split_text("\n\n".join(paragraphs), max_tokens=12, overlap_tokens=0) == paragraphs


def test_small_paragraphs_are_combined():
    text = "One.\n\nTwo.\n\nThree.\n\nA much longer fourth paragraph."
    assert split_text(text, max_tokens=8, overlap_tokens=0) == [
        "One.\n\nTwo.\n\nThree.",
        "A much longer fourth paragraph.",
    ]


def test_long_paragraph_splits_at_sentences():
    text = "The first sentence is here. The second one follows it. Is the third a question?"
    assert split_text(text, max_tokens=8, overlap_tokens=0) == [
        "The first sentence is here.",
        "The second one follows it.",
        "Is the third a question?",
    ]


def test_long_sentence_splits_at_words():
    text = "one two three four five six seven eight nine ten"
    chunks = split_text(text, max_tokens=4, overlap_tokens=0)
    assert len(chunks) > 1
    assert words(" ".join(chunks)) == words(text)


def test_very_long_word_is_cut():
    text = "x" * 100
    chunks = split_text(text, max_tokens=10, overlap_tokens=0)
    assert [len(chunk) for chunk in chunks] == [40, 40, 20]


def test_overlap_repeats_a_whole_sentence_or_else_whole_words():
    text = "Alpha comes first in line. Beta is short. Gamma comes third in the line."
    assert split_text(text, max_tokens=14, overlap_tokens=4) == [
        "Alpha comes first in line.",
        "first in line. Beta is short.",  # The first sentence is longer than the overlap.
        "Beta is short. Gamma comes third in the line.",
    ]


@pytest.mark.parametrize("overlap_tokens", [0, 5])
@pytest.mark.parametrize("max_tokens", [10, 25, 100])
def test_limit_holds_and_no_text_is_lost(max_tokens: int, overlap_tokens: int):
    text = "\n\n".join(
        " ".join(f"Sentence{p}x{s} has {'many ' * (s % 7)}words in it." for s in range(p % 5 + 1)) for p in range(30)
    )
    text += "\n\n\n\n" + "z" * 900 + "\n \n" + " " * 600 + "the end"
    chunks = split_text(text, max_tokens, overlap_tokens)

    assert all(0 < len(chunk) <= max_tokens * CHARACTERS_PER_TOKEN for chunk in chunks)
    # Walk through the text: each chunk must start at or before the point already covered.
    covered = 0
    for chunk in chunks:
        start = text.find(chunk, max(0, covered - overlap_tokens * CHARACTERS_PER_TOKEN))
        assert start != -1
        assert text[covered:start].strip() == ""
        covered = start + len(chunk)
    assert text[covered:].strip() == ""
