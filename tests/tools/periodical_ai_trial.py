"""정기 보고서의 AI 글과 표지를 실제로 한 번 돌려 본다 (ADR 0147) — 사람이 손으로 부르는 도구.

    .venv/bin/python tests/tools/periodical_ai_trial.py --items <자료.json> --out <새 폴더> \
        --day 2026-12-21 [--limit-usd 1.0] [--picks 8] [--images 0] [--topic 1] \
        [--compare] [--pdf] [--fake]

월간은 `--kind monthly [--weeklies <폴더>]` — 폴더 안의 `issue.json` 들(이 도구의 주간 결과)을
확정한 주간호로 넣어 재료로 삼고, 빠진 주는 `--items` 의 자료에서 새로 찾는다. 하나도 없어도 된다.
주간호의 소식도 글은 `--items` 에서 다시 읽으므로 주간을 만들 때 쓴 자료를 모두 넣는다.

진짜 흐름(`PeriodicalDesk`)으로 찾기 → 글 → 표지 주제 → (`--images 1` 이상이면) 그림까지 간다.
규칙이 버린 문장의 수, 단계마다의 시간과 비용을 찍는다. 글 내용은 찍지 않고 결과 폴더에만 둔다.

- `--fake` 가 없으면 **실제 AI 를 부르고 돈이 든다**. 글쓰기는 `--limit-usd` 에서 멈춘다. 그림은
  장마다 약 0.06달러가 따로 든다.
- `--compare` 는 쓴 글을 자료와 견주는 AI 까지 켠다(설정의 스위치와 관계없이). 끝에 "다름·모름·다시
  씀·뺌" 의 수와 끼운 글을 놓친 묶음의 수, 견주기만의 비용과 시간을 찍는다.
- `--pdf` 는 PDF 와 한글 파일까지 만든다(Chromium 이 있어야 한다). 넘치는 칸도 그때만
  안다.
- 자료는 목록이고 한 건은 {source, lane, title, outlet, date(YYYY-MM-DD), url, text} 이다. `text`
  (초록·본문)가 없는 건은 요약과 수가 비어 글감이 되지 못한다.
- 자료와 결과는 저장소 밖에 둔다 — 결과 폴더가 저장소 안이면 멈춘다. 운영 자료는 읽지도 쓰지도
  않는다(보관함은 메모리, 일일 횟수의 기록도 결과 폴더에 둔다).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

from rra.adapters.fake.periodicals import (
    FakeCoverPainter,
    FakePeriodicalHwpx,
    FakePeriodicalPages,
    FakePeriodicalPrinter,
    FakePeriodicalWriter,
)
from rra.adapters.periodicals.memory_store import MemoryPeriodicalStore
from rra.adapters.periodicals.records import MemoryPeriodicalRecords
from rra.adapters.runs.asyncio_runner import AsyncioTaskRunner
from rra.adapters.system import new_token, utc_stamp
from rra.application.ports.periodical_writer import Spending
from rra.application.services.periodical_compare import PeriodicalComparer
from rra.application.services.periodical_desk import CoverChange, PeriodicalDesk, Step
from rra.application.services.periodical_records import PeriodicalRecords
from rra.compose_ext import _periodical_ai, _periodical_parts
from rra.composition import build_ask, build_prompt_library
from rra.config_loader import feature_config
from rra.domain.models.periodical import (
    FoundItem,
    Issue,
    NewsItem,
    SourceDate,
    SourceFind,
    WeekChoice,
)
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.rules.periodical_period import period_of
from rra.settings import load_settings

ROOT = Path(__file__).resolve().parents[2]
OWNER = "trial"


class Timed:
    """견주기에 든 시간을 잰다 — 부르는 것은 진짜 `PeriodicalComparer` 다."""

    def __init__(self, inner: PeriodicalComparer):
        self._inner, self.counts, self.seconds = inner, inner.counts, 0.0

    def __getattr__(self, name: str):
        async def call(*args):
            start = time.monotonic()
            try:
                return await getattr(self._inner, name)(*args)
            finally:
                self.seconds += time.monotonic() - start

        return call


class FileSource:
    """자료 파일에서 한 자료원의 것 — 갈래마다 그 갈래의 것만 준다."""

    def __init__(self, source: str, rows: list[dict]):
        self.id = source
        self._rows = rows
        self.lanes = tuple(dict.fromkeys(r["lane"] for r in rows))
        self._texts = {(r["title"], r.get("url", "")): r.get("text", "") for r in rows}

    async def find(self, lane, period, fields) -> SourceFind:
        return SourceFind(
            items=[_found(r) for r in self._rows if r["lane"] == lane], asked=[self.id]
        )

    async def read(self, item: NewsItem) -> str:
        return self._texts.get((item.title, item.url), "")


def _found(row: dict) -> FoundItem:
    day = str(row.get("date") or "")
    try:
        when = SourceDate(raw=day[:60], value=date.fromisoformat(day[:10]), precision="day")
    except ValueError:
        when = SourceDate(raw=day[:60])
    return FoundItem(
        source=row.get("source") or "trial",
        lane=row["lane"],
        title=row["title"][:1000],
        outlet=(row.get("outlet") or "")[:300],
        published=when,
        url=(row.get("url") or "")[:2000],
        text=row.get("text") or "",
    )


def desk(args: argparse.Namespace, rows: list[dict]) -> tuple[PeriodicalDesk, Timed | None]:
    out = Path(args.out)
    by_source: dict[str, list[dict]] = {}
    for row in rows:
        by_source.setdefault(row.get("source") or "trial", []).append(row)
    settings = load_settings()
    cfg = feature_config(settings, "periodicals", PeriodicalSettings)
    cfg = cfg.model_copy(
        update={
            "find": cfg.find.model_copy(update={"default_picks": args.picks}),
            "cover": cfg.cover.model_copy(update={"per_round": max(1, args.images)}),
            "monthly": cfg.monthly.model_copy(update={"enabled": True}),
            "compare": cfg.compare.model_copy(update={"enabled": args.compare}),
        }
    )
    folder = Path(settings.config_dir)
    covers = {
        "weekly": (folder / cfg.weekly.default_image).read_bytes(),
        "monthly": (folder / cfg.monthly.default_image).read_bytes(),
    }
    parts = SimpleNamespace(settings=settings, fake=args.fake)
    if args.fake:
        writer, painter = FakePeriodicalWriter(), FakeCoverPainter(covers["weekly"])
    else:
        # 하루 횟수·연결 상태 기록이 운영 폴더에 쌓이지 않게 결과 폴더를 데이터 폴더로 쓴다
        settings = settings.model_copy(update={"data_dir": str(out / "data")})
        parts = SimpleNamespace(
            settings=settings,
            fake=False,
            prompts=build_prompt_library(settings),
            ask=lambda stage: build_ask(settings, stage),
        )
        writer = _periodical_ai.writer(parts, cfg)
        painter = _periodical_ai.painter(parts, cfg) if args.images else None
    pages, printer, hwpx = FakePeriodicalPages(), FakePeriodicalPrinter(), FakePeriodicalHwpx()
    if args.pdf:
        pages, printer, hwpx = _periodical_parts.printing(
            SimpleNamespace(settings=settings, fake=False), cfg
        )
    comparer = _periodical_parts.comparer(parts, cfg)
    comparer = comparer and Timed(comparer)
    made = PeriodicalDesk(
        settings=cfg,
        store=MemoryPeriodicalStore(),
        sources={s: FileSource(s, r) for s, r in by_source.items()},
        writer=writer,
        painter=painter,
        pages=pages,
        printer=printer,
        hwpx=hwpx,
        default_covers=covers,
        runner=AsyncioTaskRunner(),
        clock=utc_stamp,
        today=lambda: args.day + timedelta(days=80),
        new_token=new_token,
        records=PeriodicalRecords(MemoryPeriodicalRecords(), utc_stamp),
        comparer=comparer,
    )
    return made, comparer


def _put_weeklies(made: PeriodicalDesk, folder: Path) -> int:
    """폴더의 주간 결과를 확정한 주간호로 — 쪽은 만들지 않는다. 같은 주가 둘이면 앞의 것."""
    found = [
        Issue.model_validate_json(p.read_text(encoding="utf-8"))
        for p in sorted(folder.rglob("issue.json"))
    ]
    store, n = made.store, 0
    for issue in sorted(found, key=lambda i: i.period.start):
        fresh = issue.model_copy(
            update={"status": "draft", "published": 0, "edition": 1, "number": None, "version": 1}
        )
        if issue.kind != "weekly" or not store.create(fresh)[1]:
            continue
        number = store.reserve_number(issue.id, "weekly")
        store.fix(fresh.model_copy(update={"number": number}), b"", base_version=1)
        n += 1
    return n


def _open(made: PeriodicalDesk, args: argparse.Namespace) -> Issue:
    issue, _ = made.open(OWNER, args.kind, args.day)
    if args.kind == "weekly":
        return issue
    used = _put_weeklies(made, args.weeklies) if args.weeklies else 0
    weeks = [WeekChoice(start=w.start, choice="find") for w in made.week_choices(issue)]
    print(f"확정한 주간호로 넣은 것 {used}건, 새로 찾을 주 {len(weeks)}주")
    return made.choose_weeks(OWNER, issue.id, base_version=issue.version, weeks=weeks)


async def trial(args: argparse.Namespace) -> int:
    rows = json.loads(Path(args.items).read_text(encoding="utf-8"))
    print(f"자료 {len(rows)}건, 글이 있는 것 {sum(bool(r.get('text')) for r in rows)}건")
    (made, comparer), out = desk(args, rows), Path(args.out)
    issue = _open(made, args)
    spending = Spending(limit_usd=args.limit_usd)
    kinds = ["find", *(["plan"] if args.kind == "monthly" else []), "write", "topics"]
    kinds += ["paint"] if args.images else []
    kinds += ["compare"] if comparer else []
    for kind in kinds:
        if kind == "write" and args.kind == "monthly":  # 첫 심층 주제와 기본 핵심으로
            now = made.get(issue.id)
            chosen = {"picks": now.plan.picks, "topic": now.plan.topics[0].id}
            made.choose_plan(OWNER, issue.id, base_version=now.version, **chosen)
        elif kind == "write" and args.lead:
            now = made.get(issue.id)
            lead = next((i.id for i in now.items if args.lead in i.title), "")
            if not lead:
                print("그런 제목의 소식이 없습니다.", file=sys.stderr)
                return 2
            picks = list(dict.fromkeys([lead, *now.picks]))
            made.pick(OWNER, issue.id, base_version=now.version, picks=picks, lead=lead)
        if kind == "paint":
            now = made.get(issue.id)
            at = min(max(args.topic, 1), len(now.cover.topics))
            change = CoverChange(topic=now.cover.topics[at - 1].id)
            made.set_cover(OWNER, issue.id, base_version=now.version, change=change)
        before, start = spending.spent_usd, time.monotonic()
        job = await made.do(OWNER, issue.id, Step(kind=kind), spending=spending)
        print(
            f"[{kind}] {job.status} · {time.monotonic() - start:.0f}초 · "
            f"글 비용 ${spending.spent_usd - before:.4f} · {job.message}"
        )
        for notice in job.notices:
            print(f"    알림: {notice}")
        _save(made, made.get(issue.id), out)
        if job.status != "done":
            return 1
    done = made.get(issue.id)
    pictures = sum(i.cost_usd or 0 for i in done.cover.images)
    print(
        f"모두 글 ${spending.spent_usd:.4f} + 그림 ${pictures:.4f}"
        f" (어림한 호출 {spending.estimated}번) — 결과 {out}"
    )
    if comparer:
        n = comparer.counts
        print(
            f"견주기: 물은 글 {n.asked} · 다름 {n.different} · 모름 {n.unknown} · "
            f"다시 씀 {n.rewritten} · 뺌 {n.dropped} · 묶음 {n.packs}"
            f"(끼운 글을 놓친 것 {n.distrusted}) · ${n.usd:.4f} · {comparer.seconds:.0f}초"
        )
    if args.pdf:
        (out / "issue.pdf").write_bytes(await made.pdf(done))
        (out / "issue.hwpx").write_bytes(await made.hwpx(done))
    for problem in (await made.check(done.id)).problems:
        print(f"    확정 전에 볼 것: [{problem.code}] {problem.label}")
    return 0


def _save(made: PeriodicalDesk, issue: Issue, out: Path) -> None:
    (out / "issue.json").write_text(issue.model_dump_json(indent=2), encoding="utf-8")
    for n, image in enumerate(issue.cover.images, 1):
        (out / f"cover-{n}.jpg").write_bytes(made.cover_image(issue, image.sha))


def main(argv: list[str] | None = None) -> int:
    ask = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ask.add_argument("--items", required=True)
    ask.add_argument("--out", required=True)
    ask.add_argument("--day", required=True, type=date.fromisoformat, help="그 주나 달의 아무 날")
    ask.add_argument("--kind", choices=("weekly", "monthly"), default="weekly")
    ask.add_argument("--weeklies", type=Path, help="주간 결과의 폴더 — 월간의 재료")
    ask.add_argument("--limit-usd", type=float, default=1.0)
    ask.add_argument("--picks", type=int, default=8)
    ask.add_argument("--lead", default="", help="핵심 기사로 정할 소식의 제목에 든 말")
    ask.add_argument("--images", type=int, default=0, choices=range(0, 5))
    ask.add_argument("--topic", type=int, default=1, help="그릴 표지 주제의 차례")
    ask.add_argument("--compare", action="store_true", help="쓴 글을 자료와 견준다")
    ask.add_argument("--pdf", action="store_true", help="PDF 와 한글 파일도 만든다")
    ask.add_argument("--fake", action="store_true", help="AI 를 부르지 않는다")
    args = ask.parse_args(argv)
    out = Path(args.out).resolve()
    if out.is_relative_to(ROOT):
        print("결과 폴더는 저장소 밖에 둡니다.", file=sys.stderr)
        return 2
    if out.exists() and any(out.iterdir()):
        print("결과 폴더가 비어 있지 않습니다. 새 폴더를 주십시오.", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)
    args.out, args.day = out, period_of(args.kind, args.day).start
    logging.basicConfig(level=logging.WARNING, format="%(name)s %(message)s")
    return asyncio.run(trial(args))


if __name__ == "__main__":
    raise SystemExit(main())
