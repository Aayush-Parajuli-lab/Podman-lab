# 07 Podman Compose

## Goal

Install a compose provider for `podman compose`, then run a 3-service app (WordPress, MariaDB, Adminer) from one `compose.yaml`. Compare it with the pod approach from project 04 and write down the differences for the Anytype cheatsheet.

## Prerequisites

- Podman 4.7 or newer: `podman --version`
- A compose provider (`podman-compose` recommended): `python3 main.py install`
- Python 3 (standard library only) for `main.py`
- Nothing to `pip install` (see `requirements.txt` for system requirements)
- Host ports 8000 and 8081 free. Stop the project 04 pod first, it also uses 8000.
- A `.env` file (not committed). `main.py up` creates it from the template, or copy it yourself:

```bash
cp .env.example .env
```

```
MARIADB_ROOT_PASSWORD=change-me-root
MARIADB_DATABASE=wordpress
MARIADB_USER=wpuser
MARIADB_PASSWORD=change-me-wp
WP_PORT=8000
ADMINER_PORT=8081
```

- Shell: commands below work in bash and fish.

## Files

| File                | Purpose                                                       |
| ------------------- | ------------------------------------------------------------- |
| `compose.yaml`      | The 3 services, 2 volumes, healthcheck and `depends_on`       |
| `.env.example`      | Template for passwords and ports                              |
| `.gitignore`        | Keeps `.env` out of git                                       |
| `main.py`           | Installs, runs, tests, and compares                           |
| `anytype-notes.md`  | Pod vs compose differences, ready to paste into Anytype       |
| `requirements.txt`  | System requirements (no pip packages)                         |

## Commands

Install the provider and check which one `podman compose` uses:

```bash
python3 main.py install          # prints the command for your distro
python3 main.py install --run    # runs it
python3 main.py check            # shows the provider path and port warnings
```

By hand:

```bash
sudo dnf install podman-compose   # or: sudo apt install podman-compose
podman compose version            # the message names the provider it runs
```

Run the app:

```bash
python3 main.py up               # .env, up -d, wait for WordPress, test
python3 main.py ps
python3 main.py logs             # all services (add -f to follow)
python3 main.py logs db          # one service
python3 main.py test
```

The commands behind `up` and `down`:

```bash
podman compose up -d
podman compose logs db
podman compose down              # keeps volumes
podman compose down --volumes    # removes data too
```

Open `http://localhost:8000` for WordPress. For Adminer open `http://localhost:8081`, with server `db` and the user and password from `.env`.

Compare with the pod and write the notes:

```bash
python3 main.py compare          # live pods, networks, containers
python3 main.py notes            # the table to paste into Anytype
```

Cleanup:

```bash
python3 main.py down             # remove containers and network, keep volumes
python3 main.py nuke             # also remove volumes
```

## Verify

- `podman compose version` names a provider.
- `python3 main.py test` shows all `PASS`: WordPress, Adminer, and name resolution of `db`.
- `podman network ls` shows `wpstack_default`.
- `python3 main.py compare` shows no pod for this project (or one, only if you used `--in-pod`).
- After `down` and `up`, the WordPress site is still there. After `nuke` and `up`, it is a fresh install.

## Troubleshooting

| Problem                                          | Cause                                                     | Fix                                                                     |
| ------------------------------------------------ | --------------------------------------------------------- | ----------------------------------------------------------------------- |
| `looking up compose provider failed`             | No provider installed                                     | `python3 main.py install --run`                                         |
| Warning "Executing external compose provider"    | Normal: `podman compose` is a wrapper                     | Set `PODMAN_COMPOSE_WARNING_LOGS=false` to hide it                      |
| Port 8000 already in use                         | Project 04 pod still running                              | `python3 ../04-*/main.py down`, or change `WP_PORT` in `.env`           |
| `Error establishing a database connection`       | MariaDB still starting, or wrong credentials              | `python3 main.py logs db`; the healthcheck should delay WordPress       |
| `depends_on` condition ignored, WordPress too early | Old provider without healthcheck conditions            | Upgrade `podman-compose`; WordPress recovers once the DB is ready       |
| docker-compose cannot connect                    | Podman socket not running                                 | `systemctl --user enable --now podman.socket`                           |
| WordPress cannot find DB with `127.0.0.1`        | Containers are separate here, not in one pod              | Use the service name: `WORDPRESS_DB_HOST=db`                            |
| MariaDB ignores changed passwords                | Env vars are only read when the data dir is empty         | Revert `.env` or `python3 main.py nuke`                                 |
| Variables empty in `compose.yaml`                | `.env` missing or not in the project folder               | `cp .env.example .env`, run commands from this folder                   |
| Permission denied on a volume                    | SELinux label missing                                     | Keep `:Z` on the volume lines                                           |
| Container names differ from what you expect      | Providers name them `wpstack_db_1` or `wpstack-db-1`      | Use service names with `podman compose`, not container names            |
| Project name looks wrong                         | Compose derives it from the folder name (`07-...`)        | `main.py` sets `COMPOSE_PROJECT_NAME=wpstack`; do the same by hand      |

## What I learned

- `podman compose` is a thin wrapper that calls an external provider, so the provider decides what works.
- Compose puts services on a project network and resolves them by service name, so the DB host is `db`, not `127.0.0.1`.
- A pod shares one network namespace and publishes ports once. Compose publishes ports per service.
- `depends_on` with a `healthcheck` replaces the retry loop from project 04.
- `.env` is substituted into `compose.yaml` as `${VAR}`, so no password is typed into a command.
- `down` keeps volumes, `down --volumes` deletes the data.
- A pod exports to Kubernetes YAML with `kube generate`; compose has `compose.yaml` as its own source.
- (add anything else you noticed)

## Next step

Paste `anytype-notes.md` into your Anytype cheatsheet, then continue with your next project.
