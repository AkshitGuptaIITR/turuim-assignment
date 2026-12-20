import pytest

from app.rag.citations import CheckedAnswer, check_citations


@pytest.mark.parametrize(
    ("answer", "expected"),
    [
        ("It's one file [1].", CheckedAnswer("It's one file [1].", [1], 0)),
        ("A [3]. B [1]. C [3].", CheckedAnswer("A [1]. B [2]. C [1].", [3, 1], 0)),
        ("Both [1][2].", CheckedAnswer("Both [1][2].", [1, 2], 0)),
        ("Both [2, 3].", CheckedAnswer("Both [1][2].", [2, 3], 0)),
        ("Made up [9]. Real [2].", CheckedAnswer("Made up. Real [1].", [2], 1)),
        ("Mixed [2, 9].", CheckedAnswer("Mixed [1].", [2], 1)),
        ("Zero [0] and four [4].", CheckedAnswer("Zero and four.", [], 2)),
        ("No citation at all.", CheckedAnswer("No citation at all.", [], 0)),
        ("", CheckedAnswer("", [], 0)),
    ],
)
def test_citations_are_checked_and_renumbered(answer: str, expected: CheckedAnswer):
    assert check_citations(answer, chunk_count=3) == expected
