"""PDF 인쇄 (ADR 0147) — 포트의 약속은 진짜와 가짜가 함께 지키고, 나머지는 진짜 크로미움으로 본다.

크로미움이 없으면 건너뛴다. CI 는 `RRA_REQUIRE_BROWSER=1` 이라 건너뛰지 않고 실패한다.
"""

import asyncio
import io
import json
import logging
import os
import socket
import subprocess
import sys
import tempfile
import time
from datetime import date

import pymupdf
import pytest

from rra.adapters.fake.periodical_print import FakePeriodicalPrinter
from rra.adapters.printing import _print_worker
from rra.adapters.printing.chromium import MESSAGES, ChromiumPrinter, default_browsers
from rra.application.ports.periodical_print import PeriodicalPrinterPort, PrintFailed
from rra.application.services.periodical_fit import fitted
from rra.domain.rules import periodical_layout as layout
from tests import periodical_full_month as full
from tests.periodical_ai import CFG
from tests.periodical_sample import (
    PAGES,
    content,
    month,
    month_sheet,
    picture,
    said,
    settings,
    sheet,
    study_sheet,
)

HAS = any(default_browsers().glob("chromium_headless_shell-*"))
REQUIRED = os.environ.get("RRA_REQUIRE_BROWSER") == "1"
chromium = pytest.mark.skipif(not HAS and not REQUIRED, reason="크로미움이 없다")


def run(printer, html):
    return asyncio.run(printer.pdf(html))


@pytest.fixture(scope="module")
def html():
    return PAGES.html(sheet(), picture())


@pytest.fixture(scope="module")
def printed(html):
    return run(ChromiumPrinter(), html)


@pytest.mark.parametrize("make", [
    FakePeriodicalPrinter, pytest.param(ChromiumPrinter, marks=chromium),
])  # fmt: skip
def test_the_port_gives_four_a4_pages_and_no_overflow(make, html):
    printer = make()
    assert isinstance(printer, PeriodicalPrinterPort)
    made = run(printer, html)
    assert made.overflows == ()
    with pymupdf.open(stream=io.BytesIO(made.pdf), filetype="pdf") as doc:
        assert len(doc) == 4
        for page in doc:
            assert page.rect.width == pytest.approx(595.3, abs=1)
            assert page.rect.height == pytest.approx(841.9, abs=1)


@chromium
def test_the_pdf_has_real_text_embedded_fonts_and_only_web_links(printed):
    with pymupdf.open(stream=io.BytesIO(printed.pdf), filetype="pdf") as doc:
        text = "".join(p.get_text() for p in doc)
        fonts = [f for p in doc for f in p.get_fonts()]
        links = [x["uri"] for p in doc for x in p.get_links()]
    assert "틈을 찾다" in text and "지어낸 원리 그림" in text
    assert fonts and all("Noto" in f[3] and f[1] == "ttf" and f[2] != "Type3" for f in fonts)
    assert links == ["https://example.com/a?b=1&c=2"]


def _slots(changed):
    made = run(ChromiumPrinter(), PAGES.html(changed, picture()))
    return {o.slot: o.by_px for o in made.overflows}


@chromium
def test_overflowing_places_are_named():
    long = said("길게 이어 적은 지어낸 문장이 칸을 넘는다. " * 20, "n1")
    lead = content().lead.model_copy(update={"body": [long] * 3})
    title = "아주 길어서 한 줄에 못 들어가는 제목"
    slots = _slots(sheet(cover_title=title, content=content(lead=lead)))
    assert {"cover.title", "page.3"} <= set(slots) and "page.2" not in slots
    assert slots["page.3"] > 100


@chromium
@pytest.mark.parametrize("weeks", [4, 5, 6])
def test_a_month_of_four_to_six_weeks_fits_in_eight_pages(weeks):
    made = run(ChromiumPrinter(), PAGES.html(month_sheet(month(weeks)), picture()))
    assert made.overflows == ()
    with pymupdf.open(stream=io.BytesIO(made.pdf), filetype="pdf") as doc:
        assert len(doc) == 8


