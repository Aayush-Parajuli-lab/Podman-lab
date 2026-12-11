#!/usr/bin/env python3
"""Project 06: Vaultwarden + Gitea behind Caddy (rootless Podman).

Standard library only. Two phases, like the project list:

  Phase A (plain podman commands, to learn the pieces):
    net -> vault -> gitea -> caddy -> hosts -> test
    or all at once:  python3 main.py up

  Phase B (convert all three to Quadlets):
    python3 main.py quadlet

Only Caddy publishes ports. Vaultwarden and Gitea have no published port and
are reached by container name over the custom network.
"""

import argparse
import http.client
import os
import shutil
import socket
import ssl
import subprocess
import sys
import time
from pathlib import Path

# ---------- settings ----------

NET = "proxy-net"
VAULT_HOST = "vault.lab.test"
GIT_HOST = "git.lab.test"
HTTP_PORT = 8080  # rootless Podman cannot bind 80/443, so use high ports
HTTPS_PORT = 8443

IMG_VAULT = "docker.io/vaultwarden/server:latest"
IMG_GITEA = "docker.io/gitea/gitea:latest"
IMG_CADDY = "docker.io/library/caddy:2"

CONTAINERS = ["caddy", "gitea", "vaultwarden"]
VOLUMES_MANUAL = ["vwdata", "giteadata", "caddy_data", "caddy_config"]
# Quadlet prefixes volume names with "systemd-", so these are separate volumes.
VOLUMES_QUADLET = [
    "systemd-vwdata",
    "systemd-giteadata",
    "systemd-caddydata",
    "systemd-caddyconfig",
]

SCRIPT_DIR = Path(__file__).resolve().parent
CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
UNIT_DIR = CONFIG_HOME / "containers" / "systemd"
CADDY_DIR = CONFIG_HOME / "caddy"
CADDYFILE_SRC = SCRIPT_DIR / "Caddyfile"
CADDYFILE_DST = CADDY_DIR / "Caddyfile"

QUADLET_FILES = [
    "proxy.network",
    "vwdata.volume",
    "giteadata.volume",
    "caddydata.volume",
    "caddyconfig.volume",
    "vaultwarden.container",
    "gitea.container",
    "caddy.container",
]
SERVICES = ["vaultwarden.service", "gitea.service", "caddy.service"]

HOSTS_LINE = f"127.0.0.1 {VAULT_HOST} {GIT_HOST}"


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
        fail(f"'{binary}' not found in PATH", "install it with your package manager")


def install_caddyfile():
    """Copy the Caddyfile to ~/.config/caddy/ (used by both phases).

    copyfile writes into the same file, so a running container's bind mount
    keeps seeing the new content (an editor that replaces the file would not).
    """
    if not CADDYFILE_SRC.exists():
        fail(f"missing {CADDYFILE_SRC}", "keep Caddyfile next to main.py")
    CADDY_DIR.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(CADDYFILE_SRC, CADDYFILE_DST)
    say(f"Caddyfile installed at {CADDYFILE_DST}")


def https_status(host, timeout=5):
    """Real HTTPS request to Caddy with the right SNI/Host (no hosts file needed).

    Certificate checks are off because the cert comes from Caddy's local CA.
    """
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    with socket.create_connection(("127.0.0.1", HTTPS_PORT), timeout=timeout) as raw:
        with ctx.wrap_socket(raw, server_hostname=host) as s:
            req = f"GET / HTTP/1.1\r\nHost: {host}:{HTTPS_PORT}\r\nConnection: close\r\n\r\n"
            s.sendall(req.encode())
            return int(s.recv(64).split()[1])


def http_status(host, timeout=5):
    conn = http.client.HTTPConnection("127.0.0.1", HTTP_PORT, timeout=timeout)
    conn.request("GET", "/", headers={"Host": f"{host}:{HTTP_PORT}"})
    status = conn.getresponse().status
    conn.close()
    return status


