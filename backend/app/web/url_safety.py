"""Cleans up URLs, and checks that a site's addresses are public before we connect to it (SSRF)."""

import asyncio
import ipaddress
import socket
from collections.abc import Awaitable, Callable

import httpx2

from app.config import MAX_URL_LENGTH
from app.errors import BlockedUrl, FetchFailed

Resolver = Callable[[str, int], Awaitable[list[str]]]

# The only IPv6 range used for normal internet addresses.
GLOBAL_UNICAST_IPV6 = ipaddress.ip_network("2000::/3")


def clean_url(text: str) -> str:
    """Returns the URL in one standard form, so that the same address is always written the same way.

    Raises ValueError, with a message for the user, if it isn't a web address we can fetch.
    """
    malformed = ValueError("Enter a full web address starting with http:// or https://.")
    try:
        # Parsing also lowercases the scheme and host, and drops a default port.
        url = httpx2.URL(text).copy_with(fragment=None)
        url = httpx2.URL(str(url.copy_with(raw_path=url.raw_path)))
    except (httpx2.InvalidURL, UnicodeError):  # UnicodeError: half of a character pair, as in schemas.py.
        raise malformed from None
    if url.scheme not in ("http", "https") or not url.host or "%" in url.host:
        raise malformed
    if url.port is not None and not 1 <= url.port <= 65535:
        raise malformed
    if url.userinfo:
        # These can also disguise the real host: http://example.com@127.0.0.1/ goes to 127.0.0.1.
        raise ValueError("Web addresses with a username or password can't be saved.")
    cleaned = str(url)
    if len(cleaned) > MAX_URL_LENGTH:  # Checked last, because cleaning can make it longer.
        raise ValueError(f"Web addresses can have up to {MAX_URL_LENGTH:,} characters. Yours has {len(cleaned):,}.")
    return cleaned


async def resolve_host(host: str, port: int) -> list[str]:
    """Returns every IP address the host name points to."""
    try:
        results = await asyncio.get_running_loop().getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as error:  # UnicodeError: a part of the name is empty or too long.
        raise FetchFailed("This site couldn't be found. Check the address.") from error
    return [result[4][0] for result in results]


async def find_public_addresses(host: str, port: int, resolve: Resolver) -> list[str]:
    """Returns the addresses that are safe to connect to, or raises BlockedUrl if any of them isn't public."""
    addresses = [ipaddress.ip_address(address) for address in await resolve(host, port)]
    if not addresses or not all(is_public(address) for address in addresses):
        raise BlockedUrl
    # IPv4 first, because a computer without IPv6 can still be given IPv6 addresses.
    return [str(address) for address in sorted(set(addresses), key=lambda address: (address.version, address))]


def is_public(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    if address.version == 4:
        return address.is_global and not address.is_multicast
    # is_global alone accepts some addresses outside the normal range that can lead to internal ones,
    # such as ::127.0.0.1 and 64:ff9b::7f00:1.
    return address in GLOBAL_UNICAST_IPV6 and address.is_global
