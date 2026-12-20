from pathlib import Path

import pytest

from app.config import MAX_PAGE_TEXT_LENGTH, MIN_PAGE_TEXT_LENGTH
from app.errors import ContentTooLarge, NoReadableText
from app.web.page_fetcher import FetchedPage
from app.web.text_extraction import extract_page

ARTICLE = (Path(__file__).parent / "pages" / "article.html").read_bytes()
SENTENCE = "The café serves a naïve crème brûlée, and the menu explains each dish in a full sentence or two. "


def html(body: str, head: str = "", charset: str | None = None, encoding: str = "utf-8") -> FetchedPage:
    source = f"<html><head>{head}</head><body>{body}</body></html>"
    return FetchedPage(source.encode(encoding), is_html=True, charset=charset)


def text_page(text: str) -> FetchedPage:
    return FetchedPage(text.encode(), is_html=False, charset=None)


def test_article_keeps_its_content_and_paragraphs():
    page = extract_page(FetchedPage(ARTICLE, is_html=True, charset=None))
    assert page.title == "Choosing a database"
    assert page.original == ARTICLE.decode()
    paragraphs = page.text.split("\n\n")
    assert "SQLite keeps the whole database in a single file, so there is no server to install or run." in paragraphs
    assert "Setting it up" in paragraphs
    assert 'if connection:\n    connection.execute("PRAGMA foreign_keys = ON")' in page.text
    assert "- Back up the file every night.\n- Keep it out of version control." in paragraphs


@pytest.mark.parametrize("clutter", ["Menu", "cookies", "Sidebar", "Footer", "Privacy", "tracking", "color: red", "<"])
def test_article_loses_its_clutter(clutter: str):
    assert clutter not in extract_page(FetchedPage(ARTICLE, is_html=True, charset=None)).text


def test_article_inside_a_layout_table_keeps_its_paragraphs():
    page = extract_page(html(f"<table><tr><td>{SENTENCE}First.<br><br>{SENTENCE}Second.</td></tr></table>"))
    assert page.text.split("\n\n") == [f"{SENTENCE}First.", f"{SENTENCE}Second."]


def test_data_table_keeps_its_rows_together():
    table = "<table><tr><td>Port</td><td>8000</td></tr><tr><td>Host</td><td>local</td></tr></table>"
    page = extract_page(html(f"<article><p>{SENTENCE * 3}</p>{table}<p>{SENTENCE * 3}</p></article>"))
    assert any("8000" in block and "local" in block for block in page.text.split("\n\n"))


def test_plain_text_is_cleaned_but_keeps_its_paragraphs_and_indents():
    page = extract_page(text_page(f"{SENTENCE}\r\n  indented  \r\n\r\n \r\n{SENTENCE}\n\nSame.\n\nSame.\n"))
    assert page.text == f"{SENTENCE.strip()}\n  indented\n\n{SENTENCE.strip()}\n\nSame."
    assert page.title is None


@pytest.mark.parametrize(
    "page",
    [
        html(""),
        FetchedPage(b"", is_html=True, charset=None),
        html('<noscript>You need to enable JavaScript to run this app.</noscript><div id="root"></div>'),
        text_page(" \n\n "),
        text_page("x" * (MIN_PAGE_TEXT_LENGTH - 1)),
    ],
)
def test_page_with_almost_no_text_fails(page: FetchedPage):
    with pytest.raises(NoReadableText):
        extract_page(page)


def test_text_length_limit():
    assert len(extract_page(text_page("x" * MAX_PAGE_TEXT_LENGTH)).text) == MAX_PAGE_TEXT_LENGTH
    with pytest.raises(ContentTooLarge, match="200,000"):
        extract_page(text_page("x" * (MAX_PAGE_TEXT_LENGTH + 1)))


@pytest.mark.parametrize(
    ("charset", "head", "encoding"),
    [
        ("iso-8859-1", "", "iso-8859-1"),
        ("iso-8859-1", '<meta charset="utf-8">', "iso-8859-1"),  # The headers win, as in browsers.
        (None, '<meta charset="macintosh">', "mac_roman"),
        (None, '<meta http-equiv="Content-Type" content="text/html; charset=iso-8859-1">', "iso-8859-1"),
        (None, "", "utf-8"),
        (None, "", "utf-8-sig"),
        ("utf-8", "", "utf-8-sig"),
        (None, "", "cp1252"),
        ("no-such-encoding", "", "utf-8"),
        ("hex", "", "utf-8"),
        ("idna", "", "utf-8"),
    ],
)
def test_text_encodings(charset: str | None, head: str, encoding: str):
    page = extract_page(html(f"<article><p>{SENTENCE * 3}</p></article>", head, charset, encoding))
    assert page.text == (SENTENCE * 3).strip()
    assert page.original.startswith("<html>")