def wait_https(host, seconds=60):
    """Retry a real request. Caddy needs a few seconds to issue its first cert."""
    deadline = time.time() + seconds
    last = None
    while time.time() < deadline:
        try:
            status = https_status(host)
            if status < 500:
                return status
            last = f"HTTP {status}"
        except (OSError, ValueError, IndexError) as exc:
            last = exc
        time.sleep(2)
    fail(
        f"https://{host}:{HTTPS_PORT} not ready after {seconds}s ({last})",
        "python3 main.py logs caddy",
    )


def ensure_network():
    exists = subprocess.run(["podman", "network", "exists", NET]).returncode == 0
    if exists:
        say(f"network {NET} already exists")
    else:
        run(["podman", "network", "create", NET])


def replace_container(name):
    """Make runs repeatable: remove an old container of the same name (volumes stay)."""
    run(["podman", "rm", "-f", name], check=False, capture=True)


# ---------- phase A: plain podman ----------


def cmd_check(args):
    for binary in ("podman", "systemctl"):
        need(binary)
    out = subprocess.run(
        ["podman", "version", "--format", "{{.Client.Version}}"],
        text=True,
        capture_output=True,
    ).stdout.strip()
    say(f"podman version: {out}")
    for port in (HTTP_PORT, HTTPS_PORT):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                say(f"WARNING: host port {port} is already in use")


def cmd_net(args):
    ensure_network()


def cmd_vault(args):
    ensure_network()
    replace_container("vaultwarden")
    # No -p flag: nothing on the host can reach Vaultwarden directly.
    run(
        [
            "podman",
            "run",
            "-d",
            "--name",
            "vaultwarden",
            "--network",
            NET,
            "-v",
            "vwdata:/data:Z",
            "-e",
            f"DOMAIN=https://{VAULT_HOST}:{HTTPS_PORT}",
            "-e",
            "SIGNUPS_ALLOWED=true",
            IMG_VAULT,
        ]
    )


def cmd_gitea(args):
    ensure_network()
    replace_container("gitea")
    run(
        [
            "podman",
            "run",
            "-d",
            "--name",
            "gitea",
            "--network",
            NET,
            "-v",
            "giteadata:/data:Z",
            "-e",
            f"GITEA__server__DOMAIN={GIT_HOST}",
            "-e",
            f"GITEA__server__ROOT_URL=https://{GIT_HOST}:{HTTPS_PORT}/",
            "-e",
            "GITEA__server__HTTP_PORT=3000",
            "-e",
            "GITEA__server__DISABLE_SSH=true",
            "-e",
            "GITEA__database__DB_TYPE=sqlite3",
            IMG_GITEA,
        ]
    )


def cmd_caddy(args):
    ensure_network()
    install_caddyfile()
    replace_container("caddy")
    # Caddy is the only container with published ports.
    run(
        [
            "podman",
            "run",
            "-d",
            "--name",
            "caddy",
            "--network",
            NET,
            "-p",
            f"{HTTP_PORT}:{HTTP_PORT}",
            "-p",
            f"{HTTPS_PORT}:{HTTPS_PORT}",
            "-v",
            f"{CADDYFILE_DST}:/etc/caddy/Caddyfile:ro,Z",
            "-v",
            "caddy_data:/data:Z",
            "-v",
            "caddy_config:/config:Z",
            IMG_CADDY,
        ]
    )


def cmd_reload(args):
    """Apply a Caddyfile change without restarting the container."""
    install_caddyfile()
    run(
        [
            "podman",
            "exec",
            "caddy",
            "caddy",
            "reload",
            "--config",
            "/etc/caddy/Caddyfile",
        ]
    )


