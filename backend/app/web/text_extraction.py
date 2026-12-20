"""Turns a downloaded page into clean text with a blank line between paragraphs (D17)."""

import re
import warnings
from collections.abc import Iterable, Iterator
from dataclasses import dataclass

from lxml.etree import _Element

from app.config import MAX_PAGE_TEXT_LENGTH, MIN_PAGE_TEXT_LENGTH
from app.errors import ContentTooLarge, NoReadableText
from app.web.page_fetcher import FetchedPage

# trafilatura's own downloader, which we don't use, warns about a missing optional package.
warnings.filterwarnings("ignore", message="SOCKS support in urllib3")
from trafilatura import bare_extraction
from trafilatura.xml import xmltotxt

META_CHARSET = re.compile(rb"""<meta[^>]+charset\s*=\s*["']?([\w.:-]+)""", re.IGNORECASE)
BLANK_LINE = re.compile(r"\n\s*\n")


@dataclass(frozen=True)
class ExtractedPage:
    title: str | None
    text: str
    original: str


def extract_page(page: FetchedPage) -> ExtractedPage:
    """Can take seconds for a large page, so call it outside the event loop."""
    original = _decode(page)
    title = None
    blocks: Iterable[str] = []
    if not page.is_html:
        blocks = BLANK_LINE.split(original)
    elif document := bare_extraction(original, include_comments=False, with_metadata=True):
        title = " ".join((document.title or "").replace("¶", "").split()) or None  # ¶ is a link to the heading.
        blocks = _blocks(document.body)

    text = _join(blocks)
    # Pages that need JavaScript often still contain a short message or a caption.
    if len(text) < MIN_PAGE_TEXT_LENGTH:
        raise NoReadableText
    if len(text) > MAX_PAGE_TEXT_LENGTH:
        raise ContentTooLarge(f"This page has more than {MAX_PAGE_TEXT_LENGTH:,} characters of text.")
    return ExtractedPage(title, text, original)


def _decode(page: FetchedPage) -> str:
    """Uses the encoding the site names, in the response headers or in the page itself."""
    in_page = META_CHARSET.search(page.body[:4096]) if page.is_html else None
    for charset in (page.charset, in_page and in_page[1].decode("ascii", "replace")):
        try:
            if charset:
                return _without_markers(page.body.decode(charset, "replace"))
        except (LookupError, UnicodeError):  # Not a real text encoding.
            continue
    try:
        return _without_markers(page.body.decode("utf-8"))
    except UnicodeDecodeError:
        return _without_markers(page.body.decode("cp1252", "replace"))  # Common on old pages that don't say.


def _without_markers(text: str) -> str:
    """Removes a byte order mark, which makes trafilatura find nothing, and null characters."""
    return text.removeprefix("\ufeff").replace("\0", "")


def _blocks(parent: _Element) -> Iterator[str]:
    """Yields each paragraph, heading, list, table or code sample as text. trafilatura's own text output
    has no blank lines, so chunking couldn't tell a new paragraph from a new line."""
    for element in parent:
        cells = element.findall(".//cell") if element.tag == "table" else []
        if len(cells) == 1:  # Used for layout on older sites, with the whole article inside.
            yield cells[0].text or ""
            yield from _blocks(cells[0])
        else:
            yield xmltotxt(element, include_formatting=False)


def _join(blocks: Iterable[str]) -> str:
    """Removes blank lines inside blocks, empty blocks, and blocks that repeat the one before."""
    kept: list[str] = []
    for block in blocks:
        text = "\n".join(line.rstrip() for line in block.splitlines() if line.strip())
        if text and kept[-1:] != [text]:
            kept.append(text)
    return "\n\n".join(kept).strip()
