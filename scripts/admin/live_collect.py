"""Bounded, local capture of public organizational pages for Admin review."""

from collections import deque
from datetime import datetime, timezone
import hashlib
from html import escape
from html.parser import HTMLParser
import http.client
import ipaddress
import re
import socket
import ssl
import time
from urllib.parse import parse_qsl, unquote, urljoin, urlsplit
from urllib.robotparser import RobotFileParser

from scripts.v2 import discovery

REGISTRY = "https://www.queensland.basketball/about/bq-associations"
AGENT = "YouthSportsFinder"
MAX_REQUESTS = 36
MAX_SOURCES = 14
MAX_ASSOCIATION_SOURCES = 7
MAX_CLUBS = 8
MAX_BYTES = 2_000_000
PRIVATE_TEXT = re.compile(r"\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b|\b(?:\+61\s?|0)[23478](?:[ ()-]*\d){8}\b", re.I)
PRIVATE_LABEL = re.compile(r"contact|roster|team list|player list|nomination|registration|register|privacy", re.I)
PRIVATE_SECTION = re.compile(r"committee|volunteers|office holders|(?:our|meet the) team|player profiles?|team lists?|roster", re.I)
GENERAL_LINK = re.compile(r"^(?:learn more|visit website|click here|read more|start here|facebook|find out more|join us)$", re.I)
CLUB_DIRECTORY = re.compile(r"(?:affiliated|member|domestic|junior|our|find|local|independent|independant)\s*(?:basketball\s+)?clubs?|^(?:clubs|clubs and teams)$", re.I)
JUNIOR_INFO = re.compile(r"^(?:juniors?|junior basketball|junior competitions?|join a club)$", re.I)
TRAINING = re.compile(r"\b(?:training|venues?|courts?|schedules?|timetables?)\b", re.I)
BLOCKS = {"p", "li", "br", "tr", "div", "section", "article", "main"}
HEADINGS = {f"h{i}" for i in range(1, 7)}


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def digest(body):
    return hashlib.sha256(body.encode()).hexdigest()


def canonical_name(value):
    value = re.sub(r"\([^)]*\)", " ", value.casefold())
    value = re.sub(r"\b(?:incorporated|association|inc)\b", " ", value)
    return " ".join(re.findall(r"[a-z0-9]+", value))


def host_key(url):
    return (urlsplit(url).hostname or "").removeprefix("www.")


def same_site(left, right):
    if host_key(left) != host_key(right):
        return False
    if host_key(left) in ("facebook.com", "m.facebook.com", "websites.mygameday.app"):
        a, b = urlsplit(left), urlsplit(right)
        return (a.path.rstrip("/"), sorted(parse_qsl(a.query))) == (b.path.rstrip("/"), sorted(parse_qsl(b.query)))
    return True


def url(value, base=None):
    try:
        if not isinstance(value, str) or not value or len(value) > 1000:
            return None
        if any(ord(char) < 33 or char == "\\" for char in value):
            return None
        target = discovery.clean_url(urljoin(base or "", value))
        parsed = urlsplit(target)
        if any(ord(char) > 127 for char in parsed.netloc) or not re.fullmatch(r"[a-z0-9.-]+", parsed.hostname):
            return None
        if "." not in parsed.hostname or parsed.port not in (None, 443 if parsed.scheme == "https" else 80):
            return None
        return target
    except (ValueError, TypeError):
        return None


def approved_addresses(host, port):
    try:
        answers = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as error:
        raise discovery.SourceError("dns_unavailable") from error
    addresses = sorted({answer[4][0] for answer in answers})
    if not addresses:
        raise discovery.SourceError("dns_unavailable")
    for value in addresses:
        address = ipaddress.ip_address(value)
        if (not address.is_global or address.is_multicast or address.is_reserved
                or address.is_loopback or address.is_link_local
                or getattr(address, "ipv4_mapped", None) is not None):
            raise discovery.SourceError("dns_non_public")
    return addresses


