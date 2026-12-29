"""격리 파서 프로세스 진입점. `_sandbox.run_parser()` 만 이 모듈을 실행한다.

    python -I -m rra.adapters.sources._worker <fmt> <limits-json>  < 검증된 파일

stdout 으로 JSON 한 개만 낸다:
    {"ok": true, "result": {...}} / {"ok": false, "error": "<ClassName>"}
예외 메시지·트레이스백은 내보내지 않는다 (파일 내용·경로 노출 방지).
파서 모듈은 rlimit 을 건 **뒤에** import 한다.
"""

from __future__ import annotations

import importlib
import json
import math
import os
import resource
import sys
from typing import Any

EXIT_MEMORY = 86  # _sandbox.EXIT_MEMORY 와 같아야 한다 (부모 모듈 import 를 피하려고 복제)
EXIT_INPUT = 87

PARSERS = {
    "pdf": "rra.adapters.sources.alio.extract.pdf",
    "pdf_pages": "rra.adapters.sources.alio.extract.pdf:extract_pages",  # 쪽별 텍스트 (P2-8 표)
    "hwpx": "rra.adapters.sources.alio.extract.hwpx",
    "hwp": "rra.adapters.sources.alio.extract.hwp",
    "csv": "rra.adapters.sources.alio.extract.csv_catalog",
    "txt": "rra.adapters.sources.alio.extract.text",
    "xlsx": "rra.adapters.sources.alio.extract.spreadsheet:extract_xlsx",
    "xls": "rra.adapters.sources.alio.extract.spreadsheet:extract_xls",
    "ocr_image": "rra.adapters.vision._ocr_worker",  # macOS Vision OCR (P3, 이미지 바이트)
    "embedded_images": "rra.adapters.vision._embedded_worker",  # 첨부 속 내장 이미지 (P3 확장)
    "staff_xlsx": "rra.adapters.auth._roster_worker:extract_xlsx",  # 사번 명부 — 사번 열만 (A2)
    "staff_csv": "rra.adapters.auth._roster_worker:extract_csv",
    "photo_intake": "rra.adapters.photos._intake_worker",  # 현황 사진 다시 인코딩 (ADR 0086)
    "report_hwpx": "rra.adapters.parsing._report_worker",  # 별지 제6호 — 단락·표 짜임 (ADR 0110)
    "source_doc": "rra.adapters.parsing._source_worker",  # 보고서 네 형식 → 한 가지 모양 (ADR 0135)
}
TEST_PARSERS = {
    "_test_echo",
    "_test_sleep",
    "_test_crash",
    "_test_alloc",
    "_test_flood",
    "_test_raise",
    "_test_env",
}


def _setrlimit(which: int, soft: int, hard: int | None = None) -> None:
    try:
        resource.setrlimit(which, (soft, soft if hard is None else hard))
    except (ValueError, OSError):
        pass  # 플랫폼이 거부하는 한도는 부모 쪽 감시(타임아웃·RSS)가 대신한다


def apply_limits(limits: dict[str, Any]) -> None:
    mem = int(limits["mem_mb"]) * 1024 * 1024
    cpu = math.ceil(float(limits["timeout_sec"])) + 1
    # RLIMIT_AS 는 쓰지 않는다 — 가상 주소 공간은 공유 라이브러리 매핑(pymupdf 등)까지 세어
    # 리눅스(CI)에서 1~2GB 로도 import 가 실패한다. 힙은 RLIMIT_DATA, 상주 메모리는 부모 RSS 감시.
    _setrlimit(resource.RLIMIT_DATA, mem)
    _setrlimit(resource.RLIMIT_CPU, cpu, cpu + 5)
    _setrlimit(resource.RLIMIT_FSIZE, 0)  # 파일 쓰기 금지 (stdout 파이프는 해당 없음)
    _setrlimit(resource.RLIMIT_CORE, 0)
    _setrlimit(resource.RLIMIT_NOFILE, 64)


def _emit(payload: dict[str, Any]) -> None:
    sys.stdout.buffer.write(json.dumps(payload, ensure_ascii=False).encode("utf-8"))
    sys.stdout.buffer.flush()


def _run_test_parser(fmt: str, data: bytes, limits: dict[str, Any]) -> dict[str, Any]:
    import time

    if fmt == "_test_echo":
        return {"text": data.decode("utf-8", "replace")}
    if fmt == "_test_sleep":
        time.sleep(3600)
    if fmt == "_test_crash":
        os.abort()
    if fmt == "_test_alloc":
        hog = []
        while True:
            hog.append(bytearray(b"\x01") * (16 * 1024 * 1024))  # 실제로 페이지를 채운다
            time.sleep(0.01)
    if fmt == "_test_flood":
        chunk = b"x" * (1024 * 1024)
        while True:
            sys.stdout.buffer.write(chunk)
    if fmt == "_test_raise":
        raise KeyError("/secret/path/보고서.pdf 내용")  # 메시지는 밖으로 나가면 안 된다
    if fmt == "_test_env":
        return {"env": sorted(os.environ)}
    raise LookupError(fmt)


def main(argv: list[str]) -> int:
    fmt, limits = argv[1], json.loads(argv[2])
    apply_limits(limits)
    cap = int(float(limits["max_input_mb"]) * 1024 * 1024)
    data = sys.stdin.buffer.read(cap + 1)
    if len(data) > cap:
        return EXIT_INPUT
    try:
        if fmt in PARSERS:
            module_name, _, func = PARSERS[fmt].partition(":")
            result = getattr(importlib.import_module(module_name), func or "extract")(data, limits)
        elif fmt in TEST_PARSERS and limits.get("test_mode"):
            result = _run_test_parser(fmt, data, limits)
        else:
            raise LookupError("unknown format")
    except MemoryError:
        return EXIT_MEMORY
    except Exception as exc:
        _emit({"ok": False, "error": type(exc).__name__})
        return 0
    _emit({"ok": True, "result": result})
    return 0


if __name__ == "__main__":
    try:
        code = main(sys.argv)
    except MemoryError:
        code = EXIT_MEMORY
    os._exit(code)  # atexit·버퍼 정리 중 추가 실패가 없도록 즉시 종료 (stdout 은 이미 flush)
