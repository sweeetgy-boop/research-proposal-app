"""CI 시험 나누기·세기(ADR 0121 API · ADR 0141 화면) — tools/ci_split.py 와 ci.yml 의 짜임.

ci.yml 의 run 글은 읽어서 GitHub 와 같은 방식(bash -eo pipefail)으로 실제로 돌린다.
가상 환경의 파이썬 자리에는 받은 인자를 적거나 정해진 글을 내는 가짜를 둔다.
"""

from __future__ import annotations

import fnmatch
import importlib.util
import json
import os
import random
import shutil
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "ci_split.py"
CI = ROOT / ".github" / "workflows" / "ci.yml"
PART_JOBS = ("backend-api-1", "backend-api-2")
COUNT_JOB = "backend-api-count"
WEB_PARTS = ("web-e2e-1", "web-e2e-2", "web-e2e-3")
WEB_COUNT = "web-e2e-count"


def _load():
    spec = importlib.util.spec_from_file_location("ci_split", TOOL)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


cs = _load()


# ── 나누기 ──────────────────────────────────────────────────────────────────
def _load_of(part, cost):
    return sum(cost[f] for f in part)


def test_split_covers_every_file_exactly_once_and_ignores_input_order():
    rng = random.Random(7)
    files = [f"tests/entrypoints/test_{i}.py" for i in range(101)]
    table = {f: rng.uniform(0, 90) for f in files[:90]} | {"tests/entrypoints/test_gone.py": 500.0}
    parts = cs.split(files, table, 2)
    assert sorted(parts[0] + parts[1]) == sorted(files)
    shuffled = files[:]
    rng.shuffle(shuffled)
    reordered = dict(sorted(table.items(), reverse=True))
    assert cs.split(shuffled, reordered, 2) == parts


def test_split_balances_by_time_not_by_file_count():
    table = {"long": 100.0} | {f"s{i:02}": 10.0 for i in range(10)}
    parts = cs.split(table, table, 2)
    assert sorted(len(p) for p in parts) == [1, 10]
    assert [_load_of(p, table) for p in parts] == [100.0, 100.0]


def test_split_puts_the_longest_first():
    """짧은 것부터 넣으면 [1·2·9]처럼 기운다 — 긴 것부터 덜 찬 쪽에."""
    table = {"a": 1.0, "b": 2.0, "c": 3.0, "d": 6.0}
    assert [_load_of(p, table) for p in cs.split(table, table, 2)] == [6.0, 6.0]


def test_new_files_weigh_the_average_and_removed_files_do_not_count():
    table = {"a": 10.0, "b": 30.0, "gone": 1000.0}
    assert cs.weights(["a", "b", "new"], table) == {"a": 10.0, "b": 30.0, "new": 20.0}
    assert cs.weights(["x", "y"], {}) == {"x": 1.0, "y": 1.0}


@pytest.mark.parametrize("name", ["api", "web"])
def test_repository_split_is_complete_and_balanced(name: str):
    suite = cs.SUITES[name]
    files = cs.test_files(ROOT, suite)
    table = cs.read_table(ROOT, suite)
    parts = cs.split(files, table, suite.parts)
    assert len(parts) == suite.parts and sorted(f for p in parts for f in p) == files
    known = {"api": "tests/entrypoints/ui/test_app.py", "web": "e2e/flow.spec.ts"}
    assert known[name] in files  # 아래 폴더도
    cost = cs.weights(files, table)
    loads = [_load_of(p, cost) for p in parts]
    # 한 파일이 조각 하나 몫을 넘지 않는 한 거의 같다 — 넘으면 그 파일을 봐야 한다(ADR 0121).
    assert max(loads) - min(loads) <= 0.05 * sum(loads)


# ── 명령 (임시 저장소) ───────────────────────────────────────────────────────
@pytest.fixture
def repo(tmp_path: Path) -> Path:
    base = tmp_path / "repo"
    (base / "tests/entrypoints/ui").mkdir(parents=True)
    for name in ("test_a.py", "test_b.py", "ui/test_c.py", "ui/helper.py"):
        (base / "tests/entrypoints" / name).write_text("", encoding="utf-8")
    _table(base, {"tests/entrypoints/test_a.py": 5, "tests/entrypoints/test_b.py": 3.5})
    return base