def pinned_request(target, limit):
    """Use the resolved numeric addresses with the original HTTP host and TLS identity."""
    parsed = urlsplit(target)
    port = parsed.port or (443 if parsed.scheme == "https" else 80)
    addresses = approved_addresses(parsed.hostname, port)
    for address in addresses:
        tcp = None
        try:
            tcp = socket.create_connection((address, port), timeout=8)
            if parsed.scheme == "https":
                tcp = ssl.create_default_context().wrap_socket(tcp, server_hostname=parsed.hostname)
        except OSError:
            if tcp:
                tcp.close()
            continue
        connection = http.client.HTTPConnection(parsed.netloc, timeout=8)
        connection.sock = tcp
        try:
            path = parsed.path or "/"
            if parsed.query:
                path += "?" + parsed.query
            connection.request("GET", path, headers={"User-Agent": AGENT + "/2.0", "Accept-Encoding": "identity"})
            response = connection.getresponse()
            headers = {key.lower(): value for key, value in response.getheaders()}
            body = response.read(limit + 1) if response.status == 200 else b""
            if len(body) > limit:
                raise discovery.SourceError("size_limit")
            return response.status, headers, body
        except (OSError, http.client.HTTPException) as error:
            raise discovery.SourceError("network_error") from error
        finally:
            connection.close()
    raise discovery.SourceError("network_error")


class LiveCollector:
    """Reuse V2 URL, social access and exclusion rules with DNS-pinned transport."""

    def __init__(self, cancelled=lambda: False, request=pinned_request):
        self.cancelled = cancelled
        self.request = request
        self.remaining = MAX_REQUESTS
        self.robots = {}
        self.last = {}
        self.captures = {}

    def fetch(self, target, hosts, *, robots=False):
        for _ in range(4):
            if self.cancelled():
                raise discovery.SourceError("cancelled")
            target = url(target)
            if not target or urlsplit(target).hostname not in hosts:
                raise discovery.SourceError("domain_rejected")
            parsed = urlsplit(target)
            origin = parsed.scheme + "://" + parsed.netloc
            delay = 1
            if not robots:
                if discovery.PRIVATE.search(unquote(parsed.path + "?" + parsed.query)):
                    raise discovery.SourceError("private_path")
                if parsed.hostname in discovery.FB and discovery.facebook_state("", target) != "read":
                    raise discovery.SourceError("login_required")
                if origin not in self.robots:
                    status, _, raw, _ = self.fetch(origin + "/robots.txt", hosts, robots=True)
                    if status not in (200, 404):
                        raise discovery.SourceError("robots_unavailable")
                    rule = RobotFileParser()
                    rule.parse(raw.decode("utf-8", "replace").splitlines())
                    self.robots[origin] = rule
                rule = self.robots[origin]
                if not rule.can_fetch(AGENT, target):
                    raise discovery.SourceError("robots_disallowed")
                delay = max(1, rule.crawl_delay(AGENT) or 0)
                if delay > 15:
                    raise discovery.SourceError("crawl_delay_outside_budget")
            if self.remaining < 1:
                raise discovery.SourceError("request_limit")
            self.remaining -= 1
            time.sleep(max(0, delay - (time.monotonic() - self.last.get(origin, 0))))
            if self.cancelled():
                raise discovery.SourceError("cancelled")
            self.last[origin] = time.monotonic()
            status, headers, raw = self.request(target, 256_000 if robots else MAX_BYTES)
            if status not in (301, 302, 303, 307, 308):
                return status, headers, raw, target
            target = url(headers.get("location", ""), target)
        raise discovery.SourceError("redirect_limit")

    def read(self, target):
        if target in self.captures:
            return self.captures[target]
        host = urlsplit(target).hostname
        root = host.removeprefix("www.")
        status, headers, raw, final = self.fetch(target, {host, root, "www." + root})
        if status != 200:
            raise discovery.SourceError({401: "access_denied", 403: "access_denied",
                                        429: "rate_limited"}.get(status, f"http_{status}"))
        if headers.get("content-encoding", "identity").lower() != "identity":
            raise discovery.SourceError("unsupported_content_encoding")
        mime = headers.get("content-type", "").partition(";")[0].lower()
        if raw.startswith(b"%PDF"):
            text = pdf_text(raw)
            kind = "pdf"
        elif mime in ("text/html", "application/xhtml+xml", "text/plain", "application/xml", "text/xml"):
            text = raw.decode("utf-8", "replace")
            kind = "xml" if mime.endswith("/xml") else "html"
        else:
            raise discovery.SourceError("unsupported_source_type")
        if host in discovery.FB:
            state = discovery.facebook_state(text, final)
            if state != "read":
                raise discovery.SourceError(state)
            kind = "facebook"
        result = {"url": target, "finalUrl": final, "type": kind, "status": "read",
                  "checkedAt": stamp(), "captureSha256": hashlib.sha256(raw).hexdigest(), "text": text}
        self.captures[target] = result
        return result


