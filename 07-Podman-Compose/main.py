#!/usr/bin/env python3
"""Project 07: Podman Compose (3-service app: WordPress, MariaDB, Adminer).

Standard library only. `podman compose` is just a wrapper that runs an
external provider (podman-compose or docker-compose), so most commands here
call it with the same project name and compose file every time.

  python3 main.py install     # how to install a provider for your distro
  python3 main.py check       # which provider does `podman compose` use?
  python3 main.py up          # create .env if needed, up -d, wait, test
  python3 main.py logs db     # logs (all services if no name)
  python3 main.py compare     # live view of how this differs from the 04 pod
  python3 main.py notes       # print the Anytype cheatsheet text
  python3 main.py down        # stop and remove containers (keeps volumes)
  python3 main.py nuke        # down + remove volumes
"""

import argparse
import http.client
import os
import re
import shlex
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path

# ---------- settings ----------

PROJECT = "wpstack"   # fixed, so names do not depend on the folder name (07-...)
SCRIPT_DIR = Path(__file__).resolve().parent
COMPOSE_FILE = SCRIPT_DIR / "compose.yaml"
ENV_FILE = SCRIPT_DIR / ".env"
ENV_EXAMPLE = SCRIPT_DIR / ".env.example"
NOTES_FILE = SCRIPT_DIR / "anytype-notes.md"

SERVICES = ["db", "wordpress", "adminer"]
DEFAULT_WP_PORT = 8000
DEFAULT_ADMINER_PORT = 8081


# ---------- helpers ----------

def say(msg):
    print(f"==> {msg}")


def fail(msg, hint=None):
    print(f"ERROR: {msg}", file=sys.stderr)
    if hint:
        print(f"HINT:  {hint}", file=sys.stderr)
    sys.exit(1)


def run(cmd, check=True, capture=False, env=None):
    """Run a command from the project folder, echoing it first."""
    print("$ " + " ".join(cmd))
    result = subprocess.run(cmd, text=True, capture_output=capture,
                            cwd=SCRIPT_DIR, env=env)
    if check and result.returncode != 0:
        if capture:
            print(result.stdout, end="")
            print(result.stderr, end="", file=sys.stderr)
        fail(f"command failed (exit {result.returncode}): {' '.join(cmd)}")
    return result


def need(binary):
    if shutil.which(binary) is None:
        fail(f"'{binary}' not found in PATH", "install it with your package manager")


def compose_env():
    # Both providers read COMPOSE_PROJECT_NAME, so the project is always "wpstack".
    env = os.environ.copy()
    env["COMPOSE_PROJECT_NAME"] = PROJECT
    return env


def compose(*args, check=True, capture=False):
    cmd = ["podman", "compose", "-f", str(COMPOSE_FILE), *args]
    return run(cmd, check=check, capture=capture, env=compose_env())


def read_env_file():
    """Parse .env (KEY=VALUE lines) so ports match what compose will use."""
    values = {}
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, _, val = line.partition("=")
                values[key.strip()] = val.strip()
    return values


def ports():
    env = read_env_file()
    return (int(env.get("WP_PORT", DEFAULT_WP_PORT)),
            int(env.get("ADMINER_PORT", DEFAULT_ADMINER_PORT)))


def port_in_use(port):
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def http_get(port, path="/", timeout=5):
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=timeout)
    conn.request("GET", path)
    resp = conn.getresponse()
    body = resp.read(4096).decode(errors="replace")
    status = resp.status
    conn.close()
    return status, body


def wait_wordpress(port, seconds=120):
    """Retry a real request instead of sleeping a fixed time.

    WordPress answers with a database error page until MariaDB is ready,
    so a good status AND no error text is the honest readiness check.
    """
    deadline = time.time() + seconds
    last = None
    while time.time() < deadline:
        try:
            status, body = http_get(port)
            if status in (200, 301, 302) and "Error establishing" not in body:
                return status
            last = f"HTTP {status}"
        except (OSError, http.client.HTTPException) as exc:
            last = exc
        time.sleep(3)
    fail(f"WordPress not ready on port {port} after {seconds}s ({last})",
         "python3 main.py logs db   and   python3 main.py logs wordpress")


def provider_info():
    """Return (provider_path_or_None, raw_text, exit_code) from `podman compose version`."""
    r = subprocess.run(["podman", "compose", "version"], text=True, capture_output=True)
    text = (r.stdout + r.stderr).strip()
    match = re.search(r'Executing external compose provider "([^"]+)"', text)
    return (match.group(1) if match else None), text, r.returncode


# ---------- install and check ----------

def detect_install_command():
    ids = []
    try:
        for line in Path("/etc/os-release").read_text().splitlines():
            if line.startswith(("ID=", "ID_LIKE=")):
                ids += line.split("=", 1)[1].strip('"').split()
    except OSError:
        pass
    if any(i in ids for i in ("fedora", "rhel", "centos")):
        return "sudo dnf install -y podman-compose"
    if any(i in ids for i in ("debian", "ubuntu")):
        return "sudo apt install -y podman-compose"
    if "arch" in ids:
        return "sudo pacman -S podman-compose"
    return "pipx install podman-compose"


def cmd_install(args):
    line = detect_install_command()
    say("install command for your system:")
    print(f"   {line}")
    print("   (alternative: pipx install podman-compose)")
    if args.run:
        run(shlex.split(line))
        cmd_check(args)


