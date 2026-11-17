"""Find the host of each proxy line and ping the hosts, a batch at a time."""

from __future__ import annotations

import re
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

BATCH = 256  # hosts pinged at the same time
TIMEOUT = 1  # seconds to wait for the echo reply


def host_of(line: str) -> str | None:
    """Return the host of a proxy line, or None for a blank line or a comment."""
    line = line.strip()
    if not line or line.startswith("#"):
        return None
    line = re.sub(r"^[a-z0-9]+://", "", line).rpartition("@")[2]
    if line.startswith("["):  # [IPv6] or [IPv6]:port
        return line[1:].partition("]")[0] or None
    if line.count(":") > 1:  # a bare IPv6 address
        return line
    return line.partition(":")[0] or None


def replies(host: str) -> bool:
    """Send one ICMP echo request to `host`; tell whether it answered within TIMEOUT."""
    try:
        result = subprocess.run(
            ["ping", "-c", "1", "-W", str(TIMEOUT), host],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=TIMEOUT + 4,  # name resolution is not covered by -W
            check=False,
        )
    except (subprocess.TimeoutExpired, OSError):
        return False
    return result.returncode == 0


def alive_hosts(hosts: list[str]) -> set[str]:
    """Ping the hosts, BATCH at a time and each batch in parallel; return those that answer."""
    alive: set[str] = set()
    batches = [hosts[i : i + BATCH] for i in range(0, len(hosts), BATCH)]
    for n, batch in enumerate(batches, 1):
        with ThreadPoolExecutor(max_workers=len(batch)) as pool:
            answers = list(pool.map(replies, batch))
        alive |= {h for h, ok in zip(batch, answers) if ok}
        print(f"batch {n}/{len(batches)}: {sum(answers)} of {len(batch)} replied", file=sys.stderr)
    return alive
