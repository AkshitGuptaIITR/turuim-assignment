"""Checks the citations in an answer against the chunks it was given (D7)."""

import re
from dataclasses import dataclass

# [1] or [1, 2], with any space before it, so that removing a citation leaves no gap.
CITATION = re.compile(r"(\s*)\[(\d+(?:\s*,\s*\d+)*)\]")


@dataclass(frozen=True)
class CheckedAnswer:
    text: str
    cited: list[int]
    """The original number of each cited chunk. The first is now [1] in the text, the second [2], and so on."""
    removed: int


def check_citations(answer: str, chunk_count: int) -> CheckedAnswer:
    """Removes citations of chunks that don't exist, and renumbers the rest in the order they first appear."""
    cited: list[int] = []
    removed = 0

    def replace(match: re.Match) -> str:
        nonlocal removed
        markers = ""
        for number in map(int, match[2].split(",")):
            if not 1 <= number <= chunk_count:
                removed += 1
                continue
            if number not in cited:
                cited.append(number)
            markers += f"[{cited.index(number) + 1}]"
        return match[1] + markers if markers else ""

    text = CITATION.sub(replace, answer).strip()
    return CheckedAnswer(text, cited, removed)
