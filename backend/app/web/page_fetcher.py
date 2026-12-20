"""Downloads a web page without letting its address, redirects, size or speed cause harm."""

import asyncio
from dataclasses import dataclass

import httpx2

from app.config import (
    MAX_PAGE_BYTES,
    MAX_REDIRECTS,
    PAGE_CONNECT_TIMEOUT_SECONDS,
    PAGE_TIMEOUT_SECONDS,
)
from app.errors import ContentTooLarge, FetchFailed, FetchTimeout, UnsupportedContent
from app.web.url_safety import Resolver, clean_url, find_public_addresses, resolve_host

HTML_TYPES = {"text/html", "application/xhtml+xml"}
HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; AIKnowledgeInbox/0.1)",
    "Accept": "text/html, application/xhtml+xml, text/plain;q=0.9",
}


@dataclass(frozen=True)
class FetchedPage:
    body: bytes
    is_html: bool
    charset: str | None
    """From the response headers. HTML can also name its own."""


class PageFetcher:
    """Tests pass their own transport and resolver, so that nothing reaches the network."""

    def __init__(self, transport: httpx2.AsyncBaseTransport | None = None, resolve: Resolver = resolve_host) -> None:
        self._transport = transport
        self._resolve = resolve

    async def fetch(self, url: str) -> FetchedPage:
        """Expects a URL from clean_url(). Raises one of our own errors if the page can't be used."""
        client = httpx2.AsyncClient(
            transport=self._transport,
            headers=HEADERS,
            follow_redirects=False,  # We follow them ourselves, to check each address first.
            trust_env=False,  # A proxy from the environment would look up the host itself, skipping our check.
            timeout=httpx2.Timeout(None, connect=PAGE_CONNECT_TIMEOUT_SECONDS),
        )
        try:
            async with asyncio.timeout(PAGE_TIMEOUT_SECONDS), client:
                return await self._follow_redirects(client, httpx2.URL(url))
        except (TimeoutError, httpx2.TimeoutException) as error:
            raise FetchTimeout from error
        except httpx2.RequestError as error:
            raise FetchFailed("The site couldn't be reached.") from error

    async def _follow_redirects(self, client: httpx2.AsyncClient, url: httpx2.URL) -> FetchedPage:
        for _ in range(MAX_REDIRECTS + 1):
            response = await self._open(client, url)
            try:
                if not response.has_redirect_location:
                    return await _read(response)
                url = _redirect_target(url, response.headers["Location"])
            finally:
                # A redirect's body is never read, so this also closes the connection. It must not be reused:
                # its certificate was checked for this host, and the next one can have the same address.
                await response.aclose()
        raise FetchFailed("The page redirected too many times.")

    async def _open(self, client: httpx2.AsyncClient, url: httpx2.URL) -> httpx2.Response:
        """Connects to an address we have just checked, instead of the host name. Looking the name up
        again could give a different, internal address (DNS rebinding)."""
        port = url.port or (443 if url.scheme == "https" else 80)
        addresses = await find_public_addresses(url.host, port, self._resolve)
        for address in addresses:
            request = client.build_request(
                "GET",
                url.copy_with(host=address),
                headers={"Host": url.netloc.decode("ascii")},
                # The site's certificate is still checked against its real name.
                extensions={"sni_hostname": url.raw_host.decode("ascii")},
            )
            try:
                return await client.send(request, stream=True)
            except (httpx2.ConnectError, httpx2.ConnectTimeout):
                if address == addresses[-1]:
                    raise
        raise AssertionError("find_public_addresses() never returns an empty list")


def _redirect_target(url: httpx2.URL, location: str) -> httpx2.URL:
    try:
        return httpx2.URL(clean_url(str(url.join(location))))
    except (ValueError, httpx2.InvalidURL) as error:
        raise FetchFailed("The page redirected to an address that can't be opened.") from error


async def _read(response: httpx2.Response) -> FetchedPage:
    if not response.is_success:
        raise FetchFailed(f"The site returned an error (HTTP {response.status_code}).")
    content_type = response.headers.get("Content-Type", "").split(";")[0].strip().lower()
    if content_type not in HTML_TYPES and content_type != "text/plain":
        raise UnsupportedContent

    body = bytearray()
    async for part in response.aiter_bytes():  # Already decompressed, so the limit covers the real size.
        body += part
        if len(body) > MAX_PAGE_BYTES:
            raise ContentTooLarge("This page is too large to save.")
    return FetchedPage(bytes(body), content_type in HTML_TYPES, response.charset_encoding)
