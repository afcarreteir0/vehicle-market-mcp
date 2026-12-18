"""Polite HTTP: per site, one request at a time, a pause between requests, one retry. No block evasion."""

import logging
import threading
import time
from dataclasses import dataclass, field
from urllib.parse import urlsplit

import requests

from app import config

logger = logging.getLogger(__name__)

USER_AGENT = "Mozilla/5.0 (compatible; MotoRadar/1.0)"  # says who we are: don't pretend to be a browser


def _new_session() -> requests.Session:
    session = requests.Session()
    session.headers["User-Agent"] = USER_AGENT
    return session


@dataclass
class _Site:
    session: requests.Session = field(default_factory=_new_session)
    lock: threading.Lock = field(default_factory=threading.Lock)
    last_request: float = 0.0


_sites: dict[str, _Site] = {}
_sites_lock = threading.Lock()


def _site(url: str) -> _Site:
    with _sites_lock:
        return _sites.setdefault(urlsplit(url).netloc, _Site())


class SourceError(Exception):
    """The site could not be read (down, blocking us, or its layout changed)."""


class NotFound(SourceError):
    """The page does not exist (404 / 410)."""


class NotListed(SourceError):
    """The site has no such brand or model, so there is nothing to search for."""


def get(url: str) -> str:
    """Return the page's HTML or raise SourceError."""
    site = _site(url)
    problem = "unknown error"
    for attempt in (1, 2):
        with site.lock:  # shared by every thread, so the pause really is per site visit
            time.sleep(max(0.0, config.SCRAPE_DELAY_SECONDS * attempt - (time.monotonic() - site.last_request)))
            try:
                response = site.session.get(url, timeout=20)
            except requests.RequestException as exc:
                response, problem = None, type(exc).__name__
            site.last_request = time.monotonic()
        if response is not None:
            if response.status_code in (404, 410):
                raise NotFound(f"Página não encontrada: {url}")
            if response.ok:
                response.encoding = "utf-8"
                return response.text
            problem = f"HTTP {response.status_code}"
            if response.status_code < 500:  # 403 / 429: we are being told to stop, so stop
                break
        logger.warning("GET %s failed (attempt %d): %s", url, attempt, problem)
    raise SourceError(f"Não foi possível ler {url}: {problem}")
