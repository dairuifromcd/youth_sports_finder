import json
import os
import secrets
import shutil
import string
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts.admin.store import Store


class StoreRecoveryTest(unittest.TestCase):
    def setUp(self):
        alphabet = string.ascii_letters + string.digits
        self.test_slot = "".join(secrets.choice(alphabet) for _ in range(24))
        self.store = Store("test", self.test_slot)
        self.store_path = Path(self.store.path)
        self.addCleanup(self._close_and_remove_store_directory)

    def _close_and_remove_store_directory(self):
        try:
            self.store.close()
        finally:
            if self.store_path.is_dir():
                shutil.rmtree(self.store_path)

    def _outputs(self, sequence):
        return {
            "pilot.json": {
                "sequence": sequence,
                "synthetic": True,
                "programs": [],
            }
        }

    def _state(self, revision, outputs):
        return {
            "version": 1,
            "environment": "test",
            "manifest": {
                "revision": revision,
                "files": self.store.manifest(outputs),
            },
            "outputs": outputs,
        }

    def _commit_state(self, revision, sequence):
        outputs = self._outputs(sequence)
        state = self._state(revision, outputs)
        self.store.save(state)
        self.assertEqual(self.store.load(), state)
        return state

    def _relative_paths(self):
        return {
            path.relative_to(self.store_path).as_posix()
            for path in self.store_path.rglob("*")
            if path.is_file()
        }

    def test_state_replace_failure_keeps_previous_snapshot_and_cleans_staging(self):
        previous_state = self._commit_state("synthetic-revision-1", sequence=1)
        paths_before_failed_save = self._relative_paths()
        next_state = self._state(
            "synthetic-revision-2",
            self._outputs(sequence=2),
        )

        real_replace = os.replace
        replace_attempts = []

        def fail_only_state_replace(src, dst, *args, **kwargs):
            destination = Path(os.fspath(dst))
            replace_attempts.append(destination.name)
            if destination.name == "state.json":
                raise OSError("simulated state replacement failure")
            return real_replace(src, dst, *args, **kwargs)

        with patch("os.replace", new=fail_only_state_replace):
            with self.assertRaisesRegex(OSError, "simulated state replacement failure"):
                self.store.save(next_state)

        self.assertIn("state.json", replace_attempts)
        self.assertEqual(self.store.load(), previous_state)
        self.assertEqual(self.store.read("approved-previous.json"), previous_state)
        self.assertEqual(self._relative_paths() - paths_before_failed_save, {"approved-previous.json"})

    def test_checksum_mismatch_in_approved_output_is_rejected(self):
        state = self._commit_state("synthetic-revision-approved", sequence=1)
        state["outputs"]["pilot.json"]["programs"].append({"tampered": True})
        (self.store_path / "state.json").write_text(json.dumps(state), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "checksum mismatch"):
            self.store.load()



if __name__ == "__main__":
    unittest.main()
