#!/usr/bin/env python3
"""Fetch Lucide icons (ISC licence, https://lucide.dev/icons) as SVG files for pptx_kit.icon().

    python3 pptx_icons.py --dir work/<job>/assets/icons user sparkles shield-check

The version is pinned so every deck draws the same glyphs; files already present are kept.
Browse names at https://lucide.dev/icons. Exit 1 when a name does not exist.
"""

import argparse
import subprocess
import sys
from pathlib import Path

LUCIDE = "1.61.0"
URL = "https://unpkg.com/lucide-static@{v}/icons/{name}.svg"


def fetch(names, out_dir):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    missing = []
    for name in names:
        path = out_dir / f"{name}.svg"
        if path.exists():
            continue
        # curl, not urllib: it uses the system trust store, which corporate proxies' CAs are added to
        res = subprocess.run(["curl", "-sfL", "--max-time", "20", URL.format(v=LUCIDE, name=name)], capture_output=True)
        svg = res.stdout.decode("utf-8", "replace")
        if res.returncode or "<svg" not in svg:
            missing.append(name)
            continue
        path.write_text(svg, encoding="utf-8")
        print(f"icon {name}")
    return missing


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dir", required=True, help="output folder (e.g. work/<job>/assets/icons)")
    ap.add_argument("names", nargs="+")
    a = ap.parse_args(argv)
    missing = fetch(a.names, a.dir)
    if missing:
        sys.exit(f"unknown Lucide icon(s) {', '.join(missing)}: check names at https://lucide.dev/icons")
    print(f"{len(a.names)} icon(s) in {a.dir} (Lucide {LUCIDE})")


if __name__ == "__main__":
    main()