def cmd_hosts(args):
    """Make the two hostnames resolve to this machine (needed for a browser)."""
    if args.print_only:
        print(HOSTS_LINE)
        return
    if VAULT_HOST in Path("/etc/hosts").read_text():
        say("/etc/hosts already has the entry")
        return
    say("adding to /etc/hosts (sudo will ask for your password)")
    subprocess.run(
        ["sudo", "tee", "-a", "/etc/hosts"],
        input=f"{HOSTS_LINE}\n",
        text=True,
        stdout=subprocess.DEVNULL,
        check=True,
    )
    say(f"added: {HOSTS_LINE}")


def cmd_cacert(args):
    """Copy Caddy's local root certificate out so you can trust it."""
    dest = SCRIPT_DIR / "caddy-root.crt"
    run(["podman", "cp", "caddy:/data/caddy/pki/authorities/local/root.crt", str(dest)])
    say(f"saved {dest}")
    print(
        "Trust it system-wide (Fedora):  sudo cp caddy-root.crt /etc/pki/ca-trust/source/anchors/ && sudo update-ca-trust"
    )
    print(
        "Trust it system-wide (Debian):  sudo cp caddy-root.crt /usr/local/share/ca-certificates/ && sudo update-ca-certificates"
    )
    print(
        "Firefox and Chrome keep their own store: import it in their certificate settings."
    )


def cmd_test(args):
    """Check every promise of the setup."""
    results = []
    for host in (VAULT_HOST, GIT_HOST):
        status = wait_https(host)
        results.append((f"https://{host}:{HTTPS_PORT} answers (HTTP {status})", True))
        try:
            redirect = http_status(host)
            results.append(
                (
                    f"http://{host}:{HTTP_PORT} redirects to https (HTTP {redirect})",
                    redirect in (301, 302, 307, 308),
                )
            )
        except OSError:
            results.append((f"http://{host}:{HTTP_PORT} redirects to https", False))

    # The backends must not publish anything.
    for name in ("vaultwarden", "gitea"):
        r = subprocess.run(["podman", "port", name], text=True, capture_output=True)
        results.append(
            (
                f"{name} has no published port",
                r.returncode == 0 and not r.stdout.strip(),
            )
        )

    print()
    for label, ok in results:
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}")
    print()
    if not all(ok for _, ok in results):
        sys.exit(1)
    say("all checks passed")
    say(
        f"browser: https://{VAULT_HOST}:{HTTPS_PORT}  and  https://{GIT_HOST}:{HTTPS_PORT}"
        "  (run `hosts` and `cacert` first)"
    )


def cmd_up(args):
    """Phase A in one go."""
    say("step 1/5: check")
    cmd_check(args)
    say("step 2/5: network")
    cmd_net(args)
    say("step 3/5: Vaultwarden and Gitea (no published ports)")
    cmd_vault(args)
    cmd_gitea(args)
    say("step 4/5: Caddy")
    cmd_caddy(args)
    say("step 5/5: test by hostname")
    cmd_test(args)


# ---------- phase B: Quadlets ----------


def cmd_quadlet(args):
    """Replace the plain podman containers with Quadlet-managed services."""
    say("removing the plain podman containers (volumes and network stay)")
    for name in CONTAINERS:
        run(["podman", "rm", "-f", name], check=False, capture=True)

    UNIT_DIR.mkdir(parents=True, exist_ok=True)
    for fname in QUADLET_FILES:
        src = SCRIPT_DIR / fname
        if not src.exists():
            fail(f"missing {src}")
        shutil.copyfile(src, UNIT_DIR / fname)
    say(f"copied {len(QUADLET_FILES)} Quadlet files to {UNIT_DIR}")
    install_caddyfile()

    run(["systemctl", "--user", "daemon-reload"])
    result = run(["systemctl", "--user", "start"] + SERVICES, check=False, capture=True)
    if result.returncode != 0:
        print(result.stderr, end="", file=sys.stderr)
        fail(
            "a service failed to start",
            "python3 main.py logs caddy --journal   (see project 05 for the dry-run command)",
        )
    cmd_test(args)
    say(
        "Note: Quadlet uses NEW volumes (systemd-*). Data from the plain run is not copied."
    )


