"""Polite, safe HTTP fetching of public web pages.

Rules enforced for every request:
- http/https only, standard ports, and the host must resolve to public IP addresses
  (no localhost / private network access: SSRF protection). Re-checked on every redirect.
- robots.txt is honoured for our user agent (including Crawl-delay, capped at 10 s).
  Unreachable robots.txt (5xx / network error) means "do not crawl"; 401/403 too.
- At least 1 s between requests to the same host; max 2 MB per page; HTML/text only.
- An honest User-Agent; no cookies, no logins, no form submissions, no JavaScript,
  no CAPTCHA solving, no decoding of obfuscated (protected) content.
"""
from __future__ import annotations

import ipaddress
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from .. import __version__

ROBOTS_TOKEN = "AISalesHunter"
USER_AGENT = (f"{ROBOTS_TOKEN}/{__version__} (local B2B research tool; respects robots.txt; "
              "single requests, no automation of logins or forms)")
MAX_BYTES = 2 * 1024 * 1024
MIN_DELAY = 1.0
MAX_CRAWL_DELAY = 10.0
MAX_REDIRECTS = 3


class FetchBlocked(Exception):
    """The URL may not be fetched (robots.txt, private address, bad scheme...)."""


class FetchFailed(Exception):
    """Network / HTTP error while fetching."""


@dataclass
class FetchResult:
    url: str
    status: int
    content_type: str
    text: str


Resolver = Callable[[str], list[str]]


def system_resolver(host: str) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, None, proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise FetchFailed(f"Cannot resolve host '{host}'") from exc
    return sorted({i[4][0] for i in infos})


def _is_public(ip: str) -> bool:
    addr = ipaddress.ip_address(ip.split("%")[0])
    return addr.is_global and not addr.is_multicast


