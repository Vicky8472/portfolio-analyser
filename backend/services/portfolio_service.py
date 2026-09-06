"""
Portfolio page fetching and evidence extraction.

Three changes that matter:

* SSRF protection. Every hop of every redirect is resolved and checked against
  private, loopback, link-local and otherwise non-public address space before
  the request is made.
* Body text is extracted separately from ``<head>``, after removing script and
  style content, so the analyzer reads the page rather than the bundler output.
* Client-rendered shells are detected and flagged. An unhydrated SPA yields no
  text; that is a limitation of HTML-only fetching, and callers must report it
  as such instead of concluding the portfolio has no content.
"""

from __future__ import annotations

import asyncio
import ipaddress
import logging
import socket
from urllib.parse import urlparse, urljoin

import httpx
from bs4 import BeautifulSoup

log = logging.getLogger(__name__)

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; DevInsight/1.0; +https://github.com/devscope)",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.5",
}

MAX_REDIRECTS = 5
MAX_BYTES = 3_000_000

# Below this word count, with a JS mount point present, the page is treated as
# an unhydrated application shell rather than an empty portfolio.
SPA_WORD_THRESHOLD = 120

_SPA_ROOT_IDS = ("root", "app", "__next", "__nuxt", "svelte", "q-app")


class UnsafeURLError(ValueError):
    """The URL resolves somewhere a server-side fetcher must not go."""


# ── SSRF protection ───────────────────────────────────────────────────────


