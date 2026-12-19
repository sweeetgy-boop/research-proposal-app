"""과제·작업 문서 id 와 첨부 파일 이름 규칙 (ADR 0092) — 경로 조각이 되므로 꼴이 정확할 때만 받는다.

- 과제 `p-<12자 소문자·숫자>`, 작업 문서 `d-<12자 소문자·숫자>`.
- 기존 제안서를 과제로 옮길 때의 과제 id 는 제안서 번호에서 정해진다(`project_id_for_run`) — 같은
  제안서를 두 번 옮겨도(여러 프로세스가 동시에 옮겨도) 과제가 하나만 생긴다.
- 첨부 파일 이름: 폴더 구분자·`..`·제어 문자·앞의 점이 없는 한 조각. 한글·영문·숫자·공백·`._-()` 만.
  길이는 글자 수(120)와 UTF-8 바이트(200 — 파일 시스템의 이름 상한 255바이트 안)를 함께 본다.
  백업 묶음이 임시 파일로 보고 빼는 끝말(`.tmp`·`.lock` — `backup_archive.is_scratch`)은 받지
  않는다: 받으면 그 첨부가 백업에서 조용히 빠진다.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata

from rra.domain.rules.backup_archive import is_scratch

PROJECT_PREFIX = "p-"
DOC_PREFIX = "d-"
TOKEN_CHARS = 12
MAX_FILE_NAME = 120
MAX_FILE_NAME_BYTES = 200

_TOKEN = re.compile(r"[a-z0-9]{12}")
_PROJECT_ID = re.compile(r"p-[a-z0-9]{12}")
_DOC_ID = re.compile(r"d-[a-z0-9]{12}")
_FILE_NAME = re.compile(r"[0-9A-Za-z가-힣][0-9A-Za-z가-힣 ._()\-]{0,119}")


def is_project_id(value: object) -> bool:
    return isinstance(value, str) and _PROJECT_ID.fullmatch(value) is not None


def is_doc_id(value: object) -> bool:
    return isinstance(value, str) and _DOC_ID.fullmatch(value) is not None


def _token(token: str) -> str:
    if not isinstance(token, str) or not _TOKEN.fullmatch(token):
        raise ValueError("id 조각은 소문자·숫자 12자입니다.")
    return token


def project_id(token: str) -> str:
    """무작위 조각(소문자·숫자 12자) → 과제 id."""
    return f"{PROJECT_PREFIX}{_token(token)}"


def doc_id(token: str) -> str:
    """무작위 조각(소문자·숫자 12자) → 작업 문서 id."""
    return f"{DOC_PREFIX}{_token(token)}"


def project_id_for_run(run_id: str) -> str:
    """제안서 번호 → 그 제안서를 옮겨 담을 과제 id (언제 계산해도 같다)."""
    digest = hashlib.sha256(f"run:{run_id}".encode()).hexdigest()
    return f"{PROJECT_PREFIX}{digest[:TOKEN_CHARS]}"


def safe_file_name(name: object) -> str | None:
    """첨부 파일 이름으로 쓸 수 있으면 정리한 이름(NFC), 아니면 None."""
    if not isinstance(name, str):
        return None
    text = unicodedata.normalize("NFC", name).strip()
    if not text or len(text) > MAX_FILE_NAME or ".." in text or text.endswith((".", " ")):
        return None
    if len(text.encode("utf-8")) > MAX_FILE_NAME_BYTES or is_scratch(text.lower()):
        return None
    return text if _FILE_NAME.fullmatch(text) else None
