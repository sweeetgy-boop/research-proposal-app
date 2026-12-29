"""지문을 만드는 서버 비밀 (ADR 0131) — `<데이터 폴더>/ratings_key/secret` (폴더 700·파일 600).

평가 폴더(`data/ratings`) 밖에 두어 백업 묶음에 들지 않는다 — 백업 사본만으로는 어느 문서에
물었는지 견줄 수 없다. 없으면 만든다: 잃으면 이미 물은 문서에 한 번 더 물을 뿐이고 합계는 그대로다.
깨진 파일은 덮어쓰지 않는다(지우면 새로 만든다). 값은 로그·응답에 내지 않는다.
"""

from __future__ import annotations

import contextlib
import logging
import os
import secrets
import tempfile
from pathlib import Path

from rra.application.ports.rating_store import RatingStoreUnavailable

logger = logging.getLogger("rra.ratings")

SECRET_BYTES = 32
FILE_NAME = "secret"


class FileRatingKey:
    """RatingSecretPort — `root` 는 `data/ratings_key`. 처음 쓸 때 읽고 기억한다."""

    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self._value: bytes | None = None

    def __repr__(self) -> str:
        return "FileRatingKey()"

    def secret(self) -> bytes:
        if self._value is None:
            try:
                self._value = self._load()
            except (OSError, ValueError) as exc:
                logger.warning("ratings.key_failed error=%s", type(exc).__name__)
                raise RatingStoreUnavailable("key") from None
        return self._value

    def _load(self) -> bytes:
        path = self.root / FILE_NAME
        if not path.exists():
            self._create(path)
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as handle:
            os.fchmod(handle.fileno(), 0o600)
            value = bytes.fromhex(handle.read().decode("ascii").strip())
        if len(value) != SECRET_BYTES:
            raise ValueError("size")
        return value

    def _create(self, path: Path) -> None:
        """다 쓴 파일을 제자리에 건다 — 두 프로세스가 함께 만들어도 먼저 건 것 하나만 남는다."""
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.root, 0o700)
        fd, tmp = tempfile.mkstemp(dir=self.root, prefix=".secret.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="ascii") as handle:
                handle.write(secrets.token_hex(SECRET_BYTES))
                handle.flush()
                os.fsync(handle.fileno())
            with contextlib.suppress(FileExistsError):
                os.link(tmp, path)
        finally:
            os.unlink(tmp)
