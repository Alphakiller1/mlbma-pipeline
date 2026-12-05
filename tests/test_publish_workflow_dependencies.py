"""A publisher must install the dependencies its own code imports.

The CBB slate workflow hand-picked ``requests beautifulsoup4`` while every
other sport installed ``requirements.txt``. The X Factor Score prices
opponents with the trip fit's own ridge ratings, the fit imports numpy, and
the import failed into a logged "x factor unavailable" line on every run: the
section was missing from all 6,076 published games while the local suite --
run in an environment that has numpy -- stayed green.

A test that exercises the code cannot catch that. This one reads the
workflows instead, so the next publisher cannot ship with a narrower
environment than the code it runs.
"""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"
# Workflows that build or refresh a published public artifact.
PUBLISHERS = sorted(WORKFLOWS.glob("publish-*.yml"))


class PublishWorkflowDependencyTests(unittest.TestCase):
    def test_there_are_publishers_to_check(self):
        self.assertGreaterEqual(len(PUBLISHERS), 5, "publish-*.yml went missing")

    def test_every_publisher_installs_the_requirements_file(self):
        for path in PUBLISHERS:
            with self.subTest(workflow=path.name):
                text = path.read_text(encoding="utf-8")
                self.assertIn("pip install -r requirements.txt", text,
                              f"{path.name} installs a hand-picked dependency set; a module the "
                              "publisher imports can go missing without failing the run")

    def test_no_publisher_hand_picks_packages_instead(self):
        """``pip install requests ...`` beside the requirements file is the
        shape that caused this: the narrower list wins nothing and hides what
        the code actually needs."""
        hand_picked = re.compile(r"pip install (?!-r |--upgrade pip\b)\S")
        for path in PUBLISHERS:
            with self.subTest(workflow=path.name):
                for line in path.read_text(encoding="utf-8").splitlines():
                    self.assertIsNone(hand_picked.search(line), f"{path.name}: {line.strip()}")


if __name__ == "__main__":
    unittest.main()
