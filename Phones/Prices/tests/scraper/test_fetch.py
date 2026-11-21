"""The fetch loop: slices, resume, refresh, retries, blocking, the end of a listing."""

# pylint: disable=missing-function-docstring,missing-class-docstring,too-few-public-methods

import pytest

from src.scraper import fetch as fetch_module
from src.scraper.catalog import Selection
from src.scraper.errors import Blocked, ListingEnded, PageRejected, ScraperError, SiteChanged
from src.scraper.fetch import Page, check, fetch_catalog
from src.scraper.plan import Plan, Slice
from src.scraper.store import Snapshot, read_plan, write_plan

from .conftest import OPTIONS, YEARS, FakeFetcher, make_page


@pytest.fixture(autouse=True)
def no_waiting(monkeypatch):
    """The retry pauses are real seconds in production: none of them may reach a test."""
    monkeypatch.setattr(fetch_module.config, "RETRY_WAITS", (1, 2, 3))


def run(fetcher, directory, **options):
    pauses: list[float] = []
    summary = fetch_catalog(fetcher, directory, sleep=pauses.append, **options)
    return summary, pauses


def test_plans_the_slices_then_fetches_every_page_of_each(tmp_path):
    fetcher = FakeFetcher(last=3)
    summary, _ = run(fetcher, tmp_path)

    plan = read_plan(tmp_path)
    slices = plan.slices
    assert plan.options == OPTIONS and plan.total == 635
    assert [s.key for s in slices] == [
        "apple-9001",
        "big-one-9002-2023",
        "big-one-9002-2024",
        "big-one-9002-2025",
        "big-one-9002-2026",
        "tiny-9003",
    ]
    assert (summary.slices, summary.fetched, summary.skipped) == (6, 18, 0)
    assert fetcher.discovered == 1 and fetcher.prepared == 1
    for one in slices:
        snapshot = Snapshot(tmp_path / one.key)
        assert snapshot.missing() == [] and len(snapshot.pages) == 3
        assert snapshot.selection == one.selection(OPTIONS)


def test_a_slice_address_carries_its_ids_and_the_options(tmp_path):
    fetcher = FakeFetcher(last=1)
    run(fetcher, tmp_path, only=["apple"])
    ids = "-".join(map(str, sorted((9001, *YEARS.values()))))
    assert fetcher.requested == [
        f"https://www.idealo.it/cat/19116F{ids}{OPTIONS}/cellulari-e-smartphone.html"
    ]


def test_only_limits_the_run_by_key_prefix(tmp_path):
    summary, _ = run(FakeFetcher(last=1), tmp_path, only=["tiny", "big-one-9002-2025"])
    assert summary.slices == 2
    assert not (tmp_path / "apple-9001").exists()


def test_only_matching_nothing_is_an_error(tmp_path):
    with pytest.raises(ScraperError, match="no slice starts with nope"):
        run(FakeFetcher(), tmp_path, only=["nope"])


def test_pauses_come_between_requests_never_before_the_first(tmp_path):
    _, pauses = run(FakeFetcher(last=2), tmp_path, only=["apple", "tiny"])
    assert len(pauses) == 4 - 1 and max(pauses) < 10


def test_a_rerun_skips_what_is_saved_and_does_not_plan_again(tmp_path):
    run(FakeFetcher(last=2), tmp_path)
    again = FakeFetcher(last=2)
    summary, _ = run(again, tmp_path)
    assert (summary.fetched, summary.skipped) == (0, 12)
    assert not again.requested and again.discovered == 0


def test_resumes_after_an_interruption(tmp_path):
    run(FakeFetcher(last=3), tmp_path, max_pages=1)
    resumed = FakeFetcher(last=3)
    summary, _ = run(resumed, tmp_path)
    assert (summary.fetched, summary.skipped) == (12, 6)


def test_refresh_downloads_everything_again(tmp_path):
    run(FakeFetcher(last=2), tmp_path)
    again = FakeFetcher(last=2)
    summary, _ = run(again, tmp_path, refresh=True)
    assert summary.fetched == 12 and len(again.requested) == 12


def test_the_listing_ending_before_the_announced_last_page_is_not_a_failure(tmp_path):
    fetcher = FakeFetcher(last=112, reachable=3, total=108)  # 108 products: 3 pages, then page 1
    summary, pauses = run(fetcher, tmp_path, only=["apple"])

    assert summary.fetched == 3
    assert len(pauses) == 3 and max(pauses) < 10  # the end is not retried
    assert len(fetcher.requested) == 4  # pages 1-3 and the page that came back as page 1
    snapshot = Snapshot(tmp_path / "apple-9001")
    assert snapshot.last_page == 3 and snapshot.missing() == []


