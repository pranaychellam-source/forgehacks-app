"""Download the EAGLE-I outage files (2014 to 2025) into data/raw/.

They are public, from Oak Ridge National Laboratory: https://doi.org/10.6084/m9.figshare.24237376
This copy has all of 2022 and 2023. An older 2014-2022 zip stops on November 12, 2022.
About 12 GB in all. Files already there with the right checksum are kept.

Run:  python -m src.download
"""
import hashlib
import json
import ssl
import sys
import urllib.request
from pathlib import Path

RAW = Path("data/raw")
ARTICLE = "https://api.figshare.com/v2/articles/24237376"
USER_AGENT = "lifeline-hours/0.1"

try:  # python.org builds on macOS ship without trusted certificates; certifi supplies them
    import certifi
    SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    SSL_CONTEXT = ssl.create_default_context()


def open_url(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    return urllib.request.urlopen(req, timeout=120, context=SSL_CONTEXT)


def outage_files(listing):
    """(name, checksum, address) of each yearly outage file in figshare's listing."""
    return sorted((f["name"], f["computed_md5"], f["download_url"]) for f in listing["files"]
                  if f["name"].startswith("eaglei_outages_") and f["name"].endswith(".csv"))


def checksum(path):
    with open(path, "rb") as f:
        return hashlib.file_digest(f, "md5").hexdigest()


def main():
    RAW.mkdir(parents=True, exist_ok=True)
    with open_url(ARTICLE) as r:
        files = outage_files(json.load(r))
    for name, md5, url in files:
        path = RAW / name
        if path.exists() and checksum(path) == md5:
            print(f"  {name}: already here")
            continue
        part = path.with_suffix(".part")
        with open_url(url) as r, open(part, "wb") as f:
            while block := r.read(1 << 20):
                f.write(block)
        if checksum(part) != md5:
            print(f"  {name}: the download is damaged. Run this again.")
            return 1
        part.replace(path)
        print(f"  {name}: done", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