def cmd_check(args):
    need("podman")
    version = subprocess.run(["podman", "--version"], text=True,
                             capture_output=True).stdout.strip()
    say(version)
    provider, text, code = provider_info()
    if code != 0 and provider is None:
        fail("`podman compose` found no provider", "python3 main.py install")
    say(f"compose provider: {provider or 'unknown'}")
    print(text)
    if provider and "docker-compose" in provider:
        print("   note: docker-compose talks to Podman through its socket:")
        print("         systemctl --user enable --now podman.socket")
    for port in ports():
        if port_in_use(port):
            say(f"WARNING: host port {port} is already in use (project 04 pod still running?)")


def cmd_validate(args):
    """Check that compose.yaml parses and variables resolve."""
    ensure_env()
    result = compose("config", check=False, capture=True)
    if result.returncode != 0:
        print(result.stderr, end="", file=sys.stderr)
        fail("compose.yaml did not validate")
    say("compose.yaml is valid")


# ---------- up, down, logs ----------

def ensure_env():
    if not ENV_FILE.exists():
        shutil.copyfile(ENV_EXAMPLE, ENV_FILE)
        say("created .env from .env.example (edit the passwords if you like)")


def cmd_up(args):
    say("step 1/4: check provider")
    cmd_check(args)
    say("step 2/4: .env")
    ensure_env()
    wp_port, _ = ports()
    if port_in_use(wp_port):
        say(f"WARNING: port {wp_port} is busy; up may fail")
    say("step 3/4: compose up -d")
    compose("up", "-d")
    say("step 4/4: wait for WordPress and test")
    wait_wordpress(wp_port)
    cmd_test(args)


def cmd_down(args):
    flags = ["--volumes"] if args.volumes else []
    compose("down", *flags, check=False)


def cmd_nuke(args):
    args.volumes = True
    cmd_down(args)
    say("containers, network and volumes removed")


def cmd_ps(args):
    compose("ps", check=False)


def cmd_logs(args):
    extra = ["--tail", str(args.lines)]
    if args.follow:
        extra.append("-f")
    names = [args.service] if args.service else []
    compose("logs", *extra, *names, check=False)


# ---------- tests and comparison ----------

def cmd_test(args):
    """Check every promise of the setup."""
    wp_port, adminer_port = ports()
    results = []

    status = wait_wordpress(wp_port)
    results.append((f"WordPress answers on :{wp_port} (HTTP {status})", True))

    try:
        status, _ = http_get(adminer_port)
        results.append((f"Adminer answers on :{adminer_port} (HTTP {status})", status == 200))
    except (OSError, http.client.HTTPException):
        results.append((f"Adminer answers on :{adminer_port}", False))

    # The key difference from the pod: other services are found by NAME.
    r = compose("exec", "-T", "wordpress", "getent", "hosts", "db",
                check=False, capture=True)
    results.append(("wordpress resolves the service name 'db'", r.returncode == 0))

    print()
    for label, ok in results:
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    print()
    if not all(ok for _, ok in results):
        sys.exit(1)
    say("all checks passed")
    say(f"WordPress: http://localhost:{wp_port}   Adminer: http://localhost:{adminer_port}"
        "  (server: db)")


def cmd_compare(args):
    """Show live evidence of how compose differs from the project 04 pod."""
    say("pods on this machine (the 04 approach makes one; compose usually does not):")
    run(["podman", "pod", "ls"], check=False)
    print()
    say("networks for this project (compose makes a project network):")
    run(["podman", "network", "ls", "--filter", f"name={PROJECT}"], check=False)
    print()
    say("containers, their networks and published ports:")
    run(["podman", "ps", "--filter", f"name={PROJECT}", "--format",
         "table {{.Names}}\t{{.Networks}}\t{{.Ports}}"], check=False)
    print()
    print("Differences to notice:")
    print("  pod (04):     containers share localhost -> WORDPRESS_DB_HOST=127.0.0.1")
    print("  compose (07): separate containers on a network -> WORDPRESS_DB_HOST=db")
    print("  pod (04):     one published port, set on the pod")
    print("  compose (07): ports are listed per service")
    print("Full table: python3 main.py notes")


def cmd_notes(args):
    print(NOTES_FILE.read_text())


# ---------- CLI ----------

def build_parser():
    parser = argparse.ArgumentParser(description="Project 07: Podman Compose")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, func, help_text):
        p = sub.add_parser(name, help=help_text)
        p.set_defaults(func=func)
        return p

    i = add("install", cmd_install, "show the install command for your distro")
    i.add_argument("--run", action="store_true", help="run it (sudo may ask for a password)")
    add("check", cmd_check, "show the compose provider and port warnings")
    add("validate", cmd_validate, "check that compose.yaml parses")
    add("up", cmd_up, "check, create .env, up -d, wait, test")
    add("ps", cmd_ps, "list the project's containers")
    lg = add("logs", cmd_logs, "show logs (all services, or one)")
    lg.add_argument("service", nargs="?", choices=SERVICES)
    lg.add_argument("-n", "--lines", type=int, default=50)
    lg.add_argument("-f", "--follow", action="store_true")
    add("test", cmd_test, "test WordPress, Adminer and name resolution")
    add("compare", cmd_compare, "live comparison with the project 04 pod")
    add("notes", cmd_notes, "print the Anytype cheatsheet text")
    d = add("down", cmd_down, "compose down (keeps volumes)")
    d.add_argument("-v", "--volumes", action="store_true", help="also remove volumes")
    add("nuke", cmd_nuke, "compose down --volumes")
    return parser


def main():
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
