---
paths:
  - "**/Chart.yaml"
  - "**/values.yaml"
  - "**/templates/*.yaml"
  - "**/templates/*.tpl"
---

# Helm chart — Deployment Standards

> The image built under [`21-docker.md`](21-docker.md) runs in Kubernetes through a Helm chart. Editing a shared template is blocked by `permissions.deny`.
> **Scope:** what a change to a chart may touch, how a server receives its configuration and secrets, and who may reach it. How the image is built is [`21-docker.md`](21-docker.md).

## SECTION 1: SHARED TEMPLATES ARE FIXED

> Why: `templates/python.yaml`, `templates/web.yaml` and `templates/services.yaml` render every server in the chart, so one edit changes every server at once.

- Change a server only through its entry in `values.yaml`, using the fields the shared templates already read.
- A new server is a new entry under `python:` in `values.yaml`, with its own `image`.

## SECTION 2: CONFIGURATION IS ENVIRONMENT VARIABLES

> Why: the code reads its configuration from environment variables, and an annotation never reaches it. The annotations a chart already carries are platform settings, not configuration.

- A value a server needs reaches it as an environment variable in that server's `env` list.
- Existing annotations stay exactly as they are.

## SECTION 3: `values.yaml` STAYS SHORT

> Why: `values.yaml` is where each server's settings are read at a glance. A file's content inside it buries those settings.

- `values.yaml` stays clean, minimal and readable.
- Configuration files (YAML, JSON, …) of one kind share one ConfigMap in `templates/cm.yaml`, named for what it holds. ConfigMaps are separated by `---`.
- The ConfigMap reaches the pod through the server's `extraVolumes` and `extraVolumeMounts`. The mounted path reaches the code as an environment variable (Section 2).

## SECTION 4: EACH SERVER HOLDS ONLY ITS OWN SECRETS

> Why: whoever takes over a server — through a crafted message or a bug — holds every secret it was given. A server given the shared Secret hands over the database password and every token of the whole system.

- A new server lists the secrets it needs in its `values.yaml` entry. The chart builds it its own `ExternalSecret` holding those secrets and no others.
- A new server never reads the Secret the existing servers share.

## SECTION 5: A SERVER IS REACHED ONLY BY ITS CALLERS

> Why: a server with no public address, open only to its callers, is reached by them or through a mistake in a policy. A token on every request adds a secret, a check and a rotation to every server to guard against that mistake alone; it pays only where reaching the server reaches stored data.

- A server that only other servers call gets no public address.
- A new server's network access is its own policies in `templates/networkpolicies.yaml`; its ingress admits the servers that call it and nothing else.
- Requests between servers carry no token. A server that reads or writes stored data while serving a request — itself or through a tool — also requires a token on it.

## Forbidden in this directory

- No edit to `templates/python.yaml`, `templates/web.yaml` or `templates/services.yaml`.
- No new annotation, and no change to an existing one.
- No file content in `values.yaml`.
- No ConfigMap outside `templates/cm.yaml`.
- No new server reading the Secret the existing servers share.
- No public address for a server that only other servers call.

## REVIEW CHECKLIST

- [ ] `templates/python.yaml`, `templates/web.yaml` and `templates/services.yaml` are unchanged (Section 1)
- [ ] A new server is an entry under `python:` with its own `image` (Section 1)
- [ ] Configuration reaches the server as an `env` entry; no annotation was added or changed (Section 2)
- [ ] `values.yaml` holds short values only, with no file content (Section 3)
- [ ] Configuration files of one kind share one ConfigMap in `templates/cm.yaml`, named for what it holds, separated by `---`, mounted through `extraVolumes` / `extraVolumeMounts` (Section 3)
- [ ] A new server lists its secrets in its own entry, gets its own `ExternalSecret`, and never reads the shared Secret (Section 4)
- [ ] A server only other servers call has no public address, and its own policies admit only its callers (Section 5)
- [ ] A token only where serving the request reads or writes stored data (Section 5)
