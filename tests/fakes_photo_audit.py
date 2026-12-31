"""주간 사진 점검의 가짜 어댑터 (ADR 0144) — 진짜와 같은 계약 시험을 지난다."""

from hashlib import sha256

from rra.application.ports.photo_audit import PhotoPlaces
from rra.domain.rules.backup_archive import PhotoRecord, photo_record
from rra.domain.rules.photo_audit import PhotoAuditState, Side, photo_key


class FakePhotoAudit:
    """live·store 는 상대 경로 → 내용. before(key) 는 그 사진을 읽기 직전에 불린다."""

    def __init__(self, live=None, store=None, listed=(), doubtful=0, backed_up=True):
        self.backed_up = backed_up
        if not backed_up:  # 자동 백업이 꺼져 있다 — 백업 폴더를 보지 않는다 (ADR 0154)
            store, listed, doubtful = None, (), 0
        self.live, self.store, self.listed = dict(live or {}), dict(store or {}), set(listed)
        self.doubtful, self.broken = doubtful, False
        self.has_source, self.broken_lists = bool(self.live), 0
        self.before = lambda key: None
        self.looked = []

    async def places(self):
        if self.broken:
            raise PermissionError
        listed = {k for rel in self.listed if (k := photo_key(rel)) and not rel.endswith(".json")}
        here = {k for rel in (*self.live, *self.store) if (k := photo_key(rel))}
        stored = {photo_key(rel) for rel in self.store if not rel.endswith(".json")} - {None}
        return PhotoPlaces(
            sorted(here | listed),
            frozenset(listed),
            len(stored),
            self.has_source,
            self.broken_lists,
            self.backed_up,
        )

    async def look(self, key):
        self.before(key)
        self.looked.append(key)
        return self._side(self.live, key), self._side(self.store, key)

    async def daily_doubtful(self):
        return self.doubtful

    @staticmethod
    def _side(files, key):
        body = files.get(f"{key}.jpg", files.get(f"{key}.png"))
        photo = None if body is None else PhotoRecord(len(body), sha256(body).hexdigest())
        beside = files.get(f"{key}.json")
        return Side(photo, photo_record(beside), beside is not None)


class MemoryPhotoAuditState:
    def __init__(self):
        self.saved, self.fails = PhotoAuditState(), False

    def load(self):
        return self.saved

    def save(self, state):
        if self.fails:
            raise OSError
        self.saved = state.model_copy(deep=True)