def _table(base: Path, value) -> None:
    text = value if isinstance(value, str) else json.dumps(value)
    (base / cs.API.table).write_text(text, encoding="utf-8")


def test_files_command_lists_each_part(repo: Path, capsys):
    listed = []
    for part in ("1", "2"):
        assert cs.main(["files", "--part", part], root=repo) == 0
        listed += capsys.readouterr().out.split()
    assert sorted(listed) == [
        "tests/entrypoints/test_a.py",
        "tests/entrypoints/test_b.py",
        "tests/entrypoints/ui/test_c.py",
    ]


@pytest.mark.parametrize("bad", ["", "[]", '{"a": "3"}', '{"a": -1}', '{"a": NaN}', '{"a": true}'])
def test_unreadable_table_stops(repo: Path, bad: str, capsys):
    _table(repo, bad)
    assert cs.main(["files", "--part", "1"], root=repo) == 2
    assert capsys.readouterr().out == ""


def test_missing_table_and_empty_part_stop(repo: Path, capsys):
    """빈 목록을 pytest 에 주면 전체를 돌린다 — 도구가 멈춰야 한다."""
    for name in ("test_b.py", "ui/test_c.py"):
        (repo / "tests/entrypoints" / name).unlink()
    assert cs.main(["files", "--part", "1"], root=repo) == 0
    assert cs.main(["files", "--part", "2"], root=repo) == 2
    (repo / cs.API.table).unlink()
    assert cs.main(["files", "--part", "1"], root=repo) == 2


# ── 세기 ────────────────────────────────────────────────────────────────────
COLLECTED = """tests/entrypoints/test_a.py::test_one
tests/entrypoints/test_a.py::TestBox::test_two[a::b c]
tests/entrypoints/test_b.py::test_three
tests/entrypoints/ui/test_c.py::test_four

4 tests collected in 0.10s
"""
CASES = {
    1: [("tests.entrypoints.test_a", ""), ("tests.entrypoints.test_a.TestBox", "")],
    2: [
        ("tests.entrypoints.test_b", '<skipped type="pytest.skip" message="키 없음"/>'),
        ("tests.entrypoints.ui.test_c", '<skipped type="pytest.xfail" message=""/>'),
    ],
}
COLLECT_SKIP = ("", '<skipped type="pytest.skip" message="collection skipped">x</skipped>')


def _junit(path: Path, cases, sec: float = 1.5) -> Path:
    body = "".join(
        f'<testcase classname="{c}" name="t" time="{sec}">{x}</testcase>' for c, x in cases
    )
    path.write_text(f"<testsuites><testsuite>{body}</testsuite></testsuites>", encoding="utf-8")
    return path


def _count(tmp: Path, one, two, collected: str = COLLECTED) -> int:
    listing = tmp / "collected.txt"
    listing.write_text(collected, encoding="utf-8")
    a, b = _junit(tmp / "1.xml", one), _junit(tmp / "2.xml", two)
    return cs.main(["count", "--collected", str(listing), str(a), str(b)])


def test_count_passes_when_the_sum_matches(tmp_path: Path, capsys):
    assert _count(tmp_path, CASES[1], CASES[2]) == 0
    out = capsys.readouterr().out
    assert "조각 1: 2건 (통과 2, 건너뜀 0, xfail 0, 실패 0)" in out
    assert "조각 2: 2건 (통과 0, 건너뜀 1, xfail 1, 실패 0)" in out
    assert "합 4건, 나누지 않고 모은 시험 4건" in out


def test_count_fails_when_one_test_is_missing(tmp_path: Path, capsys):
    assert _count(tmp_path, CASES[1], CASES[2][:1]) == 1
    err = capsys.readouterr().err
    assert "모은 시험 4건, 2조각이 돌린 시험 3건" in err
    assert "tests/entrypoints/ui/test_c.py: 모은 1건, 돌린 0건" in err


def test_count_fails_when_a_missing_and_a_doubled_test_cancel_out(tmp_path: Path, capsys):
    assert _count(tmp_path, CASES[1], [CASES[2][0], CASES[2][0]]) == 1
    assert "합계:" not in capsys.readouterr().err  # 합은 같다 — 파일마다 봐서 잡는다


