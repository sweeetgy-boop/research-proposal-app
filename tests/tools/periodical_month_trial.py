"""월간 한 호를 사람 손 없이 끝까지 만들어 PDF 를 보는 시험 도구 (ADR 0152) — 사람이 손으로 부른다.

    .venv/bin/python tests/tools/periodical_month_trial.py --month 2026-11 \
        --data <시험 데이터 폴더> --out <결과 폴더> [--until write] [--fake [--print]]

앱의 평소 조립 그대로 자료를 찾고 AI 로 쓴다. 사람이 고를 자리(소식·핵심과 심층 주제·표지 주제·
연구·시사점)는 모두 규칙의 맨 앞 것을 고른 것으로 친다. AI 제안을 읽었다는 확인은 하지 않으므로
확정은 되지 않는다. 표지 그림은 그리지 않고 기본 그림을 쓴다.

- 같은 명령을 다시 부르면 끝낸 단계 다음부터 이어 간다. `--until <단계>` 는 그 단계까지만 하고,
  `--again <단계>` 는 그 단계부터 다시 한다. 단계는 `STEPS` 의 차례다.
- `--fake` 가 없으면 **실제 AI 와 자료원을 부르고 돈이 든다**. 키는 앱의 설정이 읽고 이 도구는 보지
  않는다. AI 하루 횟수도 시험 데이터 폴더에 세므로 운영의 횟수에는 더해지지 않는다.
- 호 하나의 비용(`--limit-usd`)이나 시간(`--limit-minutes`)이 상한에 닿으면 멈춘다. 처음 값은 설정의
  예약 실행 상한이고, 이어서 부른 것까지 모두 더해 센다. 상한을 올리는 것은 소유자가 정한다.
- 화면에는 건수·비용·시간·검사 결과만 찍는다. 글·제목·키·주소는 찍지 않는다. 결과 폴더에는 PDF 만.
- 두 폴더는 새 폴더이거나 이 도구의 표식이 있어야 한다. 운영 데이터와 저장소는 거절한다.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
import time
from collections import Counter
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from rra.adapters.periodicals.file_store import FilePeriodicalStore
from rra.adapters.runs.asyncio_runner import AsyncioTaskRunner
from rra.adapters.system import new_token, utc_stamp
from rra.application.ports.periodical_writer import Spending
from rra.application.services.periodical_desk import CoverChange, PeriodicalDesk, Step
from rra.compose_ext import _periodical_parts, periodicals
from rra.composition import build_ask, build_prompt_library
from rra.config_loader import feature_config, resolve_data_dir
from rra.domain.models.periodical import DEFAULT_COVER, Issue, Problem, WeekChoice
from rra.domain.models.periodical_settings import PeriodicalSettings
from rra.domain.rules import periodical_fields as fields
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules import periodical_layout as layout
from rra.domain.rules import periodical_research as research
from rra.settings import Settings, load_settings

ROOT = Path(__file__).resolve().parents[2]
OWNER = "trial"
STATE = "month-trial.json"
MARK = ".month-trial"  # 이 도구가 만든 폴더의 표식
REPOSITORY = (".git", "pyproject.toml")
APP_DATA = ("rra.sqlite", "auth", "runs", "periodicals", "backup", "deploy", "photos")
STEPS = (
    "find", "plan", "write", "topics", "studies", "pick_studies", "study_text", "implied",
    "pick_implied", "pdf", "check",
)  # fmt: skip
COLUMNS = {
    "넘침": ("overflow",),
    "숫자": ("number", "figure", "diagram_value", "condition", "compare_needed"),
    "출처": ("no_source", "unknown_source", "dropped_source", "foot"),
    "기간": ("week", "event_day", "ahead", "old"),
    "담당자 확인": ("unchecked", "name", "item_title"),
}


class Stopped(Exception):
    """까닭을 한 줄로 알리고 멈춘다 — 글이나 키가 든 말을 싣지 않는다."""


# ── 폴더 ─────────────────────────────────────────────────
def _inside(path: Path, folder: Path) -> bool:
    """맥의 디스크는 대소문자를 가리지 않는다 — 이름이 아니라 같은 폴더인지로 본다."""
    return path.is_relative_to(folder) or (
        folder.exists() and any(p.samefile(folder) for p in (path, *path.parents) if p.exists())
    )


def refused(path: Path, settings: Settings) -> str:
    """쓸 수 없는 폴더인 까닭. 써도 되면 빈칸. **허용한 곳만** 된다 — 비어 있거나 아직 없는 폴더,
    또는 이 도구의 표식이 있는 폴더. 그 위의 폴더가 저장소나 앱의 데이터여도 거절한다: 운영 앱은 이
    저장소와 다른 사본일 수 있어 정해 둔 경로로는 가릴 수 없다. 링크는 가리키는 곳으로 본다."""
    path = path.expanduser().resolve()
    above = (path, *path.parents)
    ours = {resolve_data_dir(settings, cwd=ROOT), resolve_data_dir(None, cwd=ROOT)}
    if any(_inside(path, d) or _inside(d, path) for d in ours):
        return "운영 데이터 폴더는 쓸 수 없습니다. 새 폴더를 주십시오."
    if any((p / mark).exists() for p in above for mark in REPOSITORY):
        return "저장소 안에는 둘 수 없습니다. 저장소 밖의 새 폴더를 주십시오."
    if any((p / mark).exists() for p in above for mark in APP_DATA if not (p / MARK).is_file()):
        return "앱의 데이터 폴더로 보입니다. 새 폴더를 주십시오."
    if path.exists() and not path.is_dir():
        return "폴더가 아닙니다."
    if path.exists() and any(path.iterdir()) and not (path / MARK).is_file():
        return "이 도구가 만들지 않은 폴더입니다. 새 폴더를 주십시오."
    return ""


def claim(folder: Path) -> None:
    """이 도구의 폴더라는 표식."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / MARK).write_text("정기 보고서 월간 시험 도구가 만든 폴더\n", encoding="utf-8")


