#!/usr/bin/env python3
"""Helper for task 04: WordPress + MariaDB in one Podman pod.

Standard library only, no pip install needed.

Usage:
    python main.py up         create pod, run MariaDB, wait, run WordPress
    python main.py status     show pod and container state
    python main.py logs [db|app]
    python main.py generate   podman kube generate -> wp-pod.yaml
    python main.py down       remove the pod (volumes are kept)
    python main.py play       podman kube play wp-pod.yaml
    python main.py kube-down  podman kube down wp-pod.yaml
    python main.py nuke       remove the pod AND the volumes (fresh start)
"""

import argparse
import subprocess
import sys
import time
from pathlib import Path

POD = "wp-pod"
DB = "wp-db"
APP = "wp-app"
DB_VOLUME = "wpdb"
APP_VOLUME = "wpdata"
YAML_FILE = "wp-pod.yaml"
ENV_FILE = Path(".env")

DB_IMAGE = "docker.io/library/mariadb:11"
APP_IMAGE = "docker.io/library/wordpress:latest"


def load_env(path: Path = ENV_FILE) -> dict:
    """Parse a simple KEY=VALUE .env file."""
    if not path.exists():
        sys.exit(f"Missing {path}. Create it first (see README).")
    env = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, _, value = line.partition("=")
            env[key.strip()] = value.strip()
    for key in ("MARIADB_DATABASE", "MARIADB_USER", "MARIADB_PASSWORD"):
        if key not in env:
            sys.exit(f"{key} is missing from {path}")
    return env


def podman(*args, check=True, capture=False) -> subprocess.CompletedProcess:
    cmd = ["podman", *args]
    print("+", " ".join(cmd))
    return subprocess.run(cmd, check=check, text=True, capture_output=capture)


def exists(kind: str, name: str) -> bool:
    """kind is 'pod' or 'container'."""
    result = podman(kind, "exists", name, check=False)
    return result.returncode == 0


def wait_for_db(env: dict, timeout: int = 90) -> None:
    """Retry a real login instead of sleeping a fixed time."""
    print("Waiting for MariaDB to accept connections...")
    deadline = time.time() + timeout
    while time.time() < deadline:
        result = subprocess.run(
            [
                "podman",
                "exec",
                "-e",
                f"MYSQL_PWD={env['MARIADB_PASSWORD']}",
                DB,
                "mariadb",
                "-u",
                env["MARIADB_USER"],
                env["MARIADB_DATABASE"],
                "-e",
                "SELECT 1",
            ],
            capture_output=True,
            text=True,
        )
        if result.returncode == 0:
            print("MariaDB is ready.")
            return
        time.sleep(2)
    sys.exit(f"MariaDB not ready after {timeout}s. Try: python main.py logs db")


def cmd_up(args) -> None:
    env = load_env()

    if not exists("pod", POD):
        podman("pod", "create", "--name", POD, "-p", f"{args.port}:80")
    else:
        print(f"Pod {POD} already exists, reusing it.")

    if not exists("container", DB):
        podman(
            "run",
            "-d",
            "--pod",
            POD,
            "--name",
            DB,
            "--env-file",
            str(ENV_FILE),
            "-v",
            f"{DB_VOLUME}:/var/lib/mysql:Z",
            DB_IMAGE,
        )
    else:
        podman("start", DB)

    wait_for_db(env)

    if not exists("container", APP):
        podman(
            "run",
            "-d",
            "--pod",
            POD,
            "--name",
            APP,
            # Containers in a pod share localhost, so the DB is on 127.0.0.1
            "-e",
            "WORDPRESS_DB_HOST=127.0.0.1",
            "-e",
            f"WORDPRESS_DB_NAME={env['MARIADB_DATABASE']}",
            "-e",
            f"WORDPRESS_DB_USER={env['MARIADB_USER']}",
            "-e",
            f"WORDPRESS_DB_PASSWORD={env['MARIADB_PASSWORD']}",
            "-v",
            f"{APP_VOLUME}:/var/www/html:Z",
            APP_IMAGE,
        )
    else:
        podman("start", APP)

    print(f"\nDone. Open http://localhost:{args.port} to finish the install.")


def cmd_status(_args) -> None:
    podman("pod", "ps")
    podman("ps", "-a", "--pod")


def cmd_logs(args) -> None:
    name = DB if args.which == "db" else APP
    podman("logs", "--tail", "30", name)


def cmd_generate(_args) -> None:
    podman("kube", "generate", POD, "-f", YAML_FILE)
    print(f"\nWrote {YAML_FILE}. It contains plaintext passwords: do not commit it.")


def cmd_down(_args) -> None:
    podman("pod", "rm", "-f", POD, check=False)
    print("Pod removed. Volumes kept.")


def cmd_play(_args) -> None:
    if not Path(YAML_FILE).exists():
        sys.exit(f"{YAML_FILE} not found. Run: python main.py generate")
    podman("kube", "play", YAML_FILE)


def cmd_kube_down(_args) -> None:
    podman("kube", "down", YAML_FILE)


def cmd_nuke(_args) -> None:
    podman("pod", "rm", "-f", POD, check=False)
    podman("volume", "rm", "-f", DB_VOLUME, APP_VOLUME, check=False)
    print("Pod and volumes removed. Fresh start.")


def main() -> None:
    parser = argparse.ArgumentParser(description="WordPress + MariaDB pod helper")
    sub = parser.add_subparsers(dest="command", required=True)

    up = sub.add_parser("up", help="create pod and start MariaDB + WordPress")
    up.add_argument(
        "--port", type=int, default=8000, help="host port for WordPress (default 8000)"
    )
    up.set_defaults(func=cmd_up)

    sub.add_parser("status", help="show pod and containers").set_defaults(
        func=cmd_status
    )

    logs = sub.add_parser("logs", help="show recent logs")
    logs.add_argument("which", nargs="?", choices=["db", "app"], default="db")
    logs.set_defaults(func=cmd_logs)

    sub.add_parser("generate", help="export the pod to wp-pod.yaml").set_defaults(
        func=cmd_generate
    )
    sub.add_parser("down", help="remove pod, keep volumes").set_defaults(func=cmd_down)
    sub.add_parser("play", help="recreate the pod from wp-pod.yaml").set_defaults(
        func=cmd_play
    )
    sub.add_parser("kube-down", help="remove a pod created by kube play").set_defaults(
        func=cmd_kube_down
    )
    sub.add_parser("nuke", help="remove pod AND volumes").set_defaults(func=cmd_nuke)

    args = parser.parse_args()
    try:
        args.func(args)
    except subprocess.CalledProcessError as exc:
        sys.exit(f"Command failed with exit code {exc.returncode}")


if __name__ == "__main__":
    main()
