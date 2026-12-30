#!/bin/sh
# SessionStart: puts the two git hooks into every repository of the project, where all its worktrees share them. A hook that is not ours stays.
# Not into _team: the memory component pushes that folder to main of a repository of its own.
for repo in "$CLAUDE_PROJECT_DIR" "$CLAUDE_PROJECT_DIR/.claude" "$CLAUDE_PROJECT_DIR"/*/; do
  [ "$(basename "$repo")" != _team ] && [ -e "$repo/.git" ] && ! git -C "$repo" config core.hooksPath >/dev/null || continue
  hooks=$(git -C "$repo" rev-parse --path-format=absolute --git-common-dir)/hooks && mkdir -p "$hooks" || continue
  for name in pre-push pre-commit; do
    [ -e "$hooks/$name" ] && ! grep -q "Git hook of the harness" "$hooks/$name" || { cp "$(dirname "$0")/$name" "$hooks/$name" && chmod +x "$hooks/$name"; }
  done
done
