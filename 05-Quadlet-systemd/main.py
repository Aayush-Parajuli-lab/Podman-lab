#!/usr/bin/env python3
"""Project 05: Quadlet + systemd (rootless Podman).

Automates the whole project with the standard library only:

  1. Writes web.container and webdata.volume to ~/.config/containers/systemd/
  2. Dry-runs the Quadlet generator to catch typos
  3. daemon-reload, start, wait for HTTP 200, show journalctl
  4. Enables linger so the container survives reboot without a login
  5. Tests that data in the volume survives a restart

Run `python3 main.py up` for everything, or use the single steps below.
"""

import argparse
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

NAME = "web"
SERVICE = f"{NAME}.service"
VOLUME = "webdata"
VOLUME_ON_DISK = f"systemd-{VOLUME}"  # Quadlet prefixes volume names with "systemd-"
IMAGE = "docker.io/library/nginx:alpine"
HTML_DIR = "/usr/share/nginx/html"
MARKER_FILE = "persist.txt"
MARKER_TEXT = "quadlet persistence test"

CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
UNIT_DIR = CONFIG_HOME / "containers" / "systemd"
CONTAINER_FILE = UNIT_DIR / f"{NAME}.container"
VOLUME_FILE = UNIT_DIR / f"{VOLUME}.volume"

# Where the Quadlet generator lives depends on the distro.
QUADLET_CANDIDATES = [
    "/usr/libexec/podman/quadlet",
    "/usr/lib/podman/quadlet",
]
GENERATOR_CANDIDATES = [
    "/usr/lib/systemd/system-generators/podman-system-generator",
    "/usr/lib/systemd/user-generators/podman-user-generator",
]


# ---------- helpers ----------


def say(msg):
    print(f"==> {msg}")


def fail(msg, hint=None):
    print(f"ERROR: {msg}", file=sys.stderr)
    if hint:
        print(f"HINT:  {hint}", file=sys.stderr)
    sys.exit(1)


def run(cmd, check=True, capture=False):
    """Run a command, echoing it first."""
    print("$ " + " ".join(cmd))
    result = subprocess.run(cmd, text=True, capture_output=capture)
    if check and result.returncode != 0:
        if capture:
            print(result.stdout, end="")
            print(result.stderr, end="", file=sys.stderr)
        fail(f"command failed (exit {result.returncode}): {' '.join(cmd)}")
    return result


def need(binary):
    if shutil.which(binary) is None:
        fail(f"'{binary}' not found in PATH", f"install it with your package manager")


def user_systemd_ok():
    r = subprocess.run(
        ["systemctl", "--user", "is-system-running"], text=True, capture_output=True
    )
    return r.stdout.strip() in ("running", "degraded")


def http_get(port, path="/", timeout=3):
    url = f"http://127.0.0.1:{port}{path}"
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return resp.status, resp.read().decode(errors="replace")


def wait_http(port, path="/", seconds=30):
    """Retry a real request instead of sleeping a fixed time."""
    deadline = time.time() + seconds
    last = None
    while time.time() < deadline:
        try:
            status, body = http_get(port, path)
            if status == 200:
                return body
        except (urllib.error.URLError, ConnectionError, OSError) as exc:
            last = exc
        time.sleep(1)
    fail(
        f"http://127.0.0.1:{port}{path} did not return 200 within {seconds}s ({last})",
        f"python3 main.py logs",
    )


def linger_enabled():
    user = os.environ.get("USER") or os.getlogin()
    r = subprocess.run(
        ["loginctl", "show-user", user, "--property=Linger"],
        text=True,
        capture_output=True,
    )
    return "Linger=yes" in r.stdout


# ---------- unit file content ----------


def container_unit(port, with_volume):
    volume_line = f"Volume={VOLUME}.volume:{HTML_DIR}:Z\n" if with_volume else ""
    return (
        "[Unit]\n"
        "Description=Test nginx container (Quadlet)\n"
        "\n"
        "[Container]\n"
        f"Image={IMAGE}\n"
        f"ContainerName={NAME}\n"
        f"PublishPort={port}:80\n"
        f"{volume_line}"
        "\n"
        "[Service]\n"
        "Restart=always\n"
        "\n"
        "[Install]\n"
        "WantedBy=default.target\n"
    )


VOLUME_UNIT = "[Volume]\n"


# ---------- commands ----------