def test_count_fails_on_an_extra_or_unknown_test(tmp_path: Path):
    assert _count(tmp_path, CASES[1] + CASES[1][:1], CASES[2]) == 1
    assert _count(tmp_path, CASES[1] + [("tests.entrypoints.test_abc", "")], CASES[2]) == 1


def test_count_fails_when_a_part_ran_nothing(tmp_path: Path, capsys):
    assert _count(tmp_path, CASES[1] + CASES[2], []) == 1
    assert "조각 2: 돌린 시험 0건" in capsys.readouterr().err


def test_count_does_not_count_a_file_skipped_at_collection(tmp_path: Path):
    """파일째 건너뛴 것은 모을 때도 시험이 0건이다 — 결과 쪽의 한 줄을 시험으로 세지 않는다."""
    assert _count(tmp_path, CASES[1] + [COLLECT_SKIP], CASES[2]) == 0
    assert _count(tmp_path, CASES[1], [COLLECT_SKIP]) == 1


def test_count_stops_without_results_or_with_a_broken_listing(tmp_path: Path):
    assert _count(tmp_path, CASES[1], CASES[2]) == 0
    base = ["count", "--collected", str(tmp_path / "collected.txt")]
    one, two = str(tmp_path / "1.xml"), str(tmp_path / "2.xml")
    assert cs.main([*base, one]) == 2
    assert cs.main([*base, one, str(tmp_path / "none.xml")]) == 2
    (tmp_path / "2.xml").write_text("<testsuites>", encoding="utf-8")
    assert cs.main([*base, one, two]) == 2
    for broken in ("", COLLECTED.replace("4 tests", "5 tests"), "0 tests collected in 0.1s\n"):
        assert _count(tmp_path, CASES[1], CASES[2], collected=broken) == 2


def test_count_agrees_with_real_pytest_output(tmp_path: Path):
    """진짜 pytest 의 목록·junit 꼴 — 클래스·매개변수·건너뜀·xfail·파일째 건너뜀."""
    base = tmp_path / "tests" / "entrypoints"
    base.mkdir(parents=True)
    (base / "test_a.py").write_text(
        "import pytest\n"
        "@pytest.mark.parametrize('v', ['가 b', 'x::y', 'z.py::q'])\n"
        "def test_p(v): pass\n"
        "class TestK:\n    def test_m(self): pytest.skip('s')\n",
        encoding="utf-8",
    )
    (base / "test_b.py").write_text(
        "import pytest\n@pytest.mark.xfail\ndef test_x(): assert False\n", encoding="utf-8"
    )
    (base / "test_c.py").write_text(
        "import pytest\npytest.importorskip('no_such_module_here')\ndef test_n(): pass\n",
        encoding="utf-8",
    )
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}

    def run(*args: str) -> str:
        cmd = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *args]
        done = subprocess.run(  # noqa: S603
            cmd, cwd=tmp_path, env=env, capture_output=True, text=True, check=False
        )
        assert done.returncode == 0, done.stdout + done.stderr
        return done.stdout

    (tmp_path / "all.txt").write_text(run("--collect-only", "tests/entrypoints"), encoding="utf-8")
    run("--junitxml=1.xml", "tests/entrypoints/test_a.py", "tests/entrypoints/test_c.py")
    run("--junitxml=2.xml", "tests/entrypoints/test_b.py")
    args = ["count", "--collected", str(tmp_path / "all.txt")]
    assert cs.main([*args, str(tmp_path / "1.xml"), str(tmp_path / "2.xml")]) == 0
    assert cs.main([*args, str(tmp_path / "1.xml"), str(tmp_path / "1.xml")]) == 1


# ── 화면 시험(Playwright) ───────────────────────────────────────────────────
LISTED = """Listing tests:
  [chromium] › budget.spec.ts:12:1 › 한 시험 › e2e/x.spec.ts:1:1 › 제목 속 글
  [chromium] › budget.spec.ts:30:3 › 묶음 › 두 시험
  [editor] › editor.spec.ts:8:1 › 편집
  [chromium] › sub/flow.spec.ts:8:1 › 흐름
Total: 4 tests in 3 files
"""
BUDGET, EDITOR, FLOW = ("budget.spec.ts", ""), ("editor.spec.ts", ""), ("sub/flow.spec.ts", "")


