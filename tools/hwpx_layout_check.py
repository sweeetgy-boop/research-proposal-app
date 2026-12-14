"""쪽 배치 어림(adapters/rendering/hwpx_layout)이 한/글의 실제 배치와 얼마나 맞는지 본다.

    .venv/bin/python tools/hwpx_layout_check.py <한/글이 저장한 hwpx 또는 폴더> [...]

한/글이 저장한 HWPX 에는 단락마다 줄 배치 기록(`<hp:lineseg>` — 줄 시작 글자·세로 위치·줄 높이)이
남아 있다. 세로 위치는 쪽마다 0 부터 다시 시작하므로 쪽이 어디서 나뉘었는지도 알 수 있다. 같은
파일을 이 앱의 어림으로 다시 쌓아 (1) 단락별 줄 수, (2) 표 높이, (3) 쪽 나눔 위치, (4) 쪽 안 세로
위치를 견준다. 서버에 한/글이 없어 이 앱이 만든 파일을 직접 열어 볼 수는 없다 — 이 도구는 같은
모형을 한/글이 배치한 문서에 적용했을 때의 오차를 잰다.

출력은 숫자뿐이다(본문·제목·파일 이름 없음). 사내 문서로 돌려도 내용이 남지 않는다.
"""

from __future__ import annotations

import re
import statistics
import sys
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from rra.adapters.rendering import hwpx_layout as layout  # noqa: E402

_SEG = re.compile(r"<hp:lineseg ([^/]*)/>")


def _segs(xml: str) -> list[dict[str, int]]:
    return [{k: int(v) for k, v in re.findall(r'(\w+)="(-?\d+)"', s)} for s in _SEG.findall(xml)]


def check_file(path: Path) -> dict | None:
    try:
        with zipfile.ZipFile(path) as zf:
            names = zf.namelist()
            if "Contents/section0.xml" not in names or "Contents/header.xml" not in names:
                return None
            if any(re.fullmatch(r"Contents/section[1-9]\d*\.xml", n) for n in names):
                return None  # 구역이 여럿인 문서는 보지 않는다
            section = zf.read("Contents/section0.xml").decode("utf-8")
            header = zf.read("Contents/header.xml").decode("utf-8")
    except (zipfile.BadZipFile, OSError, UnicodeDecodeError):
        return None
    if "<hp:colPr" in section and re.search(r'<hp:colPr[^>]*colCount="([2-9])"', section):
        return None  # 다단
    found = layout.paginate(section, header)
    if found is None:
        return None
    placed, _blanks = found
    out = {
        "lines_same": 0,
        "lines_total": 0,
        "line_diff": Counter(),
        "tables": [],
        "page_same": 0,
        "page_total": 0,
        "break_offsets": [],
        "y_errors": [],
        "pages_real": 1,
        "pages_est": placed[-1][1] if placed else 1,
        # 글만 이어지는 구간(첫 표·그림이 나오기 전) — 이 앱의 그림 앞 본문과 같은 조건
        "plain_same": 0,
        "plain_total": 0,
        "plain_y": [],
    }
    plain = True
    real_page = 1
    last_pos = -1
    for block, est_page, est_y in placed:
        segs = _segs(section[block.start : block.end])
        if block.kind == "table":
            # 표를 품은 단락의 줄 기록은 표 바깥 단락 것 하나 — 그 높이가 표 높이다
            own = _segs(
                re.sub(r"<hp:tbl\b.*</hp:tbl>", "", section[block.start : block.end], flags=re.S)
            )
            if own:  # 표가 놓인 줄 = 그 단락에서 가장 높은 줄
                out["tables"].append((block.table_height, max(s["vertsize"] for s in own)))
            segs = own
        if not segs:
            continue
        pos = segs[0]["vertpos"]
        # 세로 위치가 줄었다 = 새 쪽. 쪽 나눔이 적힌 단락은 위치가 줄지 않아도 새 쪽이다
        # (앞 쪽이 한 줄뿐이면 0 → 0)
        if pos < last_pos or (block.page_break and last_pos >= 0 and pos <= last_pos):
            real_page += 1
        start_page = real_page
        last_pos = pos
        for seg in segs[1:]:  # 단락이 쪽을 넘어가면 그 안에서 세로 위치가 다시 줄어든다
            if seg["vertpos"] < last_pos:
                real_page += 1
            last_pos = seg["vertpos"]
        if block.kind == "text":
            out["lines_total"] += 1
            out["lines_same"] += len(segs) == len(block.lines)
            out["line_diff"][len(block.lines) - len(segs)] += 1
        out["page_total"] += 1
        out["page_same"] += start_page == est_page
        if start_page == est_page:
            out["y_errors"].append(est_y - pos)
        if block.kind != "text":
            plain = False
        if plain:
            out["plain_total"] += 1
            out["plain_same"] += start_page == est_page
            if start_page == est_page:
                out["plain_y"].append(est_y - pos)
    out["pages_real"] = real_page
    return out


