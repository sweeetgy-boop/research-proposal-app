"""빠진 정기 백업 따라잡기의 가짜 어댑터 (ADR 0129) — 진짜와 같은 계약 시험을 지난다
(`tests/contracts/test_backup_ports.py`)."""

from __future__ import annotations

from rra.domain.rules.backup_schedule import BackupCopy, WatchState


class FakeBackupFolder:
    def __init__(self, ats=(), *, free=1 << 40, size=1000):
        self.damaged = set()
        self.ats, self.free, self.size = list(ats), free, size
        self.broken = self.unmeasured = False

    async def copies(self):
        if self.broken:
            raise OSError
        return [
            BackupCopy(f"rra-{a:%Y%m%d-%H%M%S}.sqlite", a, a not in self.damaged) for a in self.ats
        ]

    async def space(self):
        if self.unmeasured:
            raise PermissionError
        return self.free, self.size


class FakeBackupRunner:
    """result 를 돌려준다. "ok" 면 made() 로 사본이 생기고, "lie" 는 됐다고 하지만 사본이 없다."""

    def __init__(self, result="ok", made=lambda: None):
        self.result, self.made = result, made
        self.timeouts = []

    async def run(self, timeout):
        self.timeouts.append(timeout)
        if self.result == "ok":
            self.made()
        return "ok" if self.result == "lie" else self.result


class MemoryWatchState:
    def __init__(self):
        self.saved = WatchState()
        self.fails = False

    def load(self):
        return self.saved

    def save(self, state):
        if self.fails:
            raise OSError
        self.saved = state.model_copy(deep=True)


class FakeBackupFiles:
    """잠금은 메모리(같은 held 를 나눠 쓰면 다른 프로세스), 파일은 이름만 바꾼다."""

    def __init__(self, held=None):
        self.held = held if held is not None else set()
        self.mine = None

    def acquire(self, folder):
        if folder in self.held:
            return False
        folder.mkdir(parents=True, exist_ok=True)
        self.held.add(folder)
        self.mine = folder
        for part in folder.glob(".*.sqlite.part"):
            self.discard(folder / part.name[1:-5])
        return True

    def release(self):
        self.held.discard(self.mine)

    def start(self, path):
        if path.exists():
            raise FileExistsError
        return path.with_name(f".{path.name}.part")

    def publish(self, part, path, extras):
        part.rename(path)

    def discard(self, path):
        path.with_name(f".{path.name}.part").unlink(missing_ok=True)
        if "-" in path.stem and not path.exists():
            for side in path.parent.glob(f"{path.stem}.*"):
                side.unlink()

    def is_whole(self, path):
        return path.read_bytes() not in (b"", b"bad")
