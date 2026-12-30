"""`rra periodicals run-due` (ADR 0147) — 예약된 정기 보고서 초안. launchd 가 월·수 05:30 과
컴퓨터가 켜질 때 부른다. 지금 할 차례가 있는지는 규칙이 정하므로 아무 때나 불러도 된다.

출력은 호 번호와 결과뿐이다 — 소식·글·받는 사람은 적지 않는다.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys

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
    except ScheduleBusy:
        print(f"{NAME} 예약 실행이 이미 도는 중입니다. 새로 시작하지 않았습니다.")
        return EXIT_OK
    except PeriodicalUnreadable:
        print(f"{NAME} 예약 기록을 읽거나 쓰지 못해 만들지 않았습니다.")
        return EXIT_FAILED
    if not done:
        print(f"{NAME} 지금 할 차례가 없습니다.")
    for found in done:
        print(f"{NAME} {found.issue}: {RESULT_LABELS[found.result]}")
    return EXIT_FAILED if any(f.result in ("failed", "cost_cap") for f in done) else EXIT_OK


def restart() -> None:
    command = [sys.executable, "-m", "rra.entrypoints.cli", "periodicals", "run-due"]
    os.execv(command[0], command)  # noqa: S606 — 이 프로그램 자신을 다시 띄운다


def register(sub: argparse._SubParsersAction) -> None:
    periodicals = sub.add_parser("periodicals", help="정기 보고서 (ADR 0147) — 예약 실행")
    periodicals_sub = periodicals.add_subparsers(dest="periodicals_cmd", required=True)
    run = periodicals_sub.add_parser("run-due", help="지금 할 차례가 있으면 초안을 만든다")
    run.set_defaults(handler=cmd_run_due)
