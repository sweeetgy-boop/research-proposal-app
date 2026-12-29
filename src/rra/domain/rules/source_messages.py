"""보고서 파일을 읽지 못한 까닭과 읽은 뒤 알릴 것의 문구 (ADR 0135).

파일 내용·경로는 넣지 않는다. 바뀌는 자리는 형식 이름·쪽 번호·건수뿐이다.
"""

from __future__ import annotations

from collections.abc import Sequence

FORMAT_NAMES = {
    "hwpx": "한글(HWPX)",
    "hwp": "한글(HWP)",
    "pdf": "PDF",
    "docx": "워드(DOCX)",
}
SUPPORTED = "한글(HWPX·HWP), 글자가 들어 있는 PDF, 워드(DOCX)"

_UNREADABLE = {
    "empty": "빈 파일입니다. 파일을 다시 확인해 주십시오.",
    "unsupported": f"읽을 수 없는 형식입니다. {SUPPORTED} 파일만 올릴 수 있습니다.",
    "old_format": "오래된 형식의 파일입니다. 한글이나 워드에서 열어 HWPX·HWP·DOCX 로 다시 저장해 "
    "올려 주십시오.",
    "mismatch": "파일의 확장자와 내용이 다릅니다. 알맞은 확장자로 바꾸거나 다시 저장해 올려 "
    "주십시오.",
    "encrypted": "암호가 걸린 파일입니다. 암호를 풀고 다시 저장해 올려 주십시오.",
    "distribution": "배포용으로 잠근 한글 파일이라 글을 읽을 수 없습니다. 일반 문서로 저장해 올려 "
    "주십시오.",
    "damaged": "파일이 깨져 읽을 수 없습니다. 원본을 열어 다시 저장해 올려 주십시오.",
    "unsafe": "파일 안의 구성이 안전하지 않아 읽지 않았습니다. 원본을 열어 다시 저장해 올려 "
    "주십시오.",
    "too_large": "파일이 너무 큽니다. 그림을 줄이거나 나누어 올려 주십시오.",
    "too_many_pages": "쪽 수가 너무 많습니다. 나누어 올려 주십시오.",
    "timeout": "파일이 크거나 복잡해 정해진 시간 안에 읽지 못했습니다. 나누어 올려 주십시오.",
    "scanned": "글자를 읽을 수 없는 파일입니다. 종이를 그림으로 옮긴 파일(스캔본)로 보입니다. "
    "글자가 들어 있는 파일을 올려 주십시오.",
    "no_text": "글이 들어 있지 않은 파일입니다. 파일을 다시 확인해 주십시오.",
    "busy": "지금 읽는 파일이 많습니다. 잠시 뒤 다시 올려 주십시오.",
    "unreadable": "파일을 읽지 못했습니다. 원본을 열어 다시 저장해 올려 주십시오.",
}
CODES: tuple[str, ...] = tuple(_UNREADABLE)


def unreadable(code: str, *, actual: str = "") -> str:
    """못 읽은 까닭의 문구. `actual` 은 내용으로 본 형식(확장자와 다를 때)."""
    if code == "mismatch" and actual in FORMAT_NAMES:
        return (
            f"파일의 확장자와 내용이 다릅니다. 내용은 {FORMAT_NAMES[actual]} 파일입니다. "
            f"확장자를 .{actual} 로 바꾸어 올려 주십시오."
        )
    return _UNREADABLE.get(code, _UNREADABLE["unreadable"])


def page_list(pages: Sequence[int], limit: int = 10) -> str:
    """[3, 4, 5, 9] → "3~5, 9". 길면 앞의 것만 적고 "등"."""
    spans: list[list[int]] = []
    for page in sorted(set(pages)):
        if spans and page == spans[-1][1] + 1:
            spans[-1][1] = page
        else:
            spans.append([page, page])
    shown = ", ".join(str(a) if a == b else f"{a}~{b}" for a, b in spans[:limit])
    return f"{shown} 등" if len(spans) > limit else shown


def issue(code: str, *, pages: Sequence[int] = (), count: int = 0) -> str:
    """읽은 뒤 알릴 것의 문구."""
    where = page_list(pages)
    if code == "scanned_pages":
        return f"글자를 읽을 수 없는 쪽이 있습니다({where}쪽). 그 쪽의 내용은 쓰지 않습니다."
    if code == "truncated":
        return "글이 너무 많아 뒷부분을 읽지 못했습니다. 나누어 올려 주십시오."
    if code == "tables_skipped":
        return f"시간이 모자라 표를 찾지 못한 쪽이 있습니다({where}쪽). 나누어 올려 주십시오."
    if code == "nested_table":
        return f"칸 안에 든 표 {count}개는 표가 아니라 글로 옮겼습니다."
    if code == "equation":
        return f"수식 {count}개는 옮기지 못해 〔수식〕으로 표시했습니다."
    raise ValueError(code)