def cmd_check(args):
    """Check that the tools Quadlet needs are there."""
    for binary in ("podman", "systemctl", "journalctl", "loginctl"):
        need(binary)
    out = subprocess.run(
        ["podman", "version", "--format", "{{.Client.Version}}"],
        text=True,
        capture_output=True,
    ).stdout.strip()
    say(f"podman version: {out}")
    try:
        major, minor = (int(x) for x in out.split(".")[:2])
        if (major, minor) < (4, 4):
            fail("Quadlet needs Podman 4.4 or newer")
    except ValueError:
        print("   (could not parse version, continuing)")
    if not user_systemd_ok():
        fail(
            "the systemd user session is not reachable",
            "over SSH run: export XDG_RUNTIME_DIR=/run/user/$(id -u)",
        )
    say("systemd user session: OK")
    say(f"unit directory: {UNIT_DIR}")


def cmd_write(args):
    """Write the .container (and .volume) files."""
    UNIT_DIR.mkdir(parents=True, exist_ok=True)
    with_volume = not args.no_volume
    CONTAINER_FILE.write_text(container_unit(args.port, with_volume))
    say(f"wrote {CONTAINER_FILE}")
    if with_volume:
        VOLUME_FILE.write_text(VOLUME_UNIT)
        say(f"wrote {VOLUME_FILE}")
    elif VOLUME_FILE.exists():
        VOLUME_FILE.unlink()
        say(f"removed {VOLUME_FILE}")
    print()
    print(CONTAINER_FILE.read_text())


def cmd_dryrun(args):
    """Show what the Quadlet generator would produce (finds typos)."""
    for path in QUADLET_CANDIDATES:
        if os.access(path, os.X_OK):
            run([path, "-dryrun", "-user"])
            return
    found = shutil.which("quadlet")
    if found:
        run([found, "-dryrun", "-user"])
        return
    for path in GENERATOR_CANDIDATES:
        if os.access(path, os.X_OK):
            run([path, "--user", "--dryrun"])
            return
    fail(
        "could not find the Quadlet generator",
        "check: ls /usr/libexec/podman/ /usr/lib/systemd/system-generators/",
    )


def cmd_reload(args):
    run(["systemctl", "--user", "daemon-reload"])


def cmd_start(args):
    cmd_reload(args)
    result = run(["systemctl", "--user", "start", SERVICE], check=False, capture=True)
    if result.returncode != 0:
        print(result.stderr, end="", file=sys.stderr)
        fail(
            f"{SERVICE} failed to start",
            "run: python3 main.py dryrun   then   python3 main.py logs",
        )
    say(f"{SERVICE} started")


def cmd_stop(args):
    run(["systemctl", "--user", "stop", SERVICE], check=False)


def cmd_restart(args):
    run(["systemctl", "--user", "restart", SERVICE])


def cmd_status(args):
    run(["systemctl", "--user", "status", SERVICE, "--no-pager"], check=False)
    print()
    run(["podman", "ps", "--filter", f"name={NAME}"], check=False)
    print()
    run(["podman", "volume", "ls", "--filter", f"name={VOLUME}"], check=False)
    print()
    say(f"linger enabled: {'yes' if linger_enabled() else 'no'}")


def cmd_logs(args):
    cmd = ["journalctl", "--user", "-u", SERVICE, "-n", str(args.lines), "--no-pager"]
    if args.follow:
        cmd.remove("--no-pager")
        cmd.append("-f")
    run(cmd, check=False)


def cmd_test(args):
    body = wait_http(args.port)
    say(f"HTTP 200 from http://127.0.0.1:{args.port}")
    first = body.strip().splitlines()[0] if body.strip() else "(empty)"
    print(f"   first line: {first}")


def cmd_linger(args):
    user = os.environ.get("USER") or os.getlogin()
    run(["loginctl", "enable-linger", user])
    if linger_enabled():
        say("Linger=yes (user services start at boot without a login)")
    else:
        fail("linger did not turn on", "try: sudo loginctl enable-linger $USER")


def cmd_persist(args):
    """Write a file into the volume, restart, confirm it survived."""
    if not VOLUME_FILE.exists():
        fail(
            "no .volume file found",
            "run: python3 main.py write   (without --no-volume)",
        )
    say("writing a marker file into the volume")
    run(
        [
            "podman",
            "exec",
            NAME,
            "sh",
            "-c",
            f"echo '{MARKER_TEXT}' > {HTML_DIR}/{MARKER_FILE}",
        ]
    )
    say("restarting the service")
    run(["systemctl", "--user", "restart", SERVICE])
    body = wait_http(args.port, f"/{MARKER_FILE}")
    if MARKER_TEXT in body:
        say("PASS: data survived the restart")
    else:
        fail(
            "marker file missing after restart",
            "is the .volume linked in web.container?",
        )


