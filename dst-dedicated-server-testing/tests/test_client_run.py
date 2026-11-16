"""dst_client_run.py 的离线测试：假专服 + 假客户端跑完整流程，不启动游戏。

    python -m unittest discover -s dst-dedicated-server-testing/tests
"""
import argparse
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
import dst_client_run as cr  # noqa: E402
import dst_headless_run as hr  # noqa: E402

FAKE_SERVER = [sys.executable, str(HERE / "fake_server.py")]
FAKE_CLIENT = [sys.executable, str(HERE / "fake_client.py")]


def make_mod(root, name, all_clients=True, client_only=False):
    d = root / name
    d.mkdir(parents=True)
    (d / "modinfo.lua").write_text(
        f'name = "{name}"\nall_clients_require_mod = {str(all_clients).lower()}\n'
        f'client_only_mod = {str(client_only).lower()}\n', encoding="utf-8")
    (d / "modmain.lua").write_text("-- main\n", encoding="utf-8")
    return d


def fake_capture(pids, name, crop, shots_dir):
    path = shots_dir / f"{name}.png"
    path.write_bytes(b"png")
    return {"name": name, "file": str(path), "crop": crop}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.home = self.root / "game"
        (self.home / "mods").mkdir(parents=True)
        (self.home / "bin64").mkdir()
        (self.home / "version.txt").write_text("762172\n", encoding="utf-8")
        self.mod = make_mod(self.root, "sample_mod")
        self.cmod = make_mod(self.root, "sample_client_mod", all_clients=False, client_only=True)
        self.client_case = self.root / "client.lua"
        self.client_case.write_text("TEST.Done()\n", encoding="utf-8")
        self.server_case = self.root / "server.lua"
        self.server_case.write_text("TEST.Done()\n", encoding="utf-8")

    def tearDown(self):
        os.environ.pop("FAKE_MODE", None)
        os.environ.pop("FAKE_CLIENT_MODE", None)
        self.tmp.cleanup()

    def args(self, **kw):
        base = dict(mod=[str(self.mod)], client_mod=[str(self.cmod)], client_behavior=str(self.client_case),
                    server_behavior=str(self.server_case), out=str(self.root / "out"), game_home=str(self.home),
                    mod_config=None, character="wilson", window="1280x720", mute=True, start_delay=0, timeout=40,
                    startup_timeout=15, connect_timeout=8, shutdown_timeout=5, ignore_asset_error=[],
                    steam_account="12345", client_storage_root=str(self.root / "cstore"),
                    priority="below_normal", quiet_window=True, allow_sandbox_escape=False, keep_staged=False,
                    keep_client_storage=False, dry_run=False)
        base.update(kw)
        return argparse.Namespace(**base)

    def run_fake(self, server="pass", client="pass", **kw):
        os.environ["FAKE_MODE"] = server
        os.environ["FAKE_CLIENT_MODE"] = client
        return cr.run(self.args(**kw), server_cmd_override=FAKE_SERVER, client_cmd_override=FAKE_CLIENT,
                      capture=fake_capture)