def _web_count(tmp: Path, *ran, listed: str = LISTED) -> int:
    listing = tmp / "listed.txt"
    listing.write_text(listed, encoding="utf-8")
    files = [str(_junit(tmp / f"{n}.xml", cases)) for n, cases in enumerate(ran, 1)]
    return cs.main(["count", "--suite", "web", "--collected", str(listing), *files])


def test_web_count_passes_and_shows_skips(tmp_path: Path, capsys):
    skipped = (FLOW[0], "<skipped/>")
    assert _web_count(tmp_path, [BUDGET, BUDGET], [EDITOR], [skipped]) == 0
    out = capsys.readouterr().out
    assert "조각 3: 1건 (통과 0, 건너뜀 1, xfail 0, 실패 0)" in out
    assert "합 4건, 나누지 않고 모은 시험 4건" in out


def test_web_count_fails_on_missing_doubled_or_empty(tmp_path: Path, capsys):
    assert _web_count(tmp_path, [BUDGET], [EDITOR], [FLOW]) == 1
    assert "e2e/budget.spec.ts: 모은 2건, 돌린 1건" in capsys.readouterr().err
    assert _web_count(tmp_path, [BUDGET, BUDGET], [EDITOR], [EDITOR]) == 1  # 합은 같다
    assert _web_count(tmp_path, [BUDGET, BUDGET], [EDITOR, FLOW], []) == 1
    assert _web_count(tmp_path, [BUDGET, BUDGET], [EDITOR, FLOW]) == 2  # 결과 파일 하나가 없다


def test_web_count_refuses_a_broken_listing(tmp_path: Path):
    ran = ([BUDGET, BUDGET], [EDITOR], [FLOW])
    for broken in (
        "",
        LISTED.replace("4 tests", "5 tests"),
        LISTED.replace("3 files", "2 files"),
        "Listing tests:\nTotal: 0 tests in 0 files\n",
    ):
        assert _web_count(tmp_path, *ran, listed=broken) == 2


def test_part_number_must_exist():
    assert cs.main(["files", "--part", "3"], root=ROOT) == 2


# ── 시간 표 다시 만들기 ─────────────────────────────────────────────────────
def test_durations_sums_per_file_keeps_unmeasured_and_drops_removed(repo: Path, tmp_path: Path):
    _table(repo, {"tests/entrypoints/test_b.py": 3.5, "tests/entrypoints/test_gone.py": 9})
    one = _junit(tmp_path / "1.xml", CASES[1], sec=1.26)
    two = _junit(tmp_path / "2.xml", [("tests.entrypoints.ui.test_c", "")], sec=0.5)
    assert cs.main(["durations", str(one), str(two)], root=repo) == 0
    assert json.loads((repo / cs.API.table).read_text(encoding="utf-8")) == {
        "tests/entrypoints/test_a.py": 2.5,
        "tests/entrypoints/test_b.py": 3.5,
        "tests/entrypoints/ui/test_c.py": 0.5,
    }


def test_level_removes_the_speed_of_each_runner():
    """실행 1 의 둘째 러너가 1.5배, 실행 2 의 첫 러너가 2배 느려도 파일의 비율은 그대로다."""
    true = {"a": 10.0, "b": 20.0, "c": 30.0, "d": 40.0}

    def on(files, slow):
        return {f: true[f] * slow for f in files}

    got = cs.level([on("ab", 1), on("cd", 1.5), on("ac", 2), on("bd", 1)])
    assert [round(got[f] / got["a"], 3) for f in "abcd"] == [1, 2, 3, 4]
    assert cs.level([on("ab", 1), on("cd", 1.5)]) == {"a": 10, "b": 20, "c": 45, "d": 60}
    assert cs.level([{}, {"a": 0.0}]) == {}


