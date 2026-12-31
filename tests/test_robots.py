"""What a robots.txt lets the catalog fetch, as RFC 9309 reads it. No test touches the network."""

from collections.abc import Callable

import httpx
import pytest

from catalog import robots
from catalog.robots import DISALLOWED, MOST_CRAWL_DELAY, MOST_READ, MOST_REDIRECTS, OPEN, Rule, parse
from catalog.web import PRODUCT, USER_AGENT, client

pytestmark = pytest.mark.usefixtures("robots_asked")

Handler = Callable[[httpx.Request], httpx.Response]


def serving(handler: Handler) -> httpx.Client:
    return client(httpx.MockTransport(handler))


def allowed(text: str, path: str, product: str = PRODUCT) -> bool:
    return parse(text).refusal(f"https://example.test{path}", product) is None


class TestARule:
    @pytest.mark.parametrize(
        ("pattern", "path", "matches"),
        [
            ("/", "/anything", True),
            ("/fish", "/fish", True),
            ("/fish", "/fish.html", True),
            ("/fish", "/fishheads/yummy.html", True),
            ("/fish", "/Fish.asp", False),
            ("/fish", "/catfish", False),
            ("/fish/", "/fish/salmon.htm", True),
            ("/fish/", "/fish", False),
            ("/fish*", "/fish.html", True),
            ("/*.php", "/index.php", True),
            ("/*.php", "/folder/filename.php?parameters", True),
            ("/*.php", "/filename.php/", True),
            ("/*.php", "/", False),
            ("/*.php", "/windows.PHP", False),
            ("/*.php$", "/filename.php", True),
            ("/*.php$", "/filename.php?parameters", False),
            ("/*.php$", "/filename.php5", False),
            ("/fish*.php", "/fishheads/catfish.php?parameters", True),
            ("/fish*.php", "/Fish.PHP", False),
            ("/*.pdf", "/file/3464616/a-data-sheet.pdf", True),
            ("/*.pdf", "/file/3464616/a-data-sheet", False),
            ("/a*b*c", "/a-b-c-d", True),
            ("/a*b*c", "/a-c-b", False),
            ("/a*b*c$", "/a-b-c-b-c", True),
            ("/a*b*c$", "/a-b-c-d", False),
            # A part is not found twice: the end must come after what the parts before it took.
            ("/a*ab$", "/ab", False),
            ("/a**b", "/a-b", True),
            ("/$", "/", True),
            ("/$", "/a", False),
            ("*/private", "/a/private/b", True),
        ],
    )
    def test_matches_from_the_start_with_wildcards_and_an_end(self, pattern: str, path: str, matches: bool) -> None:
        assert Rule(False, pattern).matches(path) is matches

    def test_many_wildcards_are_matched_without_trying_every_way(self) -> None:
        # A pattern a backtracking matcher would take the age of the universe over.
        assert not Rule(False, "/" + "*a" * 40 + "$").matches("/" + "a" * 5000 + "b")

    def test_a_query_is_part_of_what_is_matched(self) -> None:
        text = "User-agent: *\nDisallow: /*?*preview=\nDisallow: /search?"
        assert not allowed(text, "/page?x=1&preview=2")
        assert not allowed(text, "/search?q=pla")
        assert allowed(text, "/search")
        assert allowed(text, "/page?x=1")

    def test_an_address_with_no_path_is_the_root(self) -> None:
        assert parse("User-agent: *\nDisallow: /$").refusal("https://example.test") == DISALLOWED

    def test_percent_encodings_are_compared_as_what_they_stand_for(self) -> None:
        text = "User-agent: *\nDisallow: /caf%c3%a9\nDisallow: /%7Ehome\nDisallow: /a%2fb"
        assert not allowed(text, "/café")
        assert not allowed(text, "/caf%C3%A9/menu")
        assert not allowed(text, "/~home")
        # A reserved character's encoding is not the character: "/a%2Fb" is not "/a/b".
        assert not allowed(text, "/a%2Fb")
        assert allowed(text, "/a/b")


