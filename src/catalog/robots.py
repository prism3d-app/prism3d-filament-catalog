"""What a site's robots.txt lets the catalog fetch, as RFC 9309 reads it.

Before anything is fetched from a host, its ``/robots.txt`` is asked for, once in a run for each
scheme and host (and port), through the client the fetch itself uses, so it connects only to public
addresses too (catalog.web). The rules read are those of the group that names the catalog's product
token (``catalog.web.PRODUCT``, the first word of the user agent every request sends), or else those
of ``*``; a file with neither allows everything.

- A rule matches an address's path and query from their start. ``*`` in it stands for any run of
  characters and ``$`` at its end for the address's end, so ``Disallow: /*.pdf`` forbids every PDF.
  The longest rule that matches decides, and ``Allow`` wins a tie. ``/robots.txt`` itself may always
  be asked for.
- A 4xx answer, but 429, means the site has no robots.txt: nothing is forbidden. A 5xx answer, a 429,
  a connection that fails, or a redirect that is not followed means it could not be read, and then
  nothing is fetched from that host for the rest of the run. Up to ``MOST_REDIRECTS`` redirects are
  followed, over HTTPS only. The RFC lets a longer chain count as no robots.txt; here it counts as
  one that could not be read, the stricter of the two, as 429 does: the RFC lists it with the 4xx
  answers, but a site that says "too many requests" has not said "no rules".
- ``Crawl-delay``, which the RFC leaves out but many sites write, is the seconds between two requests
  to the host, taken when it is longer than the catalog's own pause and at most ``MOST_CRAWL_DELAY``.

The standard library's ``urllib.robotparser`` is not used: it knows neither ``*`` nor ``$`` in a
rule, so it would fetch what ``Disallow: /*.pdf`` forbids, and it takes the first rule that matches
rather than the longest. What this reads differently from the RFC: the product token has a digit in
it, which the RFC's grammar for one does not, so a group names the catalog when its ``User-agent``
value begins with the token whole, compared without case; and only the first ``MOST_READ`` bytes of
a robots.txt are read, the least the RFC asks a reader to take.
"""

import re
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from urllib.parse import urljoin, urlsplit

import httpx

from catalog.web import PRODUCT

#: The most of a robots.txt that is read; what comes after is left out, as the RFC allows past 500 KiB.
MOST_READ = 500 * 1024
#: The most redirects followed to a robots.txt, the RFC's five.
MOST_REDIRECTS = 5
#: The longest ``Crawl-delay`` taken, in seconds: a longer one is taken as this.
MOST_CRAWL_DELAY = 60.0

#: Why an address a rule forbids is not fetched.
DISALLOWED = "robots.txt disallows it"

#: The characters RFC 3986 calls unreserved: a percent-encoded one is the character itself.
_UNRESERVED = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
_ENCODED = re.compile(r"%([0-9A-Fa-f]{2})")
#: What a ``User-agent`` value names: its first run of the characters a product token is written in.
_NAMED = re.compile(r"[A-Za-z0-9_-]+")


def _normal(text: str) -> str:
    """A path or a rule as it is compared: an unreserved character's percent-encoding decoded, any
    other's in capitals, and a character outside ASCII encoded as its UTF-8 bytes, so "/caf%c3%a9"
    and "/café" are one path."""

    def decoded(match: re.Match[str]) -> str:
        character = chr(int(match[1], 16))
        return character if character in _UNRESERVED else match[0].upper()

    text = _ENCODED.sub(decoded, text)
    return "".join(each if each.isascii() else "".join(f"%{byte:02X}" for byte in each.encode()) for each in text)


@dataclass(frozen=True)
class Rule:
    """One ``Allow`` or ``Disallow`` line: its path pattern, as compared (:func:`_normal`)."""

    allow: bool
    pattern: str

    def matches(self, path: str) -> bool:
        """Whether the pattern matches ``path`` from its start: each ``*`` any run of characters, and
        ``$`` at the pattern's end the path's end. The parts between the ``*`` are found in turn, the
        first where it may be, so a pattern of many takes no longer than the path is long."""
        pattern = self.pattern
        anchored = pattern.endswith("$")
        first, *rest = (pattern[:-1] if anchored else pattern).split("*")
        if not path.startswith(first):
            return False
        if not rest:
            return not anchored or len(first) == len(path)
        *middle, last = rest
        at = _past(path, middle, len(first))
        if at is None:
            return False
        if anchored:
            return len(path) - len(last) >= at and path.endswith(last)
        return path.find(last, at) >= 0


