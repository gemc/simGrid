"""Offline checks for production script recovery."""

import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from condor_io import recover_nodescripts as recovery


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.directory = self.root / "carman/job_12287"
        self.directory.mkdir(parents=True)
        self.script = self.directory / "nodescript.sh"
        self.card = self.directory / "clas12.condor"
        (self.directory / "functions.sh").write_text("original")
        self.row = {
            "user": "carman", "pool_node": "9951",
            "runscript_text": "#!/bin/bash\n# Submission ID: 12287\necho '✓'\n",
            "clas12_condor_text": "transfer_input_files = nodescript.sh, functions.sh\n",
        }
        self.db = Mock()
        self.db.query_one.return_value = self.row

    def recover(self, apply=True):
        recovery.recover(self.db, self.root, 12287, 9951, self.directory, apply)

    @patch("condor_io.recover_nodescripts.subprocess.run")
    def test_group_and_filter(self, run):
        ad = {"ClusterId": 9951, "Iwd": str(self.directory)}
        run.return_value.stdout = json.dumps([ad, ad, {"ClusterId": 99, "Iwd": "/other/job_99"}])
        self.assertEqual(recovery.held_submissions(12287), {(12287, 9951, self.directory): 2})
        self.assertIn("HoldReasonCode == 13", run.call_args[0][0][2])

    def test_preview_restore_and_repeat(self):
        self.recover(False)
        self.assertFalse(self.script.exists())
        self.assertFalse(self.card.exists())
        self.recover()
        self.assertEqual(self.script.read_bytes(), self.row["runscript_text"].encode())
        self.assertEqual(self.card.read_text(), self.row["clas12_condor_text"])
        self.assertEqual(self.script.stat().st_mode & 0o777, 0o755)
        self.assertEqual(self.card.stat().st_mode & 0o777, 0o644)
        inode = self.script.stat().st_ino
        self.recover()
        self.assertEqual(self.script.stat().st_ino, inode)
        self.assertEqual((self.directory / "functions.sh").read_text(), "original")

    def test_mismatched_records(self):
        for key, value in [("pool_node", 99), ("user", "other"), ("runscript_text", None),
                           ("runscript_text", "#!/bin/bash\n# Submission ID: 122870\n"),
                           ("clas12_condor_text", "")]:
            with self.subTest(key=key), patch.dict(self.row, {key: value}), self.assertRaises(ValueError):
                self.recover()
        self.assertFalse(self.script.exists())

    def test_missing_run_input(self):
        self.row["clas12_condor_text"] = self.row["clas12_condor_text"].strip() + ", runs.json\n"
        with self.assertRaisesRegex(ValueError, "runs.json"):
            self.recover()
        self.assertFalse(self.card.exists())

    def test_conflict_and_concurrent_creation(self):
        self.script.write_text("keep")
        with self.assertRaises(ValueError):
            self.recover()
        with self.assertRaises(FileExistsError):
            recovery.publish(self.script, b"replacement", 0o755)
        self.assertFalse(self.card.exists())
        self.assertEqual(self.script.read_text(), "keep")

    def test_outside_root_and_dangling_link(self):
        with self.assertRaises(ValueError):
            recovery.recover(self.db, self.root.parent, 12287, 9951, self.directory, True)
        self.script.symlink_to(self.root / "missing")
        with self.assertRaises(ValueError):
            self.recover()
        self.assertFalse(self.card.exists())

    @patch("condor_io.recover_nodescripts.Database")
    @patch("condor_io.recover_nodescripts.held_submissions")
    def test_cli_continues_after_error(self, held, database):
        held.return_value = {(99, 1, self.root / "missing"): 1, (12287, 9951, self.directory): 1011}
        database.return_value.__enter__.return_value = self.db
        with patch.object(Path, "home", return_value=self.root), patch("sys.argv", ["recover"]):
            (self.root / "osgOutput").symlink_to(self.root)
            self.assertEqual(recovery.main(), 1)
            self.assertFalse(self.script.exists())
            with patch("sys.argv", ["recover", "--apply"]):
                self.assertEqual(recovery.main(), 1)
            self.assertTrue(self.script.exists())
