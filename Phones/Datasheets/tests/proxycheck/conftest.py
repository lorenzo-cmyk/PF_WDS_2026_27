"""Fixtures of the proxycheck tests: nothing leaves this machine (the guard is shared with the
scraper tests, whose fake SOCKS5 server these tests use too)."""

from ..scraper.support import block_network_fixture  # pylint: disable=unused-import
