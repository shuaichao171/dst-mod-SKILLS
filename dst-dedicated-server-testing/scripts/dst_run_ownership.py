"""测试快照所有权与跨进程清理锁；不以目录前缀或 PID 存活作为删除授权。"""
import json
import os
import re
import shutil
import stat
import uuid
from pathlib import Path

PREFIX = "_altwf_"
MARKER = ".altwf-owner.json"
STATE_DIR = ".altwf-test-runs"
SCHEMA = "altwf-test-run-v1"


def plain(path, directory=False):
    """保留词法路径检查全部祖先，避免 resolve 先吞掉 junction/符号链接。"""
    path = Path(os.path.abspath(path))
    for part in reversed((path, *path.parents)):
        info = part.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f"拒绝重解析路径：{part}")
    if directory and not stat.S_ISDIR(info.st_mode):
        raise ValueError(f"不是目录：{path}")
    if not directory and not stat.S_ISREG(info.st_mode):
        raise ValueError(f"不是普通文件：{path}")
    # 完成无重解析检查后规范化 Windows 8.3 别名/大小写，保证同一根使用同一记录键。
    return path.resolve(), [info.st_dev, info.st_ino]


def read_json(path):
    plain(path)
    if path.stat().st_size > 65536:
        raise ValueError("所有权记录过大")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("所有权记录不是对象")
    return value


class RunLock:
    """锁文件永久保留，绝不 unlink 后重建，避免同名文件对应两把锁。"""
    def __init__(self, path, create=False):
        plain(path.parent, directory=True)
        if not create:
            plain(path)
        self.handle = open(path, "x+b" if create else "r+b")
        try:
            if create:
                self.handle.write(b"0")
                self.handle.flush()
            self.handle.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BaseException:
            self.handle.close()
            raise

    def close(self):
        self.handle.close()  # 关闭句柄自动释放 OS 锁

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def state_paths(root, run_id):
    if not isinstance(run_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", run_id):
        raise ValueError("无效 run_id")
    control = root.parent / STATE_DIR
    return control / (run_id + ".json"), control / (run_id + ".lock")


def validate_record(record, root, run_id):
    _, identity = plain(root, directory=True)
    if (record.get("schema") != SCHEMA or record.get("run_id") != run_id or
            record.get("mods_root") != str(root) or record.get("root_identity") != identity or
            not isinstance(record.get("token"), str) or not re.fullmatch(r"[0-9a-f]{32}", record["token"]) or
            not isinstance(record.get("directories"), dict)):
        raise ValueError("运行所有权记录不匹配")


def validate_directory(path, root, record):
    path, identity = plain(path, directory=True)
    if path.parent != root or not path.name.startswith(PREFIX + record["run_id"] + "_"):
        raise ValueError("目录不属于本次运行")
    marker = read_json(path / MARKER)
    expected = {"schema": SCHEMA, "run_id": record["run_id"], "token": record["token"],
                "directory": path.name, "identity": identity}
    if marker != expected or record["directories"].get(path.name) != identity:
        raise ValueError("目录标记、运行记录或文件身份不匹配")
    # rmtree 前拒绝整个子树的链接/junction；不越界遍历。
    for current, dirs, files in os.walk(path, followlinks=False):
        plain(Path(current), directory=True)
        for name in dirs:
            plain(Path(current) / name, directory=True)
        for name in files:
            plain(Path(current) / name)
    return path


class RunOwnership:
    def __init__(self, mods_root, run_id):
        self.root = Path(os.path.abspath(mods_root))
        plain(self.root.parent, directory=True)
        self.root.mkdir(exist_ok=True)
        self.root, identity = plain(self.root, directory=True)
        self.record_path, lock_path = state_paths(self.root, run_id)
        self.record_path.parent.mkdir(exist_ok=True)
        plain(self.record_path.parent, directory=True)
        self.lock = RunLock(lock_path, create=True)  # run_id 冲突时失败；不重用旧会话
        self.record = {"schema": SCHEMA, "run_id": run_id, "token": uuid.uuid4().hex,
                       "mods_root": str(self.root), "root_identity": identity,
                       "state": "active", "directories": {}}
        try:
            if self.record_path.exists():
                raise ValueError("运行记录已存在，拒绝重用")
            self.save()
        except BaseException:
            self.close()
            raise

    def save(self):
        temp = self.record_path.with_suffix("." + uuid.uuid4().hex + ".tmp")
        with open(temp, "x", encoding="utf-8") as stream:
            json.dump(self.record, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, self.record_path)

    def register(self, path):
        path, identity = plain(path, directory=True)
        if path.parent != self.root or not path.name.startswith(PREFIX + self.record["run_id"] + "_"):
            raise ValueError("拒绝登记其他运行的目录")
        marker = {"schema": SCHEMA, "run_id": self.record["run_id"], "token": self.record["token"],
                  "directory": path.name, "identity": identity}
        with open(path / MARKER, "x", encoding="utf-8") as stream:
            json.dump(marker, stream)
        self.record["directories"][path.name] = identity
        self.save()

    def finish(self, stopped, keep=False):
        """stopped 只由持有子进程句柄的控制器确认；未知状态绝不删除。"""
        self.record["state"] = "stopped" if stopped else "uncertain"
        self.save()
        if not stopped or keep:
            return False
        validate_record(self.record, self.root, self.record["run_id"])
        for name in self.record["directories"]:
            path = self.root / name
            if not path.exists():
                continue
            shutil.rmtree(validate_directory(path, self.root, self.record))
        return True

    def close(self):
        self.lock.close()


def inspect_directory(path, mods_root, delete=False):
    """只删除能取得锁且已明确停止的记录；老目录和崩溃残留只列出。"""
    result = {"path": str(path), "state": "unknown", "removed": False}
    try:
        root, _ = plain(mods_root, directory=True)
        path, _ = plain(path, directory=True)
        if path.parent != root or not path.name.startswith(PREFIX):
            raise ValueError("目录不在测试快照边界内")
        marker = read_json(path / MARKER)
        record_path, lock_path = state_paths(root, marker.get("run_id"))
        with RunLock(lock_path):
            record = read_json(record_path)
            validate_record(record, root, marker["run_id"])
            validate_directory(path, root, record)
            if record.get("state") != "stopped":
                result["reason"] = "运行未证明已停止（控制器崩溃也不会自动放行）"
            else:
                result["state"] = "stopped"
                if delete:
                    shutil.rmtree(validate_directory(path, root, record))
                    result["removed"] = True
    except (OSError, ValueError, KeyError, TypeError) as exc:
        result["reason"] = f"无法证明可清理（活动锁、旧目录或无效记录）：{type(exc).__name__}"
    return result


def inspect_stale(game_home, delete=False):
    root = Path(os.path.abspath(game_home)) / "mods"
    if not root.exists():
        return []
    plain(root, directory=True)
    return [inspect_directory(path, root, delete=delete) for path in sorted(root.iterdir())
            if path.name.startswith(PREFIX)]
