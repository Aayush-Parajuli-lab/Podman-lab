# 06 Vaultwarden/Gitea behind Caddy

## Goal

Run Vaultwarden and Gitea on a custom Podman network with no published ports, and put Caddy in front as the only entry point. Reach both by hostname over HTTPS, then convert all three containers to Quadlets.

## Prerequisites

- Podman 4.4 or newer: `podman --version`
- Project 05 done: linger enabled and a working `systemctl --user`
- Python 3 (standard library only) for `main.py`
- Nothing to `pip install` (see `requirements.txt` for system requirements)
- Host ports 8080 and 8443 free (rootless Podman cannot bind 80/443)
- `sudo`, only for editing `/etc/hosts`
- Shell: commands below work in bash and fish.

Hostnames used (change them in `Caddyfile`, the `.container` files and `main.py` together):

```
vault.lab.test   ->  Vaultwarden
git.lab.test     ->  Gitea
```

## Files

| File                    | Purpose                                         |
| ----------------------- | ----------------------------------------------- |
| `Caddyfile`             | Reverse proxy rules and TLS settings            |
| `proxy.network`         | Quadlet: custom network `proxy-net`             |
| `vwdata.volume`         | Quadlet: Vaultwarden data                       |
| `giteadata.volume`      | Quadlet: Gitea data                             |
| `caddydata.volume`      | Quadlet: Caddy data (certificates and local CA) |
| `caddyconfig.volume`    | Quadlet: Caddy autosaved config                 |
| `vaultwarden.container` | Quadlet: Vaultwarden, no published port         |
| `gitea.container`       | Quadlet: Gitea, no published port               |
| `caddy.container`       | Quadlet: Caddy, publishes 8080 and 8443         |
| `main.py`               | Runs both phases and the tests                  |
| `requirements.txt`      | System requirements (no pip packages)           |

## Commands

### Phase A: plain podman

Everything in order:

```bash
python3 main.py up
```

Or one step at a time:

```bash
python3 main.py net        # podman network create proxy-net
python3 main.py vault      # Vaultwarden on proxy-net, no -p
python3 main.py gitea      # Gitea on proxy-net, no -p
python3 main.py caddy      # copy Caddyfile, run Caddy with -p 8080 and 8443
python3 main.py test       # test by hostname, no hosts file needed
```

The commands behind `vault` and `caddy`:

```bash
podman network create proxy-net

podman run -d --name vaultwarden --network proxy-net \
  -v vwdata:/data:Z \
  -e DOMAIN=https://vault.lab.test:8443 \
  docker.io/vaultwarden/server:latest

podman run -d --name caddy --network proxy-net \
  -p 8080:8080 -p 8443:8443 \
  -v ~/.config/caddy/Caddyfile:/etc/caddy/Caddyfile:ro,Z \
  -v caddy_data:/data:Z -v caddy_config:/config:Z \
  docker.io/library/caddy:2
```

Test access in a browser:

```bash
python3 main.py hosts      # adds 127.0.0.1 vault.lab.test git.lab.test to /etc/hosts
python3 main.py cacert     # exports Caddy's root certificate, then trust it
```

Open `https://vault.lab.test:8443` and `https://git.lab.test:8443`. Without trusting the certificate, the browser shows a warning.

After editing the `Caddyfile`:

```bash
python3 main.py reload
```

### Phase B: Quadlets

```bash
python3 main.py quadlet    # removes plain containers, installs 8 files, starts 3 services
python3 main.py ps
python3 main.py logs caddy --journal
```

By hand:

```bash
mkdir -p ~/.config/containers/systemd ~/.config/caddy
cp proxy.network *.volume *.container ~/.config/containers/systemd/
cp Caddyfile ~/.config/caddy/
systemctl --user daemon-reload
systemctl --user start vaultwarden.service gitea.service caddy.service
```

Cleanup:

```bash
python3 main.py down       # remove containers and Quadlet files, keep volumes
python3 main.py nuke       # also remove volumes, network, Caddyfile copy
```

## Verify

- `python3 main.py test` shows all `PASS`: both hostnames answer over HTTPS, HTTP redirects to HTTPS, and `vaultwarden` and `gitea` have no published port.
- `podman port vaultwarden` prints nothing.
- `curl -k --resolve vault.lab.test:8443:127.0.0.1 https://vault.lab.test:8443` returns the Vaultwarden page.
- After Phase B, `systemctl --user is-active vaultwarden gitea caddy` prints `active` three times.
- After a reboot (linger on), `python3 main.py test` still passes.

## Troubleshooting

| Problem                                        | Cause                                                   | Fix                                                                        |
| ---------------------------------------------- | ------------------------------------------------------- | -------------------------------------------------------------------------- |
| `502 Bad Gateway` from Caddy                   | Backend not running, or wrong name or port in Caddyfile | `python3 main.py ps`; upstreams are `vaultwarden:80` and `gitea:3000`      |
| Caddy cannot resolve `vaultwarden`             | Containers are not on the same custom network           | Use `--network proxy-net` on all three; the default network has no DNS     |
| Port 8080 or 8443 already in use               | Another service on that port                            | Stop it, or change both ports in `Caddyfile`, `caddy.container`, `main.py` |
| Cannot bind port 80 or 443                     | Rootless users cannot use ports below 1024              | Keep 8080 and 8443                                                         |
| Browser: certificate not trusted               | Certificate comes from Caddy's local CA                 | `python3 main.py cacert`, then import `caddy-root.crt`                     |
| Browser: site not found                        | Hostname does not resolve                               | `python3 main.py hosts`, or use local DNS (dnsmasq, router)                |
| Vaultwarden login or web vault fails over HTTP | The web vault needs HTTPS                               | Use the `https://` URL; check `DOMAIN` matches including `:8443`           |
| Gitea shows wrong clone URLs                   | `ROOT_URL` does not match the public URL                | Set `GITEA__server__ROOT_URL=https://git.lab.test:8443/`                   |
| Data missing after `quadlet`                   | Quadlet volumes are new (`systemd-*`)                   | Expected; set up again or copy data from the old volumes                   |
| `Volume=...Caddyfile` fails in Quadlet         | `~/.config/caddy/Caddyfile` does not exist              | `python3 main.py caddy` or copy it by hand                                 |
| Caddyfile change has no effect                 | Container still has the old config                      | `python3 main.py reload`                                                   |
| Caddy fails with a permission error on a file  | SELinux label missing                                   | Keep `:Z` on the volume lines                                              |
| Anyone can register on Vaultwarden             | `SIGNUPS_ALLOWED=true`                                  | Set it to `false` after creating your account, then restart the service    |

## What I learned

- Containers on a custom network reach each other by container name; the default network has no DNS.
- Only the reverse proxy publishes ports. The backends stay unreachable from the host.
- Rootless Podman cannot bind ports below 1024, so Caddy uses 8080 and 8443 and the Caddyfile sets `http_port` and `https_port` to match.
- `local_certs` makes Caddy sign certificates with its own CA for names that are not public domains.
- Quadlet gives each container its own `systemd-` prefixed volume, so converting means new, empty volumes.
- `Network=proxy.network` and `Volume=x.volume` make Quadlet create them first and order the services.
- (add anything else you noticed)

## Next step

[07 Podman Compose](../07-Podman-Compose/README.md)