class State:
    """어디까지 했는지와 든 시간·비용."""

    def __init__(self, folder: Path, month: str, fake: bool):
        self.path = folder / STATE
        self.data = {"month": month, "fake": fake, "done": [], "seconds": {}, "usd": {}}
        if self.path.exists():
            try:
                kept = json.loads(self.path.read_text(encoding="utf-8"))
                if kept.keys() != self.data.keys():
                    raise ValueError
            except ValueError:
                raise Stopped("시험 기록을 읽지 못했습니다. 새 데이터 폴더를 주십시오.") from None
            if (kept["month"], kept["fake"]) != (month, fake):
                raise Stopped("다른 달이나 다른 방식의 시험이 있는 데이터 폴더입니다.")
            self.data = kept

    @property
    def done(self) -> list[str]:
        return self.data["done"]

    @property
    def seconds(self) -> float:
        return sum(self.data["seconds"].values())

    def again(self, step: str) -> None:
        self.data["done"] = [s for s in self.done if STEPS.index(s) < STEPS.index(step)]
        self.save()

    def add(self, step: str, seconds: float, usd: float) -> None:
        for key, more in (("seconds", seconds), ("usd", usd)):
            self.data[key][step] = round(self.data[key].get(step, 0) + more, 6)
        self.save()

    def finish(self, step: str) -> None:
        self.done.append(step)
        self.save()

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.data, indent=2), encoding="utf-8")


# ── 조립 ─────────────────────────────────────────────────
def switched_on(cfg: PeriodicalSettings, usd: float | None, minutes: float | None):
    """설정 파일은 그대로 두고 이 시험에서만 새 모양의 월간을 켠다."""
    limits = {"max_cost_usd": usd, "limit_minutes": minutes}
    return cfg.model_copy(
        update={
            "enabled": True,
            "monthly": cfg.monthly.model_copy(update={"enabled": True}),
            "field_pages": cfg.field_pages.model_copy(
                update={"enabled": True, "for_new": True, "research": True}
            ),
            "schedule": cfg.schedule.model_copy(
                update={k: v for k, v in limits.items() if v is not None}
            ),
        }
    )


def assemble(settings: Settings, cfg: PeriodicalSettings, *, fake: bool, real_print: bool):
    folder = resolve_data_dir(settings)
    parts = SimpleNamespace(
        settings=settings,
        fake=fake,
        prompts=None if fake else build_prompt_library(settings),
        ask=lambda stage: build_ask(settings, stage),
        feature_config=lambda *_: cfg,
        data_dir=lambda key: folder / key,
        tasks=AsyncioTaskRunner(),
        clock=utc_stamp,
        new_token=new_token,
    )
    printing = None
    if real_print:
        printing = _periodical_parts.printing(SimpleNamespace(settings=settings, fake=False), cfg)
    # 이어 돌리려면 가짜 모드에서도 파일에 남아야 한다
    store = FilePeriodicalStore(folder / "periodicals")
    desk = periodicals.build(parts, store=store, printing=printing)
    if desk is None:
        raise Stopped("앱의 설정으로 AI 를 조립하지 못했습니다(키나 모델 설정).")
    return desk