def cmd_ps(args):
    run(
        [
            "podman",
            "ps",
            "--filter",
            "name=caddy",
            "--filter",
            "name=gitea",
            "--filter",
            "name=vaultwarden",
        ],
        check=False,
    )
    print()
    for svc in SERVICES:
        r = subprocess.run(
            ["systemctl", "--user", "is-active", svc], text=True, capture_output=True
        )
        print(f"  {svc}: {r.stdout.strip() or 'not found'}")


def cmd_logs(args):
    if args.journal:
        cmd = [
            "journalctl",
            "--user",
            "-u",
            f"{args.name}.service",
            "-n",
            str(args.lines),
        ]
        cmd.append("-f" if args.follow else "--no-pager")
    else:
        cmd = ["podman", "logs", "--tail", str(args.lines)]
        if args.follow:
            cmd.append("-f")
        cmd.append(args.name)
    run(cmd, check=False)


# ---------- cleanup ----------


def cmd_down(args):
    """Stop everything and remove containers and Quadlet files (keeps volumes and network)."""
    installed = [f for f in QUADLET_FILES if (UNIT_DIR / f).exists()]
    if installed:
        run(["systemctl", "--user", "stop"] + SERVICES, check=False, capture=True)
        for f in installed:
            (UNIT_DIR / f).unlink()
        say(f"removed {len(installed)} Quadlet files")
        run(["systemctl", "--user", "daemon-reload"], check=False)
    for name in CONTAINERS:
        run(["podman", "rm", "-f", name], check=False, capture=True)


def cmd_nuke(args):
    """down + remove volumes, network, and the Caddyfile copy. Deletes data."""
    cmd_down(args)
    for vol in VOLUMES_MANUAL + VOLUMES_QUADLET:
        run(["podman", "volume", "rm", "-f", vol], check=False, capture=True)
    run(["podman", "network", "rm", "-f", NET], check=False, capture=True)
    shutil.rmtree(CADDY_DIR, ignore_errors=True)
    say("everything removed (remove the /etc/hosts line yourself if you added it)")


# ---------- CLI ----------


def build_parser():
    parser = argparse.ArgumentParser(
        description="Project 06: Vaultwarden/Gitea behind Caddy"
    )
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name, func, help_text):
        p = sub.add_parser(name, help=help_text)
        p.set_defaults(func=func)
        return p

    add("check", cmd_check, "check tools and free ports")
    add("net", cmd_net, "create the custom network")
    add("vault", cmd_vault, "run Vaultwarden (no published port)")
    add("gitea", cmd_gitea, "run Gitea (no published port)")
    add("caddy", cmd_caddy, "install the Caddyfile and run Caddy")
    add("reload", cmd_reload, "apply Caddyfile changes without a restart")
    h = add("hosts", cmd_hosts, "add the hostnames to /etc/hosts (sudo)")
    h.add_argument(
        "--print", dest="print_only", action="store_true", help="only print the line"
    )
    add("cacert", cmd_cacert, "export Caddy's local root certificate")
    add("test", cmd_test, "test access by hostname and that backends are unpublished")
    add("up", cmd_up, "phase A: net, vault, gitea, caddy, test")
    add("quadlet", cmd_quadlet, "phase B: convert all three to Quadlets")
    add("ps", cmd_ps, "containers and service states")
    lg = add("logs", cmd_logs, "show logs for caddy, gitea or vaultwarden")
    lg.add_argument("name", choices=CONTAINERS)
    lg.add_argument("-n", "--lines", type=int, default=50)
    lg.add_argument("-f", "--follow", action="store_true")
    lg.add_argument(
        "--journal", action="store_true", help="use journalctl (Quadlet phase)"
    )
    add("down", cmd_down, "remove containers and Quadlet files, keep volumes")
    add("nuke", cmd_nuke, "remove everything including volumes")
    return parser


def main():
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
