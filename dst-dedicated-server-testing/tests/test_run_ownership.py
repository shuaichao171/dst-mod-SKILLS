"""仅使用临时合成目录和 Python 假控制器验证清理安全，不访问真实 mods。"""
import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import dst_run_ownership as ownership
import dst_headless_run as headless
import dst_client_run as client


class OwnershipTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name).resolve() / "game"
        self.mods = self.home / "mods"
        self.mods.mkdir(parents=True)
        self.user = self.mods / "_altwf_user_mod"
        self.user.mkdir()
        (self.user / "sentinel").write_bytes(b"user data")

    def owned(self, run="run1"):
        lease = ownership.RunOwnership(self.mods, run)
        self.addCleanup(lease.close)
        path = self.mods / ("_altwf_" + run + "_0")
        path.mkdir()
        (path / "modmain.lua").write_text("-- fixture", encoding="utf-8")
        lease.register(path)
        return lease, path

    def test_prefix_only_legacy_directory_is_never_deleted(self):
        result = ownership.inspect_stale(self.home, delete=True)
        self.assertEqual(result[0]["state"], "unknown")
        self.assertFalse(result[0]["removed"])
        self.assertEqual((self.user / "sentinel").read_bytes(), b"user data")

    def test_only_stopped_unlocked_owned_directory_is_deleted(self):
        lease, path = self.owned()
        lease.finish(stopped=True, keep=True)
        self.assertFalse(ownership.inspect_directory(path, self.mods, delete=True)["removed"])
        lease.close()
        self.assertTrue(ownership.inspect_directory(path, self.mods, delete=True)["removed"])
        self.assertTrue(lease.record_path.exists())
        self.assertTrue(lease.record_path.with_suffix(".lock").exists())
        self.assertTrue(self.user.exists())

    def test_uncertain_children_and_run_id_reuse_are_preserved(self):
        lease, path = self.owned()
        self.assertFalse(lease.finish(stopped=False))
        lease.close()
        self.assertFalse(ownership.inspect_directory(path, self.mods, delete=True)["removed"])
        with self.assertRaises(FileExistsError):
            ownership.RunOwnership(self.mods, "run1")

    def test_active_other_process_then_controller_crash_is_never_deleted(self):
        code = """
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from dst_run_ownership import RunOwnership
root = Path(sys.argv[2])
lease = RunOwnership(root, 'other')
path = root / '_altwf_other_0'
path.mkdir()
print('created', flush=True)
sys.stdin.readline()
lease.register(path)
print('registered', flush=True)
sys.stdin.readline()
os._exit(19)
"""
        proc = subprocess.Popen([sys.executable, "-B", "-c", code, str(SCRIPTS), str(self.mods)],
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0)
        def stop():
            if proc.poll() is None:
                proc.kill()
            proc.wait(5)
            proc.stdin.close()
            proc.stdout.close()
        self.addCleanup(stop)
        self.assertEqual(proc.stdout.readline().strip(), "created")
        path = self.mods / "_altwf_other_0"
        # 建目录尚未登记，以及登记后持锁的两个启动阶段，都不允许清理。
        self.assertFalse(ownership.inspect_directory(path, self.mods, delete=True)["removed"])
        proc.stdin.write("next\n")
        proc.stdin.flush()
        self.assertEqual(proc.stdout.readline().strip(), "registered")
        self.assertFalse(ownership.inspect_directory(path, self.mods, delete=True)["removed"])
        proc.stdin.write("crash\n")
        proc.stdin.flush()
        self.assertEqual(proc.wait(5), 19)
        # OS 锁释放也不等于游戏退出；没有 stopped 证明就保留。
        self.assertFalse(ownership.inspect_directory(path, self.mods, delete=True)["removed"])
        self.assertTrue(path.exists())

    def test_tampered_marker_and_replaced_directory_are_preserved(self):
        lease, path = self.owned()
        lease.finish(stopped=True, keep=True)
        lease.close()
        marker = path / ownership.MARKER
        data = json.loads(marker.read_text())
        data["token"] = "0" * 32
        marker.write_text(json.dumps(data))
        self.assertFalse(ownership.inspect_directory(path, self.mods, delete=True)["removed"])
        data["token"] = lease.record["token"]
        data["identity"] = [0, 0]
        marker.write_text(json.dumps(data))
        self.assertFalse(ownership.inspect_directory(path, self.mods, delete=True)["removed"])

    def test_reparse_root_nested_directory_and_record_are_preserved(self):
        lease, path = self.owned()
        nested = path / "nested"
        nested.mkdir()
        lease.finish(stopped=True, keep=True)
        lease.close()
        original = Path.lstat
        for target in (self.mods, nested, lease.record_path, lease.record_path.with_suffix(".lock")):
            def lstat(candidate, *args, **kw):
                if candidate == target:
                    return SimpleNamespace(st_mode=stat.S_IFDIR, st_file_attributes=stat.FILE_ATTRIBUTE_REPARSE_POINT)
                return original(candidate, *args, **kw)
            with self.subTest(target=target), patch.object(Path, "lstat", lstat), \
                    patch.object(ownership.shutil, "rmtree") as remove:
                self.assertFalse(ownership.inspect_directory(path, self.mods, delete=True)["removed"])
                remove.assert_not_called()
        self.assertTrue(path.exists())

    def test_cleanup_holds_lock_through_deletion(self):
        lease, path = self.owned()
        lease.finish(stopped=True, keep=True)
        lease.close()
        real_remove = ownership.shutil.rmtree
        def remove(target):
            second = ownership.inspect_directory(path, self.mods, delete=True)
            self.assertFalse(second["removed"])
            real_remove(target)
        with patch.object(ownership.shutil, "rmtree", remove):
            self.assertTrue(ownership.inspect_directory(path, self.mods, delete=True)["removed"])

    def test_existing_runner_without_scripts_cannot_be_claimed(self):
        behavior = self.home / "behavior.lua"
        behavior.write_text("TEST.Done()", encoding="utf-8")
        args = SimpleNamespace(start_delay=0, character="wilson", server_behavior=None,
                               client_behavior=str(behavior))
        for run_id, create in (
            ("headless", lambda: headless.write_runner(self.mods, "headless", behavior, 0)),
            ("client", lambda: client.stage_driver(self.mods, "client", args)),
        ):
            with self.subTest(run=run_id):
                lease = ownership.RunOwnership(self.mods, run_id)
                self.addCleanup(lease.close)
                path = self.mods / ("_altwf_" + run_id + "_runner")
                path.mkdir()
                sentinel = path / "sentinel"
                sentinel.write_bytes(b"existing user content")
                with self.assertRaises(FileExistsError):
                    info = create()
                    lease.register(Path(info["staged"]))
                lease.finish(stopped=True)
                lease.close()
                self.assertEqual(list(path.iterdir()), [sentinel])
                self.assertEqual(sentinel.read_bytes(), b"existing user content")
                self.assertFalse(ownership.inspect_directory(path, self.mods, delete=True)["removed"])

    def test_stage_mod_refuses_target_created_after_precheck(self):
        source = self.home / "source"
        source.mkdir()
        (source / "modinfo.lua").write_text("name='test'", encoding="utf-8")
        target = self.mods / "_altwf_race_0"
        original = headless.manifest
        def manifest(path):
            result = original(path)
            target.mkdir()
            (target / "sentinel").write_bytes(b"other owner")
            return result
        with patch.object(headless, "manifest", manifest):
            with self.assertRaises(FileExistsError):
                headless.stage_mod(source, target)
        self.assertEqual((target / "sentinel").read_bytes(), b"other owner")
        self.assertEqual([p.name for p in target.iterdir()], ["sentinel"])


if __name__ == "__main__":
    unittest.main()
