"""Runs what settings.json runs before a compact, in throwaway projects. Run: python checks/test_compact_hook.py [check names]"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_memory import main

HARNESS = Path(__file__).resolve().parent.parent
COMMANDS = [hook["command"] for group in json.loads((HARNESS / "settings.json").read_text(encoding="utf-8"))["hooks"].get("PreCompact", []) for hook in group["hooks"]]
LONG_AGO = 1_000_000_000


class CompactHookTest(unittest.TestCase):
    def setUp(self):
        self.project = Path(tempfile.mkdtemp(prefix="compact hook ")).resolve()  # with a blank in the name
        self.rules = self.project / ".claude" / "rules"

    def tearDown(self):
        shutil.rmtree(self.project, ignore_errors=True)

    def before_compact(self):
        """Exit code 2 would stop the compact, and anything printed would become an instruction for the summary."""
        for command in COMMANDS:
            result = subprocess.run([shutil.which("bash"), "-c", command], cwd=self.project, env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.project)}, capture_output=True, text=True)
            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""), command)

    def test_every_rule_file_counts_as_changed_and_keeps_its_text(self):
        shutil.copytree(HARNESS / "rules", self.rules)
        files = list(self.rules.glob("*.md"))
        texts = {file: file.read_bytes() for file in files}
        for file in files:
            os.utime(file, (LONG_AGO, LONG_AGO))
        self.before_compact()
        self.assertTrue(files)
        self.assertEqual([file.name for file in files if file.stat().st_mtime == LONG_AGO], [])
        self.assertEqual({file: file.read_bytes() for file in files}, texts)

    def test_a_project_without_rules_gets_no_new_file(self):
        self.rules.mkdir(parents=True)
        self.before_compact()
        self.assertEqual(list(self.rules.iterdir()), [])


if __name__ == "__main__":
    sys.exit(main(CompactHookTest))
