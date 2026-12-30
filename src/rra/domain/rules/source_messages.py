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
    "scanned": "글자를 읽을 수 없는 파일입니다. 종이를 그림으로 옮긴 파일(스캔본)이거나 글자가 "
    "그림으로 들어 있는 파일로 보입니다. "
    "글자가 들어 있는 파일을 올려 주십시오.",
    "no_text": "글이 들어 있지 않은 파일입니다. 파일을 다시 확인해 주십시오.",
    "busy": "지금 읽는 파일이 많습니다. 잠시 뒤 다시 올려 주십시오.",
    "unreadable": "파일을 읽지 못했습니다. 원본을 열어 다시 저장해 올려 주십시오.",
}
CODES: tuple[str, ...] = tuple(_UNREADABLE)

# 읽은 뒤 알릴 것 — {count} 건수, {at} "(3~5쪽)" 또는 빈칸
_TOLD = {
    "hidden_text": "보이지 않게 해 둔 글 {count}곳은 옮기지 않았습니다{at}.",
    "tracked_changes": "변경 내용 추적이 남아 있는 파일입니다. 지운 글이 섞여 있을 수 있으니 "
    "변경 내용을 모두 적용해 저장한 뒤 다시 올려 주십시오.",
    "damaged_part": "파일의 일부가 깨져 본문 {count}곳을 끝까지 읽지 못했습니다. 원본을 열어 다시 "
    "저장해 올려 주십시오.",
    "embedded_part": "끼워 넣은 다른 문서 {count}개의 글은 옮기지 못했습니다. 원본에서 합쳐 저장한 "
    "뒤 올려 주십시오.",
    "tilted_text": "비스듬히 쓴 글 {count}줄은 옮기지 않았습니다{at}.",
    "split_number": "하나인지 둘인지, 앞의 글에 이어지는지 확실하지 않은 수가 {count}곳 "
    "있습니다{at}. 원본과 견주어 주십시오.",
    "unknown_symbol": "무슨 글자인지 알 수 없는 기호가 {count}개 있습니다. 원본과 견주어 주십시오.",
    "small_pictures": "작은 조각 그림 {count}개는 무늬로 보고 옮기지 않았습니다{at}.",
    "table_shape": "칸의 자리가 맞지 않는 표가 {count}개 있습니다{at}. 원본과 견주어 주십시오.",
    "cell_overflow": "칸을 넘겨 쓴 글이 {count}곳 있습니다{at}. 어느 칸의 글인지 원본과 견주어 "
    "주십시오.",
    "loose_shapes": "그림 위에 겹쳐 그린 도형이 든 그림 {count}개는 도형을 빼고 옮겼습니다.",
    "cropped_picture": "잘라 넣은 그림 {count}개는 자르기 전의 모습으로 옮겼습니다.",
}
TOLD: tuple[str, ...] = tuple(_TOLD)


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
        return (
            f"글자가 그림으로 들어 있어 읽을 수 없는 쪽이 있습니다({where}쪽). 그 쪽의 글은 옮기지 "
            "못했습니다. 원본을 확인해 주십시오."
        )
    if code == "no_body":
        return (
            "본문에서 글자를 찾지 못했습니다. 그림만 옮길 수 있습니다 — 글이 그림으로 들어 있는 "
            "파일이면 글자가 있는 파일로 다시 올려 주십시오."
        )
    if code == "truncated":
        return "글이 너무 많아 뒷부분을 읽지 못했습니다. 나누어 올려 주십시오."
    if code == "tables_skipped":
        return f"시간이 모자라 표를 찾지 못한 쪽이 있습니다({where}쪽). 나누어 올려 주십시오."
    if code == "nested_table":
        return f"칸 안에 든 표 {count}개는 표가 아니라 글로 옮겼습니다."
    if code == "equation":
        return f"수식 {count}개는 옮기지 못해 〔수식〕으로 표시했습니다."
    if code in _TOLD:
        at = f"({where}쪽)" if where else ""
        return _TOLD[code].format(count=count, at=at)
    raise ValueError(code)
