"""Download the licensed Seatwise demo video into ``data/`` and verify its SHA-256."""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import urllib.request
from pathlib import Path

DEMO_VIDEO_URL = "https://assets.mixkit.co/videos/4385/4385-720.mp4"
DEMO_VIDEO_SHA256 = "0949077e575842910401fda801dea0aaa47f259064ccd0d32d89f53652a45af3"
DEFAULT_OUT_PATH = Path("data/demo.mp4")


def sha256_file(path: Path) -> str:
    """Return the lowercase hex SHA-256 digest of ``path``."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 256), b""):
            digest.update(chunk)
    return digest.hexdigest()


def download_demo(
    out_path: Path = DEFAULT_OUT_PATH,
    *,
    url: str = DEMO_VIDEO_URL,
    expected_sha256: str = DEMO_VIDEO_SHA256,
    force: bool = False,
) -> Path:
    """Download the demo clip to ``out_path`` and verify its SHA-256 checksum."""
    dest = Path(out_path)
    if dest.exists() and not force:
        actual = sha256_file(dest)
        if actual == expected_sha256:
            print(f"Verified existing demo clip: {dest} ({actual[:12]}...)")
            return dest
        print(
            f"Checksum mismatch on existing {dest} (got {actual[:12]}..., "
            f"expected {expected_sha256[:12]}...); re-downloading."
        )

    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = dest.with_suffix(dest.suffix + ".part")

    req = urllib.request.Request(url, headers={"User-Agent": "seatwise-download-demo/0.1"})
    print(f"Downloading demo clip from {url} -> {dest}")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp, tmp_path.open("wb") as fh:
            shutil.copyfileobj(resp, fh, length=1024 * 256)
        actual = sha256_file(tmp_path)
        if actual != expected_sha256:
            raise ValueError(
                f"SHA-256 mismatch for {url}: got {actual}, expected {expected_sha256}"
            )
        tmp_path.replace(dest)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise

    print(f"Downloaded and verified {dest} ({dest.stat().st_size / 1e6:.2f} MB, {actual[:12]}...)")
    return dest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Download the Seatwise demo cafe clip and verify its SHA-256 checksum."
    )
    parser.add_argument(
        "--out",
        type=Path,
        default=DEFAULT_OUT_PATH,
        help=f"Destination path (default: {DEFAULT_OUT_PATH}).",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Re-download even if the file already exists with a matching checksum.",
    )
    args = parser.parse_args(argv)
    try:
        download_demo(args.out, force=args.force)
    except Exception as exc:
        print(f"download_demo: error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
