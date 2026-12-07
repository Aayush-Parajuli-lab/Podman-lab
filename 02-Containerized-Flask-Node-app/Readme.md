# 02 Containerized Flask app

## Goal

Package a small Flask app with one route into a container image, run it with Podman, and shrink the image.

## Prerequisites

- Podman version: `podman --version`
- Python 3 (only for the local test before containerizing)

## Commands

Run the app locally first:

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python app.py
```

Build and run in a container:

```bash
podman build -t flask-hello .
podman run -d --name flask-hello -p 5000:5000 flask-hello
```

Inspect layers:

```bash
podman history flask-hello
```

## Verify

```bash
curl http://localhost:5000/
# {"message":"Hello from a container!","status":"ok"}
```

## Troubleshooting

| Problem                      | Cause                          | Fix                                      |
| ---------------------------- | ------------------------------ | ---------------------------------------- |
| Connection refused from host | App bound to 127.0.0.1         | Use `host="0.0.0.0"` in `app.run`        |
| Registry prompt on build     | Short image name               | Use `docker.io/library/python:3.12-slim` |
| Port already in use          | Local dev server still running | Stop it with Ctrl+C                      |

## What I learned

- Layer order matters: copy `requirements.txt` before app code so `pip install` stays cached.
- `EXPOSE` is documentation only; `-p` publishes the port.
- (add more after steps 3 and 4)

## Next step

[03 Postgres + persistent volume](../03-Postgres-persistent-volume/README.md)