class TestWhichRuleDecides:
    def test_the_longest_match_decides_whichever_comes_first(self) -> None:
        text = "User-agent: *\nDisallow: /\nAllow: /products/\nDisallow: /products/private/"
        assert not allowed(text, "/cart")
        assert allowed(text, "/products/pla")
        assert not allowed(text, "/products/private/list")

    def test_an_allow_wins_a_tie(self) -> None:
        assert allowed("User-agent: *\nDisallow: /page\nAllow: /page", "/page")
        assert allowed("User-agent: *\nAllow: /page\nDisallow: /page", "/page")

    def test_a_longer_disallow_beats_an_allow_of_everything(self) -> None:
        assert not allowed("User-agent: *\nAllow: /\nDisallow: /*.pdf", "/sheets/a.pdf")
        assert allowed("User-agent: *\nAllow: /\nDisallow: /*.pdf", "/sheets/a.html")

    def test_no_rule_that_matches_allows(self) -> None:
        assert allowed("User-agent: *\nDisallow: /admin", "/sheets/a.pdf")
        assert allowed("", "/sheets/a.pdf")

    def test_a_rule_with_no_path_decides_nothing(self) -> None:
        assert allowed("User-agent: *\nDisallow:", "/a.pdf")
        assert not allowed("User-agent: *\nAllow:\nDisallow: /", "/a.pdf")

    def test_a_path_written_without_its_slash_is_read_under_the_root(self) -> None:
        assert not allowed("User-agent: *\nDisallow: admin", "/admin/users")

    def test_robots_txt_itself_may_always_be_asked_for(self) -> None:
        assert allowed("User-agent: *\nDisallow: /", "/robots.txt")
        assert robots.Rules(unread="HTTP 503").refusal("https://example.test/robots.txt") is None


class TestWhoseGroup:
    def test_the_group_that_names_us_is_read_and_not_everyone_elses(self) -> None:
        text = f"User-agent: *\nDisallow: /\n\nUser-agent: {PRODUCT}\nDisallow: /cart"
        assert allowed(text, "/sheets/a.pdf")
        assert not allowed(text, "/cart")
        assert not allowed(text, "/sheets/a.pdf", "otherbot")

    def test_our_name_is_the_one_the_user_agent_sends(self) -> None:
        assert USER_AGENT.split()[0] == PRODUCT
        assert USER_AGENT.endswith("(+https://github.com/prism3d-app/prism3d-filament-catalog)")
        with serving(lambda request: httpx.Response(200, text=request.headers["user-agent"])) as http:
            assert http.get("https://example.test/").text.split()[0] == PRODUCT

    def test_a_name_is_compared_without_case_and_whole(self) -> None:
        assert not allowed("User-agent: PRISM3D-Filament-Catalog/1.0\nDisallow: /", "/a.pdf")
        # Another crawler's name that only begins as ours, or that ours begins with, is not ours.
        assert allowed(f"User-agent: {PRODUCT}-extra\nDisallow: /", "/a.pdf")
        assert allowed("User-agent: prism3d\nDisallow: /", "/a.pdf")

    def test_without_our_group_everyones_is_read_and_without_either_all_is_allowed(self) -> None:
        assert not allowed("User-agent: otherbot\nAllow: /\n\nUser-agent: *\nDisallow: /", "/a.pdf")
        assert allowed("User-agent: otherbot\nDisallow: /", "/a.pdf")

    def test_our_group_with_no_rules_still_sets_everyones_aside(self) -> None:
        assert allowed(f"User-agent: {PRODUCT}\nDisallow:\n\nUser-agent: *\nDisallow: /", "/a.pdf")

    def test_names_one_after_another_share_a_group_and_a_later_group_adds_to_the_first(self) -> None:
        text = (
            f"User-agent: otherbot\nUser-agent: {PRODUCT}\nDisallow: /a\n\n"
            f"User-agent: thirdbot\nDisallow: /b\n\nUser-agent: {PRODUCT}\nDisallow: /c\n"
        )
        assert [allowed(text, path) for path in ("/a", "/b", "/c")] == [False, True, False]
        assert [allowed(text, path, "otherbot") for path in ("/a", "/b", "/c")] == [False, True, True]

    def test_other_lines_and_comments_are_passed_over(self) -> None:
        text = (
            "\ufeff# a comment\nSitemap: https://example.test/sitemap.xml\nDisallow: /before-any-group\n"
            "User-agent: *   # everyone\nSitemap: https://example.test/other.xml\nnot a line\n"
            "Disallow: /cart # the cart\nHost: example.test\nDisallow: /admin\n"
        )
        assert [allowed(text, path) for path in ("/before-any-group", "/cart", "/admin", "/a")] == [
            True,
            False,
            False,
            True,
        ]