def pdf_text(raw):
    try:
        import pymupdf
    except ImportError as error:
        raise discovery.SourceError("pdf_dependency_missing") from error
    try:
        with pymupdf.open(stream=raw, filetype="pdf") as doc:
            if len(doc) <= 12 and not doc.needs_pass:
                text = "\n".join(page.get_text(sort=True) for page in doc)
                if text.strip():
                    return text
    except RuntimeError as error:
        raise discovery.SourceError("pdf_unreadable") from error
    raise discovery.SourceError("pdf_review_needed")


def safe_text(value):
    value = " ".join(value.split())
    return PRIVATE_TEXT.sub("[redacted]", value)


class Content(HTMLParser):
    def __init__(self, body):
        super().__init__(convert_charrefs=True)
        self.hidden = []
        self.active = []
        self.parts = []
        self.text = []
        self.links = []
        self.heading = ""
        self.headings = []
        self.feed(body)
        self.close()
        self.flush()

    def flush(self):
        paragraph = safe_text(" ".join(self.parts))
        self.parts.clear()
        if (paragraph and not PRIVATE_LABEL.search(paragraph[:35])
                and (not PRIVATE_SECTION.search(self.heading) or paragraph == self.heading)
                and "[redacted]" not in paragraph):
            self.text.append(paragraph[:2500])

    def handle_starttag(self, tag, attrs):
        if tag in {"script", "style", "noscript", "template", "svg"}:
            self.hidden.append(tag)
            return
        if self.hidden:
            return
        if tag in BLOCKS or tag in HEADINGS:
            self.flush()
        if tag == "a" or tag in HEADINGS:
            self.active.append((tag, dict(attrs).get("href"), [], []))
        if tag == "img":
            data = dict(attrs)
            alt = re.sub(r"[ _-]+logo$", "", data.get("alt") or "", flags=re.I)
            for active, _, _, images in self.active:
                if active == "a" and alt:
                    images.append(alt.replace("-", " "))

    def handle_endtag(self, tag):
        if self.hidden:
            if tag == self.hidden[-1]:
                self.hidden.pop()
            return
        if self.active and self.active[-1][0] == tag:
            _, href, parts, images = self.active.pop()
            label = safe_text(" ".join(parts or images))
            if tag in HEADINGS:
                self.heading = label
                self.headings.append(label)
            elif href and label:
                self.links.append((label, href, self.heading))
        if tag in BLOCKS or tag in HEADINGS:
            self.flush()

    def handle_data(self, data):
        if not self.hidden and data.strip():
            self.parts.append(data)
            for _, _, parts, _ in self.active:
                parts.append(data)


def registry_match(page, target, existing):
    key = canonical_name(target if not existing else existing["name"])
    aliases = {key, canonical_name(target)}
    if existing:
        aliases.update(canonical_name(item) for item in re.findall(r"\(([^)]*)\)", existing["name"]))
    requested = url(target)
    matches = {
        (heading, destination)
        for label, href, heading in page.links
        if label.casefold() in ("learn more", "visit website", "website")
        and (destination := url(href, REGISTRY))
        and host_key(destination) != host_key(REGISTRY)
        and (same_site(destination, requested) if requested else canonical_name(heading) in aliases)
    }
    return next(iter(matches)) if len(matches) == 1 else None


