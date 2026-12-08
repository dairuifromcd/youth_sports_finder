"""Directory-anchored, single-writer storage for Local Admin."""
import contextlib
import fcntl
import hashlib
import json
import os
import shutil
import stat
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SEED = ROOT / "public/data/v2/combined/pilot.json"
DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2).encode() + b"\n"


def timestamp():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def open_directory(parent, name):
    try:
        os.mkdir(name, mode=0o700, dir_fd=parent)
    except FileExistsError:
        pass
    return os.open(name, DIRECTORY, dir_fd=parent)


class Store:
    def __init__(self, mode, test_slot=None):
        if mode not in ("real", "test"):
            raise ValueError("Specify real or test environment")
        if test_slot is not None and (
            mode != "test" or not test_slot.isascii() or not test_slot.isalnum()
        ):
            raise ValueError("Invalid test slot")
        name = "admin-real" if mode == "real" else "admin-test"
        if test_slot:
            name += "-" + test_slot
        with contextlib.ExitStack() as handles:
            root = os.open(ROOT, DIRECTORY)
            handles.callback(os.close, root)
            output = open_directory(root, "output")
            handles.callback(os.close, output)
            self.fd = open_directory(output, name)
        self.mode = mode
        self.path = ROOT / "output" / name
        self.lock = None
        try:
            self.lock = self.open_file("writer.lock", os.O_RDWR | os.O_CREAT)
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BaseException:
            self.close()
            raise

    def close(self):
        if self.lock is not None:
            os.close(self.lock)
        os.close(self.fd)

    def open_file(self, name, flags):
        fd = os.open(name, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600, dir_fd=self.fd)
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            os.close(fd)
            raise ValueError("Unsafe Admin storage entry")
        return fd

    def read(self, name):
        with os.fdopen(self.open_file(name, os.O_RDONLY), "rb") as file:
            return json.load(file)

    def atomic_write(self, name, value):
        raw = encode(value)
        stage = "stage-" + uuid.uuid4().hex
        try:
            with os.fdopen(self.open_file(stage, os.O_WRONLY | os.O_CREAT | os.O_EXCL), "wb") as file:
                file.write(raw)
                file.flush()
                os.fsync(file.fileno())
            os.replace(stage, name, src_dir_fd=self.fd, dst_dir_fd=self.fd)
            os.fsync(self.fd)
        finally:
            with contextlib.suppress(FileNotFoundError):
                os.unlink(stage, dir_fd=self.fd)

    def load(self, name="state.json"):
        try:
            state = self.read(name)
        except FileNotFoundError:
            return None
        if state.get("version") != 1 or state.get("environment") != self.mode:
            raise ValueError("Unrecognized Admin state or environment")
        if state.get("manifest", {}).get("files") != self.manifest(state["outputs"]):
            raise ValueError("Approved snapshot checksum mismatch")
        return state

    @staticmethod
    def manifest(outputs):
        return {name: hashlib.sha256(encode(value)).hexdigest() for name, value in outputs.items()}

    def save(self, state):
        previous = self.load()
        if previous and previous["manifest"] != state["manifest"]:
            self.atomic_write("approved-previous.json", previous)
        self.atomic_write("state.json", state)

    def reset_private(self):
        if self.mode != "test":
            raise ValueError("Cannot reset private Real Data")
        try:
            private = os.open("private", DIRECTORY, dir_fd=self.fd)
        except FileNotFoundError:
            return
        os.close(private)
        shutil.rmtree("private", dir_fd=self.fd)

    def recover_previous(self):
        previous = self.load("approved-previous.json")
        if previous is None:
            raise ValueError("No previous approved snapshot to recover")
        if not self.restore_backup():
            raise ValueError("A recovery backup already exists; keep it before retrying")
        self.atomic_write("state.json", previous)
        return previous["manifest"]["revision"]

    def restore_backup(self):
        try:
            current = self.open_file("state.json", os.O_RDONLY)
        except FileNotFoundError:
            return True
        with os.fdopen(current, "rb") as source:
            try:
                backup = self.open_file("recovery-backup.json", os.O_WRONLY | os.O_CREAT | os.O_EXCL)
            except FileExistsError:
                return False
            with os.fdopen(backup, "wb") as target:
                shutil.copyfileobj(source, target)
                target.flush()
                os.fsync(target.fileno())
        os.fsync(self.fd)
        return True

    def open_private(self):
        current = self.path.stat(follow_symlinks=False)
        anchored = os.fstat(self.fd)
        if (current.st_dev, current.st_ino) != (anchored.st_dev, anchored.st_ino):
            raise ValueError("Admin environment directory changed")
        return open_directory(self.fd, "private")

    def private_directory(self):
        os.close(self.open_private())
        return self.path / "private"
