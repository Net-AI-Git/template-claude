---
paths:
  - "**/Dockerfile*"
  - "**/.dockerignore"
---

# Dockerfile — Container Build Standards

> The image every service root ships. Dependencies come from [`CLAUDE.md`](../CLAUDE.md) "Running a service" (`uv`); editing a Docker file needs approval (`permissions.ask`).
> **Scope:** how a service root's image is built. How it is deployed — registry, tags, orchestration, health probes — is the pipeline's concern, not this file's.

## SECTION 1: REPRODUCIBLE BUILD

> Why: an unpinned base image or tool lets the same commit build a different image tomorrow, and the registry differs per environment — a registry written into the file breaks every other environment.

- The base image is a build argument with a pinned default: `ARG BASE_IMAGE=python:<major.minor.patch>-slim`, then `FROM ${BASE_IMAGE}`. An environment's registry arrives through `--build-arg BASE_IMAGE=...`.
- `uv` is copied from a pinned tag: `COPY --from=ghcr.io/astral-sh/uv:<version> /uv /uvx /bin/`.

## SECTION 2: LAYER ORDER

> Why: Docker rebuilds every layer after the first one that changed. Dependencies installed before the code mean a code change rebuilds in seconds; `--frozen` means the image holds exactly what `uv.lock` pins.

- Order: `COPY pyproject.toml uv.lock ./` → install → `COPY` the code.
- The install is one `RUN` with a uv cache mount:

```dockerfile
RUN --mount=type=cache,target=/root/.cache/uv \
    uv export --frozen --no-hashes --no-emit-project -o /tmp/requirements.txt && \
    uv pip install --system -r /tmp/requirements.txt && \
    rm -f /tmp/requirements.txt
```

## SECTION 3: NON-ROOT

> Why: a process that breaks out through the code or a library gets whatever user the container runs as. As root, it controls the container and has a path toward the host.

- The image creates user `10001` and switches to it before `CMD`:

```dockerfile
RUN groupadd -g 10001 appgroup && useradd -u 10001 -g appgroup -M -s /usr/sbin/nologin appuser
USER 10001
```

## SECTION 4: BUILD CONTEXT AND START

> Why: everything in the build context can reach the image. A `.env` in the context ships its secrets inside every copy of the image.

- Every service root has a `.dockerignore` that excludes at least:

```
.env
.env.*
!.env.example
.venv/
.git/
tests/
__pycache__/
*.pyc
```

- `COPY` names each path the image needs (`src`, `static`, `main.py`).
- `CMD` is in exec form: `CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]`.

## Forbidden in this directory

- No `latest` tag, and no registry hostname written into `FROM`.
- No `COPY . .` and no `ADD` of local files.
- No secret in the image — no `.env`, no credential in `ENV` or `ARG`.
- No `pip install` — `uv` installs everything.
- No `CMD` or `ENTRYPOINT` running as root.

## REVIEW CHECKLIST

- [ ] `ARG BASE_IMAGE` with a pinned default, `FROM ${BASE_IMAGE}`; `uv` copied from a pinned tag (Section 1)
- [ ] `pyproject.toml` and `uv.lock` copied and installed before the code, `--frozen`, with the uv cache mount (Section 2)
- [ ] User `10001` created, `USER 10001` before `CMD` (Section 3)
- [ ] `.dockerignore` excludes `.env`, `.venv/`, `.git/`, `tests/` and caches; `COPY` names its paths; `CMD` in exec form (Section 4)
