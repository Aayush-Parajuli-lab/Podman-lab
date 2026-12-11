# Podman pod vs Podman Compose (Anytype cheatsheet)

Same app both times: WordPress + MariaDB (project 04 pod, project 07 compose with Adminer added).

| Topic              | Pod (project 04)                              | Compose (project 07)                                   |
| ------------------ | --------------------------------------------- | ------------------------------------------------------ |
| Definition         | Shell commands or a script                    | One declarative `compose.yaml`                         |
| Networking         | Shared network namespace                      | Project network (`<project>_default`)                  |
| Service-to-service | `127.0.0.1`                                   | Service name (`db`), resolved by DNS                   |
| Ports              | Published once, on the pod                    | Per service, under `ports:`                            |
| Start order        | You wait (retry a real login)                 | `depends_on` + `healthcheck`                           |
| Secrets/config     | `--env-file`, password typed into a command   | `.env` substituted as `${VAR}`                         |
| Pod object         | Yes, plus an infra container                  | Usually none (only with podman-compose `--in-pod`)     |
| Start / stop       | `pod create`, `run --pod`, `pod rm`           | `compose up -d`, `compose down`                        |
| Delete data        | `podman volume rm` (or nuke)                  | `compose down -v`                                      |
| Export             | `podman kube generate` gives Kubernetes YAML  | `compose.yaml` is already the source                   |
| Systemd            | Quadlet `.kube` file with the generated YAML  | One Quadlet `.container` per service (podlet can convert) |
| Moves to           | Kubernetes                                    | Docker Compose users, CI, most tutorials               |

## Rules of thumb

- A pod is the right shape when containers must share localhost (sidecars, Kubernetes-bound).
- Compose is the right shape for multi-service apps with their own ports and names.
- In compose, never use `127.0.0.1` to reach another service; use its service name.
- `compose.yaml` ports are host:container, so `8081:8080` means host 8081.
- `podman compose` is only a wrapper; run `podman compose version` to see which provider runs.