def test_a_slice_with_a_single_page_stops_there(tmp_path):
    fetcher = FakeFetcher(last=1)
    run(fetcher, tmp_path, only=["tiny"])
    assert len(fetcher.requested) == 1


def test_a_challenge_page_is_retried_after_a_pause(tmp_path):
    challenge = Page(200, b"<html>checking your browser</html>", None, None)
    fetcher = FakeFetcher(last=1, script={1: [challenge]})
    summary, pauses = run(fetcher, tmp_path, only=["tiny"])

    assert summary.fetched == 1
    assert pauses == [1]  # the first retry wait, nothing else
    assert len(fetcher.requested) == 2


def test_a_navigation_error_is_retried_too(tmp_path):
    class Flaky(FakeFetcher):
        def get(self, url):
            if not self.requested:
                self.requested.append(url)
                raise PageRejected("navigation failed: timeout")
            return super().get(url)

    summary, _ = run(Flaky(last=1), tmp_path, only=["tiny"])
    assert summary.fetched == 1


def test_a_page_that_never_comes_right_blocks_the_run_and_keeps_the_rest(tmp_path):
    forbidden = Page(403, b"denied", None, None)
    fetcher = FakeFetcher(last=4, script={3: [forbidden] * 10})

    with pytest.raises(Blocked, match="page 3"):
        run(fetcher, tmp_path)
    assert sorted(Snapshot(tmp_path / "apple-9001").pages) == [1, 2]
    assert not (tmp_path / "tiny-9003").exists()


def test_a_slice_over_the_capacity_is_reported_as_cut_off(tmp_path):
    summary, _ = run(FakeFetcher(last=1, total=900), tmp_path, only=["tiny"])
    assert summary.truncated == ["tiny-9003"]
    summary, _ = run(FakeFetcher(last=1, total=100), tmp_path / "other", only=["tiny"])
    assert not summary.truncated


@pytest.mark.parametrize(
    "page, message",
    [
        (Page(403, b"x", None, None), "HTTP 403"),
        (Page(200, b"<html></html>", 1, 1), "no product tiles"),
        (Page(200, b'<li data-testid="result-item"></li>', 1, 1), "still shows used"),
        (make_page(2, 5), "expected 1"),
        (make_page(1, 5, current=None), "expected 1"),
    ],
)
def test_check_rejects_what_is_not_the_asked_page(page, message):
    with pytest.raises(PageRejected, match=message):
        check(page, 1)


def test_check_accepts_a_good_page():
    check(make_page(7, 9), 7)


def test_check_reads_page_1_for_a_later_page_as_the_end_of_the_listing():
    with pytest.raises(ListingEnded):
        check(make_page(1, 112), 15)


def test_a_slice_fetched_with_other_filters_is_refused_not_mixed(tmp_path):
    old = Snapshot(tmp_path / "apple-9001")
    old.selection = Selection((1,), "oOLD")
    old.save(1, b"a", 4)

    with pytest.raises(ScraperError, match="other filters"):
        run(FakeFetcher(last=2), tmp_path, only=["apple"])


def test_refresh_replaces_a_slice_made_with_other_filters(tmp_path):
    old = Snapshot(tmp_path / "apple-9001")
    old.selection = Selection((1,), "oOLD")
    old.save(1, b"stale", 9)

    summary, _ = run(FakeFetcher(last=2), tmp_path, only=["apple"], refresh=True)
    assert summary.fetched == 2
    assert b"stale" not in (tmp_path / "apple-9001" / "page-0001.html").read_bytes()
    assert Snapshot(tmp_path / "apple-9001").selection.options == OPTIONS


def test_a_plan_made_with_other_options_is_refused(tmp_path):
    run(FakeFetcher(last=1), tmp_path, only=["tiny"])

    class Other(FakeFetcher):
        def prepare(self):
            return "oOTHER"

    with pytest.raises(ScraperError, match="plan made with options"):
        run(Other(last=1), tmp_path)


def test_session_setup_that_never_works_blocks_the_run(tmp_path):
    class NoSetup(FakeFetcher):
        def prepare(self):
            raise PageRejected("no cookie banner button")

    with pytest.raises(Blocked, match="session setup"):
        run(NoSetup(last=1), tmp_path)


