"""测试用假客户端：按 dst_client_run.py 传入的隔离目录写出与原生客户端日志同格式的行。

工作目录是假游戏根目录（mods/ 在其下）；run_id 取隔离存储目录名。
FAKE_CLIENT_MODE：pass（默认）/ fail / asset / noready / missing / scripterror / nodone / exit_after_done / shutdown_hang
"""
import os
import re
import sys
import time
from pathlib import Path


def arg(name):
    return sys.argv[sys.argv.index(name) + 1]


cstore = Path(arg("-persistent_storage_root"))
conf = cstore / arg("-conf_dir")
run_id = cstore.name
mode = os.environ.get("FAKE_CLIENT_MODE", "pass")
user = next(p for p in conf.iterdir() if p.is_dir() and (p / "client.ini").exists())
assert "warn_mods_enabled = false" in (user / "client.ini").read_text(encoding="utf-8")
modindex = (user / "client_save" / "modindex").read_text(encoding="utf-8")
log = open(conf / "client_log.txt", "w", encoding="utf-8")


def say(line):
    log.write(f"[00:00:01]: {line}\n")
    log.flush()


mods = sorted(p for p in (Path.cwd() / "mods").iterdir() if p.name.startswith(f"_altwf_{run_id}_"))
for i, m in enumerate(mods):
    info = (m / "modinfo.lua").read_text(encoding="utf-8")
    all_clients = re.search(r"all_clients_require_mod\s*=\s*true", info)
    if (all_clients or f'["{m.name}"]' in modindex) and not (mode == "missing" and i == 0):
        say(f"Loading mod: {m.name} (Fake) Version:1")

tag = f"[ALTTEST {run_id}] "
if mode == "noready":
    time.sleep(30)
    sys.exit(0)
say(tag + 'CLIENT_MOD_LOADED {"online":false}')
say("[CRITICAL] before ready errors are ignored")
say(tag + 'READY {"dedicated":false}')
say(tag + "START {}")
ok = "false" if mode == "fail" else "true"
say(tag + f'CHECK {{"name":"panel visible","ok":{ok}}}')
say(tag + 'METRIC {"name":"panel","value":{"x":640,"y":600}}')
say(tag + 'SHOT {"name":"hud","screen":{"w":1280,"h":720},"crop":{"cx":640,"cy":120,"half":50}}')
time.sleep(0.6)
if mode == "asset":
    say("WARNING! Could not find region 'missing.tex' from atlas 'images/x.xml'. Is the region specified in the atlas?")
if mode == "scripterror":
    say(tag + 'SCRIPT_ERROR {"error":"boom"}')
if mode != "nodone":
    say(tag + 'DONE {"passed":1,"failed":0}')
time.sleep(0.5 if mode != "nodone" else 30)
if mode == "exit_after_done":
    sys.exit(17)
if mode == "shutdown_hang":
    time.sleep(30)
sys.exit(0)