def test_durations_refuses_foreign_results(repo: Path, tmp_path: Path):
    before = (repo / cs.API.table).read_text(encoding="utf-8")
    foreign = _junit(tmp_path / "x.xml", [("tests.domain.test_z", "")])
    assert cs.main(["durations", str(foreign)], root=repo) == 2
    assert (repo / cs.API.table).read_text(encoding="utf-8") == before


# ── ci.yml ──────────────────────────────────────────────────────────────────
def _jobs() -> dict:
    return yaml.safe_load(CI.read_text(encoding="utf-8"))["jobs"]


def _step(job: dict, word: str) -> dict:
    (step,) = [s for s in job["steps"] if word in str(s.get("run", ""))]
    return step


def _uses(job: dict, word: str) -> dict:
    return next(s for s in job["steps"] if word in s.get("uses", ""))


def test_gate_needs_both_parts_and_the_count():
    """판정 줄이 실제로 막는지는 test_git_identity 의 모음 job 시험이 모든 조합으로 돌려 본다."""
    backend = _jobs()["backend"]
    assert {*PART_JOBS, COUNT_JOB} <= set(backend["needs"])
    lines = [line.strip() for line in backend["steps"][0]["run"].splitlines()]
    for name in (*PART_JOBS, COUNT_JOB):
        assert lines.count(f'test "${{{{ needs.{name}.result }}}}" = "success"') == 1, name


def test_web_gate_needs_every_web_job():
    """판정이 실제로 막는지는 test_git_identity 의 모음 job web 시험이 돌려 본다."""
    web = _jobs()["web"]
    names = {n for n in _jobs() if n.startswith("web-")}
    assert names == {"web-check", "web-build", *WEB_PARTS, WEB_COUNT}
    assert set(web["needs"]) == {"detect", *names}
    lines = [line.strip() for line in web["steps"][0]["run"].splitlines()]
    for name in names:
        assert lines.count(f'test "${{{{ needs.{name}.result }}}}" = "success"') == 1, name


def test_web_part_jobs_run_side_by_side_and_hide_nothing():
    jobs = _jobs()
    only_if_web = "needs.detect.outputs.web == 'true'"
    for name in WEB_PARTS:
        assert set(jobs[name]["needs"]) == {"detect", "web-build"}, name
        assert jobs[name]["if"] == only_if_web, name
    assert set(jobs[WEB_COUNT]["needs"]) == {"detect", "web-build", *WEB_PARTS}
    assert jobs[WEB_COUNT]["if"] == f"${{{{ !cancelled() && {only_if_web} }}}}"
    for name in ("web-build", *WEB_PARTS, WEB_COUNT):
        assert "continue-on-error" not in jobs[name]
        loose = [s for s in jobs[name]["steps"] if "continue-on-error" in s or "shell" in s]
        assert loose == ([s for s in jobs[name]["steps"] if s.get("id") == "results"]), name
    # 세 조각은 번호만 다르다
    same = [json.dumps(jobs[n], sort_keys=True) for n in WEB_PARTS]
    for i, text in enumerate(same, 1):
        for word in ("part {} of", "--part {} ", "junit-{}", "report-{}"):
            text = text.replace(word.format(i), word.format("N"))
        same[i - 1] = text
    assert len(set(same)) == 1


def test_web_results_and_listing_reach_the_count():
    jobs = _jobs()
    ups = [
        s["with"]
        for n in ("web-build", *WEB_PARTS)
        for s in jobs[n]["steps"]
        if "upload-artifact" in s.get("uses", "") and s.get("if") != "failure()"
    ]
    assert all(u["overwrite"] is True and u["if-no-files-found"] == "error" for u in ups)
    downs = [s for s in jobs[WEB_COUNT]["steps"] if "download-artifact" in s.get("uses", "")]
    first, second = downs
    assert first["continue-on-error"] is True and "continue-on-error" not in second
    assert first["with"] == second["with"] and first["with"]["merge-multiple"] is True
    pattern = first["with"]["pattern"]
    got = {Path(u["path"]).name for u in ups if fnmatch.fnmatch(u["name"], pattern)}
    assert got == {"e2e-collected.txt", *(f"e2e-junit-{n}.xml" for n in (1, 2, 3))}
    assert all(f"hashFiles('{name}') == ''" in second["if"] for name in got)
    (dist,) = [u for u in ups if u["name"] == "web-dist"]
    for name in WEB_PARTS:
        assert _uses(jobs[name], "download-artifact")["with"] == {
            "name": "web-dist",
            "path": dist["path"],
        }
        assert not [s for s in jobs[name]["steps"] if "npm run build" in str(s.get("run", ""))]


