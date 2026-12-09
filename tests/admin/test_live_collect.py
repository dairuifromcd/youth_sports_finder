"""Local fixtures exercise the official-source and socket trust boundaries."""

import socket
import unittest
from unittest.mock import patch

from scripts.admin import live_collect as live
from scripts.v2.discovery import SourceError


ASSOCIATION_URL = "https://association.example.test/"
CLUB_URL = "https://club.example.test/"
DIRECTORY_URL = ASSOCIATION_URL + "our-clubs"
TRAINING_URL = CLUB_URL + "training"
REGISTRY_PAGE = """
<h2>Example District Basketball</h2>
<p>Private fixture contact: user@example.test</p>
<a href="https://association.example.test/"><span>Learn more</span></a>
<h2>Other District Basketball</h2>
<a href="https://second.example.test/">Learn more</a>
"""
PAGES = {
    live.REGISTRY: REGISTRY_PAGE,
    ASSOCIATION_URL: '<a href="/our-clubs/">Our Clubs</a><a href="/roster">Player List</a>',
    DIRECTORY_URL + "/": (
        '<h2>Affiliated Clubs</h2><a href="https://club.example.test/">Example Comets Basketball Club</a>'
        '<h2>Related News</h2><a href="https://unverified.example.test/">Other Basketball Club</a>'
    ),
    CLUB_URL: '<a href="/training">Training schedule</a>',
    TRAINING_URL: '<p>Example Comets Basketball Club junior teams train at Example Hall.</p>',
    ASSOCIATION_URL + "sitemap.xml": "<urlset></urlset>",
}


class LocalSources:
    def __init__(self, pages=None):
        self.pages = PAGES if pages is None else pages
        self.requests = []

    def read(self, target):
        self.requests.append(target)
        if target not in self.pages:
            raise SourceError("fixture_not_found")
        text = self.pages[target]
        return {"url": target, "finalUrl": target, "text": text, "captureSha256": live.digest(text),
                "type": "xml" if target.endswith(".xml") else "html", "checkedAt": "2026-12-08",
                "status": "read"}


