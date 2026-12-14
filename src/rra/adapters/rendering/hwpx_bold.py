"""HWPX 본문 강조 — 굵게 할 구절을 굵은 글자 모양의 run 으로 나눈다 (ADR 0074).

렌더러가 슬롯 값을 만들 때 굵게 할 구절 앞뒤에 표식 문자(사용자 영역 U+E000·U+E001)를 넣는다.
양식 채우기·서식 점검이 끝난 뒤 이 모듈이 표식이 든 run 을 나눠, 표식 사이 글자만 "같은 글자
모양 + 굵게"(header.xml 에 복제)로 바꾸고 표식을 지운다. 템플릿 모드(본문 "○ " 단락)와 생성 모드
(표 칸 안 줄바꿈)가 같은 경로를 쓴다.

보안 F: 글자를 새로 넣지 않는다 — run 을 나누고 charPrIDRef 를 바꾸고 header.xml 에 글자 모양을
더하는 것뿐. 나눌 수 없는 모양의 run(글자 말고 다른 것이 든 run)은 굵게 하지 않고 표식만 지운다.
마지막에 모든 섹션 XML 에서 표식을 한 번 더 지운다 — 표식이 파일에 남는 일은 없다.
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from rra.adapters.rendering.hwpx_format import (
    _LINESEG,
    _SECTION_PATH,
    HEADER_PATH,
    Header,
    _read,
    _write,
)

BOLD_ON = ""
BOLD_OFF = ""
_MARKS = re.compile(f"[{BOLD_ON}{BOLD_OFF}]")
_MARK_SPLIT = re.compile(f"([{BOLD_ON}{BOLD_OFF}])")
_P_CLOSE = "</hp:p>"
_BREAK = "<hp:lineBreak/>"
# 글자(와 줄바꿈)만 든 run — 이 모양만 나눈다
_PLAIN_RUN = re.compile(
    r'<hp:run charPrIDRef="(\d+)"><hp:t>((?:[^<]|<hp:lineBreak/>)*)</hp:t></hp:run>'
)


def strip_marks(text: str) -> str:
    return _MARKS.sub("", text)


def mark(segments: Iterable[tuple[str, bool]]) -> str:
    """(조각, 굵게 여부) 목록(domain.rules.emphasis.segments) → 표식을 넣은 글."""
    return "".join(f"{BOLD_ON}{part}{BOLD_OFF}" if bold else part for part, bold in segments)


def _split_run(m: re.Match[str], header: Header, made: list[int]) -> str:
    base, inner = m.group(1), m.group(2)
    if not _MARKS.search(inner):
        return m.group(0)
    bold_id = header.char(base, bold=True)
    out: list[str] = []
    on = False
    for piece in _MARK_SPLIT.split(inner):
        if piece == BOLD_ON:
            on = True
        elif piece == BOLD_OFF:
            on = False
        elif piece:
            # 줄바꿈·공백만 있는 조각은 보통 글자 모양으로 둔다
            bold = on and bool(piece.replace(_BREAK, "").strip())
            made[0] += int(bold)
            char_id = bold_id if bold else base
            out.append(f'<hp:run charPrIDRef="{char_id}"><hp:t>{piece}</hp:t></hp:run>')
    return "".join(out) or f'<hp:run charPrIDRef="{base}"><hp:t></hp:t></hp:run>'


def _drop_stale_linesegs(xml: str) -> str:
    """표식이 든 단락의 줄 배치 캐시를 지운다 (굵은 글자는 폭이 달라 한/글이 다시 배치한다).
    run 을 나누기 전에(표식이 아직 있을 때) 부른다."""
    out: list[str] = []
    pos = 0
    for m in _LINESEG.finditer(xml):
        start = xml.rfind("<hp:p ", 0, m.start())
        own = xml[start : m.start()] if start >= 0 else ""
        stale = bool(own) and _P_CLOSE not in own and bool(_MARKS.search(own))
        out.append(xml[pos : m.start()])
        if not stale:
            out.append(m.group(0))
        pos = m.end()
    out.append(xml[pos:])
    return "".join(out)


def _bold_section(xml: str, header: Header) -> tuple[str, int]:
    if not _MARKS.search(xml):
        return xml, 0
    made = [0]
    xml = _drop_stale_linesegs(xml)
    xml = _PLAIN_RUN.sub(lambda r: _split_run(r, header, made), xml)
    return strip_marks(xml), made[0]  # 나누지 못한 run 의 표식도 여기서 지운다


def apply_bold(data: bytes) -> tuple[bytes, int]:
    """표식 → 굵은 run. (결과 bytes, 굵게 만든 곳 수). 표식이 없으면 그대로."""
    raw_on, raw_off = BOLD_ON.encode("utf-8"), BOLD_OFF.encode("utf-8")
    infos, parts = _read(data)
    names = [i.filename for i in infos if _SECTION_PATH.fullmatch(i.filename)]
    if not any(raw_on in parts[n] or raw_off in parts[n] for n in names):
        return data, 0
    header = Header(parts[HEADER_PATH].decode("utf-8")) if HEADER_PATH in parts else None
    total = 0
    for name in names:
        xml = parts[name].decode("utf-8")
        if header is None:
            new_xml, made = strip_marks(xml), 0
        else:
            new_xml, made = _bold_section(xml, header)
        total += made
        parts[name] = new_xml.encode("utf-8")
    if header is not None and header.added:
        parts[HEADER_PATH] = header.render().encode("utf-8")
    return _write(infos, parts), total


def has_marks(data: bytes) -> bool:
    """검증용 — 결과 파일의 섹션 XML 에 표식이 남았는지."""
    infos, parts = _read(data)
    raw_on, raw_off = BOLD_ON.encode("utf-8"), BOLD_OFF.encode("utf-8")
    return any(
        raw_on in parts[i.filename] or raw_off in parts[i.filename]
        for i in infos
        if _SECTION_PATH.fullmatch(i.filename)
    )