class TestCrawlDelay:
    def test_is_read_for_our_group_and_capped(self) -> None:
        assert parse("User-agent: *\nCrawl-delay: 10\nDisallow: /cart").delay() == 10.0
        assert parse(f"User-agent: *\nCrawl-delay: 10\n\nUser-agent: {PRODUCT}\nCrawl-delay: 2.5").delay() == 2.5
        assert parse("User-agent: *\nCrawl-delay: 86400").delay() == MOST_CRAWL_DELAY

    def test_none_or_one_that_is_no_number_is_no_delay(self) -> None:
        assert parse("User-agent: *\nDisallow: /cart").delay() == 0.0
        assert parse("User-agent: *\nCrawl-delay: soon\nCrawl-delay: -1\nCrawl-delay: inf").delay() == 0.0
        assert OPEN.delay() == 0.0

    def test_of_two_the_longer_is_kept_and_it_ends_a_groups_heading(self) -> None:
        text = "User-agent: *\nCrawl-delay: 3\nCrawl-delay: 7\nUser-agent: otherbot\nDisallow: /"
        assert parse(text).delay() == 7.0
        assert allowed(text, "/a.pdf")

    def test_a_host_not_asked_yet_has_none(self) -> None:
        assert robots.delay("https://example.test/a.pdf") == 0.0
        assert robots.delay("https://[bad/a.pdf") == 0.0