def _is_public_ip(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return not (
        addr.is_private
        or addr.is_loopback
        or addr.is_link_local
        or addr.is_multicast
        or addr.is_reserved
        or addr.is_unspecified
        # Carrier-grade NAT / shared address space, and IPv6-mapped IPv4.
        or (addr.version == 4 and addr in ipaddress.ip_network("100.64.0.0/10"))
        or (addr.version == 6 and addr.ipv4_mapped is not None and not _is_public_ip(str(addr.ipv4_mapped)))
    )


async def _assert_safe_url(url: str) -> None:
    """Reject non-public destinations before any request is issued.

    Resolution happens here, and every address the hostname resolves to must be
    public — a name that returns both a public and a private record is refused.
    """
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise UnsafeURLError(f"Only http and https URLs are supported (got '{parsed.scheme or 'none'}')")

    host = parsed.hostname
    if not host:
        raise UnsafeURLError("URL has no hostname")

    lowered = host.lower().rstrip(".")
    if lowered == "localhost" or lowered.endswith(".localhost") or lowered.endswith(".local"):
        raise UnsafeURLError("Refusing to fetch a local address")

    try:
        infos = await asyncio.to_thread(
            socket.getaddrinfo, host, parsed.port or (443 if parsed.scheme == "https" else 80),
            0, socket.SOCK_STREAM,
        )
    except socket.gaierror as exc:
        raise UnsafeURLError(f"Could not resolve '{host}'") from exc

    addresses = {info[4][0] for info in infos}
    if not addresses:
        raise UnsafeURLError(f"Could not resolve '{host}'")

    for address in addresses:
        if not _is_public_ip(address):
            raise UnsafeURLError(
                "Refusing to fetch a private, loopback or link-local address "
                f"({host} resolves to {address})"
            )


async def _get_with_safe_redirects(client: httpx.AsyncClient, url: str) -> httpx.Response:
    """Follow redirects manually, re-validating the target of every hop."""
    current = url
    for _ in range(MAX_REDIRECTS + 1):
        await _assert_safe_url(current)
        response = await client.get(current)
        if response.is_redirect:
            location = response.headers.get("location")
            if not location:
                return response
            current = urljoin(current, location)
            continue
        return response
    raise UnsafeURLError(f"Too many redirects (more than {MAX_REDIRECTS})")


# ── Extraction ────────────────────────────────────────────────────────────


def _classify_links(links: list[str], base_url: str) -> dict[str, list[str]]:
    """Group outbound links that matter for career presentation."""
    buckets: dict[str, list[str]] = {}
    base_host = (urlparse(base_url).hostname or "").lower()

    def add(kind: str, value: str) -> None:
        buckets.setdefault(kind, [])
        if value not in buckets[kind]:
            buckets[kind].append(value)

    for href in links:
        if not href:
            continue
        lowered = href.lower()
        if lowered.startswith("mailto:"):
            add("email", href[7:])
            continue
        host = (urlparse(urljoin(base_url, href)).hostname or "").lower()
        if not host or host == base_host:
            continue
        if "github.com" in host:
            add("github", href)
        elif "linkedin.com" in host:
            add("linkedin", href)
        elif host in ("twitter.com", "x.com"):
            add("twitter", href)
        elif "gitlab.com" in host:
            add("gitlab", href)
        elif any(k in host for k in ("dev.to", "medium.com", "hashnode", "substack")):
            add("writing", href)
        else:
            add("external", href)

    return {k: v[:10] for k, v in buckets.items()}


def _detect_spa_shell(soup: BeautifulSoup, word_count: int) -> tuple[bool, dict]:
    """Identify a client-rendered shell so callers do not read 'no text' as
    'no content'."""
    root_ids = []
    for candidate in _SPA_ROOT_IDS:
        node = soup.find(id=candidate)
        if node is not None and not node.get_text(strip=True):
            root_ids.append(candidate)

    has_react_root = soup.find(attrs={"data-reactroot": True}) is not None
    module_scripts = len(soup.find_all("script", attrs={"type": "module"}))
    total_scripts = len(soup.find_all("script"))
    noscript_warning = any(
        "javascript" in (tag.get_text() or "").lower() for tag in soup.find_all("noscript")
    )

    signals = {
        "emptyMountPoints": root_ids,
        "hasReactRoot": has_react_root,
        "moduleScripts": module_scripts,
        "totalScripts": total_scripts,
        "noscriptJavascriptWarning": noscript_warning,
        "extractedWordCount": word_count,
    }

    is_shell = word_count < SPA_WORD_THRESHOLD and bool(
        root_ids or has_react_root or module_scripts or noscript_warning
    )
    return is_shell, signals


def _extract(soup: BeautifulSoup, url: str) -> dict:
    title = soup.title.string.strip() if soup.title and soup.title.string else ""

    meta_desc = ""
    meta_tag = soup.find("meta", attrs={"name": "description"})
    if meta_tag and meta_tag.get("content"):
        meta_desc = str(meta_tag["content"]).strip()

    h1s = [h.get_text(strip=True) for h in soup.find_all("h1")]
    h2s = [h.get_text(strip=True) for h in soup.find_all("h2")]
    h3s = [h.get_text(strip=True) for h in soup.find_all("h3")]

    anchors = soup.find_all("a", href=True)
    links = [a.get("href", "") for a in anchors]
    link_texts = [t for t in (a.get_text(strip=True) for a in anchors) if t][:40]

    # Three distinct alt states, deliberately not collapsed into one count:
    #   attribute absent   -> genuinely missing, a real accessibility gap
    #   alt=""             -> explicitly decorative, the WCAG-correct marker
    #                         (technique H67) so screen readers skip the image
    #   alt="   "          -> whitespace only; a mistake, not a decorative marker
    # Counting alt="" as missing penalised sites for marking decoration
    # correctly, which is the opposite of what the score should reward.
    images = soup.find_all("img")
    imgs_no_alt = 0
    imgs_decorative = 0
    for img in images:
        if not img.has_attr("alt"):
            imgs_no_alt += 1
        elif img["alt"] == "":
            imgs_decorative += 1
        elif not img["alt"].strip():
            imgs_no_alt += 1

    nav = bool(soup.find("nav"))
    html_tag = soup.find("html")
    lang = (html_tag.get("lang", "") if html_tag else "") or ""

    og_tags = {
        str(tag.get("property", "")).replace("og:", ""): tag.get("content", "")
        for tag in soup.find_all("meta", property=True)
        if str(tag.get("property", "")).startswith("og:")
    }

    # Body text only, with script/style/noscript removed — otherwise the
    # "content" being analyzed is mostly bundler output.
    body = soup.find("body") or soup
    body_copy = BeautifulSoup(str(body), "html.parser")
    for tag in body_copy(["script", "style", "noscript", "template"]):
        tag.decompose()
    body_text = body_copy.get_text(separator=" ", strip=True)
    word_count = len(body_text.split())

    spa_shell, spa_signals = _detect_spa_shell(soup, word_count)

    return {
        "title": title,
        "meta_description": meta_desc,
        "h1s": h1s[:8],
        "h2s": h2s[:12],
        "h3s": h3s[:12],
        "link_count": len(links),
        "link_texts": link_texts,
        "profile_links": _classify_links(links, url),
        "image_count": len(images),
        "images_missing_alt": imgs_no_alt,
        "images_decorative": imgs_decorative,
        "has_nav": nav,
        "html_lang": lang,
        "og_tags": og_tags,
        "word_count": word_count,
        "body_text": body_text,
        "spa_shell": spa_shell,
        "spa_signals": spa_signals,
        "html_snippet": str(soup)[:5000],
    }


async def fetch_portfolio(url: str) -> dict:
    async with httpx.AsyncClient(
        headers=HEADERS,
        follow_redirects=False,  # handled manually so each hop is validated
        timeout=15.0,
    ) as client:
        resp = await _get_with_safe_redirects(client, url)
        resp.raise_for_status()

        content_type = resp.headers.get("content-type", "")
        if "html" not in content_type:
            raise ValueError(f"URL returned non-HTML content: {content_type}")
        if len(resp.content) > MAX_BYTES:
            raise ValueError("Page is too large to analyze")

        final_url = str(resp.url)
        soup = BeautifulSoup(resp.text, "html.parser")
        data = _extract(soup, final_url)
        data["url"] = final_url
        data["status_code"] = resp.status_code
        return data
