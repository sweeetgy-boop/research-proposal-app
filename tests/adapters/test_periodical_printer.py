"""PDF 인쇄 (ADR 0147) — 포트의 약속은 진짜와 가짜가 함께 지키고, 나머지는 진짜 크로미움으로 본다.

크로미움이 없으면 건너뛴다. CI 는 `RRA_REQUIRE_BROWSER=1` 이라 건너뛰지 않고 실패한다.
"""

import asyncio
import io
import json
import logging
import os
import subprocess
import sys
import time

import pymupdf
import pytest

from rra.adapters.fake.periodical_print import FakePeriodicalPrinter
from rra.adapters.printing.chromium import MESSAGES, ChromiumPrinter, default_browsers
from rra.application.ports.periodical_print import PeriodicalPrinterPort, PrintFailed
from tests.periodical_sample import PAGES, content, month, month_sheet, picture, said, sheet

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
@pytest.mark.parametrize("weeks", [4, 5])
def test_a_month_of_four_or_five_weeks_fits_in_eight_pages(weeks):
    made = run(ChromiumPrinter(), PAGES.html(month_sheet(month(weeks)), picture()))
    assert made.overflows == ()
    with pymupdf.open(stream=io.BytesIO(made.pdf), filetype="pdf") as doc:
        assert len(doc) == 8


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
