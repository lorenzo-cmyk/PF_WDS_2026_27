"""Fixtures of the proxycheck tests: nothing leaves this machine (the guard is shared with the
scraper tests, whose fake SOCKS5 server these tests use too), and log records show on stderr."""

# pylint: disable=unused-import
from ..scraper.support import block_network_fixture, stderr_logging_fixture