@chromium
@pytest.mark.parametrize("weeks", [4, 5, 6])
def test_a_day_of_another_month_stays_on_one_line_and_the_line_ends_above_the_foot(weeks):
    made = month(weeks)
    for week in made.flow.weeks:  # 앞뒤 달의 날 — 가장 넓은 이름
        week.lines[0].day = date(2030, 11, 30)
    pdf = run(ChromiumPrinter(), PAGES.html(month_sheet(made), picture())).pdf
    px = 1240 / 595.3
    with pymupdf.open(stream=io.BytesIO(pdf), filetype="pdf") as doc:
        page = doc[2]
        days = page.search_for("11월 30일")
        news = [page.search_for(f"지어낸 소식 {n}-0")[0] for n in range(weeks)]
        lowest = max(d["rect"].y1 for d in page.get_drawings() if d["rect"].height * px < 1700)
        foot = page.search_for("가상 부서")[0].y0
    assert len(days) == weeks  # 두 줄로 나뉘면 하나로 찾아지지 않거나 높이가 는다
    for day, text in zip(days, news, strict=True):
        assert day.height * px < 60 and abs(day.y0 - text.y0) * px < 8
        assert (text.x0 - day.x1) * px > 6  # 소식과 붙지 않는다
    assert (foot - lowest) * px > 24


@chromium
def test_an_overflowing_month_names_the_place():
    long = month()
    long.proposals[2].work = "길게 이어 적은 지어낸 할 일이다. " * 30
    slots = _slots(month_sheet(long))
    assert {"proposals.p3", "page.7"} <= set(slots) and "page.6" not in slots


@chromium
def test_a_number_wider_than_its_place_is_named():
    rows = content().highlights
    rows[0].figure.measure.value = "1,234,567,890"
    assert "highlights.h1" in _slots(sheet(content=content(highlights=rows)))


@chromium
@pytest.mark.parametrize("value, unit, less, over", [
    ("300", "건", False, False),
    ("12.4", "만㎡", False, False),
    ("234.5", "km", True, False),  # 견본 크기로는 단위가 칸을 넘는다
    ("61.7조", "원", False, False),
    ("153.7조", "원", True, False),
    ("12", "개 주제", False, False),
    ("1,234.5", "만㎡", True, True),
])  # fmt: skip
def test_a_number_and_its_unit_stay_together_one_step_smaller_or_named(value, unit, less, over):
    whole = content()
    for figure in (whole.highlights[0].figure, whole.lead.figure):
        figure.measure.value, figure.measure.unit = value, unit
    page = sheet(content=whole)
    glance = PAGES.html(page, picture()).split('data-page="2"')[1].split('data-page="3"')[0]
    # 나란한 숫자는 크기가 같다
    numbers = sum(bool(h.figure.measure.value) for h in whole.highlights)
    assert glance.count(" less") == (numbers if less else 0)
    made = run(ChromiumPrinter(), PAGES.html(page, picture()))
    assert ("highlights.h1" in {o.slot for o in made.overflows}) is over
    with pymupdf.open(stream=made.pdf) as doc:
        lines = [x for b in doc[1].get_text("dict")["blocks"] for x in b.get("lines", [])]
    small = unit if "조" not in value else "조원"
    tops = [s["bbox"] for x in lines for s in x["spans"] if s["text"].strip() == small]
    big = [s["bbox"] for x in lines for s in x["spans"]
           if s["text"].strip() == value.rstrip("조") and s["size"] > 30]  # fmt: skip
    tops.sort(key=lambda box: box[1])
    assert tops and big and big[0][1] < tops[0][1] < tops[0][3] <= big[0][3]