class TestReadingASitesRobots:
    def answering(self, status: int, text: str = "") -> tuple[httpx.Client, list[str]]:
        asked: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            asked.append(str(request.url))
            return httpx.Response(status, text=text)

        return serving(handler), asked

    def test_a_disallowed_address_is_refused_and_another_is_not(self) -> None:
        http, asked = self.answering(200, "User-agent: *\nDisallow: /*.pdf")
        assert robots.refusal(http, "https://www.maker.test/file/1/a.pdf") == DISALLOWED
        assert robots.refusal(http, "https://www.maker.test/products/pla") is None
        assert asked == ["https://www.maker.test/robots.txt"]

    def test_it_is_asked_for_once_a_run_for_each_scheme_host_and_port(self) -> None:
        http, asked = self.answering(200, "User-agent: *\nDisallow: /private")
        for url in (
            "https://www.maker.test/a.pdf",
            "https://WWW.maker.test/b.pdf?x=1",
            "https://cdn.maker.test/a.pdf",
            "http://www.maker.test/a.pdf",
            "https://www.maker.test:8443/a.pdf",
            "https://www.maker.test/private/c.pdf",
            "https://user@www.maker.test/d.pdf",
        ):
            robots.refusal(http, url)
        assert asked == [
            "https://www.maker.test/robots.txt",
            "https://cdn.maker.test/robots.txt",
            "http://www.maker.test/robots.txt",
            "https://www.maker.test:8443/robots.txt",
        ]

    @pytest.mark.parametrize("status", [400, 401, 403, 404, 410])
    def test_a_4xx_answer_is_no_robots_txt_so_nothing_is_forbidden(self, status: int) -> None:
        http, asked = self.answering(status, "User-agent: *\nDisallow: /")
        assert robots.refusal(http, "https://www.maker.test/a.pdf") is None
        assert robots.refusal(http, "https://www.maker.test/b.pdf") is None
        assert len(asked) == 1

    @pytest.mark.parametrize("status", [429, 500, 502, 503, 304])
    def test_one_that_could_not_be_read_forbids_everything_for_the_run(self, status: int) -> None:
        http, asked = self.answering(status)
        why = f"its site's robots.txt could not be read (HTTP {status}), so nothing there is fetched this run"
        assert robots.refusal(http, "https://www.maker.test/a.pdf") == why
        assert robots.refusal(http, "https://www.maker.test/b.pdf") == why
        # It is not asked for again in the run, as its answer would not be either.
        assert len(asked) == 1

    @pytest.mark.parametrize(("message", "said"), [("cannot connect", "cannot connect"), ("", "ConnectError")])
    def test_a_site_that_cannot_be_reached_forbids_everything_too(self, message: str, said: str) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError(message, request=request)

        with serving(handler) as http:
            assert robots.refusal(http, "https://www.maker.test/a.pdf") == (
                f"its site's robots.txt could not be read ({said}), so nothing there is fetched this run"
            )

    def test_a_redirect_is_followed_and_the_rules_are_the_first_hosts(self) -> None:
        asked: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            asked.append(str(request.url))
            if request.url.host == "maker.test":
                return httpx.Response(301, headers={"location": "https://www.maker.test/robots.txt"})
            return httpx.Response(200, text="User-agent: *\nDisallow: /cart")

        with serving(handler) as http:
            assert robots.refusal(http, "https://maker.test/cart") == DISALLOWED
            assert robots.refusal(http, "https://maker.test/a.pdf") is None
        assert asked == ["https://maker.test/robots.txt", "https://www.maker.test/robots.txt"]

    def test_five_redirects_are_followed_and_a_sixth_is_not(self) -> None:
        def chain(hops: int) -> Handler:
            def handler(request: httpx.Request) -> httpx.Response:
                at = int(request.url.params.get("hop", "0"))
                if at < hops:
                    return httpx.Response(302, headers={"location": f"/robots.txt?hop={at + 1}"})
                return httpx.Response(200, text="User-agent: *\nDisallow: /cart")

            return handler

        with serving(chain(MOST_REDIRECTS)) as http:
            assert robots.refusal(http, "https://five.test/cart") == DISALLOWED
        with serving(chain(MOST_REDIRECTS + 1)) as http:
            assert robots.refusal(http, "https://six.test/a.pdf") == (
                "its site's robots.txt could not be read (more than 5 redirects), so nothing there is fetched this run"
            )

    def test_a_redirect_off_https_is_not_followed(self) -> None:
        asked: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            asked.append(str(request.url))
            return httpx.Response(302, headers={"location": "http://maker.test/robots.txt"})

        with serving(handler) as http:
            assert "a redirect that does not lead to HTTPS" in str(robots.refusal(http, "https://maker.test/a.pdf"))
        assert asked == ["https://maker.test/robots.txt"]

    def test_only_the_first_of_a_very_long_one_is_read(self) -> None:
        text = "User-agent: *\nDisallow: /early\n" + "# padding\n" * (MOST_READ // 10) + "Disallow: /late\n"
        http, _ = self.answering(200, text)
        assert robots.refusal(http, "https://www.maker.test/early") == DISALLOWED
        assert robots.refusal(http, "https://www.maker.test/late") is None

    def test_bytes_that_are_not_text_forbid_nothing(self) -> None:
        with serving(lambda _: httpx.Response(200, content=b"\xff\xfe%PDF-1.7\x00\x01")) as http:
            assert robots.refusal(http, "https://www.maker.test/a.pdf") is None

    def test_each_request_for_it_takes_its_sites_turn(self) -> None:
        paced: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            if request.url.host == "maker.test":
                return httpx.Response(301, headers={"location": "https://www.maker.test/robots.txt"})
            return httpx.Response(404)

        with serving(handler) as http:
            assert robots.refusal(http, "https://maker.test/a.pdf", paced.append) is None
            assert robots.refusal(http, "https://maker.test/b.pdf", paced.append) is None
        assert paced == ["https://maker.test/robots.txt", "https://www.maker.test/robots.txt"]

    def test_what_is_no_address_is_refused_as_one(self) -> None:
        http, asked = self.answering(200)
        assert robots.refusal(http, "https://[bad/a.pdf") == "not an address"
        assert asked == []

    def test_its_crawl_delay_is_known_once_it_is_read(self) -> None:
        http, _ = self.answering(200, "User-agent: *\nCrawl-delay: 12")
        assert robots.delay("https://www.maker.test/a.pdf") == 0.0
        assert robots.refusal(http, "https://www.maker.test/a.pdf") is None
        assert robots.delay("https://www.maker.test/b.pdf") == 12.0
        assert robots.delay("https://cdn.maker.test/b.pdf") == 0.0


def test_the_client_that_reads_it_connects_only_to_public_addresses(monkeypatch: pytest.MonkeyPatch) -> None:
    """A host that resolves to this machine is not asked for its robots.txt, and so for nothing."""
    monkeypatch.setattr("socket.getaddrinfo", lambda host, port, **_: [(2, 1, 6, "", ("127.0.0.1", port))])
    with client() as http:
        assert robots.refusal(http, "https://inside.test/a.pdf") == (
            "its site's robots.txt could not be read (inside.test resolves to a private address), "
            "so nothing there is fetched this run"
        )
