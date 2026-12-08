# 03 Postgres + persistent volume

## Goal

Run Postgres in a Podman container with its data stored in a named volume, so the data survives `podman rm`.

## Prerequisites

- Podman version: `podman --version`
- Python 3 (tested on 3.14) for `main.py`
- A `.env` file (not committed) with:

```
POSTGRES_USER=labuser
POSTGRES_PASSWORD=change-me-please
POSTGRES_DB=labdb
```

## Commands

Create the volume and run Postgres by hand:

```bash
podman volume create pgdata
podman run -d --name pg \
  --env-file .env \
  -v pgdata:/var/lib/postgresql/data:Z \
  -p 5432:5432 \
  docker.io/library/postgres:16
```

Or use the helper script, which does the same thing:

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

python main.py up            # create volume if missing, run container, wait until ready
python main.py init          # create the notes table
python main.py add "first row"
python main.py add "second row"
python main.py list
```

Query with psql inside the container:

```bash
podman exec -it pg psql -U labuser -d labdb -c "SELECT * FROM notes;"
```

Prove persistence:

```bash
python main.py down          # podman rm -f pg (volume is kept)
python main.py up            # new container, same volume
python main.py list          # rows are still there
```

## Verify

- `podman ps` shows `pg` as `Up`.
- `podman logs pg` contains `database system is ready to accept connections`.
- `python main.py list` prints both rows, before and after `down` and `up`.

## Troubleshooting

| Problem                                                    | Cause                                                 | Fix                                                                                         |
| ---------------------------------------------------------- | ----------------------------------------------------- | ------------------------------------------------------------------------------------------- |
| `No matching distribution found for psycopg-binary==3.2.3` | Old pin has no wheel for Python 3.14                  | Pin `psycopg[binary]==3.2.13`                                                               |
| `connection refused` on port 5432                          | Container not running, or Postgres still starting     | `podman ps -a`, `podman logs pg`, or use `python main.py up`, which waits                   |
| `password authentication failed`                           | `.env` changed after the volume was first initialized | Postgres reads the env vars only on an empty data dir; revert `.env` or recreate the volume |
| Container name `pg` already in use                         | Stale container                                       | `python main.py down` or `podman rm pg`                                                     |
| Port 5432 already in use                                   | Local Postgres is running                             | Map `-p 5433:5432` and set `POSTGRES_PORT=5433`                                             |
| `ModuleNotFoundError`                                      | venv not activated                                    | `source venv/bin/activate`                                                                  |

## What I learned

- A named volume lives outside the container, so `podman rm` deletes the container but not the data.
- Postgres reads `POSTGRES_USER/PASSWORD/DB` only when the data directory is empty.
- `--env-file` keeps the password out of shell history and the command line.
- Pin versions against the Python version actually in use, and read the version list pip prints on failure.
- Retrying a real connection is a better readiness check than a fixed `sleep`.
- (add anything else you noticed)

## Next step

[04 WordPress + MariaDB pod](../04-WordPress-MariaDB-pod/Readme.md)