class FlowTests(Base):
    def test_pass_flow(self):
        result, run_dir = self.run_fake()
        self.assertEqual(result["status"], "passed", result.get("reason"))
        self.assertEqual({c["side"] for c in result["checks"]}, {"server", "client"})
        self.assertEqual(result["shots"][0]["name"], "hud")
        self.assertEqual(result["shots"][0]["crop"]["screen_w"], 1280)
        self.assertTrue(result["staged_removed"])
        self.assertEqual(hr.stale_dirs(self.home), [])
        self.assertEqual(result["steam_appid"], "本次创建，已删除")
        self.assertFalse((self.home / "bin64" / "steam_appid.txt").exists())
        self.assertTrue(result["client_storage_removed"])
        self.assertTrue((run_dir / "logs" / "client_log.txt").exists())
        # 纯客户端模组只进客户端 modindex，不进专服 modoverrides
        overrides = (run_dir / "storage" / hr.CONF_DIR / hr.CLUSTER / "Master" / "modoverrides.lua").read_text(
            encoding="utf-8")
        self.assertIn(result["mods"][0]["key"], overrides)
        self.assertNotIn(result["client_mods"][0]["key"], overrides)
        self.assertIn(result["client_mods"][0]["key"], result["loaded"]["client"])
        events = [json.loads(l) for l in (run_dir / "results" / "events.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertIn(("client", "DONE"), [(e["side"], e["kind"]) for e in events])
        self.assertEqual(result["other_clients_running"], 0)
        self.assertEqual(result["focus"]["focus_steals"], 0)

    def test_existing_appid_untouched(self):
        appid = self.home / "bin64" / "steam_appid.txt"
        appid.write_text("322330", encoding="ascii")
        result, _ = self.run_fake()
        self.assertEqual(result["steam_appid"], "已存在，未改动")
        self.assertTrue(appid.exists())

    def test_client_check_fail(self):
        result, _ = self.run_fake(client="fail")
        self.assertEqual(result["status"], "failed")

    def test_server_check_fail(self):
        result, _ = self.run_fake(server="fail")
        self.assertEqual(result["status"], "failed")

    def test_asset_error_fails(self):
        result, _ = self.run_fake(client="asset")
        self.assertEqual(result["status"], "failed")
        self.assertEqual(len(result["asset_errors"]), 1)

    def test_asset_error_ignored(self):
        result, _ = self.run_fake(client="asset", ignore_asset_error=[r"missing\.tex"])
        self.assertEqual(result["status"], "passed", result.get("reason"))

    def test_client_never_ready(self):
        result, _ = self.run_fake(client="noready")
        self.assertEqual(result["status"], "interrupted")
        self.assertIn("客户端没有进入世界", result["reason"])
        self.assertEqual(hr.stale_dirs(self.home), [])

    def test_client_mod_not_loaded(self):
        result, _ = self.run_fake(client="missing")
        self.assertEqual(result["status"], "invalid")

    def test_script_error(self):
        result, _ = self.run_fake(client="scripterror")
        self.assertEqual(result["status"], "failed")

    def test_server_behavior_optional(self):
        result, _ = self.run_fake(server="nodone", server_behavior=None)
        self.assertEqual(result["status"], "passed", result.get("reason"))

    def test_server_not_done_interrupts(self):
        result, _ = self.run_fake(server="nodone", timeout=12)
        self.assertEqual(result["status"], "interrupted")


class UnitTests(Base):
    def test_client_storage_files(self):
        info = {"key": "_altwf_x_c0", "source": str(self.cmod)}
        log = cr.write_client_storage(self.root / "cs", "777", [info], {"sample_client_mod": {"size": 2}},
                                      (800, 600), True)
        user = self.root / "cs" / cr.CLIENT_CONF / "777"
        ini = (user / "client.ini").read_text(encoding="utf-8")
        for line in ("modswarning = false", "warn_mods_enabled = false", "fullscreen = false",
                     "windowed_width = 800", "volume_sfx = 0"):
            self.assertIn(line, ini)
        self.assertIn('["_altwf_x_c0"]={["enabled"]=true}', (user / "client_save" / "modindex").read_text(encoding="utf-8"))
        cfg = (user / "client_save" / "mod_config_data" / "modconfiguration__altwf_x_c0").read_text(encoding="utf-8")
        self.assertIn('["name"]="size"', cfg)
        self.assertEqual(log, self.root / "cs" / cr.CLIENT_CONF / "client_log.txt")

    def test_driver_template_filled(self):
        info = cr.stage_driver(self.home / "mods", "RID", self.args())
        main = (Path(info["staged"]) / "modmain.lua").read_text(encoding="utf-8")
        import re
        self.assertEqual(re.findall(r"%[A-Z_]+%", main), [])
        self.assertIn("local HAS_SERVER = true", main)
        self.assertIn('local RUN_ID = "RID"', main)
        self.assertTrue((Path(info["staged"]) / "scripts" / cr.SERVER_BEHAVIOR).exists())
        self.assertIn("all_clients_require_mod = true", (Path(info["staged"]) / "modinfo.lua").read_text(encoding="utf-8"))

    def test_save_crop_scales(self):
        from PIL import Image
        img = Image.new("RGB", (640, 360))
        out = cr.save_crop(img, {"cx": 640, "cy": 360, "half": 100, "screen_w": 1280, "screen_h": 720},
                           self.root / "c.png")
        self.assertEqual(Image.open(out).size, (100, 100))

    def test_requires_all_clients(self):
        self.assertTrue(cr.requires_all_clients(self.mod))
        self.assertFalse(cr.requires_all_clients(self.cmod))

    def test_focus_guard_noop_without_windows(self):
        g = cr.FocusGuard(enabled=True)
        g.tick({999999})
        self.assertEqual(g.report()["focus_steals"], 0)
        self.assertEqual(cr.FocusGuard(enabled=False).report()["enabled"], False)

    def test_parse_window(self):
        self.assertEqual(cr.parse_window("1600x900"), (1600, 900))
        with self.assertRaises(ValueError):
            cr.parse_window("big")


if __name__ == "__main__":
    unittest.main()
