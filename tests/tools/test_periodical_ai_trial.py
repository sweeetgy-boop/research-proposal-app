"""측정 도구가 가짜 AI 로 끝까지 돈다 — 진짜 AI 는 부르지 않는다."""

import json

from tests.tools import periodical_ai_trial as tool

ROWS = [
    {
        "source": "x", "lane": lane, "title": f"지어낸 소식 {n}", "outlet": "가상 매체",
        "date": "2027-01-05T00:00:00+09:00", "url": f"https://example.org/{n}",
        "text": "가상 노선의 점검 시간이 90분에서 30분으로 줄었다. 장비를 바꿨다.",
    }
    for n, lane in enumerate(("news", "domestic", "overseas", "news"))
]  # fmt: skip


def run(tmp_path, *more, out="out"):
    items = tmp_path / "items.json"
    items.write_text(json.dumps(ROWS, ensure_ascii=False), encoding="utf-8")
    args = ["--items", str(items), "--out", str(tmp_path / out), "--day", "2027-01-07", "--fake"]
    return tool.main([*args, *more])


def test_goes_to_the_end_and_prints_no_text(tmp_path, capsys):
    assert run(tmp_path, "--images", "2") == 0
    said = capsys.readouterr().out
    assert all(f"[{k}] done" in said for k in ("find", "write", "topics", "paint"))
    assert "지어낸 소식" not in said
    issue = json.loads((tmp_path / "out/issue.json").read_text(encoding="utf-8"))
    assert issue["content"]["highlights"] and len(issue["cover"]["images"]) == 2
    assert (tmp_path / "out/cover-2.jpg").read_bytes()[:2] == b"\xff\xd8"


def test_compares_and_prints_only_the_numbers(tmp_path, capsys):
    assert run(tmp_path, "--compare") == 0
    said = capsys.readouterr().out
    assert "[compare] done" in said and "지어낸 소식" not in said and "가상 노선" not in said
    (row,) = [x for x in said.split("\n") if x.startswith("견주기: ")]
    assert "물은 글 0" not in row and "다름 0 · 모름 0" in row and "놓친 것 0" in row
    assert run(tmp_path, out="off") == 0
    assert "견주기" not in capsys.readouterr().out


def test_never_writes_into_the_repository_or_over_a_result(tmp_path, capsys):
    assert run(tmp_path, "--out", str(tool.ROOT / "trial-out")) == 2
    assert not (tool.ROOT / "trial-out").exists()
    assert run(tmp_path) == 0 and run(tmp_path) == 2


def test_stops_at_the_cost_cap(tmp_path, capsys):
    assert run(tmp_path, "--limit-usd", "0.005") == 1
    assert "상한" in capsys.readouterr().out


def test_a_month_is_made_from_the_weekly_results_and_refills_the_rest(tmp_path, capsys):
    assert run(tmp_path, out="weeks/w1") == 0
    capsys.readouterr()
    more = ["--kind", "monthly", "--weeklies", str(tmp_path / "weeks")]
    assert run(tmp_path, *more, out="month") == 0
    said = capsys.readouterr().out
    assert "확정한 주간호로 넣은 것 1건, 새로 찾을 주 4주" in said and "[plan] done" in said
    assert "지어낸 소식" not in said
    issue = json.loads((tmp_path / "month/issue.json").read_text(encoding="utf-8"))
    assert [m["number"] for m in issue["made_from"]] == [1]
    assert issue["content"]["deep"]["title"]["text"] and len(issue["content"]["flow"]["weeks"]) == 5


def test_a_month_needs_no_weekly(tmp_path, capsys):
    assert run(tmp_path, "--kind", "monthly") == 0
    assert "넣은 것 0건, 새로 찾을 주 5주" in capsys.readouterr().out