def test_part_jobs_always_run_side_by_side_and_hide_nothing():
    jobs = _jobs()
    for name in PART_JOBS:
        assert "needs" not in jobs[name] and "if" not in jobs[name], name
    assert set(jobs[COUNT_JOB]["needs"]) == set(PART_JOBS)
    assert jobs[COUNT_JOB]["if"] == "${{ !cancelled() }}"
    for name in (*PART_JOBS, COUNT_JOB):
        assert "continue-on-error" not in jobs[name]
        # 결과를 처음 받는 단계만 예외 — 한 번 더 받고, 그래도 없으면 세는 단계가 멈춘다
        loose = [s for s in jobs[name]["steps"] if "continue-on-error" in s or "shell" in s]
        assert loose == ([s for s in jobs[name]["steps"] if s.get("id") == "results"]), name


def test_results_are_downloaded_again_before_counting():
    steps = _jobs()[COUNT_JOB]["steps"]
    down = [i for i, s in enumerate(steps) if "download-artifact" in s.get("uses", "")]
    count = next(i for i, s in enumerate(steps) if "ci_split.py count" in s.get("run", ""))
    assert len(down) == 2 and down[0] < down[1] < count
    first, second = steps[down[0]], steps[down[1]]
    assert first["continue-on-error"] is True and "continue-on-error" not in second
    assert "steps.results.outcome == 'failure'" in second["if"]
    assert first["with"] == second["with"]


def test_uploaded_results_match_what_is_downloaded():
    jobs = _jobs()
    ups = [_uses(jobs[n], "upload-artifact")["with"] for n in PART_JOBS]
    names = [u["name"] for u in ups]
    assert len(set(names)) == len(PART_JOBS)
    assert len({u["path"] for u in ups}) == len(PART_JOBS)
    assert all(u["overwrite"] is True and u["if-no-files-found"] == "error" for u in ups)
    down = _uses(jobs[COUNT_JOB], "download-artifact")
    assert all(fnmatch.fnmatch(n, down["with"]["pattern"]) for n in names)
    assert down["with"]["merge-multiple"] is True


def test_required_check_names_stay_and_cannot_be_softened():
    # main 보호 규칙의 필수 검사 이름 — job 에 name 을 붙이면 이름이 사라져 모든 PR 이 막힌다
    jobs = _jobs()
    for name in ("backend", "detect", "web"):
        assert "name" not in jobs[name] and "continue-on-error" not in jobs[name], name
        assert not any("continue-on-error" in s for s in jobs[name]["steps"]), name
    # 건너뛴 필수 검사는 막지 않는다 — 앞 job 이 실패해도 모음 job 은 돌아서 빨개져야 한다
    assert jobs["backend"]["if"] == jobs["web"]["if"] == "always()"
    assert "if" not in jobs["detect"]


def test_unit_job_and_the_count_step_are_not_softened():
    jobs = _jobs()
    unit = jobs["backend-unit"]
    assert not {"if", "needs", "continue-on-error"} & set(unit)
    assert not any({"if", "continue-on-error"} & set(s) for s in unit["steps"])
    run = _step(unit, "-m pytest")["run"].split()
    narrowing = ("-k", "-m=", "--ignore", "--deselect", "-x", "--maxfail")
    assert not [a for a in run if a.startswith(narrowing)]
    assert run.count("-m") == 1  # python -m pytest 의 것 하나 — 표식으로 거르지 않는다
    assert "if" not in _step(jobs[COUNT_JOB], "ci_split.py count")


def _test_files(base: Path) -> list[Path]:
    return [*base.rglob("test_*.py"), *base.rglob("*_test.py")]  # pytest 가 모으는 두 꼴