def _past(path: str, parts: list[str], at: int) -> int | None:
    """Where ``path`` is past each of ``parts`` in turn, looking from ``at``; ``None`` when one is not there."""
    for part in parts:
        found = path.find(part, at)
        if found < 0:
            return None
        at = found + len(part)
    return at


@dataclass(frozen=True)
class Group:
    """The rules a robots.txt gives one user agent, and its ``Crawl-delay`` in seconds when it names one."""

    rules: tuple[Rule, ...] = ()
    delay: float | None = None

    def allows(self, path: str) -> bool:
        """Whether ``path`` may be fetched: as the longest rule that matches says, ``Allow`` when an
        ``Allow`` and a ``Disallow`` are as long, and yes when none matches."""
        matching = [rule for rule in self.rules if rule.matches(path)]
        if not matching:
            return True
        return max(matching, key=lambda rule: (len(rule.pattern), rule.allow)).allow


@dataclass(frozen=True)
class Rules:
    """A host's robots.txt as read: each user agent's group by its name in small letters, ``*`` the
    one for everyone else. ``unread`` says why it could not be read, and then nothing may be fetched."""

    groups: dict[str, Group] = field(default_factory=dict)
    unread: str | None = None

    def group(self, product: str = PRODUCT) -> Group:
        """The group that names ``product``, or else the one for ``*``, or else one with no rules."""
        return self.groups.get(product.lower()) or self.groups.get("*") or Group()

    def refusal(self, url: str, product: str = PRODUCT) -> str | None:
        """Why ``url`` is not to be fetched under ``product``, or ``None`` when it may be."""
        path = _path(url)
        if path == "/robots.txt":
            return None
        if self.unread is not None:
            return f"its site's robots.txt could not be read ({self.unread}), so nothing there is fetched this run"
        return None if self.group(product).allows(path) else DISALLOWED

    def delay(self, product: str = PRODUCT) -> float:
        """The seconds ``product`` is asked to leave between two requests, at most ``MOST_CRAWL_DELAY``;
        none when the file names none."""
        return min(self.group(product).delay or 0.0, MOST_CRAWL_DELAY)


#: The rules of a site with no robots.txt: everything may be fetched.
OPEN = Rules()


def _path(url: str) -> str:
    """The part of ``url`` rules are matched against: its path, "/" when it has none, and its query."""
    parts = urlsplit(url)
    return _normal((parts.path or "/") + (f"?{parts.query}" if parts.query else ""))


def _name(value: str) -> str:
    """Whom a ``User-agent`` value names, in small letters: ``*``, or the product token it begins
    with, so "ExampleBot/2.1" names examplebot. Nothing when it begins with neither."""
    if value.startswith("*"):
        return "*"
    named = _NAMED.match(value)
    return named[0].lower() if named else ""


def _pattern(value: str) -> str:
    """A rule's path as compared. One that begins with neither "/" nor "*" is read as under the root,
    as it was surely meant."""
    return _normal(value if value.startswith(("/", "*")) else f"/{value}")


