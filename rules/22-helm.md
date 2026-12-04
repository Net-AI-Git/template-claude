---
paths:
  - "**/Chart.yaml"
  - "**/values.yaml"
  - "**/templates/*.yaml"
  - "**/templates/*.tpl"
---

# Helm chart — Deployment Standards

> The image built under [`21-docker.md`](21-docker.md) runs in Kubernetes through a Helm chart. Editing a shared template is blocked by `permissions.deny`.
> **Scope:** what a change to a chart may touch, and how a server receives its configuration. How the image is built is [`21-docker.md`](21-docker.md).

## SECTION 1: SHARED TEMPLATES ARE FIXED

> Why: `templates/deployment.yaml`, `templates/ingress.yaml` and `templates/service.yaml` render every server in the chart, so one edit changes every server at once.

- Change a server only through its entry in `values.yaml`, using the fields the shared templates already read.

## SECTION 2: CONFIGURATION IS ENVIRONMENT VARIABLES

> Why: the code reads its configuration from environment variables, and an annotation never reaches it. The annotations a chart already carries are platform settings, not configuration.

- A value a server needs reaches it as an environment variable in that server's `env` list.
- Existing annotations stay exactly as they are.

## SECTION 3: `values.yaml` STAYS SHORT

> Why: `values.yaml` is where each server's settings are read at a glance. A file's content inside it buries those settings.

- `values.yaml` stays clean, minimal and readable.
- Configuration files (YAML, JSON, …) of one kind share one ConfigMap in `templates/cm.yaml`, named for what it holds. ConfigMaps are separated by `---`.
- The ConfigMap reaches the pod through the server's `extraVolumes` and `extraVolumeMounts`. The mounted path reaches the code as an environment variable (Section 2).

## Forbidden in this directory

- No edit to `templates/deployment.yaml`, `templates/ingress.yaml` or `templates/service.yaml`.
- No new annotation, and no change to an existing one.
- No file content in `values.yaml`.
- No ConfigMap outside `templates/cm.yaml`.

## REVIEW CHECKLIST

- [ ] `templates/deployment.yaml`, `templates/ingress.yaml` and `templates/service.yaml` are unchanged (Section 1)
- [ ] Configuration reaches the server as an `env` entry; no annotation was added or changed (Section 2)
- [ ] `values.yaml` holds short values only, with no file content (Section 3)
- [ ] Configuration files of one kind share one ConfigMap in `templates/cm.yaml`, named for what it holds, separated by `---`, mounted through `extraVolumes` / `extraVolumeMounts` (Section 3)
