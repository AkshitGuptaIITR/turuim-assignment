import asyncio
import ipaddress

import pytest

from app.errors import BlockedUrl, FetchFailed
from app.web.url_safety import clean_url, find_public_addresses, is_public, resolve_host


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("HTTPS://Example.COM:443/Path?q=1#part", "https://example.com/Path?q=1"),
        ("http://example.com:80", "http://example.com/"),
        ("https://example.com", "https://example.com/"),
        ("http://example.com:8080/a", "http://example.com:8080/a"),
        ("http://münchen.de/ä", "http://xn--mnchen-3ya.de/%C3%A4"),
    ],
)
def test_url_is_cleaned(text: str, expected: str):
    assert clean_url(text) == expected
    assert clean_url(expected) == expected


@pytest.mark.parametrize(
    "text",
    [
        "example.com",
        "//example.com",
        "http://",
        "http:///path",
        "ftp://example.com",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "http://exa mple.com",
        "http://exam\nple.com",
        "http://example.com:0",
        "http://example.com:99999",
        "http://[::1",
        "http://[fe80::1%25eth0]/",
        "http://①②⑦.0.0.1/",
        "http://example.com/\ud800",
    ],
)
def test_malformed_url_is_rejected(text: str):
    with pytest.raises(ValueError, match="starting with http:// or https://"):
        clean_url(text)


@pytest.mark.parametrize(
    "text", ["http://user:password@example.com/", "http://example.com@127.0.0.1/", "http://example.com\\@127.0.0.1/"]
)
def test_url_with_a_username_is_rejected(text: str):
    with pytest.raises(ValueError, match="username or password"):
        clean_url(text)


def test_long_url_is_rejected():
    with pytest.raises(ValueError, match="2,048"):
        clean_url("https://example.com/" + "a" * 2048)
    with pytest.raises(ValueError, match="2,048"):
        clean_url("https://example.com/" + "ä" * 1000)  # Each one is stored as %C3%A4.


@pytest.mark.parametrize("address", ["8.8.8.8", "93.184.215.14", "2606:4700::1111", "2a00:1450:4001:80b::200e"])
def test_public_addresses(address: str):
    assert is_public(ipaddress.ip_address(address))


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "0.0.0.0",
        "10.0.0.1",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",  # Cloud servers hand out credentials here.
        "100.64.0.1",
        "224.0.0.1",
        "255.255.255.255",
        "::",
        "::1",
        "fe80::1",
        "fe80::1%5",
        "fc00::1",
        "fec0::1",
        "ff0e::1",
        "::127.0.0.1",
        "::ffff:127.0.0.1",
        "::ffff:10.0.0.1",
        "64:ff9b::7f00:1",
        "2002:7f00:1::",
        "2001:0:1::1",
    ],
)
def test_internal_and_special_addresses(address: str):
    assert not is_public(ipaddress.ip_address(address))


def find(addresses: list[str]) -> list[str]:
    async def resolve(host: str, port: int) -> list[str]:
        return addresses

    return asyncio.run(find_public_addresses("example.com", 443, resolve))


def test_addresses_are_unique_with_ipv4_first():
    assert find(["2606:4700::1", "8.8.8.8", "1.1.1.1", "8.8.8.8"]) == ["1.1.1.1", "8.8.8.8", "2606:4700::1"]


@pytest.mark.parametrize("addresses", [["8.8.8.8", "10.0.0.1"], []])
def test_one_internal_address_blocks_the_site(addresses: list[str]):
    with pytest.raises(BlockedUrl):
        find(addresses)


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "::1"])
def test_real_resolver_with_local_names(host: str):
    with pytest.raises(BlockedUrl):
        asyncio.run(find_public_addresses(host, 80, resolve_host))


@pytest.mark.parametrize("host", ["a..example", "a" * 70 + ".example"])
def test_impossible_host_name_is_not_found(host: str):
    with pytest.raises(FetchFailed, match="couldn't be found"):
        asyncio.run(resolve_host(host, 80))
