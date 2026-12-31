"""정기 보고서의 명령 — 서버 컴퓨터에서만 돈다.

`rra periodicals put <파일> --base <버전> [--dry-run]` (ADR 0151) — 준비한 호를 새 버전의 초안으로
저장한다. 확정하지 않는다. 출력은 건수와 칸의 이름뿐이다 — 보고서의 글은 적지 않는다.

`rra periodicals run-due` (ADR 0147) — 예약된 정기 보고서 초안. launchd 가 매일 01:00 과
컴퓨터가 켜질 때 부른다. 지금 할 차례가 있는지, 시작해도 되는 시간인지는 규칙이 정하므로 아무
때나 불러도 된다.

`rra periodicals review <호> [--against <견줄 호>] --out <폴더>` (ADR 0153) — 다 만든 호를 표로
살핀다. 저장된 것은 읽기만 하고 AI 를 부르지 않는다. 화면에는 건수만, 글이 든 표와 PDF 는 그 폴더에.

출력은 호 번호와 결과뿐이다 — 소식·글·받는 사람은 적지 않는다.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

from rra.domain.models.periodical import Issue

MAX_FILE = 20 * 1024 * 1024
PUT = "[periodicals put]"
REVIEW = "[periodicals review]"
EXIT_OK = 0
EXIT_FAILED = 1
NAME = "[periodicals run-due]"


def cmd_run_due(args: argparse.Namespace) -> int:  # noqa: ARG001
    from rra.application.ports.periodical_store import PeriodicalUnreadable
    from rra.application.services.scheduled_drafts import ScheduleBusy
    from rra.composition import build_scheduled_drafts, load_settings
    from rra.domain.rules.periodical_schedule import RESULT_LABELS

    drafts = build_scheduled_drafts(load_settings())
    if drafts is None:
        print(f"{NAME} 예약이 꺼져 있습니다.")
        return EXIT_OK
    if asyncio.run(drafts.wait()):
        print(f"{NAME} 배포가 끝나 새 버전으로 다시 시작합니다.", flush=True)
        restart()
    try:
        done = asyncio.run(drafts.run())
        put_off = drafts.put_off()
    except ScheduleBusy:
        print(f"{NAME} 예약 실행이 이미 도는 중입니다. 새로 시작하지 않았습니다.")
        return EXIT_OK
    except PeriodicalUnreadable:
        print(f"{NAME} 예약 기록을 읽거나 쓰지 못해 만들지 않았습니다.")
        return EXIT_FAILED
    if put_off:
        print(f"{NAME} 할 차례가 남았습니다. 시작할 시간이 아니거나 다른 작업이 있어 미뤘습니다.")
    elif not done:
        print(f"{NAME} 지금 할 차례가 없습니다.")
    for found in done:
        print(f"{NAME} {found.issue}: {RESULT_LABELS[found.result]}")
    return EXIT_FAILED if any(f.result in ("failed", "cost_cap") for f in done) else EXIT_OK


def cmd_put(args: argparse.Namespace) -> int:
    from rra.application.ports.periodical_print import PrintFailed
    from rra.application.ports.periodical_store import (
        PeriodicalConflict,
        PeriodicalNotFound,
        PeriodicalReadOnly,
        PeriodicalUnreadable,
    )
    from rra.application.services.periodical_desk import PeriodicalBusy, PeriodicalRejected
    from rra.composition import active_periodical_jobs, build_periodical_desk, load_settings
    from rra.domain.rules.periodical_flow import COMMAND_OWNER
    from rra.domain.rules.periodical_text import TextRejected

    settings = load_settings()
    file = _read(args.file)
    if file is None:
        return _refused("파일을 읽지 못했습니다. 이 버전의 앱이 읽는 호의 JSON 이어야 합니다.")
    desk = build_periodical_desk(settings)
    if desk is None:
        return _refused("정기 보고서가 꺼져 있거나 준비되지 않았습니다.")
    if active_periodical_jobs(settings):
        return _refused("지금 만드는 중인 정기 보고서가 있습니다. 끝난 뒤 다시 해 주십시오.")
    try:
        done, changed = asyncio.run(
            desk.put(COMMAND_OWNER, file, base_version=args.base, dry_run=args.dry_run)
        )
    except TextRejected as e:
        print(f"{PUT} 검사에 걸린 칸 {len(e.problems)}곳. 저장하지 않았습니다.")
        for p in e.problems:
            print(f"  {p.code} {p.slot or '-'}")
        return EXIT_FAILED
    except (
        PeriodicalBusy,
        PeriodicalConflict,
        PeriodicalNotFound,
        PeriodicalReadOnly,
        PeriodicalRejected,
        PeriodicalUnreadable,
        PrintFailed,
    ) as e:
        return _refused(str(e))
    print(
        f"{PUT} {done.id}: 더하는 칸 {changed.added}, 빼는 칸 {changed.removed},"
        f" 새 소식 {changed.items}건, 연구 자료 {changed.studies}건,"
        f" 쪽의 모양 {'바뀜' if changed.layout else '그대로'}"
    )
    if args.dry_run:
        print(f"{PUT} 시험만 했습니다. 아무것도 저장하지 않았습니다.")
    else:
        print(
            f"{PUT} 버전 {done.version} 초안으로 저장했습니다. 앞의 버전 {args.base} 도 남습니다."
        )
    return EXIT_OK


def cmd_review(args: argparse.Namespace) -> int:
    from rra.application.ports.periodical_print import PrintFailed
    from rra.application.ports.periodical_store import PeriodicalNotFound, PeriodicalUnreadable
    from rra.composition import build_periodical_review, load_settings

    review, folder = build_periodical_review(load_settings(), args.out)
    if folder.refused:
        print(f"{REVIEW} {folder.refused}")
        return EXIT_FAILED
    if review is None:
        print(f"{REVIEW} 정기 보고서가 꺼져 있거나 준비되지 않았습니다.")
        return EXIT_FAILED
    try:
        found = asyncio.run(review.run(args.issue, args.against))
        folder.write(found.files)
    except (PeriodicalNotFound, PeriodicalUnreadable, PrintFailed) as e:
        print(f"{REVIEW} {e or '없는 호입니다.'}")
        return EXIT_FAILED
    except OSError as e:
        print(f"{REVIEW} 결과를 쓰지 못했습니다({type(e).__name__}).")
        return EXIT_FAILED
    print(f"{REVIEW} {' / '.join(x for x in (args.issue, args.against) if x)}")
    for name, values in found.review.counts.items():
        print(f"  {name}: {' / '.join(values)}")
    print(f"{REVIEW} 표와 PDF {len(found.files)}개를 폴더에 두었습니다: {folder.path}")
    return EXIT_OK


def _refused(why: str) -> int:
    print(f"{PUT} {why} 저장하지 않았습니다.")
    return EXIT_FAILED


def _read(path: Path) -> Issue | None:
    """못 읽는 까닭에는 파일의 글이 들어 있어 말하지 않는다."""
    try:
        if path.stat().st_size > MAX_FILE:
            return None
        return Issue.model_validate_json(path.read_bytes())
    except (OSError, ValueError):
        return None


def restart() -> None:
    command = [sys.executable, "-m", "rra.entrypoints.cli", "periodicals", "run-due"]
    os.execv(command[0], command)  # noqa: S606 — 이 프로그램 자신을 다시 띄운다


def register(sub: argparse._SubParsersAction) -> None:
    periodicals = sub.add_parser(
        "periodicals", help="정기 보고서 (ADR 0147) — 예약 실행, 준비한 호 넣기"
    )
    periodicals_sub = periodicals.add_subparsers(dest="periodicals_cmd", required=True)
    run = periodicals_sub.add_parser("run-due", help="지금 할 차례가 있으면 초안을 만든다")
    run.set_defaults(handler=cmd_run_due)
    put = periodicals_sub.add_parser(
        "put", help="준비한 호(JSON)를 새 버전의 초안으로 저장한다. 확정하지 않는다"
    )
    put.add_argument("file", type=Path)
    put.add_argument("--base", type=int, required=True, help="지금 저장된 버전. 다르면 거절한다")
    put.add_argument("--dry-run", action="store_true", help="검사만 하고 아무것도 쓰지 않는다")
    put.set_defaults(handler=cmd_put)
    review = periodicals_sub.add_parser(
        "review", help="다 만든 호를 표로 살핀다. 저장된 것은 읽기만 한다"
    )
    review.add_argument("issue", help="weekly-20261228 처럼 적는다")
    review.add_argument("--against", default="", help="나란히 볼 호")
    review.add_argument("--out", type=Path, required=True, help="표와 PDF 를 둘 새 폴더")
    review.set_defaults(handler=cmd_review)