# ── 단계 ─────────────────────────────────────────────────
class Trial:
    def __init__(self, desk: PeriodicalDesk, issue_id: str, state: State, out: Path, looks: bool):
        self.desk, self.id, self.state, self.out = desk, issue_id, state, out
        self.cfg = desk.settings
        self.failed = False
        self.looks = looks  # 진짜로 찍은 PDF 인가 — 가짜 인쇄기의 것은 읽어 볼 글이 없다

    @property
    def issue(self) -> Issue:
        return self.desk.get(self.id)

    async def run(self, until: str) -> None:
        for step in STEPS[: STEPS.index(until) + 1]:
            if step in self.state.done:
                continue
            left = self.cfg.schedule.limit_minutes * 60 - self.state.seconds
            if left <= 0:
                raise Stopped("시간 상한에 닿아 멈췄습니다.")
            before, start = self.issue.text_cost_usd, time.monotonic()
            said = ""
            try:
                async with asyncio.timeout(left):
                    said = await getattr(self, step)()
            except TimeoutError:
                raise Stopped("시간 상한에 닿아 멈췄습니다.") from None
            finally:
                spent, took = self.issue.text_cost_usd - before, time.monotonic() - start
                self.state.add(step, took, spent)
                print(f"[{step}] {said or '끝내지 못함'} · {took:.0f}초 · ${spent:.4f}", flush=True)
            self.state.finish(step)
            if self.issue.text_cost_usd >= self.cfg.schedule.max_cost_usd and step != until:
                print("비용 상한에 닿았습니다. 남은 단계 가운데 AI 를 부르는 것은 멈춥니다.")

    async def _job(self, kind: str, **more) -> str:
        left = self.cfg.schedule.max_cost_usd - self.issue.text_cost_usd
        if left <= 0:
            raise Stopped("비용 상한에 닿아 멈췄습니다.")
        job = await self.desk.do(
            OWNER, self.id, Step(kind, **more), spending=Spending(limit_usd=left)
        )
        if job.status != "done":
            raise Stopped(f"{kind} 단계를 끝내지 못했습니다: {job.message}")
        return f"알림 {len(job.notices)}건"

    async def find(self) -> str:
        issue = self.issue
        weeks = [WeekChoice(start=w.start, choice="find") for w in self.desk.week_choices(issue)]
        self.desk.choose_weeks(OWNER, self.id, base_version=issue.version, weeks=weeks)
        said = await self._job("find")
        issue = self.issue
        down = sum(bool(lane.failed) for lane in issue.lanes)
        if not issue.items:
            raise Stopped("소식을 한 건도 찾지 못했습니다.")
        own = Counter(i.field for i in issue.items if i.id in issue.picks)
        spread = "·".join(f"{f.label} {own[f.id]}" for f in fields.specs(self.cfg, issue))
        return (
            f"소식 {len(issue.items)}건, 고른 것 {len(issue.picks)}건({spread}), "
            f"답하지 않은 자료원이 있는 갈래 {down}개, {said}"
        )

    async def plan(self) -> str:
        said = await self._job("plan")
        issue = self.issue
        found = issue.plan
        if found is None or not found.topics:
            raise Stopped("심층 주제의 후보가 없습니다.")
        self.desk.choose_plan(
            OWNER, self.id, base_version=issue.version, picks=found.picks, topic=found.topics[0].id
        )
        return (
            f"핵심 후보 {len(found.highlights)}개 가운데 {len(found.picks)}개, "
            f"심층 주제 후보 {len(found.topics)}개 가운데 맨 앞, {said}"
        )

    async def write(self) -> str:
        some = self.issue.content is not None  # 쓰다 만 글은 모자란 묶음만 이어 쓴다
        said = "" if some and not flow.to_write(self.issue, self.cfg) else None
        if said is None:
            said = await self._job("write", fill=some)
        issue = self.issue
        pages = [p for p in issue.content.field_pages if p.title.text]
        left = len(flow.to_write(issue, self.cfg))
        return (
            f"분야 쪽 {len(pages)}/{len(issue.content.field_pages)}, 못 쓴 묶음 {left}개, "
            f"내린 글 {len(issue.lowered)}개, {said}"
        )

    async def topics(self) -> str:
        said = await self._job("topics")
        issue = self.issue
        found = issue.cover.topics
        change = CoverChange(topic=found[0].id if found else None, image=DEFAULT_COVER)
        self.desk.set_cover(OWNER, self.id, base_version=issue.version, change=change)
        return f"표지 주제 후보 {len(found)}개 가운데 맨 앞, 기본 그림, {said}"

    async def studies(self) -> str:
        said = await self._job("studies")
        seats = [v.seat for v in self.desk.seats(self.issue) if v.seat]
        rows = [c for s in seats for c in s.candidates]
        down = sum(len(s.failed) for s in seats)
        return (
            f"자리 {len(seats)}곳, 찾은 연구 {sum(s.found for s in seats)}건, 후보 {len(rows)}건, "
            f"자료원 실패 {down}번, {said}"
        )

    async def pick_studies(self) -> str:
        picks = self.desk.pick_first_studies(self.id)
        empty = sum(not n for n in picks.values())
        return f"규칙의 맨 앞 것으로 {sum(picks.values())}건, 칸을 뺀 자리 {empty}곳"

    async def study_text(self) -> str:
        if not any(v.seat and v.seat.picks for v in self.desk.seats(self.issue)):
            return "고른 연구가 없음"
        said = await self._job("study_text")
        boxes = [research.shown(b) for _, b in research.boxes(self.issue.content)]
        return f"찍히는 칸 {sum(map(bool, boxes))}개, 연구 {sum(map(len, boxes))}건, {said}"

    async def implied(self) -> str:
        said = await self._job("implied")
        found = self.desk.implied(self.issue)
        return f"시사점 후보 {len(found.found.rows) if found else 0}개, {said}"

    async def pick_implied(self) -> str:
        return f"규칙의 맨 앞 것으로 {self.desk.pick_first_implied(OWNER, self.id)}개"

    async def pdf(self) -> str:
        issue = self.issue
        made = await self.desk.pdf(issue)
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / f"{issue.id}.pdf").write_bytes(made)
        return f"PDF {len(made) // 1024} KB"

    async def check(self) -> str:
        issue = self.issue
        got = await self.desk.check(self.id)
        sheet = layout.sheet(issue, self.cfg)
        pages = printed(self.out / f"{issue.id}.pdf") if self.looks else []
        more = [
            *foot_problems(sheet, pages),
            *old_studies(issue),
        ]
        rows = table([*got.problems, *more], issue)
        for line in lines_of(rows):
            print(line)
        wrong = sum(n for row in rows.values() for k, n in row.items() if k != "담당자 확인")
        self.failed = wrong > 0
        return (
            f"{len(pages)}쪽, 고칠 것 {wrong}건, "
            f"담당자가 확인할 것 {sum(r['담당자 확인'] for r in rows.values())}건, "
            f"알림 {len(got.advice)}건"
        )