@chromium
def test_the_longest_text_of_a_full_page_is_named_with_the_pushed_out_one():
    """앞의 글이 길면 넘치는 것은 뒤의 칸이다 — 줄일 칸을 함께 알린다."""
    long = said("길게 이어 적은 지어낸 문장이 뒤의 칸을 밀어낸다. " * 18, "n1")
    lead = content().lead.model_copy(update={"body": [long, long]})
    made = run(ChromiumPrinter(), PAGES.html(sheet(content=content(lead=lead)), picture()))
    told = {o.slot: o.longest for o in made.overflows}
    assert told["lead.meaning"] == "lead.body" and "lead.body" not in told


PAGE = """<!doctype html><style>*{margin:0}.p{position:relative;width:1240px;height:1753px}</style>
<body><section class="p" data-page="1">%s</section></body>"""


@chromium
def test_text_past_the_right_margin_and_outside_a_diagram_is_named():
    line = '<p data-slot="%s" style="position:absolute;left:%dpx;white-space:nowrap">글자</p>'
    drawn = (
        '<div data-slot="%s"><svg viewBox="0 0 400 100" width="400" height="100">'
        '<text x="%d" y="50" font-size="20">글자</text></svg></div>'
    )
    parts = [line % ("news.in", 900), line % ("news.out", 1140),
             drawn % ("deep.in", 10), drawn % ("deep.out", 390),
             drawn % ("deep.left", -30)]  # fmt: skip
    made = run(ChromiumPrinter(), PAGE % "".join(parts))
    assert {o.slot for o in made.overflows} == {"news.out", "deep.out", "deep.left"}


@chromium
def test_names_are_not_looked_up(monkeypatch):
    """요청을 가로채는 것과 따로, 브라우저가 어떤 이름도 풀지 못한다 — 미리 잇기 같은 것은 가로채지
    못할 수 있다."""
    from playwright.sync_api import Error, sync_playwright

    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(default_browsers()))
    with socket.create_server(("127.0.0.1", 0)) as server, sync_playwright() as p:
        browser = p.chromium.launch(args=_print_worker.ARGS)
        try:
            for host in ("localhost", "127.0.0.1"):
                with pytest.raises(Error, match="ERR_NAME_NOT_RESOLVED"):
                    browser.new_page().goto(
                        f"http://{host}:{server.getsockname()[1]}/", timeout=3000)  # fmt: skip
        finally:
            browser.close()


@chromium
@pytest.mark.parametrize("bad", [
    '<img src="https://example.com/a.png">',
    '<iframe src="https://example.com/"></iframe>',
    '<meta http-equiv="refresh" content="0;url=https://example.com/">',
    "<style>@import url(https://example.com/a.css);</style>",
])  # fmt: skip
def test_a_page_that_calls_out_is_not_printed(bad):
    page = f"<!doctype html><body><section class='p'>글{bad}</section></body>"
    with pytest.raises(PrintFailed) as told:
        run(ChromiumPrinter(), page)
    assert str(told.value) == MESSAGES["request_blocked"]


@chromium
def test_files_of_the_server_are_not_read():
    page = "<!doctype html><body>글<iframe src='file:///etc/hosts'></iframe></body>"
    try:
        made = run(ChromiumPrinter(), page)
    except PrintFailed:
        return
    with pymupdf.open(stream=io.BytesIO(made.pdf), filetype="pdf") as doc:
        assert "localhost" not in "".join(p.get_text() for p in doc)


@chromium
def test_scripts_do_not_run():
    page = "<!doctype html><body><p>처음</p><script>document.body.textContent='바뀜'</script>"
    made = run(ChromiumPrinter(), page)
    with pymupdf.open(stream=io.BytesIO(made.pdf), filetype="pdf") as doc:
        assert "바뀜" not in doc[0].get_text()


def test_without_a_browser_the_reason_is_plain(tmp_path):
    with pytest.raises(PrintFailed) as told:
        run(ChromiumPrinter(browsers=tmp_path), "<p>글</p>")
    assert str(told.value) == MESSAGES["no_browser"]