def test_every_test_file_is_run_by_some_backend_job():
    # tests/ 바로 아래 파일과 폴더가 어느 job 에도 없으면 CI 가 한 번도 돌리지 않는다
    root = Path(__file__).resolve().parents[2]
    run = _step(_jobs()["backend-unit"], "-m pytest")["run"].split()
    covered: set[Path] = set(_test_files(root / "tests" / "entrypoints"))
    for arg in (a for a in run if a.startswith("tests/")):
        for hit in root.glob(arg):
            covered |= {hit} if hit.is_file() else set(_test_files(hit))
    missing = set(_test_files(root / "tests")) - covered
    assert not missing, sorted(str(m.relative_to(root)) for m in missing)


def _run_ci_step(script: str, cwd: Path, fake_python: str) -> subprocess.CompletedProcess:
    fake = cwd / ".venv" / "bin" / "python"
    fake.parent.mkdir(parents=True, exist_ok=True)
    fake.write_text("#!/bin/bash\n" + fake_python, encoding="utf-8")
    fake.chmod(0o755)
    (cwd / "step.sh").write_text(script, encoding="utf-8")
    return subprocess.run(  # noqa: S603
        [shutil.which("bash"), "--noprofile", "--norc", "-eo", "pipefail", "step.sh"],
        cwd=cwd,
        capture_output=True,
        text=True,
        check=False,
    )


needs_shell = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("python3") is None, reason="bash·python3 필요"
)


@pytest.fixture
def checkout(repo: Path) -> Path:
    (repo / "tools").mkdir()
    shutil.copy(TOOL, repo / "tools" / "ci_split.py")
    return repo


@needs_shell
def test_part_steps_run_every_file_once_and_name_their_results(checkout: Path):
    seen: Counter[str] = Counter()
    for n, name in enumerate(PART_JOBS, 1):
        job = _jobs()[name]
        done = _run_ci_step(_step(job, "ci_split.py")["run"], checkout, 'printf "%s\\n" "$@"\n')
        assert done.returncode == 0, done.stderr
        args = done.stdout.split()
        assert f"--junitxml=api-junit-{n}.xml" in args
        seen.update(a for a in args if a.endswith(".py"))
        assert "tests/entrypoints" not in args
        (upload,) = [s for s in job["steps"] if "upload-artifact" in str(s.get("uses", ""))]
        assert upload["if"] == "always()"  # 실패한 조각의 결과도 센다
        assert upload["with"]["path"] == f"api-junit-{n}.xml"
        assert upload["with"]["if-no-files-found"] == "error"
    assert seen == Counter(cs.test_files(checkout))


@needs_shell
def test_part_steps_fail_when_the_split_or_pytest_fails(checkout: Path):
    for name in PART_JOBS:
        script = _step(_jobs()[name], "ci_split.py")["run"]
        assert _run_ci_step(script, checkout, "exit 1\n").returncode != 0
    _table(checkout, "깨진 표")
    for name in PART_JOBS:
        script = _step(_jobs()[name], "ci_split.py")["run"]
        done = _run_ci_step(script, checkout, "echo ran\n")
        assert done.returncode != 0 and "ran" not in done.stdout


@needs_shell
def test_count_step_compares_with_the_unsplit_collection(checkout: Path):
    script = _step(_jobs()[COUNT_JOB], "ci_split.py")["run"]
    assert "--collect-only" in script and "tests/entrypoints >" in script
    (checkout / "listing").write_text(COLLECTED, encoding="utf-8")
    _junit(checkout / "api-junit-1.xml", CASES[1])
    _junit(checkout / "api-junit-2.xml", CASES[2])
    assert _run_ci_step(script, checkout, "cat listing\n").returncode == 0
    assert _run_ci_step(script, checkout, "cat listing; exit 2\n").returncode != 0  # 모으기 실패
    _junit(checkout / "api-junit-2.xml", CASES[2][:1])
    assert _run_ci_step(script, checkout, "cat listing\n").returncode != 0  # 하나 모자람
    (checkout / "api-junit-2.xml").unlink()
    assert _run_ci_step(script, checkout, "cat listing\n").returncode != 0  # 결과 없음


