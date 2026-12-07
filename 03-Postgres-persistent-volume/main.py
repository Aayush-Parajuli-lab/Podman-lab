import os
import subprocess
import sys
import time
from pathlib import Path

import psycopg
from dotenv import load_dotenv

HERE = Path(__file__).resolve().parent
load_dotenv(HERE / ".env")

CONTAINER = "pg"
VOLUME = "pgdata"
IMAGE = "docker.io/library/postgres:16"

DSN = (
    f"host={os.getenv('POSTGRES_HOST', 'localhost')} "
    f"port={os.getenv('POSTGRES_PORT', '5432')} "
    f"dbname={os.environ['POSTGRES_DB']} "
    f"user={os.environ['POSTGRES_USER']} "
    f"password={os.environ['POSTGRES_PASSWORD']}"
)


def podman(*args, check=True):
    return subprocess.run(
        ["podman", *args], check=check, capture_output=True, text=True
    )


def wait_ready(timeout=40):
    """Retry a real connection until Postgres accepts it."""
    print("waiting for Postgres", end="", flush=True)
    for _ in range(timeout):
        try:
            with psycopg.connect(DSN, connect_timeout=2):
                print(" ready")
                return
        except psycopg.OperationalError:
            print(".", end="", flush=True)
            time.sleep(1)
    sys.exit("\nPostgres did not become ready, check: podman logs pg")


def up():
    # create the volume only if it doesn't exist yet
    if podman("volume", "exists", VOLUME, check=False).returncode != 0:
        podman("volume", "create", VOLUME)
        print(f"created volume {VOLUME}")

    state = podman("inspect", "-f", "{{.State.Running}}", CONTAINER, check=False)
    if state.returncode == 0:
        if state.stdout.strip() == "true":
            print(f"container {CONTAINER} already running")
        else:
            podman("start", CONTAINER)
            print(f"started existing container {CONTAINER}")
    else:
        podman(
            "run",
            "-d",
            "--name",
            CONTAINER,
            "--env-file",
            str(HERE / ".env"),
            "-v",
            f"{VOLUME}:/var/lib/postgresql/data:Z",
            "-p",
            "5432:5432",
            IMAGE,
        )
        print(f"created container {CONTAINER}")
    wait_ready()


def down():
    # removes the container only; the volume (your data) is kept
    podman("rm", "-f", CONTAINER, check=False)
    print(f"removed container {CONTAINER} (volume {VOLUME} kept)")


def init():
    with psycopg.connect(DSN) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS notes (
                id SERIAL PRIMARY KEY,
                body TEXT NOT NULL,
                created_at TIMESTAMPTZ DEFAULT now()
            )
            """
        )
    print("table 'notes' is ready")


def add(text):
    with psycopg.connect(DSN) as conn:
        conn.execute("INSERT INTO notes (body) VALUES (%s)", (text,))
    print(f"inserted: {text}")


def list_rows():
    with psycopg.connect(DSN) as conn:
        rows = conn.execute(
            "SELECT id, body, created_at FROM notes ORDER BY id"
        ).fetchall()
    if not rows:
        print("(no rows)")
    for row in rows:
        print(row)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    if cmd == "up":
        up()
    elif cmd == "down":
        down()
    elif cmd == "init":
        init()
    elif cmd == "add":
        add(" ".join(sys.argv[2:]) or "hello from python")
    elif cmd == "list":
        list_rows()
    else:
        print("usage: python main.py [up | down | init | add <text> | list]")
