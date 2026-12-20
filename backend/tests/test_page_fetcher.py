import asyncio
import gzip
import threading
from collections.abc import AsyncIterator, Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx2
import pytest

from app.config import MAX_PAGE_BYTES, MAX_REDIRECTS
from app.errors import AppError, BlockedUrl, ContentTooLarge, FetchFailed, FetchTimeout, UnsupportedContent
from app.web import page_fetcher
from app.web.page_fetcher import FetchedPage, PageFetcher

HOSTS = {
    "example.com": ["93.184.215.14"],
    "other.com": ["8.8.8.8"],
    "two.com": ["1.1.1.1", "8.8.8.8"],
    "v6.com": ["2606:4700::1111"],
    "localhost": ["127.0.0.1"],
    "internal.com": ["10.0.0.5"],
    "metadata.com": ["169.254.169.254"],
}


class FakeSite:
    """Answers requests without a network, and records what was asked for."""

    def __init__(self, respond: Callable[[httpx2.Request], httpx2.Response]) -> None:
        self.respond = respond
        self.requests: list[httpx2.Request] = []
        self.lookups: list[str] = []

    def fetch(self, url: str) -> FetchedPage:
        async def handle(request: httpx2.Request) -> httpx2.Response:
            self.requests.append(request)
            return self.respond(request)

        async def resolve(host: str, port: int) -> list[str]:
            self.lookups.append(host)
            return HOSTS.get(host, [host])

        return asyncio.run(PageFetcher(httpx2.MockTransport(handle), resolve).fetch(url))


def html(text: str = "<p>Hello</p>", **headers: str) -> httpx2.Response:
    return httpx2.Response(200, text=text, headers={"Content-Type": "text/html; charset=utf-8", **headers})


def redirect(location: str) -> httpx2.Response:
    return httpx2.Response(302, headers={"Location": location})


def test_html_page():
    page = FakeSite(lambda request: html()).fetch("https://example.com/")
    assert page == FetchedPage(b"<p>Hello</p>", is_html=True, charset="utf-8")


def test_plain_text_page():
    respond = lambda request: httpx2.Response(200, content=b"Hello", headers={"Content-Type": "Text/Plain"})
    assert FakeSite(respond).fetch("https://example.com/a.txt") == FetchedPage(b"Hello", is_html=False, charset=None)


def test_connects_to_the_checked_address_but_asks_for_the_real_host():
    site = FakeSite(lambda request: html())
    site.fetch("https://example.com:8443/page?q=1")
    [request] = site.requests
    assert str(request.url) == "https://93.184.215.14:8443/page?q=1"
    assert request.headers["Host"] == "example.com:8443"
    assert request.extensions["sni_hostname"] == "example.com"
    assert site.lookups == ["example.com"]  # A second lookup could give a different address.


def test_ipv6_site():
    site = FakeSite(lambda request: html())
    site.fetch("http://v6.com/")
    assert str(site.requests[0].url) == "http://[2606:4700::1111]/"


def test_tries_the_next_address_if_one_is_unreachable():
    def respond(request: httpx2.Request) -> httpx2.Response:
        if request.url.host == "1.1.1.1":
            raise httpx2.ConnectError("unreachable")
        return html()

    site = FakeSite(respond)
    assert site.fetch("http://two.com/").is_html
    assert [request.url.host for request in site.requests] == ["1.1.1.1", "8.8.8.8"]


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:8000/",
        "http://127.0.0.1/",
        "http://[::1]/",
        "http://[::ffff:127.0.0.1]/",
        "http://192.168.1.1/",
        "http://169.254.169.254/latest/meta-data/",
        "http://internal.com/",
        "http://metadata.com/",
    ],
)
def test_internal_address_is_blocked_directly_and_after_a_redirect(url: str):
    site = FakeSite(lambda request: html("secret"))
    with pytest.raises(BlockedUrl):
        site.fetch(url)
    assert site.requests == []

    site = FakeSite(lambda request: redirect(url))
    with pytest.raises(BlockedUrl):
        site.fetch("https://example.com/")
    assert len(site.requests) == 1


def test_redirects_are_followed_and_checked_one_by_one():
    responses = {
        "/start": redirect("next"),
        "/next": redirect("http://other.com/end#part"),
        "/end": html(),
    }
    site = FakeSite(lambda request: responses[request.url.path])
    assert site.fetch("https://example.com/start").is_html
    assert site.lookups == ["example.com", "example.com", "other.com"]
    assert site.requests[-1].headers["Host"] == "other.com"


