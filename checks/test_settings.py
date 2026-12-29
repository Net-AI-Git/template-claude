"""Checks what settings.json allows without a question. Run: python checks/test_settings.py [check names]"""
import json
import sys
import unittest
from pathlib import Path

from test_memory import main

PERMISSIONS = json.loads((Path(__file__).resolve().parent.parent / "settings.json").read_text(encoding="utf-8"))["permissions"]


class SettingsTest(unittest.TestCase):
    def test_public_pages_open_without_a_question_and_private_addresses_do_not(self):
        """With `domain:*` in place of the bare rule, commands in a sandbox could reach every host too."""
        self.assertEqual([rule for rule in PERMISSIONS["allow"] if rule.startswith("WebFetch")], ["WebFetch"])
        private = ("0.0.0.0", "10.*.*.*", "127.*.*.*", "169.254.*.*", "172.*.*.*", "192.168.*.*")
        self.assertEqual([rule for rule in PERMISSIONS["ask"] if rule.startswith("WebFetch")], [f"WebFetch(domain:{address})" for address in private])


if __name__ == "__main__":
    sys.exit(main(SettingsTest))
