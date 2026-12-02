"""Tests for snapshot validation and selective process shutdown."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import importlib.util
spec = importlib.util.spec_from_file_location("start_all", Path(__file__).with_name("start-all.py"))
launcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(launcher)


class StartupTests(unittest.TestCase):
    def test_powershell_single_process_result_is_normalized(self):
        from types import SimpleNamespace
        with patch.object(launcher.subprocess, "run", return_value=SimpleNamespace(
                stdout='{"ProcessId":123,"ExecutablePath":"C:/other.exe"}')):
            self.assertEqual(launcher.processes()[0]["ProcessId"], 123)

    def test_snapshot_requires_correct_contents_not_only_size(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            (folder / "CURRENT").write_bytes(b"ok")
            document = {"files": [{"path": "CURRENT", "size": 2,
                                   "sha256": hashlib.sha256(b"ok").hexdigest()}]}
            (folder / ".sync_manifest.json").write_text(json.dumps(document))
            _, files = launcher.manifest_files(folder)
            launcher.verify_files(files)
            (folder / "CURRENT").write_bytes(b"no")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                launcher.verify_files(files)

    def test_incomplete_snapshot_and_escape_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            for relative in ("missing.ldb", "../outside.ldb"):
                document = {"files": [{"path": relative, "size": 2, "sha256": "a" * 64}]}
                (folder / ".sync_manifest.json").write_text(json.dumps(document))
                with self.assertRaises(ValueError):
                    launcher.manifest_files(folder)

    def test_existing_disable_marker_is_respected(self):
        with tempfile.TemporaryDirectory() as directory:
            release = Path(directory)
            (release / "sync_url.txt").write_text("# config\nhttps://one\nhttps://two always\n")
            (release / "data").mkdir()
            (release / "data/disable").touch()
            self.assertEqual(launcher.active_directories(release), [release / "data1"])

    def test_other_databases_and_tunnels_are_not_stopped(self):
        items = [
            {"ProcessId": 1, "ExecutablePath": str(launcher.RELEASE / "stockdb.exe"), "CommandLine": "stockdb"},
            {"ProcessId": 2, "ExecutablePath": "C:/other/stockdb.exe", "CommandLine": "stockdb"},
            {"ProcessId": 3, "ExecutablePath": str(launcher.ROOT / ".tools/tunnel-client/bin/tunnel-client.exe"),
             "CommandLine": "tunnel-client.exe run --profile unrelated"},
        ]
        with patch.object(launcher, "processes", return_value=items), \
             patch.object(launcher, "port_open", return_value=False), \
             patch.object(launcher, "stop_pid") as stop:
            launcher.stop_services()
            stop.assert_called_once_with(1)


if __name__ == "__main__":
    unittest.main()