def test_old_leftovers_of_a_print_are_swept_when_it_starts(tmp_path, monkeypatch):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    old, new, other = (tmp_path / n for n in ("rra-print-old", "rra-print-new", "rra-other"))
    kept = tmp_path / "kept"
    for folder in (old, new, other, kept):
        folder.mkdir()
        (folder / "a.txt").write_text("글")
    (tmp_path / "rra-print-link").symlink_to(kept)
    past = time.time() - 2 * 3600
    for folder in (old, other):
        os.utime(folder, (past, past))
    ChromiumPrinter()
    left = {p.name for p in tmp_path.iterdir()}
    assert left == {"rra-print-new", "rra-other", "kept", "rra-print-link"}
    assert (kept / "a.txt").exists()


def test_a_child_that_cannot_yield_still_works(monkeypatch, capsysbinary):
    def refuse(_):
        raise PermissionError

    monkeypatch.setattr(_print_worker.os, "nice", refuse)
    monkeypatch.setattr(_print_worker, "run", lambda html, sandbox: ([], 0, b"%PDF-"))
    monkeypatch.setattr(sys, "argv", ["worker"])
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"<p>")))
    assert _print_worker.main() == 0
    assert capsysbinary.readouterr().out.endswith(b"%PDF-")


def _child(code):
    return (sys.executable, "-I", "-c", code)


def test_the_child_gets_no_secret(monkeypatch, tmp_path):
    """서버의 환경 변수는 자식에게 가지 않는다 (보안 D)."""
    monkeypatch.setenv("RRA_API_TOKEN", "x" * 8)
    monkeypatch.setenv("RRA_GEMINI_API_KEY", "x" * 8)
    seen = tmp_path / "env.json"
    code = (
        "import json,os; "
        f"open({str(seen)!r},'w').write(json.dumps([dict(os.environ), os.getcwd()]))"
    )
    with pytest.raises(PrintFailed):
        run(ChromiumPrinter(command=_child(code)), "<p>글</p>")
    env, cwd = json.loads(seen.read_text())
    env.pop("__CF_USER_TEXT_ENCODING", None)  # macOS 가 스스로 넣는다
    assert set(env) <= {"LANG", "LC_ALL", "LC_CTYPE", "PATH", "HOME", "TMPDIR",
                        "PLAYWRIGHT_BROWSERS_PATH"}  # fmt: skip
    assert "rra-print-" in env["HOME"] and "rra-print-" in cwd
    assert not os.path.exists(env["HOME"])  # 임시 폴더는 지운다


@pytest.mark.parametrize("code", [
    "import sys; sys.exit(3)",
    "print('not json')",
    "print('{\"ok\": true, \"overflows\": []}'); print('not a pdf')",
    "print('{\"ok\": false, \"error\": \"/Users/x hidden\"}')",
])  # fmt: skip
def test_a_broken_child_is_one_plain_reason(code, caplog):
    with caplog.at_level(logging.WARNING), pytest.raises(PrintFailed) as told:
        run(ChromiumPrinter(command=_child(code)), "<p>본문글자</p>")
    assert str(told.value) == MESSAGES["crashed"]
    assert "본문글자" not in caplog.text and "hidden" not in caplog.text


def test_a_slow_print_stops_and_the_next_one_goes_on():
    async def flow():
        slow = ChromiumPrinter(command=_child("import time; time.sleep(60)"), timeout_sec=1.0,
                               queue_wait_sec=0.2)  # fmt: skip
        first = asyncio.create_task(slow.pdf("<p>1</p>"))
        await asyncio.sleep(0.3)
        with pytest.raises(PrintFailed) as busy:
            await slow.pdf("<p>2</p>")
        with pytest.raises(PrintFailed) as late:
            await first
        with pytest.raises(PrintFailed) as again:  # 자리를 돌려주었다
            await slow.pdf("<p>3</p>")
        return [str(x.value) for x in (busy, late, again)]

    assert asyncio.run(flow()) == [MESSAGES["busy"], MESSAGES["timeout"], MESSAGES["timeout"]]