def test_redirect_limit():
    def respond_after(redirects: int) -> FakeSite:
        site = FakeSite(lambda request: html() if len(site.requests) > redirects else redirect("/again"))
        return site

    assert respond_after(MAX_REDIRECTS).fetch("https://example.com/").is_html
    site = respond_after(MAX_REDIRECTS + 1)
    with pytest.raises(FetchFailed, match="too many times"):
        site.fetch("https://example.com/")
    assert len(site.requests) == MAX_REDIRECTS + 1


@pytest.mark.parametrize("location", ["ftp://example.com/", "file:///etc/passwd", "http://a@other.com/", "http://[::1"])
def test_redirect_to_an_unusable_address(location: str):
    with pytest.raises(FetchFailed, match="can't be opened"):
        FakeSite(lambda request: redirect(location)).fetch("https://example.com/")


@pytest.mark.parametrize(
    ("response", "error_type", "message"),
    [
        (httpx2.Response(404), FetchFailed, "HTTP 404"),
        (httpx2.Response(500), FetchFailed, "HTTP 500"),
        (httpx2.Response(302), FetchFailed, "HTTP 302"),
        (httpx2.Response(200, content=b"%PDF", headers={"Content-Type": "application/pdf"}), UnsupportedContent, None),
        (httpx2.Response(200, content=b"?"), UnsupportedContent, None),
        (httpx2.ConnectError(""), FetchFailed, "couldn't be reached"),
        (httpx2.ReadError(""), FetchFailed, "couldn't be reached"),
        (httpx2.ConnectTimeout(""), FetchTimeout, None),
    ],
)
def test_failures(response: httpx2.Response | Exception, error_type: type[AppError], message: str | None):
    def respond(request: httpx2.Request) -> httpx2.Response:
        if isinstance(response, Exception):
            raise response
        return response

    with pytest.raises(error_type, match=message):
        FakeSite(respond).fetch("https://example.com/")


def test_page_at_the_size_limit_is_accepted():
    assert len(FakeSite(lambda request: html("x" * MAX_PAGE_BYTES)).fetch("https://example.com/").body) == MAX_PAGE_BYTES


def test_download_stops_at_the_size_limit():
    sent = 0

    async def endless() -> AsyncIterator[bytes]:
        nonlocal sent
        while True:
            sent += 1_000_000
            yield b"x" * 1_000_000

    respond = lambda request: httpx2.Response(200, content=endless(), headers={"Content-Type": "text/html"})
    with pytest.raises(ContentTooLarge):
        FakeSite(respond).fetch("https://example.com/")
    assert sent <= MAX_PAGE_BYTES + 1_000_000


def test_size_limit_covers_the_decompressed_page():
    small_download = gzip.compress(b"x" * (MAX_PAGE_BYTES + 1))
    headers = {"Content-Type": "text/html", "Content-Encoding": "gzip"}
    with pytest.raises(ContentTooLarge):
        FakeSite(lambda request: httpx2.Response(200, content=small_download, headers=headers)).fetch("https://example.com/")


def test_slow_download_stops_at_the_time_limit(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(page_fetcher, "PAGE_TIMEOUT_SECONDS", 0.05)

    async def slow() -> AsyncIterator[bytes]:
        for _ in range(100):  # Each part arrives quickly, so only a limit on the total time stops it.
            yield b"x"
            await asyncio.sleep(0.01)

    respond = lambda request: httpx2.Response(200, content=slow(), headers={"Content-Type": "text/html"})
    with pytest.raises(FetchTimeout):
        FakeSite(respond).fetch("https://example.com/")


def test_real_connections_skip_the_proxy_and_are_not_shared_between_hosts(monkeypatch: pytest.MonkeyPatch):
    """Uses a small local server, because fake responses can't show how connections are made."""
    requests: list[tuple[str, int]] = []

    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"  # Keeps connections open, so the client could reuse them.

        def do_GET(self) -> None:
            requests.append((self.headers["Host"], self.client_address[1]))
            body = b"Hello"
            self.send_response(302 if self.path == "/start" else 200)
            self.send_header("Location", f"http://other.com:{self.server.server_port}/end")
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: object) -> None:
            pass

    async def find_local_server(*args: object) -> list[str]:
        return ["127.0.0.1"]

    monkeypatch.setattr(page_fetcher, "find_public_addresses", find_local_server)
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")  # Nothing listens here, so using it would fail.
    monkeypatch.delenv("NO_PROXY", raising=False)
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        port = server.server_port
        page = asyncio.run(PageFetcher().fetch(f"http://example.com:{port}/start"))
        server.shutdown()

    assert page.body == b"Hello"
    assert [host for host, _ in requests] == [f"example.com:{port}", f"other.com:{port}"]
    assert requests[0][1] != requests[1][1]  # Different client ports mean separate connections.
