#!/usr/bin/env python3
"""Render templates/init_lx06.sh into deploy/init.sh with URL + SHA-256 filled.

Usage:
  python tools/render_init.py --url http://<OPENWRT_IP>/xiaoai-lx06.tar.gz \
      [--package www/xiaoai-lx06.tar.gz] [--out deploy/init.sh]

The template already contains the low-RAM zram setup, package SHA-256 check,
usage-directory chmod fix and the original guardian loop.
"""
import argparse
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True, help="HTTP(S) URL of xiaoai-lx06.tar.gz")
    ap.add_argument("--package", default=str(ROOT / "www" / "xiaoai-lx06.tar.gz"),
                    help="local runtime package used to compute PKG_SHA256")
    ap.add_argument("--out", default=str(ROOT / "deploy" / "init.sh"))
    args = ap.parse_args()

    url = args.url.strip()
    if not url.startswith(("http://", "https://")) or len(url) > 512 or any(c in url for c in "\"' \t\r\n"):
        print("STOP: --url must be a plain http(s) URL without quotes/whitespace")
        return 2
    pkg = Path(args.package)
    if not pkg.is_file():
        print("STOP: runtime package not found:", pkg)
        return 2
    digest = sha256_file(pkg)
    template = (ROOT / "templates" / "init_lx06.sh").read_text(encoding="utf-8")
    if "__PKG_URL__" not in template or "__PKG_SHA256__" not in template:
        print("STOP: template is missing __PKG_URL__/__PKG_SHA256__ placeholders")
        return 3
    rendered = template.replace("__PKG_URL__", url).replace("__PKG_SHA256__", digest)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(rendered.encode("utf-8"))
    print("rendered %s (%d bytes), package %d bytes sha256=%s" %
          (out, out.stat().st_size, pkg.stat().st_size, digest))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