def _left(mark):
    command = ["/bin/ps", "-axo", "pid=,command="]
    lines = subprocess.run(command, capture_output=True, text=True).stdout  # noqa: S603
    return [x for x in lines.splitlines() if mark in x]


@chromium
@pytest.mark.parametrize("wait", [0.4, 0.9])
def test_no_browser_is_left_when_time_runs_out(html, wait, monkeypatch):
    """띄운 브라우저는 임시 프로필 폴더의 이름으로 찾는다 — 다른 일의 브라우저는 보지 않는다."""
    homes = []
    kept = ChromiumPrinter._env
    monkeypatch.setattr(ChromiumPrinter, "_env",
                        lambda self, home: homes.append(home) or kept(self, home))  # fmt: skip
    big = html.replace("</body>", "<p>글자</p>" * 200_000 + "</body>")
    with pytest.raises(PrintFailed) as told:
        run(ChromiumPrinter(timeout_sec=wait), big)
    assert str(told.value) == MESSAGES["timeout"]
    mark = os.path.basename(homes[0])
    until = time.monotonic() + 10
    while _left(mark) and time.monotonic() < until:
        time.sleep(0.2)
    assert _left(mark) == []


@chromium
def test_the_weekly_limit_is_what_fits_the_cover():
    most = settings().cover_title_chars("weekly")
    assert "cover.title" not in _slots(sheet(cover_title="뷁" * most))
    assert "cover.title" in _slots(sheet(cover_title="뷁" * (most + 1)))


# ── 가득 찬 월간호 ────────────────────────────────────────
@chromium
@pytest.mark.parametrize("stages, count", [(4, 18), (3, 18), (4, 22)])
def test_a_full_month_fits_without_losing_more_than_it_must(stages, count):
    """덜어 낸 뒤에도 자리를 채운다 — 다섯 핵심, 소식 열 건, 상자마다 사례 둘 이상, "읽기 전에"."""
    printer, seen = ChromiumPrinter(), []

    async def measure(issue):
        seen.append(await printer.pdf(PAGES.html(layout.sheet(issue, CFG), picture())))
        return seen[-1]

    issue = full.issue(full.content(stages=stages, last=count), count=count)

    async def go():
        done, _ = await fitted(issue, measure)
        return done.content, await measure(done)

    done, last = asyncio.run(go())
    assert last.overflows == () and len(seen) <= 20
    # 사이가 먼저 줄어 덜 것이 없는 쪽, 소식의 뒤 문장만 덜면 되는 쪽
    first = {o.slot: o.by_px for o in seen[0].overflows}
    assert not first.keys() & {"page.2", "page.3", "page.8", "notes"} and first["page.6"] < 150
    assert len(done.highlights) == 5 and all(h.body for h in done.highlights)
    assert len(done.news) == 10 and {r.field for r in done.news} == set(full.FIELDS)
    assert min(len(s.cases) for s in done.deep.stages) >= 2 and len(done.proposals) == 3
    assert all(w.lines for w in done.flow.weeks)
    with pymupdf.open(stream=last.pdf, filetype="pdf") as doc:
        px = 1240 / 595.3
        for number, words in ((2, ["58"]), (8, ["읽기 전에", "실제 장비나"])):
            foot = doc[number - 1].search_for("철도연구원 기술연구처")[-1].y0
            for word in words:
                assert (foot - doc[number - 1].search_for(word)[0].y1) * px > 10, word


