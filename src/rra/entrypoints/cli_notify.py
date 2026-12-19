"""`rra notify` 서브명령 (ADR 0093) — 알림 상태와 "하루 한 번 할 일"을 손으로 돌리기.

- `rra notify status`: 알림 켜짐 여부, 메일 설정 여부, 빠진 항목의 **이름**, 하루 한 번 할 일의
  마지막 실행. 값(주소·계정·서버 이름·비밀번호)은 출력하지 않는다. API 를 띄우지 않고 파일만 읽는다.
- `rra notify run-daily [--job 이름] [--force]`: 하루 한 번 할 일을 지금 돌린다(시각 전이어도).
  **오늘 이미 돈 일은 건너뛴다** — 같은 알림·메일이 두 번 나가지 않게. 다시 돌리려면 `--force`.
  일은 기능이 REST 조립 때 거는 것이라 이 명령도 같은 조립을 한 번 한다(포트는 열지 않는다).
  돌린 날짜가 기록돼 떠 있는 API 가 같은 날 다시 돌리지 않는다. 출력은 일 이름과 결과만.

하루 한 번 할 일은 알림용이다(기한 알림 등) — 자료 자동 수집에 쓰지 않는다.
cli.py 는 `register as register_notify` 를 import 해 `register_notify(sub)` 한 줄로 단다.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from typing import Any

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2

STATUS_LABEL = {"ok": "완료", "failed": "실패", "started": "도는 중이거나 멈춤"}
SKIPPED_NOTE = "오늘 이미 돌았습니다(또는 돌고 있습니다) — 건너뜀. 다시 돌리려면 --force"
QUIET_NOTE = (
    "[notify run-daily] 지금은 돌리지 않는 시간대(백업)입니다. 잠시 뒤에 다시 돌려 주십시오."
)


def status_lines(status: dict[str, Any]) -> list[str]:
    """`rra notify status` 의 출력 — 참/거짓·항목 이름·날짜만."""
    lines = [f"알림: {'켜짐' if status['enabled'] else '꺼짐 (config/notify.yaml enabled: false)'}"]
    if status["mail_ready"]:
        lines.append("메일: 보낼 수 있음")
    else:
        lines.append("메일: 메일 설정 필요 — 앱 안 알림만 보냅니다")
    if status["missing"]:
        lines.append("빠졌거나 꼴이 맞지 않는 항목(.env): " + ", ".join(status["missing"]))
    if status["mail_ready"] and not status["admin_mail_ready"]:
        lines.append("관리자 알림 메일: 받을 주소가 없어 관리자 화면의 알림함에만 남습니다")
    lines.append(f"하루 한 번 할 일: 매일 {status['run_at']} 뒤 (API 가 떠 있는 동안)")
    jobs = status["jobs"]
    if not jobs:
        lines.append("  마지막 실행 기록 없음")
    for name in sorted(jobs):
        run = jobs[name]
        label = STATUS_LABEL.get(run.get("status", ""), "알 수 없음")
        lines.append(f"  {name}: {run.get('date', '')} {label}")
    return lines


def cmd_notify_status(args: argparse.Namespace) -> int:
    from rra.composition import build_notify_status, load_settings

    status = build_notify_status(load_settings())
    if getattr(args, "json", False):
        print(json.dumps(status, ensure_ascii=False, indent=2))
    else:
        print("\n".join(status_lines(status)))
    return EXIT_OK


async def run_daily(jobs: Any, notifier: Any, name: str | None, *, force: bool = False) -> Any:
    """일을 돌리고, 뒤에서 보내는 메일이 (다시 보내기까지) 끝날 때까지 기다린다."""
    result = await jobs.run(name, force=force)
    drain = getattr(notifier, "drain", None)
    if callable(drain):
        await drain()
    return result


def cmd_notify_run_daily(args: argparse.Namespace) -> int:
    from rra.composition import build_api, load_settings

    app = build_api(load_settings())
    ctx = app.state.api_context
    jobs = ctx.daily_jobs
    names = list(jobs.names) if jobs is not None else []
    if not names:
        print("[notify run-daily] 걸린 일이 없습니다.")
        return EXIT_OK
    if args.job is not None and args.job not in names:
        print(f"[notify run-daily] 없는 일입니다. 걸린 일: {', '.join(names)}")
        return EXIT_USAGE
    if jobs.quiet():
        print(QUIET_NOTE)
        return EXIT_USAGE
    result = asyncio.run(run_daily(jobs, ctx.notifier, args.job, force=bool(args.force)))
    failed = 0
    for name in sorted(result.ran):
        run = result.ran[name]
        failed += run.status != "ok"
        print(f"[notify run-daily] {name}: {STATUS_LABEL.get(run.status, run.status)}")
    for name in sorted(result.skipped):
        print(f"[notify run-daily] {name}: {SKIPPED_NOTE}")
    return EXIT_FAILED if failed else EXIT_OK


def register(sub: argparse._SubParsersAction) -> None:
    """`notify` 서브명령 등록 — cli.py 의 `sub = parser.add_subparsers(dest="cmd")` 뒤에 한 번."""
    notify = sub.add_parser("notify", help="알림 (ADR 0093) — 상태·하루 한 번 할 일")
    notify_sub = notify.add_subparsers(dest="notify_cmd", required=True)
    status = notify_sub.add_parser(
        "status",
        help="메일 설정 여부·빠진 항목 이름·하루 한 번 할 일의 마지막 실행 (값은 출력 안 함)",
    )
    status.add_argument("--json", action="store_true")
    status.set_defaults(handler=cmd_notify_status)
    run = notify_sub.add_parser(
        "run-daily",
        help="하루 한 번 할 일(알림용)을 지금 돌린다 — 일 이름과 결과만 출력",
    )
    run.add_argument("--job", default=None, help="이 이름의 일만 (없으면 전부)")
    run.add_argument(
        "--force",
        action="store_true",
        help="오늘 이미 돈 일도 다시 돌린다 (같은 알림·메일이 한 번 더 나갈 수 있다)",
    )
    run.set_defaults(handler=cmd_notify_run_daily)