class SafeFetcher:
    def __init__(self, transport: httpx.BaseTransport | None = None,
                 resolver: Resolver = system_resolver, min_delay: float = MIN_DELAY,
                 timeout: float = 15.0, sleep: Callable[[float], None] = time.sleep):
        self._resolver = resolver
        self._min_delay = min_delay
        self._sleep = sleep
        self._robots: dict[str, RobotFileParser | None] = {}
        self._last_hit: dict[str, float] = {}
        self._lock = threading.Lock()
        self._http = httpx.Client(transport=transport, timeout=timeout, follow_redirects=False,
                                  headers={"User-Agent": USER_AGENT,
                                           "Accept": "text/html,application/xhtml+xml,text/plain",
                                           "Accept-Language": "en,ar;q=0.8"})

    def close(self) -> None:
        self._http.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ------------------------------------------------------------ checks

    def check_url(self, url: str) -> str:
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https"):
            raise FetchBlocked("Only http and https URLs are allowed")
        if parts.username or parts.password:
            raise FetchBlocked("URLs with credentials are not allowed")
        if parts.port not in (None, 80, 443):
            raise FetchBlocked("Only standard web ports (80/443) are allowed")
        host = (parts.hostname or "").lower()
        if not host or host == "localhost" or host.endswith((".local", ".internal", ".localhost")):
            raise FetchBlocked("Local/internal hosts are not allowed")
        try:
            ips = [str(ipaddress.ip_address(host))]
        except ValueError:
            ips = self._resolver(host)
        if not ips or not all(_is_public(ip) for ip in ips):
            raise FetchBlocked(f"'{host}' resolves to a private or reserved address")
        return host

    def _origin(self, url: str) -> str:
        p = urlsplit(url)
        return f"{p.scheme}://{p.netloc}"

    def _robots_for(self, url: str) -> RobotFileParser | None:
        """Return parsed robots.txt, or None meaning 'crawling not permitted'."""
        origin = self._origin(url)
        if origin in self._robots:
            return self._robots[origin]
        rp = RobotFileParser()
        robots_url = origin + "/robots.txt"
        try:
            self.check_url(robots_url)
            r = self._request(robots_url)
            hops = 0
            while r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location") \
                    and hops < MAX_REDIRECTS:
                robots_url = urljoin(robots_url, r.headers["location"])
                self.check_url(robots_url)
                r = self._request(robots_url)
                hops += 1
            if r.status_code in (401, 403):
                parsed = None
            elif 400 <= r.status_code < 500:
                rp.parse([])  # no robots.txt: everything allowed
                parsed = rp
            elif r.status_code >= 300:
                parsed = None  # 5xx or odd redirects: be conservative
            else:
                rp.parse(r.text.splitlines())
                parsed = rp
        except (FetchFailed, FetchBlocked, httpx.HTTPError):
            parsed = None
        self._robots[origin] = parsed
        return parsed

    def allowed_by_robots(self, url: str) -> bool:
        rp = self._robots_for(url)
        return bool(rp and rp.can_fetch(ROBOTS_TOKEN, url))

    def _wait_turn(self, host: str, url: str) -> None:
        rp = self._robots.get(self._origin(url))
        delay = self._min_delay
        if rp:
            cd = rp.crawl_delay(ROBOTS_TOKEN)
            if cd:
                delay = max(delay, min(float(cd), MAX_CRAWL_DELAY))
        with self._lock:
            last = self._last_hit.get(host)
            wait = 0 if last is None else delay - (time.monotonic() - last)
            self._last_hit[host] = time.monotonic() + max(wait, 0)
        if wait > 0:
            self._sleep(wait)

    def _request(self, url: str) -> httpx.Response:
        host = urlsplit(url).hostname or ""
        self._wait_turn(host, url)
        try:
            with self._http.stream("GET", url) as r:
                chunks, size = [], 0
                for chunk in r.iter_bytes():
                    size += len(chunk)
                    if size > MAX_BYTES:
                        raise FetchFailed("Page is larger than 2 MB; skipped")
                    chunks.append(chunk)
                body = b"".join(chunks)
                # iter_bytes() already decompressed the body: drop the encoding headers so
                # the rebuilt response does not try to decompress it a second time.
                headers = {k: v for k, v in r.headers.items()
                           if k.lower() not in ("content-encoding", "content-length",
                                                "transfer-encoding")}
                return httpx.Response(r.status_code, headers=headers, content=body,
                                      request=r.request)
        except httpx.TimeoutException as exc:
            raise FetchFailed(f"Timed out fetching {url}") from exc
        except httpx.TransportError as exc:
            raise FetchFailed(f"Could not connect to {host}") from exc
        except httpx.DecodingError as exc:
            raise FetchFailed(f"Could not decode the response from {host}") from exc

    # ------------------------------------------------------------ public API

    def fetch_json(self, url: str, params: dict | None = None) -> tuple[object, dict]:
        """GET a public JSON API under the same safety rules. Returns (data, headers)."""
        from urllib.parse import urlencode
        full = url + ("?" + urlencode(params) if params else "")
        current = full
        for _ in range(MAX_REDIRECTS + 1):
            self.check_url(current)
            if not self.allowed_by_robots(current):
                raise FetchBlocked(f"robots.txt does not allow fetching {current}")
            r = self._request(current)
            if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                current = urljoin(current, r.headers["location"])
                continue
            if r.status_code in (401, 403):
                raise FetchBlocked(f"Access to {current} is restricted (HTTP {r.status_code}); "
                                   "not bypassing it")
            if r.status_code >= 400:
                raise FetchFailed(f"HTTP {r.status_code} for {current}")
            ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
            if ctype != "application/json":
                raise FetchFailed(f"Expected JSON but got {ctype or 'unknown content'}")
            try:
                return r.json(), dict(r.headers)
            except ValueError as exc:
                raise FetchFailed("Invalid JSON response") from exc
        raise FetchFailed("Too many redirects")

    def fetch_image(self, url: str, max_bytes: int = 1024 * 1024) -> tuple[bytes, str]:
        """Fetch a public raster image (PNG/JPEG/WebP) under the same safety rules."""
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            self.check_url(current)
            if not self.allowed_by_robots(current):
                raise FetchBlocked(f"robots.txt does not allow fetching {current}")
            r = self._request(current)
            if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                current = urljoin(current, r.headers["location"])
                continue
            if r.status_code >= 400:
                raise FetchFailed(f"HTTP {r.status_code} for {current}")
            ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
            if ctype not in ("image/png", "image/jpeg", "image/webp"):
                raise FetchFailed(f"Not a PNG, JPEG or WebP image ({ctype or 'unknown type'})")
            if len(r.content) > max_bytes:
                raise FetchFailed("Image is larger than allowed")
            return r.content, current
        raise FetchFailed("Too many redirects")

    def fetch(self, url: str) -> FetchResult:
        current = url
        for _ in range(MAX_REDIRECTS + 1):
            self.check_url(current)
            if not self.allowed_by_robots(current):
                raise FetchBlocked(f"robots.txt does not allow fetching {current}")
            r = self._request(current)
            if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                current = urljoin(current, r.headers["location"])
                continue
            if r.status_code in (401, 403):
                raise FetchBlocked(f"Access to {current} is restricted (HTTP {r.status_code}); "
                                   "not bypassing it")
            if r.status_code >= 400:
                raise FetchFailed(f"HTTP {r.status_code} for {current}")
            ctype = r.headers.get("content-type", "").split(";")[0].strip().lower()
            if ctype and ctype not in ("text/html", "application/xhtml+xml", "text/plain"):
                raise FetchFailed(f"Not a web page ({ctype})")
            return FetchResult(url=current, status=r.status_code, content_type=ctype,
                               text=r.text)
        raise FetchFailed("Too many redirects")