def parse(text: str) -> Rules:
    """A robots.txt's groups. ``User-agent`` lines one after another head one group; a later group for
    the same name adds to the first. A rule before any ``User-agent`` line belongs to no one, an
    ``Allow`` or ``Disallow`` with no path forbids and allows nothing, and any other line, such as
    ``Sitemap``, is passed over. A ``Crawl-delay`` that is not a number of seconds is too; of two for
    one name, the longer is kept."""
    rules: dict[str, list[Rule]] = {}
    delays: dict[str, float] = {}
    names: list[str] = []
    heading = False
    for line in text.removeprefix("\ufeff").splitlines():
        key, colon, value = line.split("#", 1)[0].partition(":")
        key, value = key.strip().lower(), value.strip()
        if not colon:
            continue
        if key == "user-agent":
            if not heading:
                names = []
            names.append(_name(value))
            heading = True
        elif key in {"allow", "disallow"}:
            heading = False
            for name in names:
                rules.setdefault(name, [])
                if value:
                    rules[name].append(Rule(key == "allow", _pattern(value)))
        elif key == "crawl-delay":
            heading = False
            seconds = _seconds(value)
            for name in names:
                rules.setdefault(name, [])
                if seconds is not None:
                    delays[name] = max(seconds, delays.get(name, 0.0))
    return Rules({name: Group(tuple(found), delays.get(name)) for name, found in rules.items() if name})


def _seconds(value: str) -> float | None:
    """A ``Crawl-delay``'s seconds, or ``None`` when it is not a number of them."""
    try:
        seconds = float(value)
    except ValueError:
        return None
    return seconds if 0 <= seconds < float("inf") else None


def origin(url: str) -> str:
    """Whose robots.txt governs ``url``: its scheme and host, and its port when it names one."""
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc.rpartition('@')[2]}".lower()


def _ask(http: httpx.Client, url: str) -> Rules | str:
    """What ``url`` answers: the rules, or the address it redirects to."""
    try:
        with http.stream("GET", url, follow_redirects=False) as response:
            if response.has_redirect_location:
                return urljoin(url, response.headers["location"])
            if response.is_success:
                return parse(_body(response).decode("utf-8", "replace"))
            status = response.status_code
    except (httpx.HTTPError, ValueError) as error:
        return Rules(unread=str(error) or type(error).__name__)
    return OPEN if 400 <= status < 500 and status != 429 else Rules(unread=f"HTTP {status}")


def _read(http: httpx.Client, site: str, pace: Callable[[str], None] | None = None) -> Rules:
    """The robots.txt of ``site``, an origin, asked for now. ``pace`` is called with each address
    before it is asked, so the request takes its site's turn as any other does."""
    url = f"{site}/robots.txt"
    for _ in range(MOST_REDIRECTS + 1):
        if pace is not None:
            pace(url)
        answer = _ask(http, url)
        if isinstance(answer, Rules):
            return answer
        url = answer
        if not url.startswith("https://"):
            return Rules(unread="a redirect that does not lead to HTTPS")
    return Rules(unread=f"more than {MOST_REDIRECTS} redirects")


def _body(response: httpx.Response) -> bytes:
    """The first ``MOST_READ`` bytes of a response's body."""
    body = bytearray()
    for chunk in response.iter_bytes():
        body += chunk
        if len(body) >= MOST_READ:
            break
    return bytes(body[:MOST_READ])


#: Each origin's rules as read in this run, and a lock for each while it is read, so two workers that
#: ask of one host at once read its robots.txt once.
_known: dict[str, Rules] = {}
_reading: dict[str, threading.Lock] = {}
_guard = threading.Lock()


def rules_of(http: httpx.Client, url: str, pace: Callable[[str], None] | None = None) -> Rules:
    """The rules of the host ``url`` is on: read through ``http`` the first time a run asks, and kept
    for the rest of it, whatever they were."""
    site = origin(url)
    with _guard:
        lock = _reading.setdefault(site, threading.Lock())
    with lock:
        if site not in _known:
            _known[site] = _read(http, site, pace)
        return _known[site]


def refusal(http: httpx.Client, url: str, pace: Callable[[str], None] | None = None) -> str | None:
    """Why ``url`` is not to be fetched, as its host's robots.txt has it, or ``None`` when it may be."""
    try:
        return rules_of(http, url, pace).refusal(url)
    except ValueError:
        return "not an address"


def delay(url: str) -> float:
    """The ``Crawl-delay`` of the host ``url`` is on, when this run has read its robots.txt; else none."""
    try:
        found = _known.get(origin(url))
    except ValueError:
        return 0.0
    return found.delay() if found is not None else 0.0
