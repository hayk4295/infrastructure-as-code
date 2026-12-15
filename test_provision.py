import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

from provision import apply, decode, inspect, load_spec

ROOT = Path(__file__).resolve().parent
EX = ROOT / "web-lab.json"


class LabTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.resources = load_spec(EX)

    def command(self, action):
        return subprocess.run([sys.executable, str(ROOT / "provision.py"), action, "--root",
                               str(self.root), "--spec", str(EX)], capture_output=True, text=True, timeout=10)

    def test_cli_real_provision_then_idempotent_reapply(self):
        plan = self.command("plan")
        self.assertEqual(plan.returncode, 0, plan.stderr)
        self.assertEqual(list(self.root.iterdir()), [])
        applied = self.command("apply")
        self.assertEqual(applied.returncode, 0, applied.stderr)
        self.assertEqual(len(json.loads(applied.stdout)["created"]), 4)
        self.assertIn("127.0.0.1:8080", (self.root / "service" / "settings.ini").read_text())
        second = self.command("apply")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(json.loads(second.stdout)["created"], [])

    def test_conflict_preflight_prevents_unrelated_creation(self):
        service = self.root / "service"
        service.mkdir()
        changed = service / "settings.ini"
        changed.write_text("mine", encoding="utf-8")
        result = self.command("apply")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertEqual(changed.read_text(), "mine")
        self.assertFalse((self.root / "logs").exists())
        self.assertFalse((service / "index.html").exists())
        self.assertFalse(json.loads(result.stdout)["applied"])

    def test_reject_unsafe_and_conflicting_paths(self):
        for entries in ([{"kind":"directory","path":p}] for p in
                        ("..", "a/../out", "/root", "a//b", "C:drive", "a/CON")):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                decode({"version":1,"resources":entries})
        for entries in (
            [{"kind":"file","path":"one","content":"x"},{"kind":"directory","path":"one/child"}],
            [{"kind":"directory","path":"One"},{"kind":"directory","path":"one/child"}],
        ):
            with self.subTest(entries=entries), self.assertRaises(ValueError):
                decode({"version":1,"resources":entries})

    def test_symlink_ancestor_is_conflict(self):
        (self.root / "real").mkdir()
        try:
            (self.root / "service").symlink_to(self.root / "real", target_is_directory=True)
        except OSError as exc:
            self.skipTest(str(exc))
        rows = inspect(self.root,self.resources)
        actions = {row["path"]:row["action"] for row in rows}
        self.assertEqual(actions["service"], "conflict")
        self.assertEqual(actions["service/index.html"], "conflict")
        self.assertFalse(apply(self.root,self.resources)["applied"])
        self.assertEqual(list((self.root / "real").iterdir()), [])

    def test_unmanaged_files_never_removed(self):
        path = self.root / "unmanaged.txt"
        path.write_text("unmanaged")
        self.assertTrue(apply(self.root,self.resources)["applied"])
        self.assertEqual(path.read_text(), "unmanaged")
