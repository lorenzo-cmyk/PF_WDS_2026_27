"""The command line: `python3 -m src.pingfilter FILE [-o OUTPUT]`."""

from __future__ import annotations

import argparse
import os
import shutil
import sys
from pathlib import Path

from .ping import alive_hosts, host_of


def main() -> int:
    """Read the list, ping its hosts, write the lines whose host replied."""
    ap = argparse.ArgumentParser(
        prog="python3 -m src.pingfilter",
        description="Keep only the hosts of a proxy list that answer a ping (1 s, 256 at a time).",
    )
    ap.add_argument("file", type=Path, help="the proxy list, one [user:pass@]host[:port] per line")
    ap.add_argument("-o", "--output", type=Path, help="write here instead of rewriting FILE")
    args = ap.parse_args()
    if shutil.which("ping") is None:
        sys.exit("the `ping` command was not found")
    lines = args.file.read_text(encoding="utf-8").splitlines()
    hosts = list(dict.fromkeys(h for h in map(host_of, lines) if h))  # distinct, in order
    if not hosts:
        sys.exit(f"no host found in {args.file}")
    alive = alive_hosts(hosts)
    if not alive:
        sys.exit("no host replied (no network, or ICMP is blocked): nothing written")
    kept = [ln for ln in lines if (h := host_of(ln)) is None or h in alive]
    out = args.output or args.file
    tmp = out.with_name(out.name + ".part")
    tmp.write_text("\n".join(kept) + "\n", encoding="utf-8")
    os.replace(tmp, out)
    proxies = sum(host_of(ln) is not None for ln in lines)
    left = sum(host_of(ln) is not None for ln in kept)
    print(
        f"{len(alive)} of {len(hosts)} hosts replied; {left} of {proxies} proxies kept -> {out}",
        file=sys.stderr,
    )
    return 0


sys.exit(main())
