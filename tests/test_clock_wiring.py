"""조립이 어느 시계를 넣는가 (ADR 0139) — 시계마다 꼴이 다르다. 백업 이름은 서버의 벽시계, 기록은
UTC 글자, 하루 할 일은 시간대가 있는 시각이다. 뒤바뀌면 이름이 9시간 어긋나거나 저장된 글의 꼴이
달라진다. 옛 코드가 기본값으로 쓰던 것과 같은 표다.
"""

import ast
from pathlib import Path

SRC = Path(__file__).parents[1] / "src" / "rra"

WIRED = {
    ("BackupDatabase", "clock", "local_now"),
    ("BackupShelf", "clock", "utc_now"),
    ("BackupWatch", "now", "local_now"),
    ("BenchGenerate", "now", "local_now"),
    ("DailyJobs", "now", "local_now_with_zone"),
    ("EditProblemCard", "now", "utc_stamp"),
    ("EvaluateQuality", "now", "local_now"),
    ("EvaluateSuite", "now", "local_now_with_zone"),
    ("ExtractTermCandidates", "today", "today"),
    ("LiveSearch", "wall_clock", "unix_time"),
    ("LocalReviewSuggester", "clock", "utc_stamp"),
    ("Login", "clock", "unix_time"),
    ("MakeFigures", "clock", "utc_stamp"),
    ("NoticeMatcher", "today", "today"),
    ("NotificationCenter", "clock", "utc_stamp_exact"),
    ("NotifyRouter", "clock", "utc_now"),
    ("NotifyRouter", "new_token", "new_token"),
    ("PeriodicalDesk", "today", "korea_today"),
    ("PhotoAuditWatch", "now", "local_now"),
    ("PhotoStaging", "clock", "utc_now"),
    ("ProjectManager", "clock", "utc_stamp"),
    ("ProjectManager", "new_token", "new_token"),
    ("ProjectManager", "today", "today"),
    ("PromoteStrategy", "", "local_now"),
    ("ProposalAssistant", "clock", "utc_stamp"),
    ("PurgeRuns", "clock", "utc_now"),
    ("ReadImages", "now", "utc_now"),
    ("RunManager", "clock", "utc_stamp"),
    ("RunManager", "new_token", "new_token"),
    ("ScheduleBoard", "now", "utc_now"),
    ("ScheduledDrafts", "clock", "utc_stamp"),
    ("ScheduledDrafts", "now", "utc_now"),
    ("SweepPhotos", "clock", "utc_now"),
    ("TermsReview", "today", "today"),
    ("WorkspaceParts", "clock", "utc_stamp"),
    ("WorkspaceParts", "new_token", "new_token"),
    ("WorkspaceParts", "today", "korea_today"),
    ("WorkspaceParts", "today", "today"),
}


def wired(source: str) -> set[tuple[str, str, str]]:
    found = set()
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, ast.Call):
            continue
        given = [("", a) for a in node.args] + [(k.arg or "", k.value) for k in node.keywords]
        for name, value in given:
            last = value.values[-1] if isinstance(value, ast.BoolOp) else value
            if isinstance(last, ast.Attribute) and ast.unparse(last.value) == "system":
                found.add((ast.unparse(node.func), name, last.attr))
    return found


def test_every_clock_is_the_one_the_old_defaults_used():
    files = [SRC / "composition.py", *sorted((SRC / "compose_ext").glob("*.py"))]
    found = set().union(*(wired(f.read_text(encoding="utf-8")) for f in files))
    assert found == WIRED