# ── 검사 ─────────────────────────────────────────────────
def printed(path: Path) -> list[str]:
    """PDF 의 쪽마다 글 — 빈칸을 뺀다."""
    import pymupdf

    with pymupdf.open(path) as doc:
        return ["".join(page.get_text().split()) for page in doc]


def foot_problems(sheet, pages: list[str]) -> list[Problem]:
    """본문이 단 출처가 그 쪽 아래에 번호와 함께 찍혔는가 — 찍힌 PDF 에서 본다."""
    out = []
    on = layout.cited_on(sheet.content)
    for page, ids in on.items():
        wanted = {sheet.numbers[i] for i in ids if i in sheet.numbers}
        feet = {f.number: "".join(f.text.split()) for f in sheet.feet.get(page, ())}
        missing = wanted - feet.keys()
        if pages:
            body = pages[page - 1] if page <= len(pages) else ""
            missing |= {n for n, text in feet.items() if text not in body}
        out += [Problem(code="foot", text="", slot=f"page.{page}") for _ in missing]
    return out


def old_studies(issue: Issue) -> list[Problem]:
    """실은 연구 가운데 기간을 벗어난 것."""
    period = issue.period
    late = {
        i.id for i in issue.studies if i.study and research.too_old(i.study, i.published, period)
    }
    return [
        Problem(code="old", text="", slot=slot)
        for slot, box in research.boxes(issue.content)
        for e in box.entries
        if e.item in late
    ]


def table(problems: list[Problem], issue: Issue) -> dict[int, Counter]:
    """쪽 → 검사 → 건수."""
    rows = {n: Counter() for n in range(1, fields.last_page(issue.content) + 1)}
    for p in problems:
        head, _, n = p.slot.partition(".")
        known = head == "page" and n.isdigit()
        page = int(n) if known else layout.page_of(issue.kind, issue.content, p.slot)
        name = next((k for k, codes in COLUMNS.items() if p.code in codes), "그 밖")
        rows.setdefault(page, Counter())[name] += 1
    return rows


