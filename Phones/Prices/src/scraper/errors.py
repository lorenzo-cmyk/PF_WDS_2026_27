"""The exceptions that end a run."""


class ScraperError(Exception):
    """Base class: the command line prints the message and exits."""


class BrowserError(ScraperError):
    """Chrome could not be found, started, or a navigation failed."""


class PageRejected(ScraperError):
    """The server answered, but not with the catalogue page that was asked for."""


class ListingEnded(ScraperError):
    """The site sent page 1 back for a later page: the listing has no more pages."""


class EarlyEnd(PageRejected):
    """Page 1 came back for a page the announced product count says should exist."""


class SiteChanged(ScraperError):
    """The site no longer looks like what the scraper expects (a filter or a year is gone)."""


class Blocked(ScraperError):
    """A page stayed invalid after every retry: the run stops, a rerun resumes."""
