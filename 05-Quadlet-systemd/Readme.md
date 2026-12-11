# 05 Quadlet + systemd

## Goal

Run an nginx container as a systemd user service using a Quadlet `.container` file. Make it survive reboot with `loginctl enable-linger`, then add a `.volume` Quadlet and link it so data persists across restarts.

## Prerequisites

- Podman 4.4 or newer: `podman --version`
- A systemd user session: `systemctl --user status`
- Python 3 (standard library only) for `main.py`
- Nothing to `pip install` (see `requirements.txt` for system requirements)
- Docs to read first (30m): `man podman-systemd.unit`
- Shell: commands below work in bash and fish. Heredocs (`<< 'EOF'`) do not work in fish.

## Commands

Quadlet files live in `~/.config/containers/systemd/`. At `daemon-reload`, a systemd generator turns each file into a real `.service`.

Run everything in order:

```bash
python3 main.py up               # check, write, dry-run, start, test, linger, persistence
python3 main.py up --port 8081   # use another host port
```

Or one step at a time:

```bash
python3 main.py check            # Podman version and user session
python3 main.py write --no-volume   # step 1: only web.container
python3 main.py dryrun           # see what the generator produces
python3 main.py start            # daemon-reload + start
python3 main.py test             # curl until HTTP 200
python3 main.py logs             # journalctl (add -f to follow)
python3 main.py linger           # loginctl enable-linger
python3 main.py write            # step 2: add webdata.volume and link it
python3 main.py restart
python3 main.py persist          # write a file, restart, confirm it survived
```

The file `main.py` writes (`web.container`):

```ini
[Unit]
Description=Test nginx container (Quadlet)

[Container]
Image=docker.io/library/nginx:alpine
ContainerName=web
PublishPort=8080:80
Volume=webdata.volume:/usr/share/nginx/html:Z

[Service]
Restart=always

[Install]
WantedBy=default.target
```

And `webdata.volume`:

```ini
[Volume]
```

Reboot test (the one step the script does not do for you):

```bash
python3 main.py linger
sudo reboot
# SSH back in, do NOT open a desktop session, then:
python3 main.py verify
```

Other helper commands:

```bash
python3 main.py status           # service, container, volume, linger
python3 main.py down             # stop and remove unit files, keep volume
python3 main.py nuke             # remove unit files, container AND volume
```

## Verify

- `systemctl --user status web.service` shows `active (running)`.
- `curl localhost:8080` returns the nginx page.
- `podman volume ls` shows `systemd-webdata`.
- `python3 main.py persist` ends with `PASS: data survived the restart`.
- After a reboot with no login, `python3 main.py verify` shows all four checks as `PASS`.

## Troubleshooting

| Problem                                     | Cause                                               | Fix                                                                     |
| ------------------------------------------- | --------------------------------------------------- | ----------------------------------------------------------------------- |
| `Unit web.service not found`                | Typo in the file, or no `daemon-reload`             | `python3 main.py dryrun` shows the error; then `python3 main.py reload` |
| `Failed to connect to bus` over SSH         | `XDG_RUNTIME_DIR` not set                           | `export XDG_RUNTIME_DIR=/run/user/$(id -u)`                             |
| `systemctl --user enable web.service` fails | Quadlet units are generated, they cannot be enabled | Use `[Install] WantedBy=default.target` in the `.container` file        |
| Container does not start after reboot       | Linger is off, user services wait for a login       | `loginctl enable-linger $USER`, check with `loginctl show-user $USER`   |
| Port already in use                         | Another service on 8080                             | `python3 main.py down`, then `up --port 8081`                           |
| Can't bind port below 1024                  | Rootless users cannot use privileged ports          | Use 1024 or higher, or set `net.ipv4.ip_unprivileged_port_start`        |
| Permission denied writing to the volume     | SELinux label missing                               | Keep the `:Z` suffix on the `Volume=` line                              |
| Volume is missing after changing the unit   | Quadlet names it `systemd-<name>`                   | Look for `systemd-webdata` in `podman volume ls`                        |
| Changes to the file have no effect          | systemd still has the old generated unit            | `python3 main.py reload`, then `restart`                                |
| Generator binary not found                  | Path differs by distro                              | `ls /usr/libexec/podman/` or `/usr/lib/systemd/system-generators/`      |

## What I learned

- Quadlet is declarative: a `.container` file becomes a `.service` at `daemon-reload`.
- Quadlet units are not enabled with `systemctl enable`; `[Install]` in the file does that.
- User services only run at boot if linger is enabled.
- Referencing `webdata.volume` makes Quadlet create the volume first and order the services.
- Quadlet volumes get a `systemd-` prefix in `podman volume ls`.
- The dry-run command is the fastest way to find typos.
- (add anything else you noticed)

## Next step

[06 Vaultwarden/Gitea behind Caddy](../06-Vaultwarden-Gitea-behind-Caddy/Readme.md)