def main(argv: list[str]) -> int:
    paths: list[Path] = []
    for arg in argv[1:]:
        p = Path(arg)
        paths += sorted(p.rglob("*.hwpx")) if p.is_dir() else [p]
    if not paths:
        print(__doc__)
        return 2
    results = [r for r in (check_file(p) for p in paths) if r is not None]
    if not results:
        print("볼 수 있는 파일이 없습니다 (한/글이 저장한 단일 구역 HWPX 만).")
        return 1
    lines_total = sum(r["lines_total"] for r in results)
    lines_same = sum(r["lines_same"] for r in results)
    diff: Counter[int] = Counter()
    for r in results:
        diff.update(r["line_diff"])
    tables = [t for r in results for t in r["tables"]]
    page_total = sum(r["page_total"] for r in results)
    page_same = sum(r["page_same"] for r in results)
    y_errors = [e for r in results for e in r["y_errors"]]
    print(f"파일 {len(results)}개 (건너뜀 {len(paths) - len(results)}개)")
    print(
        f"단락 줄 수: {lines_same}/{lines_total} 일치 ({lines_same / max(lines_total, 1):.1%}) "
        f"— 차이 분포(어림−실제) {dict(sorted(diff.items()))}"
    )
    if tables:
        rel = [abs(a - b) / max(b, 1) for a, b in tables]
        print(
            f"표 높이: {len(tables)}개, 오차 중앙값 {statistics.median(rel):.1%}, "
            f"10% 안 {sum(1 for x in rel if x <= 0.10)}/{len(tables)}"
        )
    print(
        f"쪽: 문서별 쪽 수 일치 {sum(1 for r in results if r['pages_real'] == r['pages_est'])}/"
        f"{len(results)}, 단락이 같은 쪽에 놓임 {page_same}/{page_total} "
        f"({page_same / max(page_total, 1):.1%})"
    )
    if y_errors:
        abs_err = sorted(abs(e) for e in y_errors)
        q = lambda p: abs_err[min(len(abs_err) - 1, int(len(abs_err) * p))]  # noqa: E731
        print(
            f"같은 쪽 안 세로 위치 오차(HWPUNIT, 1줄 ≈ 1280): 중앙값 {q(0.5)}, 90% {q(0.9)}, "
            f"95% {q(0.95)}, 최대 {abs_err[-1]}"
        )
    plain_total = sum(r["plain_total"] for r in results)
    plain_y = sorted(abs(e) for r in results for e in r["plain_y"])
    if plain_total:
        plain_same = sum(r["plain_same"] for r in results)
        pq = lambda p: plain_y[min(len(plain_y) - 1, int(len(plain_y) * p))] if plain_y else 0  # noqa: E731
        print(
            f"글만 이어지는 구간(첫 표·그림 전): 같은 쪽 {plain_same}/{plain_total} "
            f"({plain_same / plain_total:.1%}), 세로 위치 오차 중앙값 {pq(0.5)}, 90% {pq(0.9)}, "
            f"최대 {plain_y[-1] if plain_y else 0}"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