@chromium
def test_a_source_number_never_starts_a_line():
    whole = full.issue()
    for n, h in enumerate(whole.content.highlights):  # 줄 끝에 닿는 길이를 여러 가지로
        h.body = h.body[:1]
        h.body[0].text = "가상 기관이 설비를 고치고 재어 본 결과를 내놓았다" + "가" * n + "."
    pdf = run(ChromiumPrinter(), PAGES.html(layout.sheet(whole, CFG), picture())).pdf
    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        lines = [x for b in doc[1].get_text("dict")["blocks"] for x in b.get("lines", [])]
    said = ["".join(s["text"] for s in x["spans"]).strip() for x in lines]
    tops = [x["bbox"][1] for x in lines]
    for n, text in enumerate(said):
        if text.startswith("["):
            near = [m for m, t in enumerate(tops) if m != n and abs(t - tops[n]) < 8]
            assert any(lines[m]["bbox"][0] < lines[n]["bbox"][0] and "가" in said[m] for m in near)


@chromium
def test_a_source_number_stays_with_its_word_in_the_weekly_number_box_and_dark_box():
    """좁은 상자에서도 — 글의 길이를 한 글자씩 늘려 가며 줄 끝을 지난다."""

    def texts(slot, whole, page):
        pdf = run(ChromiumPrinter(), PAGES.html(whole, picture())).pdf
        with pymupdf.open(stream=pdf, filetype="pdf") as doc:
            blocks = doc[page].get_text("dict")["blocks"]
        lines = [s for b in blocks for x in b.get("lines", []) for s in x["spans"]]
        lines = [s for s in lines if s["text"].strip()]
        marks = [x for x in lines if x["text"].strip().startswith("[")]
        assert marks, slot
        for mark in marks:
            top, left = mark["bbox"][1], mark["bbox"][0]
            near = [x["bbox"] for x in lines if x is not mark and abs(x["bbox"][1] - top) < 12]
            assert any(b[0] < left and left - b[2] < 20 for b in near), slot

    for n in range(6):
        note = "가상 노선의 지어낸 값을 재고 견준 결과이다" + "가" * n + "."
        weekly = content()
        weekly.lead.figure_note = [said(note, "n1")]
        texts("lead.figure", sheet(content=weekly), 2)
        monthly = month(4)
        monthly.deep.dark.body = [said(note, "n1")]
        texts("deep.dark", month_sheet(monthly), 4)


@chromium
def test_the_printed_lines_of_the_lead_are_counted(printed):
    """세는 줄 수가 PDF 에 찍힌 줄 수와 같다 — 굵은 글과 올려 쓴 출처 번호가 있어도."""
    one = said("지어낸 문장이 쪽의 폭을 넘어 다음 줄로 이어질 만큼 길게 적혀 있다.", "n1")
    one.bold = ["다음 줄로"]
    for n in (1, 3, 5):
        lead = content().lead.model_copy(update={"body": [one] * n, "diagram": None})
        made = run(ChromiumPrinter(), PAGES.html(sheet(content=content(lead=lead)), picture()))
        with pymupdf.open(stream=made.pdf) as doc:
            spans = [s for b in doc[2].get_text("dict")["blocks"] for x in b.get("lines", [])
                     for s in x["spans"]]  # fmt: skip
        size = 26 * 595.3 / 1240
        rows = {round(s["origin"][1]) for s in spans if abs(s["size"] - size) < 0.1}
        assert made.lead_lines == len(rows)
    assert made.lead_lines > 2 and printed.lead_lines > 0
    month_made = run(ChromiumPrinter(), PAGES.html(month_sheet(month(4)), picture()))
    assert month_made.lead_lines == 0


@chromium
def test_text_that_reaches_the_sources_at_the_foot_is_named():
    long = study_sheet("monthly")
    assert _slots(long) == {}
    page = long.content.field_pages[0]
    page.research.entries[0].body[0].text = "길게 이어 적은 지어낸 문장이다. " * 60
    slots = _slots(long)
    assert {"fields.track.research.e1", f"page.{long.fields[0].page}"} <= set(slots)