# ── 화면 시험 단계를 실제로 돌린다 ───────────────────────────────────────────
@pytest.fixture
def web_checkout(checkout: Path) -> Path:
    base = checkout / "web" / "e2e"
    base.mkdir(parents=True)
    for name in ("a", "b", "c", "d-new"):
        (base / f"{name}.spec.ts").write_text("", encoding="utf-8")
    (base / "helpers.ts").write_text("", encoding="utf-8")
    table = {"e2e/a.spec.ts": 9, "e2e/b.spec.ts": 8, "e2e/c.spec.ts": 3}
    (checkout / cs.SUITES["web"].table).write_text(json.dumps(table), encoding="utf-8")
    return checkout


def _run_web_step(script: str, checkout: Path, monkeypatch, fake: str = "", cwd: str = "web"):
    """npm·npx 자리에 가짜를 둔다."""
    bin_dir = checkout / "bin"
    bin_dir.mkdir(exist_ok=True)
    for name in ("npm", "npx"):
        (bin_dir / name).write_text(f"#!/bin/bash\n{fake}", encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ['PATH']}")
    return _run_ci_step(script, checkout / cwd, "exit 9\n")


@needs_shell
def test_web_part_steps_run_every_spec_once_and_name_their_results(web_checkout, monkeypatch):
    seen: Counter[str] = Counter()
    for n, name in enumerate(WEB_PARTS, 1):
        job = _jobs()[name]
        step = _step(job, "ci_split.py")
        assert step["working-directory"] == "web"
        done = _run_web_step(step["run"], web_checkout, monkeypatch, 'printf "%s\\n" "$@"\n')
        assert done.returncode == 0, done.stderr
        args = done.stdout.split()
        assert args[:3] == ["run", "e2e", "--"] and len(args) > 3
        seen.update(args[3:])
        assert step["env"]["RRA_E2E_JUNIT"] == f"e2e-junit-{n}.xml"
        upload = next(s for s in job["steps"] if "junit" in str(s.get("with", {}).get("name")))
        assert upload["if"] == "always()"  # 실패한 조각의 결과도 센다
        assert upload["with"]["path"] == f"web/e2e-junit-{n}.xml"
    # 표에 없는 새 파일(d-new)도 저절로 들어간다
    assert seen == Counter(f"e2e/{n}.spec.ts" for n in ("a", "b", "c", "d-new"))


@needs_shell
def test_web_part_steps_fail_when_the_split_or_playwright_fails(web_checkout, monkeypatch):
    scripts = [_step(_jobs()[name], "ci_split.py")["run"] for name in WEB_PARTS]
    for script in scripts:
        assert _run_web_step(script, web_checkout, monkeypatch, "exit 1\n").returncode != 0
    (web_checkout / cs.SUITES["web"].table).unlink()
    for script in scripts:
        done = _run_web_step(script, web_checkout, monkeypatch, "echo ran\n")
        assert done.returncode != 0 and "ran" not in done.stdout


@needs_shell
def test_web_listing_step_fails_when_playwright_cannot_list(web_checkout, monkeypatch):
    script = _step(_jobs()["web-build"], "--list")["run"]
    assert _run_web_step(script, web_checkout, monkeypatch, "echo listed\n").returncode == 0
    assert (web_checkout / "web/e2e-collected.txt").read_text(encoding="utf-8") == "listed\n"
    assert _run_web_step(script, web_checkout, monkeypatch, "exit 1\n").returncode != 0


@needs_shell
def test_web_count_step_blocks_a_missing_test_or_result(web_checkout, monkeypatch):
    script = _step(_jobs()[WEB_COUNT], "ci_split.py")["run"]

    def run() -> int:
        return _run_web_step(script, web_checkout, monkeypatch, cwd=".").returncode

    (web_checkout / "e2e-collected.txt").write_text(LISTED, encoding="utf-8")
    for n, cases in enumerate(([BUDGET, BUDGET], [EDITOR], [FLOW]), 1):
        _junit(web_checkout / f"e2e-junit-{n}.xml", cases)
    assert run() == 0
    _junit(web_checkout / "e2e-junit-1.xml", [BUDGET])  # 하나 모자람
    assert run() != 0
    (web_checkout / "e2e-junit-1.xml").unlink()  # 취소된 조각 — 결과 없음
    assert run() != 0
