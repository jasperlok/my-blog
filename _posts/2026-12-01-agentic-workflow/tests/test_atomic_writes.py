"""Atomic publication survives transient Windows destination locks."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from workflow.workflow_utils import atomic_text


def locked_file():
    error = PermissionError("Destination temporarily locked")
    error.winerror = 5
    return error


class AtomicWriteTests(unittest.TestCase):
    def test_transient_lock_retries_without_removing_previous_file(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "status.json"
            target.write_text("previous", encoding="utf-8")
            replace = os.replace
            calls = []

            def temporarily_locked(source, destination):
                calls.append(source)
                self.assertEqual(target.read_text(encoding="utf-8"), "previous")
                if len(calls) < 3:
                    raise locked_file()
                replace(source, destination)

            with patch("workflow.workflow_utils.os.replace", side_effect=temporarily_locked), \
                    patch("workflow.workflow_utils.time.sleep") as sleep:
                atomic_text(target, "updated")
            self.assertEqual(sleep.call_count, 2)
            self.assertEqual(target.read_text(encoding="utf-8"), "updated")
            self.assertEqual(list(Path(directory).iterdir()), [target])

    def test_persistent_lock_is_bounded_and_cleans_temporary_file(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "status.json"
            target.write_text("previous", encoding="utf-8")
            with patch("workflow.workflow_utils.os.replace", side_effect=locked_file()) as replace, \
                    patch("workflow.workflow_utils.time.sleep"):
                with self.assertRaises(PermissionError):
                    atomic_text(target, "updated")
            self.assertEqual(replace.call_count, 7)
            self.assertEqual(target.read_text(encoding="utf-8"), "previous")
            self.assertEqual(list(Path(directory).iterdir()), [target])

    def test_unrelated_error_is_not_retried(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch("workflow.workflow_utils.os.replace", side_effect=OSError("Disk error")), \
                    patch("workflow.workflow_utils.time.sleep") as sleep:
                with self.assertRaisesRegex(OSError, "Disk error"):
                    atomic_text(Path(directory) / "status.json", "updated")
            sleep.assert_not_called()
            self.assertEqual(list(Path(directory).iterdir()), [])
