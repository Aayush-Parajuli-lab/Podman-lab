# 01 Nginx Static Site

## Goal

Serve a static `index.html` with Nginx in a Podman container, using a bind-mounted folder. `requirements.txt` lists the image and `main.py` pulls it and runs the container.

## Prerequisites

- Podman version: `podman --version` (Docker also works; `main.py` detects either)
- Python 3 (standard library only, nothing to pip install)
- Linux with SELinux (the `:Z` volume flag relabels the mounted folder)

## Commands

Project layout:

```
01-nginx-static/
├── main.py
├── requirements.txt
└── site/
    └── index.html
```

Run from inside `01-nginx-static/`:

```bash
python3 main.py
```

What `main.py` does, equivalent to running these by hand:

```bash
podman pull docker.io/library/nginx:1.27
podman rm -f nginx-static
podman run -d --name nginx-static \
  -p 8080:80 \
  -v "$(pwd)/site:/usr/share/nginx/html:Z" \
  docker.io/library/nginx:1.27
```

Cleanup:

```bash
podman rm -f nginx-static
```

## Verify

Open `http://localhost:8080` in a browser, or:

```bash
curl http://localhost:8080          # should print the index.html contents
podman ps                           # nginx-static is Up, 0.0.0.0:8080->80/tcp
podman logs nginx-static            # shows: "GET / HTTP/1.1" 200
podman exec -it nginx-static ls /usr/share/nginx/html   # shows index.html
```

Expected: the page "Hello from Nginx in a container!" and `main.py` printing `OK: http://localhost:8080 -> HTTP 200`.

Live mount check: edit `site/index.html`, save, refresh the browser. The change appears immediately.

Screenshot: _add one here_

## Troubleshooting

| Problem                                             | Cause                                | Fix                                                                        |
| --------------------------------------------------- | ------------------------------------ | -------------------------------------------------------------------------- |
| `Connection reset by peer` right after `podman run` | The check ran before Nginx was ready | `main.py` retries for up to 10 seconds; or just run `curl` again           |
| `403 Forbidden`                                     | SELinux label or file permissions    | Keep `:Z` on the volume; run `chmod 755 site && chmod 644 site/index.html` |
| `port is already allocated`                         | Something else uses 8080             | Change `HOST_PORT` in `main.py`                                            |
| `name "nginx-static" is already in use`             | Old container exists                 | `podman rm -f nginx-static` (`main.py` already does this)                  |
| `Missing site/index.html`                           | Wrong folder or file not created     | Run from `01-nginx-static/` and check `site/index.html` exists             |

## What I learned

- A bind mount (`-v host:container`) lets the container serve files from my machine, and edits show up live.
- `:Z` relabels the folder for SELinux so the container can read it.
- `-p 8080:80` maps a host port to the container's port 80.
- `podman logs` shows what the container prints, and `podman exec` runs commands inside it.
- A container can be "Up" before the service inside is ready, so checks need a retry.
- Container images are not pip packages, so `requirements.txt` here is just a list that `main.py` reads.

## Next step

[02-Containerized-Flask-Node-app](../02-Containerized-Flask-Node-app/Readme.md)