def lines_of(rows: dict[int, Counter]) -> list[str]:
    names = [*COLUMNS, "그 밖"]
    return [
        " | ".join(["쪽", *names]),
        *(" | ".join([str(n), *(str(row[k]) for k in names)]) for n, row in sorted(rows.items())),
    ]


# ── 부르기 ───────────────────────────────────────────────
def _month(text: str) -> date:
    try:
        return date.fromisoformat(f"{text}-01")
    except ValueError:
        raise argparse.ArgumentTypeError("2026-11 처럼 적습니다") from None


def _amount(text: str) -> float:
    value = float(text)
    if not 0 < value <= 100_000:
        raise argparse.ArgumentTypeError("0보다 커야 합니다")
    return value


def arguments() -> argparse.ArgumentParser:
    ask = argparse.ArgumentParser(description=(__doc__ or "").split("\n")[0])
    ask.add_argument("--month", required=True, type=_month, help="2026-11")
    ask.add_argument("--data", required=True, type=Path, help="시험 데이터 폴더(운영 폴더는 거절)")
    ask.add_argument("--out", required=True, type=Path, help="PDF 를 둘 폴더")
    ask.add_argument("--limit-usd", type=_amount, help="호 하나의 비용 상한(없으면 설정의 값)")
    ask.add_argument("--limit-minutes", type=_amount, help="호 하나의 시간 상한(없으면 설정의 값)")
    ask.add_argument("--until", choices=STEPS, default=STEPS[-1], help="이 단계까지만")
    ask.add_argument("--again", choices=STEPS, help="이 단계부터 다시")
    ask.add_argument("--fake", action="store_true", help="AI 와 자료원을 부르지 않는다")
    ask.add_argument("--print", dest="real_print", action="store_true",
                     help="가짜 모드에서도 진짜로 찍는다(Chromium)")  # fmt: skip
    return ask


async def trial(args: argparse.Namespace, settings: Settings) -> int:
    state = State(args.data, f"{args.month:%Y-%m}", args.fake)
    if args.again:
        state.again(args.again)
    settings = settings.model_copy(update={"data_dir": str(args.data)})
    cfg = feature_config(settings, "periodicals", PeriodicalSettings)
    cfg = switched_on(cfg, args.limit_usd, args.limit_minutes)
    state.save()
    desk = assemble(settings, cfg, fake=args.fake, real_print=args.real_print)
    issue, _ = desk.open(OWNER, "monthly", args.month)
    if issue.layout != fields.STUDIED:
        raise Stopped("새 모양의 호가 아닙니다. 새 데이터 폴더를 주십시오.")
    run = Trial(desk, issue.id, state, args.out, not args.fake or args.real_print)
    limits = cfg.schedule
    print(f"상한 ${limits.max_cost_usd:g} · {limits.limit_minutes:g}분 · 고르기는 규칙의 맨 앞 것")
    try:
        await run.run(args.until)
    finally:
        now = desk.get(issue.id)
        print(
            f"모두 {state.seconds:.0f}초 · ${now.text_cost_usd:.4f} "
            f"(값을 모르는 호출 {now.unpriced_calls}번) · 끝낸 단계 {len(state.done)}/{len(STEPS)}"
        )
        await desk.aclose()
    return 1 if run.failed else 0


def main(argv: list[str] | None = None) -> int:
    """0 = 고칠 것 없음, 1 = 검사에서 고칠 것이 나옴, 2 = 멈춤."""
    args = arguments().parse_args(argv)
    # 바깥 라이브러리의 기록에는 주소와 키가 들 수 있다 — 앱의 정기 보고서 기록만 본다
    handler = logging.StreamHandler()
    handler.addFilter(logging.Filter("rra.periodical"))
    logging.basicConfig(level=logging.WARNING, format="%(name)s %(message)s", handlers=[handler])
    try:
        settings = load_settings()
        for folder in (args.data, args.out):
            if why := refused(folder, settings):
                raise Stopped(why)
        args.data, args.out = (p.expanduser().resolve() for p in (args.data, args.out))
        if _inside(args.out, args.data) or _inside(args.data, args.out):
            raise Stopped("데이터 폴더와 결과 폴더는 따로 두어야 합니다.")
        for folder in (args.data, args.out):  # 둘 다 살핀 뒤에야 처음 쓴다
            claim(folder)
        return asyncio.run(trial(args, settings))
    except Stopped as e:
        print(e, file=sys.stderr)
    except Exception as e:  # 오류의 글에 보고서 글이나 주소가 들 수 있다 — 갈래만 찍는다
        print(f"예상하지 못한 오류로 멈췄습니다: {type(e).__name__}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
