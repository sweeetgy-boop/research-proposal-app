#!/usr/bin/env python3
"""CI 의 긴 시험 묶음을 실행 시간으로 나누고, 빠진 시험이 없는지 센다 (ADR 0121·0141).

묶음은 둘이다(`--suite`): `api` = tests/entrypoints(pytest, 두 조각, 기본값),
`web` = web/e2e(Playwright, 세 조각). 표준 라이브러리만 쓴다(시스템 python3 로 돈다).
ci.yml 의 job `backend-api-1·2`·`backend-api-count`, `web-e2e-1·2·3`·`web-e2e-count` 가 쓴다.

    python3 tools/ci_split.py files --part 1              # 조각 1 이 돌릴 시험 파일(한 줄에 하나)
    python3 tools/ci_split.py plan --suite web            # 조각마다 파일 수·예상 시간
    python3 tools/ci_split.py count --collected <글> <junit 1> <junit 2>…  # 돌린 수의 합 = 모은 수?
    python3 tools/ci_split.py durations <junit>…          # 시간 표 다시 만들기

종료 코드: 0 = 통과, 1 = 시험 수가 어긋남, 2 = 할 수 없음(표·결과 파일을 읽을 수 없음, 빈 조각).
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from xml.etree import ElementTree  # noqa: S405 — 같은 CI 의 시험 도구가 쓴 파일만 읽는다

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Suite:
    """나눠 돌리는 시험 묶음 하나. 파일 이름은 `cwd`(시험을 돌리는 폴더) 기준 경로다."""

    cwd: str
    folder: str
    patterns: tuple[str, ...]  # 시험 도구가 스스로 모으는 파일 이름의 꼴
    table: str  # 저장소 기준
    parts: int
    playwright: bool = False


SUITES = {
    "api": Suite(
        ".", "tests/entrypoints", ("test_*.py", "*_test.py"), "tests/ci_durations.json", 2
    ),
    "web": Suite("web", "e2e", ("*.spec.ts", "*.test.ts"), "tests/ci_durations_web.json", 3, True),
}
API = SUITES["api"]


class SplitError(Exception):
    """나누거나 셀 수 없음 — 조용히 넘어가지 않고 종료 코드 2."""


# ── 나누기 (순수 함수) ───────────────────────────────────────────────────────
def weights(files: Iterable[str], table: Mapping[str, float]) -> dict[str, float]:
    """파일마다 예상 초. 표에 없는 새 파일은 표에 있는 파일들의 평균, 지운 파일의 줄은 무시."""
    files = sorted(set(files))
    known = [table[f] for f in files if f in table]
    mean = sum(known) / len(known) if known else 1.0
    return {f: table.get(f, mean) for f in files}


def split(files: Iterable[str], table: Mapping[str, float], parts: int) -> list[list[str]]:
    """긴 파일부터 지금까지 덜 찬 조각에 넣는다. 같은 입력이면 순서와 관계없이 같은 결과."""
    cost = weights(files, table)
    out: list[list[str]] = [[] for _ in range(parts)]
    load = [0.0] * parts
    for name in sorted(cost, key=lambda f: (-cost[f], f)):
        i = min(range(parts), key=lambda n: (load[n], len(out[n]), n))
        out[i].append(name)
        load[i] += cost[name]
    return [sorted(part) for part in out]


def level(results: Sequence[Mapping[str, float]], rounds: int = 50) -> dict[str, float]:
    """결과(러너 하나에서 잰 파일별 초) 여럿 → 파일마다 러너 빠르기를 뺀 초.

    GitHub 러너는 1.5배 넘게 빠르기가 다르다. 겹치는 파일로 러너마다의 배율을 맞춘 뒤 평균한다.
    겹치는 파일이 없는 결과(CI 실행 하나의 두 조각)끼리는 배율을 알 수 없어 잰 값 그대로다.
    """
    results = [r for r in results if sum(r.values()) > 0]
    if not results:
        return {}
    speed = [1.0] * len(results)
    cost: dict[str, float] = {}
    for _ in range(rounds):
        seen: dict[str, list[float]] = {}
        for r, s in zip(results, speed, strict=True):
            for name, sec in r.items():
                seen.setdefault(name, []).append(sec / s)
        cost = {name: sum(v) / len(v) for name, v in seen.items()}
        speed = [sum(r.values()) / sum(cost[f] for f in r) for r in results]
        mean = sum(speed) / len(speed)
        speed = [s / mean for s in speed]
    return cost


# ── 세기 (순수 함수) ─────────────────────────────────────────────────────────
def module_of(path: str) -> str:
    """pytest 가 junit classname 앞부분에 쓰는 꼴 — tests/a/test_b.py → tests.a.test_b."""
    return path.removesuffix(".py").replace("/", ".")


def names_in_junit(files: Iterable[str], suite: Suite) -> dict[str, str]:
    """junit classname 에 쓰이는 이름 → 시험 파일. Playwright 는 시험 폴더 기준 경로를 적는다."""
    if suite.playwright:
        return {f.removeprefix(f"{suite.folder}/"): f for f in files}
    return {module_of(f): f for f in files}


def file_of(classname: str, modules: Mapping[str, str]) -> str | None:
    """junit classname(모듈[.클래스…]) → 시험 파일. 모르는 모듈이면 None."""
    names = classname.split(".")
    for end in range(len(names), 0, -1):
        found = modules.get(".".join(names[:end]))
        if found is not None:
            return found
    return None


def parse_collected(text: str) -> Counter[str]:
    """`pytest --collect-only -q` 의 글 → 파일마다 시험 수. 끝 줄의 합계와 다르면 거절."""
    counts = Counter(
        line.split("::", 1)[0] for line in text.splitlines() if re.match(r"\S+\.py::", line)
    )
    total = re.search(r"^(\d+) tests? collected\b", text, re.MULTILINE)
    if total is None:
        raise SplitError("모은 시험 수를 읽지 못했다(끝 줄 'n tests collected' 없음)")
    if int(total.group(1)) != counts.total() or not counts:
        raise SplitError(f"모은 시험 목록 {counts.total()}줄과 합계 {total.group(1)}이 다르다")
    return counts


def parse_listed(text: str, folder: str) -> Counter[str]:
    """`playwright test --list` 의 글 → 파일마다 시험 수. 끝 줄의 합계와 다르면 거절."""
    rows = re.findall(r"^ +(?:\[[^\]]+\] › )?(\S+?):\d+:\d+ › ", text, re.MULTILINE)
    counts = Counter(f"{folder}/{name}" for name in rows)
    total = re.search(r"^Total: (\d+) tests? in (\d+) files?$", text, re.MULTILINE)
    if total is None:
        raise SplitError("모은 시험 수를 읽지 못했다(끝 줄 'Total: n tests in m files' 없음)")
    if (int(total[1]), int(total[2])) != (counts.total(), len(counts)) or not counts:
        raise SplitError(f"모은 시험 목록 {counts.total()}줄과 끝 줄 '{total[0]}' 이 다르다")
    return counts


def compare(collected: Mapping[str, int], ran: Sequence[Mapping[str, int]]) -> list[str]:
    """어긋난 점의 목록(비면 통과). 파일마다도 본다 — 빠짐과 겹침이 서로 지우지 못하게."""
    totals = [sum(part.values()) for part in ran]
    problems = [f"조각 {n}: 돌린 시험 0건" for n, total in enumerate(totals, 1) if not total]
    summed: Counter[str] = Counter()
    for part in ran:
        summed.update(part)
    want, got = sum(collected.values()), summed.total()
    if want != got:
        problems.append(f"합계: 모은 시험 {want}건, {len(ran)}조각이 돌린 시험 {got}건")
    for name in sorted(set(collected) | set(summed)):
        if collected.get(name, 0) != summed[name]:
            problems.append(f"{name}: 모은 {collected.get(name, 0)}건, 돌린 {summed[name]}건")
    return problems


# ── 파일 읽기 ────────────────────────────────────────────────────────────────
def test_files(root: Path, suite: Suite = API) -> list[str]:
    """시험 도구가 모으는 꼴의 시험 파일 — `suite.cwd` 기준 경로."""
    cwd = root / suite.cwd
    found = {p for pattern in suite.patterns for p in (cwd / suite.folder).rglob(pattern)}
    if not found:
        raise SplitError(f"{suite.folder} 에 시험 파일이 없다")
    return sorted(p.relative_to(cwd).as_posix() for p in found)


def read_table(root: Path, suite: Suite = API) -> dict[str, float]:
    name_of_table = suite.table
    try:
        raw = json.loads((root / name_of_table).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SplitError(f"시간 표 {name_of_table} 을 읽지 못했다: {e}") from e
    if not isinstance(raw, dict):
        raise SplitError(f"시간 표 {name_of_table}: 파일 → 초 꼴이 아니다")
    for name, sec in raw.items():
        ok = isinstance(sec, int | float) and not isinstance(sec, bool)
        if not ok or not math.isfinite(sec) or sec < 0:
            raise SplitError(f"시간 표 {name_of_table}: {name} 의 값이 0 이상의 초가 아니다")
    return raw


def read_junit(path: Path) -> list[tuple[str, float, str]]:
    """돌린 시험마다 (classname, 초, 결과). 파일째 건너뛴 것은 모을 때도 세지 않으므로 뺀다."""
    try:
        root = ElementTree.parse(path).getroot()  # noqa: S314 — 같은 CI 의 시험 도구가 쓴 파일
    except (OSError, ElementTree.ParseError) as e:
        raise SplitError(f"결과 파일을 읽지 못했다: {path}: {e}") from e
    out = []
    for case in root.iter("testcase"):
        skipped = case.find("skipped")
        if skipped is not None and skipped.get("message") == "collection skipped":
            print(f"파일째 건너뜀(세지 않음): {case.get('name')}")
            continue
        if case.find("failure") is not None or case.find("error") is not None:
            result = "실패"
        elif skipped is not None:
            result = "xfail" if skipped.get("type") == "pytest.xfail" else "건너뜀"
        else:
            result = "통과"
        out.append((case.get("classname") or "", float(case.get("time") or 0), result))
    return out


# ── 명령 ────────────────────────────────────────────────────────────────────
def cmd_files(root: Path, suite: Suite, part: int) -> int:
    if part > suite.parts:
        raise SplitError(f"조각은 {suite.parts}개다(받은 번호 {part})")
    chosen = split(test_files(root, suite), read_table(root, suite), suite.parts)[part - 1]
    if not chosen:  # 빈 목록을 시험 도구에 주면 전체를 돌린다 — 여기서 멈춘다
        raise SplitError(f"조각 {part} 이 비었다")
    print("\n".join(chosen))
    return 0


def cmd_plan(root: Path, suite: Suite) -> int:
    files, table = test_files(root, suite), read_table(root, suite)
    cost = weights(files, table)
    for n, part in enumerate(split(files, table, suite.parts), 1):
        longest = max(part, key=lambda f: cost[f], default="-")
        print(
            f"조각 {n}: 파일 {len(part)}개, 예상 {sum(cost[f] for f in part):.1f}초,"
            f" 가장 긴 파일 {longest} {cost.get(longest, 0):.1f}초"
        )
    new = [f for f in files if f not in table]
    gone = sorted(set(table) - set(files))
    print(f"표에 없는 새 파일 {len(new)}개(평균으로 배분), 지운 파일 {len(gone)}개(무시)")
    for name in new:
        print(f"  새 파일: {name}")
    return 0


def cmd_count(suite: Suite, collected_path: Path, junit: Sequence[Path]) -> int:
    if len(junit) != suite.parts:
        raise SplitError(f"결과 파일이 {suite.parts}개여야 한다(받은 것 {len(junit)}개)")
    try:
        text = collected_path.read_text(encoding="utf-8")
    except OSError as e:
        raise SplitError(f"모은 시험 목록을 읽지 못했다: {e}") from e
    collected = parse_listed(text, suite.folder) if suite.playwright else parse_collected(text)
    modules = names_in_junit(collected, suite)
    ran = []
    for n, path in enumerate(junit, 1):
        cases = read_junit(path)
        ran.append(
            Counter(file_of(name, modules) or f"(모으지 않은) {name}" for name, _, _ in cases)
        )
        kinds = Counter(result for _, _, result in cases)
        detail = ", ".join(f"{k} {kinds[k]}" for k in ("통과", "건너뜀", "xfail", "실패"))
        print(f"조각 {n}: {len(cases)}건 ({detail})")
    print(f"합 {sum(part.total() for part in ran)}건, 나누지 않고 모은 시험 {collected.total()}건")
    problems = compare(collected, ran)
    for line in problems:
        print(f"어긋남 — {line}", file=sys.stderr)
    return 1 if problems else 0


def cmd_durations(root: Path, suite: Suite, junit: Sequence[Path]) -> int:
    files = test_files(root, suite)
    modules = names_in_junit(files, suite)
    results: list[dict[str, float]] = []
    for path in junit:
        one: dict[str, float] = {}
        for classname, sec, _ in read_junit(path):
            name = file_of(classname, modules)
            if name is not None:
                one[name] = one.get(name, 0.0) + sec
        results.append(one)
    seconds = level(results)
    if not seconds:
        raise SplitError("결과 파일에 이 저장소의 시험이 없다")
    try:
        old = read_table(root, suite)
    except SplitError:
        old = {}
    measured = {f: round(sec, 1) for f, sec in seconds.items()}
    table = {f: {**old, **measured}[f] for f in files if f in measured or f in old}
    for name in files:
        if name not in seconds:
            print(f"결과에 없음({'옛 값을 둔다' if name in old else '표에 넣지 않는다'}): {name}")
    text = json.dumps(table, ensure_ascii=False, indent=2) + "\n"
    (root / suite.table).write_text(text, encoding="utf-8")
    print(f"{suite.table}: 파일 {len(table)}개, 합 {sum(table.values()):.1f}초")
    return 0


def main(argv: Sequence[str] | None = None, root: Path = ROOT) -> int:
    parser = argparse.ArgumentParser(description="CI 시험 나누기·세기 (ADR 0121·0141)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    files = sub.add_parser("files", help="조각이 돌릴 시험 파일")
    files.add_argument("--part", type=int, required=True, choices=(1, 2, 3))
    plan = sub.add_parser("plan", help="조각마다 파일 수·예상 시간")
    count = sub.add_parser("count", help="돌린 시험 수의 합 = 모은 시험 수")
    count.add_argument("--collected", type=Path, required=True)
    count.add_argument("junit", type=Path, nargs="+")
    durations = sub.add_parser("durations", help="시간 표 다시 만들기")
    durations.add_argument("junit", type=Path, nargs="+")
    for command in (files, plan, count, durations):
        command.add_argument("--suite", choices=sorted(SUITES), default="api")
    args = parser.parse_args(argv)
    suite = SUITES[args.suite]
    try:
        if args.cmd == "files":
            return cmd_files(root, suite, args.part)
        if args.cmd == "plan":
            return cmd_plan(root, suite)
        if args.cmd == "count":
            return cmd_count(suite, args.collected, args.junit)
        return cmd_durations(root, suite, args.junit)
    except SplitError as e:
        print(f"ci_split: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
