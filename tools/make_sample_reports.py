#!/usr/bin/env python
"""지어낸 용역보고서를 네 형식(HWPX·HWP·PDF·DOCX)으로 만든다 — 손으로 확인할 때 쓴다 (ADR 0135).

    .venv/bin/python tools/make_sample_reports.py <폴더> [--size 30]

두 자료(`sample-a`·`sample-b`)를 만든다 — 같은 조사, 32쪽, 표 10개, 그림 10개이고 숫자
일부가 서로 다르다. 기관·사람·과제 이름은 모두 지어낸 것이다. 만든 파일은 커밋하지 않는다.
`--size 30` 은 그림이 많은 200쪽 PDF·DOCX(파일 크기 약 30 MB)를 더 만든다 — 상한과 시간을 잴 때.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from tests.tools import sample_reports as samples  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="지어낸 보고서를 네 형식으로 만든다")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--size", type=float, default=0, help="큰 파일도 만든다 (MB)")
    args = parser.parse_args(argv)
    args.folder.mkdir(parents=True, exist_ok=True)
    reports = {f"sample-{which}": samples.long(which) for which in ("a", "b")}
    if args.size:
        reports["sample-big"] = samples.big(args.size)
    for name, report in reports.items():
        for fmt in samples.FORMATS:
            if name == "sample-big" and fmt == "hwp":
                continue  # 시험용 OLE 쓰기는 7 MB 까지만 된다
            data = samples.write(fmt, report)
            path = args.folder / f"{name}.{fmt}"
            path.write_bytes(data)
            print(f"{path}  {len(data) / 1024:,.0f} KB")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
