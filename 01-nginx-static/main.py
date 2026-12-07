#!/usr/bin/env python3
"""Connects requirements.txt (images) and site/index.html (content) to run Nginx."""

import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
REQUIREMENTS = BASE / "requirements.txt"
SITE_DIR = BASE / "site"
NAME = "nginx-static"
HOST_PORT = 8080


def run(cmd, check=True):
    print("$", " ".join(cmd))
    subprocess.run(cmd, check=check)


def main():
    engine = next((e for e in ("podman", "docker") if shutil.which(e)), None)
    if not engine:
        sys.exit("Install podman or docker first.")

    if not REQUIREMENTS.exists():
        sys.exit("Missing requirements.txt")
    if not (SITE_DIR / "index.html").exists():
        sys.exit("Missing site/index.html")

    images = [
        line.strip()
        for line in REQUIREMENTS.read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]
    if not images:
        sys.exit("requirements.txt has no images.")

    for image in images:
        run([engine, "pull", image])

    run([engine, "rm", "-f", NAME], check=False)
    run(
        [
            engine,
            "run",
            "-d",
            "--name",
            NAME,
            "-p",
            f"{HOST_PORT}:80",
            "-v",
            f"{SITE_DIR}:/usr/share/nginx/html:Z",
            images[0],
        ]
    )

    url = f"http://localhost:{HOST_PORT}"
    print(f"\nWaiting for {url} ...")
    for _ in range(10):
        try:
            with urllib.request.urlopen(url, timeout=3) as r:
                print(f"OK: {url} -> HTTP {r.status}")
                break
        except Exception:
            time.sleep(1)
    else:
        print(f"Could not reach {url}. Check: {engine} logs {NAME}")

    print(f"\nNext: {engine} logs {NAME}")
    print(f"      {engine} exec -it {NAME} ls /usr/share/nginx/html")
    print(f"      {engine} rm -f {NAME}   # cleanup")


if __name__ == "__main__":
    main()
