#!/bin/sh
# SessionStart: puts the two git hooks into every repository of the project, where all its worktrees share them. A hook that is not ours stays.
for repo in "$CLAUDE_PROJECT_DIR" "$CLAUDE_PROJECT_DIR/.claude" "$CLAUDE_PROJECT_DIR"/*/; do
  [ -e "$repo/.git" ] && ! git -C "$repo" config core.hooksPath >/dev/null || continue
  hooks=$(git -C "$repo" rev-parse --path-format=absolute --git-common-dir)/hooks && mkdir -p "$hooks" || continue
  for name in pre-push pre-commit; do
    [ -e "$hooks/$name" ] && ! grep -q "Git hook of the harness" "$hooks/$name" || { cp "$(dirname "$0")/$name" "$hooks/$name" && chmod +x "$hooks/$name"; }
  done
done
# What stays on this computer: the scratch files, whose folder is always there, and the tests of the harness. A folder that ignores itself reaches no commit.
mkdir -p "$CLAUDE_PROJECT_DIR/tests/tmp"
for folder in "$CLAUDE_PROJECT_DIR/tests/tmp" "$CLAUDE_PROJECT_DIR/tests/harness"; do
  [ ! -d "$folder" ] || [ -e "$folder/.gitignore" ] || echo '*' > "$folder/.gitignore"
done