class LiveCollectorTests(unittest.TestCase):
    def test_registry_club_and_training_evidence_are_bound_without_private_links(self):
        source = LocalSources()
        found = live.collect("Example District Basketball", collector=source)
        self.assertEqual(found["association"]["sourceUrl"], ASSOCIATION_URL)
        self.assertNotIn("user@", found["registry"]["text"])
        self.assertEqual(len(found["clubLinks"]), 1)
        entry = found["clubLinks"][0]
        self.assertEqual(entry["name"], "Example Comets Basketball Club")
        directory = next(p for p in found["sources"] if p["url"].endswith("/our-clubs/"))
        self.assertEqual(directory["sha256"], live.digest(directory["text"]))
        self.assertEqual(directory["text"].count(entry["fragment"]), 1)
        self.assertEqual(directory["sha256"], entry["sourceSha256"])
        training = next(p for p in found["sources"] if p["url"] == TRAINING_URL)
        self.assertEqual(training["authority"], "official_club")
        self.assertEqual(training["clubName"], entry["name"])
        self.assertNotIn("https://unverified.example.test/", source.requests)
        self.assertNotIn(ASSOCIATION_URL + "roster", source.requests)

    def test_user_supplied_website_never_fetched_without_binding(self):
        source = LocalSources()
        found = live.collect("https://unverified.example.test/", collector=source)
        self.assertIsNone(found["association"])
        self.assertEqual(source.requests, [live.REGISTRY])
        by_url = live.collect(ASSOCIATION_URL, collector=source)
        self.assertEqual(by_url["association"]["name"], "Example District Basketball")

    def test_established_association_still_uses_approved_source_when_registry_unavailable(self):
        pages = {key: value for key, value in PAGES.items() if key != live.REGISTRY}
        existing = {"id": "established", "name": "Example District Basketball Association",
                    "checkedAt": "2026-10-01", "sourceUrl": DIRECTORY_URL + "/"}
        found = live.collect("established", existing, collector=LocalSources(pages))
        self.assertEqual(found["association"], existing)
        self.assertEqual(len(found["clubLinks"]), 1)

    def test_logo_name_is_retained_and_club_scope_excludes_training(self):
        pages = {**PAGES, DIRECTORY_URL + "/": (
            '<h2>Independent Clubs</h2><a href="https://club.example.test/">'
            '<img alt="Example Comets-logo" src="/club.png"></a>'
        )}
        source = LocalSources(pages)
        found = live.collect(ASSOCIATION_URL, scope="clubs", collector=source)
        self.assertEqual(found["clubLinks"][0]["name"], "Example Comets")
        self.assertNotIn(TRAINING_URL, source.requests)

    def test_continuation_collects_unexamined_club_first_within_source_limit(self):
        new_club_url = "https://second-club.example.test/"
        pages = {**PAGES, DIRECTORY_URL + "/": (
            '<h2>Affiliated Clubs</h2><a href="https://club.example.test/">First Basketball Club</a>'
            f'<a href="{new_club_url}">Second Basketball Club</a>'
        ), new_club_url: '<h2>Second Basketball Club</h2>'}
        prior = ("First Basketball Club",)
        with patch.object(live, "MAX_SOURCES", 4):
            source = LocalSources(pages)
            found = live.collect(ASSOCIATION_URL, scope="clubs", examined_clubs=prior, collector=source)
        self.assertEqual(len(source.requests), 5)  # The registry plus four bounded sources.
        self.assertEqual(found["examinedClubs"], ["second basketball club"])
        self.assertNotIn(CLUB_URL, source.requests)
        self.assertEqual(found["clubLinks"][0]["url"], new_club_url)

    def test_focused_club_uses_directory_bound_profile_and_only_its_official_site(self):
        profile = ASSOCIATION_URL + "clubs/north-brisbane-dragons"
        pages = {**PAGES, DIRECTORY_URL + "/": (
            f'<a href="{profile}">North Brisbane Dragons</a><a href="{CLUB_URL}">Other Basketball Club</a>'
        ), profile: '<a href="https://dragons.example.test/">Club website</a>',
            "https://dragons.example.test/": "<h1>North Brisbane Dragons</h1>"}
        source = LocalSources(pages)
        found = live.collect(ASSOCIATION_URL, focus_club="North Brisbane Dragons Basketball Club", collector=source)
        self.assertEqual([item["name"] for item in found["clubLinks"]], ["North Brisbane Dragons"])
        self.assertEqual(found["examinedClubs"], ["north brisbane dragons"])
        self.assertIn("https://dragons.example.test/", source.requests)
        self.assertNotIn(CLUB_URL, source.requests)
        source = LocalSources(pages)
        missing = live.collect(ASSOCIATION_URL, focus_club="Unverified Other Club", collector=source)
        self.assertEqual(missing["examinedClubs"], [])
        self.assertEqual(missing["clubLinks"], [])
        self.assertNotIn(CLUB_URL, source.requests)

    def test_mixed_public_and_private_dns_answers_are_rejected(self):
        records = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 443))
                   for address in ("8.8.8.8", "127.0.0.1")]
        with patch.object(live.socket, "getaddrinfo", return_value=records):
            with self.assertRaisesRegex(SourceError, "dns_non_public"):
                live.approved_addresses("mixed.example.test", 443)

    def test_robots_disallow_and_cross_host_redirect_stop_before_request(self):
        calls = []

        def request(target, limit):
            calls.append(target)
            if target.endswith("/robots.txt"):
                return 200, {}, b"User-agent: *\nDisallow: /restricted\n"
            return 302, {"location": "https://unapproved.example.test/"}, b""

        with patch.object(live.time, "sleep"):
            collector = live.LiveCollector(request=request)
            with self.assertRaisesRegex(SourceError, "robots_disallowed"):
                collector.read(ASSOCIATION_URL + "restricted")
            self.assertEqual(calls, [ASSOCIATION_URL + "robots.txt"])
            with self.assertRaisesRegex(SourceError, "domain_rejected"):
                collector.read(ASSOCIATION_URL + "redirect")
            self.assertEqual(calls[-1], ASSOCIATION_URL + "redirect")

    def test_cancel_stops_before_socket(self):
        def must_not_call(*args):
            self.fail("A cancelled investigation attempted an HTTP request")

        collector = live.LiveCollector(cancelled=lambda: True, request=must_not_call)
        with self.assertRaisesRegex(SourceError, "cancelled"):
            collector.read(ASSOCIATION_URL)


if __name__ == "__main__":
    unittest.main()