def anchor_fragment(label, destination):
    return f'<a href="{escape(destination, quote=True)}">{escape(label)}</a>'


def capture(raw, page, authority, fragments=()):
    paragraphs = page.text if page is not None else [safe_text(line) for line in raw["text"].splitlines()]
    body = "\n".join(dict.fromkeys(line for line in paragraphs if line))[:70_000]
    body += "\n" + "\n".join(dict.fromkeys(fragments))
    return {**raw, "status": "read", "text": body, "sha256": digest(body), "authority": authority}


def association_id(name):
    slug = "-".join(canonical_name(name).split())
    return "association-" + slug[:100]


def focus_key(value):
    return re.sub(r"\s+(?:basketball club|basketball|club)$", "", canonical_name(value))


def scheduled_clubs(directory, focus_club, examined_clubs):
    if focus_club:
        exact = canonical_name(focus_club)
        if exact in directory:
            return [directory[exact]]
        return [item for key, item in directory.items() if focus_key(key) == focus_key(focus_club)]
    examined = {canonical_name(name) for name in examined_clubs}
    return sorted(directory.values(), key=lambda item: canonical_name(item["name"]) in examined)[:MAX_CLUBS]


def collect(target, existing=None, *, scope="full", cancelled=lambda: False, progress=lambda _: None,
            collector=None, focus_club="", examined_clubs=()):
    """Collect evidence only from the registry, a verified Association, or a listed club."""
    collector = collector or LiveCollector(cancelled)
    results = {"association": None, "registry": None, "sources": [], "clubLinks": [],
               "examinedClubs": [], "reviews": []}

    def issue(location, reason):
        results["reviews"].append({"target": target, "sourceUrl": location, "reason": reason})

    def read(location):
        if cancelled():
            return None
        try:
            return collector.read(location)
        except discovery.SourceError as exception:
            issue(location, exception.status)
            return None

    progress("Checking Basketball Queensland association registry")
    raw = read(REGISTRY)
    verified = None
    if raw:
        page = Content(raw["text"])
        verified = registry_match(page, target, existing)
        # Registry cards contain contact fields. Persist only the matched identity evidence.
        if verified:
            heading, official = verified
            fragment = anchor_fragment(heading, official)
            results["registry"] = {**raw, "text": fragment, "sha256": digest(fragment), "authority": "state_registry"}
    if not verified and not (existing and existing.get("sourceUrl")):
        issue(REGISTRY, "Association identity or official website was not uniquely established")
        return results
    heading, official = verified or (existing["name"], existing["sourceUrl"])
    name = existing["name"] if existing else heading
    seed = url(existing.get("sourceUrl")) if existing else official
    seed = seed or official
    if not seed:
        return results
    results["association"] = {"id": existing["id"] if existing else association_id(name),
                              "name": name, "sourceUrl": seed,
                              "checkedAt": raw["checkedAt"] if verified else existing["checkedAt"]}
    association_sites = [seed, official]
    root = urljoin(official, "/")
    if host_key(official) not in discovery.FB and host_key(official) != "websites.mygameday.app":
        association_sites.append(root)
    queue = deque((site, "official_association", 0, None) for site in dict.fromkeys(association_sites))
    seen = set()
    directory = {}
    discovering = True
    progress("Collecting bounded official directory and training sources")
    while not cancelled():
        budget_left = getattr(collector, "remaining", 1) > 0
        if discovering and (not queue or len(seen) >= min(MAX_ASSOCIATION_SOURCES, MAX_SOURCES)
                            or not budget_left):
            discovering = False
            selected = scheduled_clubs(directory, focus_club, examined_clubs)
            if focus_club and len(selected) != 1:
                issue(seed, "Focused Club could not be uniquely bound to an official directory link")
                break
            results["clubLinks"].extend(selected)
            queue = deque((item["url"], "official_club", 0, item["name"]) for item in selected)
        if not queue or not budget_left or len(seen) >= MAX_SOURCES:
            break
        location, authority, depth, club_context = queue.popleft()
        if not location or location in seen:
            continue
        seen.add(location)
        raw = read(location)
        if club_context and depth == 0 and not cancelled():
            if raw or not results["reviews"] or results["reviews"][-1]["reason"] != "request_limit":
                results["examinedClubs"].append(canonical_name(club_context))
        if not raw:
            continue
        page = Content(raw["text"]) if raw["type"] in ("html", "facebook") else None
        if page is None and raw["type"] == "xml":
            if authority == "official_association":
                for link in re.findall(r"<loc>([^<]+)</loc>", raw["text"], flags=re.I):
                    destination = url(link.strip(), raw["finalUrl"])
                    if destination and same_site(destination, location) and (
                        CLUB_DIRECTORY.search(urlsplit(destination).path.replace("-", " "))
                        or (scope != "clubs" and TRAINING.search(urlsplit(destination).path))
                    ):
                        queue.append((destination, authority, 1, None))
            continue
        allowed_links = []
        if page:
            for label, href, context in page.links:
                link = url(href, raw["finalUrl"])
                if not link or PRIVATE_LABEL.search(label) or discovery.PRIVATE.search(urlsplit(link).path):
                    continue
                if "[redacted]" in label or PRIVATE_TEXT.search(link):
                    continue
                allowed_links.append((label, link, context))
        captured = capture(raw, page, authority, [
            anchor_fragment(label, link) for label, link, _ in allowed_links[:80]
        ])
        if club_context:
            captured["clubName"] = club_context
        results["sources"].append(captured)
        if not page:
            continue
        directory_path = bool(CLUB_DIRECTORY.search(urlsplit(location).path.strip("/").replace("-", " ")))
        directory_heading = any(CLUB_DIRECTORY.search(heading) for heading in page.headings)
        for label, link, context in allowed_links[:80]:
            recognized = (CLUB_DIRECTORY.search(label) or JUNIOR_INFO.fullmatch(label) or (scope != "clubs" and (
                TRAINING.search(label) or TRAINING.search(urlsplit(link).path))))
            if depth < 2 and recognized and same_site(link, raw["finalUrl"]):
                queue.appendleft((link, authority, depth + 1, club_context))
            if authority != "official_association":
                if (depth == 0 and club_context and same_site(location, seed)
                        and not same_site(link, raw["finalUrl"])
                        and label.casefold() in {"website", "club website", "visit website", "visit club website"}):
                    queue.appendleft((link, authority, depth + 1, club_context))
                continue
            # Only addressable names inside a club-directory context. Generic buttons
            # and headings cannot establish affiliation or ownership.
            if not (CLUB_DIRECTORY.search(context) or (directory_path and not directory_heading)):
                continue
            if recognized or GENERAL_LINK.fullmatch(label) or not re.search(r"\w+\s+\w+", label):
                continue
            club_profile = same_site(link, location) and bool(
                re.match(r"^/(?:clubs|our-clubs)/[^/]+/?$", urlsplit(link).path)
            )
            if (not CLUB_DIRECTORY.search(context) and not club_profile
                    and not re.search(r"\b(?:basketball|club)\b", label, re.I)):
                continue
            key = canonical_name(label)
            if key == canonical_name(name) or key in directory:
                continue
            fragment = anchor_fragment(label, link)
            directory[key] = {"name": label, "url": link, "sourceUrl": raw["finalUrl"],
                              "sourceSha256": captured["sha256"], "fragment": fragment}
        if depth == 0 and location == root:
            queue.append((urljoin(root, "/sitemap.xml"), authority, 1, None))
    if not results["clubLinks"] and scope != "venues" and not focus_club and not cancelled():
        issue(seed, "No automatically attributable Club links found in bounded directory sources")
    return results
