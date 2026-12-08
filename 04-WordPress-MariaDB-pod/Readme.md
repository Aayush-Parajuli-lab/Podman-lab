# 04 WordPress + MariaDB pod

## Goal

Run WordPress and MariaDB together in one Podman pod (shared network namespace, one published port), then export the pod to YAML with `podman kube generate` and recreate it on a clean setup with `podman kube play`.

## Prerequisites

- Podman version: `podman --version`
- Python 3 (standard library only) for `main.py`
- A `.env` file (not committed). Copy the template and edit the passwords:

```bash
cp .env.example .env
```

```
MARIADB_ROOT_PASSWORD=change-me-root
MARIADB_DATABASE=wordpress
MARIADB_USER=wpuser
MARIADB_PASSWORD=change-me-wp
```

- Shell: commands below work in bash and fish. Heredocs (`<< 'EOF'`) do not work in fish.

## Commands

Create the pod. The port is published on the pod, not on the containers:

```bash
podman pod create --name wp-pod -p 8000:80
podman pod ps
```

Run MariaDB in the pod:

```bash
podman run -d --pod wp-pod --name wp-db \
  --env-file .env \
  -v wpdb:/var/lib/mysql:Z \
  docker.io/library/mariadb:11

podman logs wp-db | tail -n 5     # wait for "ready for connections"
```

Run WordPress in the pod. The DB host is `127.0.0.1` because all containers in a pod share localhost. The password must match `MARIADB_PASSWORD` in `.env`:

```bash
podman run -d --pod wp-pod --name wp-app \
  -e WORDPRESS_DB_HOST=127.0.0.1 \
  -e WORDPRESS_DB_NAME=wordpress \
  -e WORDPRESS_DB_USER=wpuser \
  -e WORDPRESS_DB_PASSWORD=change-me-wp \
  -v wpdata:/var/www/html:Z \
  docker.io/library/wordpress:latest
```

Finish the install in the browser at `http://localhost:8000`.

Or use the helper script, which does the same thing and waits for MariaDB before starting WordPress:

```bash
python3 main.py up --port 8000   # pod, MariaDB, wait until ready, WordPress
python3 main.py status
python3 main.py logs db          # or: logs app
```

Export the pod to Kubernetes YAML and rebuild it on a fresh setup:

```bash
python3 main.py generate         # podman kube generate wp-pod -f wp-pod.yaml
python3 main.py nuke             # remove pod AND volumes (truly fresh)
python3 main.py play             # podman kube play wp-pod.yaml
```

Tear down a pod that was created with `kube play`:

```bash
python3 main.py kube-down        # podman kube down wp-pod.yaml
```

Other helper commands:

```bash
python3 main.py down             # remove the pod, keep volumes
python3 main.py nuke             # remove the pod and the volumes
```

## Verify

- `podman pod ps` shows `wp-pod` as `Running` with 3 containers (infra, `wp-db`, `wp-app`).
- `podman logs wp-db` contains `ready for connections`.
- `http://localhost:8000` shows the WordPress setup page (or your site after install).
- After `nuke` and `play`, the site comes up again on port 8000.

## Troubleshooting

| Problem                                            | Cause                                                   | Fix                                                                                     |
| -------------------------------------------------- | ------------------------------------------------------- | --------------------------------------------------------------------------------------- |
| `podman ps` shows nothing right after `pod create` | The infra container is hidden by default                | `podman ps -a --pod` or `podman pod ps`                                                 |
| Pod status stays `Created`                         | No real container started yet                           | Start MariaDB; the pod becomes `Running`                                                |
| `Error establishing a database connection`         | MariaDB still starting, or wrong DB host or credentials | `podman logs wp-db`; use `WORDPRESS_DB_HOST=127.0.0.1` and match the password in `.env` |
| `Pod name wp-pod already in use`                   | Stale pod                                               | `python3 main.py down` or `podman pod rm -f wp-pod`                                     |
| Port 8000 already in use                           | Another service on that port                            | Recreate the pod with another port, e.g. `python3 main.py up --port 8001`               |
| Port can't be changed on an existing pod           | Ports belong to the pod and are fixed at creation       | `python3 main.py down`, then `up --port <new>`                                          |
| Can't use `-p` with `podman run --pod`             | Ports belong to the pod                                 | Publish at `podman pod create`                                                          |
| `cat > file << 'EOF'` fails                        | fish shell has no heredocs                              | Use `printf`, an editor, or run the block inside `bash`                                 |
| Credentials appear in `wp-pod.yaml`                | `kube generate` copies env values                       | Keep the YAML out of git (it is in `.gitignore`)                                        |
| MariaDB ignores changed passwords                  | Env vars are only read when the data dir is empty       | Revert `.env` or run `python3 main.py nuke`                                             |

## What I learned

- Containers in a pod share one network namespace, so they reach each other over `127.0.0.1`.
- Ports are published at the pod level, not per container.
- A pod shows `Created` until a real container runs; the infra container holds the namespace.
- `podman kube generate` turns a running pod into Kubernetes YAML, and `kube play` rebuilds it.
- Generated YAML contains plaintext env values, so treat it like a secret.
- Retrying a real login is a better readiness check than a fixed `sleep`.
- (add anything else you noticed)

## Next step

[05 Quadlet + systemd](../05-Quadlet-systemd/README.md)