def test_a_discovery_that_never_works_blocks_the_run(tmp_path):
    class NoDiscovery(FakeFetcher):
        def discover(self, options):
            raise PageRejected("filter option not found")

    with pytest.raises(Blocked, match="filter discovery"):
        run(NoDiscovery(last=1), tmp_path)
    assert read_plan(tmp_path) is None


def test_a_discovery_with_the_wrong_years_is_refused(tmp_path):
    class WrongYears(FakeFetcher):
        def discover(self, options):
            discovery = super().discover(options)
            return type(discovery)({2022: 1}, discovery.brands)

    with pytest.raises(SiteChanged, match="expected the years"):
        run(WrongYears(last=1), tmp_path)


def test_the_announced_count_overrules_a_pagination_bar_that_stops_short(tmp_path):
    # 50 products take two pages, but the bar claims one (a two-page bar shows "1" only)
    fetcher = FakeFetcher(last=1, reachable=2, total=50)
    summary, _ = run(fetcher, tmp_path, only=["tiny"])

    assert summary.fetched == 2
    snapshot = Snapshot(tmp_path / "tiny-9003")
    assert snapshot.last_page == 2 and snapshot.missing() == []


def test_a_rerun_repairs_a_slice_an_earlier_run_ended_too_soon(tmp_path):
    slices = [Slice("tiny-9003", "Tiny", (9003, *YEARS.values()), 50)]
    write_plan(tmp_path, Plan(OPTIONS, slices, 50))
    early = Snapshot(tmp_path / "tiny-9003")
    early.selection = Selection((9003, *YEARS.values()), OPTIONS)
    early.save(1, b'<li data-testid="result-item"></li>', 1, 50)  # bar said 1, 50 take 2 pages

    fetcher = FakeFetcher(last=1, reachable=2, total=50)
    summary, _ = run(fetcher, tmp_path, only=["tiny"])
    assert (summary.fetched, summary.skipped) == (1, 1)
    assert Snapshot(tmp_path / "tiny-9003").last_page == 2


def test_a_page_1_answer_where_the_count_says_there_is_more_is_retried(tmp_path):
    # 108 products are 3 pages: page 2 answered with page 1 is a hiccup, not the end
    hiccup = make_page(1, 3, total=108)
    fetcher = FakeFetcher(last=3, script={2: [hiccup]})
    summary, pauses = run(fetcher, tmp_path, only=["tiny"])

    assert summary.fetched == 3 and pauses.count(1) == 1  # one retry wait, then page 2 is fine
    assert Snapshot(tmp_path / "tiny-9003").missing() == []


def test_an_end_the_site_keeps_confirming_is_accepted_with_a_warning_and_remembered(
    tmp_path, caplog
):
    # the count announces 3 pages, the site serves 1: after the retries the site is believed
    fetcher = FakeFetcher(last=3, reachable=1, total=108)
    summary, _ = run(fetcher, tmp_path, only=["tiny"])

    assert summary.fetched == 1
    assert "stayed invalid" in caplog.text
    snapshot = Snapshot(tmp_path / "tiny-9003")
    assert snapshot.ended and snapshot.last_page == 1 and snapshot.missing() == []

    again = FakeFetcher(last=3, reachable=1, total=108)
    summary, _ = run(again, tmp_path, only=["tiny"])
    assert not again.requested and summary.skipped == 1  # a confirmed end is not asked again


def test_a_listing_that_ends_beyond_the_announced_pages_needs_no_retry(tmp_path):
    fetcher = FakeFetcher(last=112, reachable=2, total=72)  # 72 products: 2 pages, 3rd is page 1
    _, pauses = run(fetcher, tmp_path, only=["tiny"])
    assert max(pauses) < 10  # no retry wait
    assert Snapshot(tmp_path / "tiny-9003").ended


def test_refresh_forgets_a_confirmed_end(tmp_path):
    run(FakeFetcher(last=3, reachable=1, total=108), tmp_path, only=["tiny"])
    summary, _ = run(FakeFetcher(last=3), tmp_path, only=["tiny"], refresh=True)
    snapshot = Snapshot(tmp_path / "tiny-9003")
    assert summary.fetched == 3 and snapshot.last_page == 3 and not snapshot.ended


def test_brands_that_do_not_add_up_to_the_catalogue_are_reported(tmp_path, caplog):
    fetcher = FakeFetcher(last=1)
    fetcher.catalog_total = 640  # the brands announce 635
    run(fetcher, tmp_path, only=["tiny"])
    assert "5 are in no brand" in caplog.text