def cmd_verify(args):
    """Run after a reboot: checks everything the project promises."""
    checks = []

    checks.append(("linger enabled", linger_enabled()))

    active = subprocess.run(
        ["systemctl", "--user", "is-active", SERVICE], text=True, capture_output=True
    ).stdout.strip()
    checks.append((f"{SERVICE} is active", active == "active"))

    try:
        status, _ = http_get(args.port)
        checks.append(("HTTP 200 on port", status == 200))
    except (urllib.error.URLError, OSError):
        checks.append(("HTTP 200 on port", False))

    try:
        _, body = http_get(args.port, f"/{MARKER_FILE}")
        checks.append(("volume data survived", MARKER_TEXT in body))
    except (urllib.error.URLError, OSError):
        checks.append(("volume data survived (run 'persist' first)", False))

    print()
    for label, ok in checks:
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    print()
    if not all(ok for _, ok in checks):
        sys.exit(1)
    say("all checks passed")


def cmd_down(args):
    """Stop the service and remove the unit files (keeps the volume)."""
    run(["systemctl", "--user", "stop", SERVICE], check=False)
    for f in (CONTAINER_FILE, VOLUME_FILE):
        if f.exists():
            f.unlink()
            say(f"removed {f}")
    run(["systemctl", "--user", "daemon-reload"], check=False)


def cmd_nuke(args):
    """down + remove the container and the volume."""
    cmd_down(args)
    run(["podman", "rm", "-f", NAME], check=False)
    run(["podman", "volume", "rm", "-f", VOLUME_ON_DISK], check=False)
    say("everything removed")


def cmd_up(args):
    """Do the whole project in order."""
    say("step 1/6: checking tools")
    cmd_check(args)
    say("step 2/6: writing .container and .volume")
    cmd_write(args)
    say("step 3/6: dry-run the generator")
    cmd_dryrun(args)
    say("step 4/6: daemon-reload and start")
    cmd_start(args)
    cmd_test(args)
    say("recent journal output:")
    cmd_logs(argparse.Namespace(lines=15, follow=False))
    say("step 5/6: enabling linger")
    cmd_linger(args)
    say("step 6/6: testing volume persistence")
    cmd_persist(args)
    print()
    say("done. Now reboot, SSH back in, and run: python3 main.py verify")


# ---------- CLI ----------


def build_parser():
    parser = argparse.ArgumentParser(description="Project 05: Quadlet + systemd")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, func, help_text, port=False):
        p = sub.add_parser(name, help=help_text)
        if port:
            p.add_argument(
                "--port", type=int, default=8080, help="host port (default 8080)"
            )
        p.set_defaults(func=func)
        return p

    add("check", cmd_check, "check Podman, systemd and the user session")
    w = add("write", cmd_write, "write the .container and .volume files", port=True)
    w.add_argument(
        "--no-volume", action="store_true", help="container only (no .volume)"
    )
    add("dryrun", cmd_dryrun, "dry-run the Quadlet generator")
    add("reload", cmd_reload, "systemctl --user daemon-reload")
    add("start", cmd_start, "daemon-reload and start the service")
    add("stop", cmd_stop, "stop the service")
    add("restart", cmd_restart, "restart the service")
    add("status", cmd_status, "service, container, volume and linger status")
    lg = add("logs", cmd_logs, "show journalctl output")
    lg.add_argument("-n", "--lines", type=int, default=50)
    lg.add_argument("-f", "--follow", action="store_true")
    add("test", cmd_test, "curl the container until it answers", port=True)
    add("linger", cmd_linger, "enable linger for your user")
    add(
        "persist",
        cmd_persist,
        "write to the volume, restart, confirm data survived",
        port=True,
    )
    add("verify", cmd_verify, "post-reboot checks", port=True)
    add("down", cmd_down, "stop and remove the unit files (keep volume)")
    add("nuke", cmd_nuke, "remove unit files, container AND volume")
    u = add("up", cmd_up, "run every step in order", port=True)
    u.add_argument("--no-volume", action="store_true", help=argparse.SUPPRESS)
    u.set_defaults(no_volume=False)
    return parser


def main():
    args = build_parser().parse_args()
    if not hasattr(args, "port"):
        args.port = 8080
    args.func(args)


if __name__ == "__main__":
    main()
