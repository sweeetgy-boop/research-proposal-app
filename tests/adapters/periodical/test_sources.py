"""정기 보고서 자료원 어댑터 — 자료원마다의 모양·날짜·거르기와 막힘 (ADR 0147). 네트워크 없음."""

from __future__ import annotations

import asyncio
import json
import logging
from datetime import date

import httpx
import pytest

from rra.domain.models.periodical import Period
from tests.periodical_sites import KEY, ROWS, WEEK, Site, make, text

NAMES = list(ROWS)
FIRST = {n: ROWS[n][1][0] for n in NAMES}


async def find(name, site=None, lane=None, period=WEEK, **kw):
    return await make(name, site or Site(), **kw).find(lane or FIRST[name], period, ())


def titles(got):
    return [i.title for i in got.items]


# ── 막힘·모양이 바뀜 ─────────────────────────────────────
@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize(
    ("how", "reason"),
    [
        ({"status": 403}, "refused"),
        ({"status": 503}, "connection"),
        ({"status": 429}, "quota"),
        ({"status": 404}, "bad_answer"),
        ({"error": httpx.ReadTimeout("slow")}, "timeout"),
        ({"body": "<html><body>자동화된 접근이 차단되었습니다</body></html>"}, "bad_answer"),
        ({"body": ""}, "bad_answer"),
    ],
)
async def test_why_it_failed(name, how, reason):
    got = await find(name, Site(**how))
    assert got.items == [] and [f.reason for f in got.failed] == [reason]


@pytest.mark.parametrize("name", NAMES)
async def test_sent_elsewhere_is_refused(name):
    """사람 확인 쪽처럼 허용하지 않은 곳으로 넘기면 따라가지 않는다."""
    site = Site(
        change=lambda r: httpx.Response(302, headers={"location": "https://unblock.example.org/"})
    )
    got = await find(name, site)
    assert [f.reason for f in got.failed] == ["refused"]
    assert all(u.host != "unblock.example.org" for u in site.urls)


@pytest.mark.parametrize("name", [n for n in NAMES if ROWS[n][0].check_robots])
async def test_robots_is_kept(name):
    site = Site(robots="User-agent: *\nAllow: /\nDisallow: /*\n")
    got = await find(name, site)
    assert [f.reason for f in got.failed] == ["refused"]
    assert [u.path for u in site.urls] == ["/robots.txt"]


async def test_robots_that_cannot_be_read_is_not_permission():
    site = Site()
    source = make("jp_mlit", site)
    site.change = None

    def answer(request):
        site.urls.append(request.url)
        return httpx.Response(500)

    source.client._client._transport.handler = answer
    got = await source.find("news", WEEK, ())
    assert [f.reason for f in got.failed] == ["connection"]
    assert {u.path for u in site.urls} == {"/robots.txt"}


async def test_not_allowed_by_security_settings():
    got = await find("jp_mlit", allowed=set())
    assert [f.reason for f in got.failed] == ["refused"]


async def test_name_not_resolved_is_connection():
    source = make("jp_mlit", Site())
    source.client._resolver = lambda host: True
    got = await source.find("news", WEEK, ())
    assert [f.reason for f in got.failed] == ["connection"]


# ── 조심할 것 ────────────────────────────────────────────
@pytest.mark.parametrize("name", NAMES)
async def test_plain_name_and_pause(name):
    site, sleeps = Site(), []
    source = make(name, site, options={"interval_sec": 7}, sleeps=sleeps)
    source.client._clock = lambda: 100.0
    await source.find(FIRST[name], WEEK, ())
    assert {h["user-agent"] for h in site.headers} == {"periodical-digest/1.0"}
    assert len(sleeps) == len(site.urls) - 1 and set(sleeps) <= {7.0}


@pytest.mark.parametrize("name", NAMES)
async def test_log_has_no_text_address_or_key(name, caplog):
    caplog.set_level(logging.DEBUG, logger="rra")
    await find(name)
    await find(name, Site(status=403))
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "refused" in logged
    for word in ("http", KEY, "가온", "Imaginary", "架空"):
        assert word not in logged


@pytest.mark.parametrize("name", NAMES)
async def test_unknown_option_is_an_error(name):
    with pytest.raises(ValueError, match="intervel"):
        make(name, Site(), options={"intervel_sec": 1})


@pytest.mark.parametrize("name", NAMES)
async def test_cap_is_told(name):
    got = await find(name, options={"max_items": 1})
    assert len(got.items) == 1
    assert got.capped == ([name] if name not in ("uk_raib", "uk_orr") else [])


@pytest.mark.parametrize("name", ["jp_mlit", "uk_raib", "uk_orr"])
async def test_feed_that_does_not_reach_the_first_day(name):
    month = Period(kind="monthly", start=date(2026, 10, 1), end=date(2026, 10, 31))
    got = await find(name, period=month)
    assert got.capped == [name]


async def test_names_and_phones_never_come_out():
    for name in NAMES:
        for lane in ROWS[name][1]:
            for item in (await find(name, lane=lane)).items:
                shown = item.model_dump_json() + item.text
                for word in ("홍", "044-", "@", "Gaon Writer", "Gaon Press", "架空山", "TEL"):
                    assert word not in shown, (name, word)


# ── 국토교통부 ───────────────────────────────────────────
async def test_molit():
    site = Site()
    got = await find("molit", site)
    assert titles(got) == [
        "가온선 고속철도 연결 기본계획 고시",
        "가온중앙선 출퇴근길 배차 간격 줄인다",
        "철도 건널목 도로 정비 착수",  # 도로 말이 있어도 철도 소식
        "이용 불편 해소 방안 마련",  # 모르는 것은 담당자에게 보인다
    ]
    first = got.items[0]
    assert (first.published.raw, first.published.precision) == ("2026-12-27", "day")
    assert first.url == "https://www.molit.go.kr/USR/NEWS/m_71/dtl.jsp?id=90000005"
    assert "최대 1,234억원" in first.text and "2051년 개통을 목표로" in first.text
    asked = site.urls[1].params
    assert (asked["search_regdate_s"], asked["search_regdate_e"]) == ("2026-12-21", "2026-12-27")


async def test_molit_pages():
    page = text("molit_list.html").replace("전체 5건", "전체 12건")
    site = Site(
        change=lambda r: httpx.Response(200, text=page) if "lst.jsp" in r.url.path else None
    )
    await find("molit", site)
    assert [u.params["lcmspage"] for u in site.urls if "lst.jsp" in u.path] == ["1", "2"]
    got = await find("molit", site, options={"max_pages": 1})
    assert got.capped == ["molit"]


async def test_molit_count_without_rows_is_a_changed_page():
    got = await find("molit", Site(body=text("molit_empty.html").replace("0건", "8건")))
    assert [f.reason for f in got.failed] == ["bad_answer"]


async def test_next_file_when_the_first_cannot_be_read():
    seen = []

    async def runner(fd, fmt, limits):
        seen.append(fmt)
        return {"text": "짧다" if fmt == "hwpx" else text("press_text.txt")}

    def files(request):
        if request.url.path.endswith("DWN.jsp"):
            return httpx.Response(200, content=b"%PDF-1.7 imaginary")
        return None

    got = await find("molit", Site(change=files), options={"max_items": 1}, runner=runner)
    assert seen == ["hwpx", "pdf"] and got.items[0].text


async def test_unread_text_does_not_lose_the_item():
    async def runner(fd, fmt, limits):
        return {"text": ""}

    got = await find("molit", runner=runner)
    assert len(got.items) == 4 and not any(i.text for i in got.items) and not got.failed


async def test_no_time_for_texts():
    site = Site()
    got = await find("molit", site, options={"text_seconds": 0})
    assert len(got.items) == 4 and not any(i.text for i in got.items)
    assert not any("dtl.jsp" in u.path for u in site.urls)


async def test_stops_knocking_when_refused_midway():
    site = Site(change=lambda r: httpx.Response(403) if "dtl.jsp" in r.url.path else None)
    got = await find("molit", site)
    assert len(got.items) == 4 and not got.failed
    assert sum("dtl.jsp" in u.path for u in site.urls) == 1


# ── 정책브리핑 ───────────────────────────────────────────
async def test_korea_kr():
    got = await find("korea_kr")
    assert [(i.title, i.outlet) for i in got.items] == [
        ("가온선 고속철도 연결 기본계획 고시", "국토교통부"),
        ("도시철도 혼잡 알림 시범 운영", "가온안전부"),
    ]
    assert got.items[1].text.startswith("보도자료")


async def test_korea_kr_opens_the_main_file_first():
    site = Site()
    await find("korea_kr", site, options={"max_items": 1})
    assert [u.params["fileId"] for u in site.urls if "download.do" in u.path] == ["73"]


@pytest.mark.parametrize("mark", ["공공누리 제4유형", "저작권 보호"])
async def test_korea_kr_reads_only_what_the_license_allows(mark):
    view = text("korea_view.html").replace("공공누리 제1유형", mark)
    site = Site(
        change=lambda r: httpx.Response(200, text=view) if "View.do" in r.url.path else None
    )
    got = await find("korea_kr", site)
    assert len(got.items) == 2 and not any(i.text for i in got.items)
    assert not any("download.do" in u.path for u in site.urls)


async def test_korea_kr_reads_agencies_read_elsewhere_last():
    site = Site()
    await find("korea_kr", site, options={"read_last": ["국토교통부"]})
    views = [u.params["newsId"] for u in site.urls if "View.do" in u.path]
    assert views == ["150000004", "150000001"]


# ── 국외 ─────────────────────────────────────────────────
async def test_mlit():
    got = await find("jp_mlit")
    assert [(i.title, i.published.raw) for i in got.items] == [
        ("架空線ホームドア協議会 ～第１回～", "2026/12/22"),
        ("架空駅の段差解消の進捗", "2026/12/22"),
    ]
    assert "最大55.5％" in got.items[0].text and "報道発表資料" not in got.items[0].text
    assert got.capped == []


async def test_raib_uses_the_first_published_day():
    got = await find("uk_raib")
    assert len(got.items) == 1  # 알림과 보고서는 하나, 고친 옛 보고서는 기간 밖
    item = got.items[0]
    assert item.url.endswith("/raib-reports/report-99-imaginary")
    assert item.published.raw.startswith("2026-12-23T") and item.published.precision == "day"
    assert "up to 33 mph" in item.text


async def test_raib_without_a_published_day_stays_unknown():
    site = Site(change=lambda r: httpx.Response(404) if "/api/content" in r.url.path else None)
    got = await find("uk_raib", site)
    assert {i.published.value for i in got.items} == {None}


async def test_orr():
    got = await find("uk_orr")
    assert titles(got) == ["ORR approves imaginary services"]
    assert got.items[0].published.value == date(2026, 12, 22)
    assert got.items[0].text == "ORR has approved up to 12 new services from May 2027."


async def test_federal_register():
    site = Site()
    got = await find("us_fra", site)
    rule, proposed = got.items
    assert "Document type: Rule" in rule.text and "up to 123 mph" in rule.text
    assert "Document type: Proposed Rule" in proposed.text
    asked = site.urls[1].params
    assert asked["conditions[publication_date][gte]"] == "2026-12-21"
    assert asked["conditions[publication_date][lte]"] == "2026-12-27"


async def test_dtd_is_not_opened():
    evil = '<!DOCTYPE feed [<!ENTITY a "b">]><feed xmlns="http://www.w3.org/2005/Atom">&a;</feed>'
    for name in ("uk_raib", "uk_orr", "kipris"):
        got = await find(name, Site(body=evil))
        assert [f.reason for f in got.failed] == ["bad_answer"]


# ── 연구·특허 ────────────────────────────────────────────
async def test_openalex_asks_for_sure_days_and_no_authors():
    site = Site()
    got = await find("openalex", site, lane="overseas", options={"journals": ["0000-0001"]})
    journals, words = (u.params["filter"] for u in site.urls)
    for asked in (journals, words):
        assert "from_publication_date:2026-12-21,to_publication_date:2026-12-27" in asked
        assert "publication_date_precision:day" in asked
        assert "authorships.institutions.country_code:!kr" in asked
    assert "primary_location.source.issn:0000-0001" in journals
    assert 'title_and_abstract.search:("railway" OR "metro station")' in words
    assert "is_core:true" in words and "has_abstract:true" in words
    assert all("authorships" not in u.params["select"] for u in site.urls)
    first = got.items[0]
    assert (first.title, first.outlet) == (
        "Imaginary railway track study",
        "Journal of Imaginary Rail",
    )
    assert first.text == "Wear fell by about 12% in trials."
    assert [i.published.precision for i in got.items] == ["day", "month", "year"]


async def test_openalex_domestic_lane():
    site = Site()
    await find("openalex", site, lane="domestic")
    asked = site.urls[0].params["filter"]
    assert "country_code:kr" in asked and "is_core" not in asked and "has_abstract" not in asked


async def test_openalex_lane_without_a_rule():
    with pytest.raises(ValueError, match="by_lane"):
        make("openalex", Site(), lanes=["news"])


async def test_kipris():
    site = Site()
    got = await find("kipris", site)
    assert [(i.title, i.outlet, i.published.raw) for i in got.items] == [
        ("가온 분기기 장치", "공개특허공보", "20261224"),
        ("가온 침목", "등록특허공보", "20261222"),
    ]
    assert (
        got.items[0].text.startswith("출원인: 가온철도 주식회사\n")
        and "최대 30%" in got.items[0].text
    )
    assert got.items[0].url == "https://doi.org/10.8080/1020250000001"
    asked = [dict(u.params) for u in site.urls]
    assert [a.get("openDate") or a.get("registerDate") for a in asked] == ["20261221~20261227"] * 4


async def test_kipris_without_a_key():
    site = Site()
    got = await find("kipris", site, api_key=None)
    assert [f.reason for f in got.failed] == ["no_key"] and site.urls == []


async def test_kipris_daily_count():
    class Two:
        left = 2

        def try_spend(self, n=1):
            self.left -= n
            return self.left >= 0

    site = Site()
    got = await find("kipris", site, counter=Two())
    assert len(site.urls) == 2 and [f.reason for f in got.failed] == ["quota"]
    assert got.items  # 받은 데까지는 남는다


@pytest.mark.parametrize(
    ("code", "reason"), [("30", "refused"), ("22", "quota"), ("99", "bad_answer")]
)
async def test_kipris_codes(code, reason):
    body = f"<response><header><resultCode>{code}</resultCode></header></response>"
    got = await find("kipris", Site(body=body))
    assert [f.reason for f in got.failed] == [reason]


async def test_kipris_word_answers_must_be_about_rail():
    """분류로 온 것은 그대로, 낱말로만 온 것은 제목·요약을 본다. 출원인 이름은 치지 않는다."""
    rail = {"rail_words": ["철도"]}
    assert len((await find("kipris", options=rail)).items) == 2  # 분류 질의로도 온다
    assert (await find("kipris", options={**rail, "ipc": []})).items == []
    got = await find("kipris", options={"rail_words": ["분기기"], "ipc": []})
    assert titles(got) == ["가온 분기기 장치"]


async def test_openalex_word_answers_must_be_about_rail():
    got = await find("openalex", options={"rail_words": ["metro"]})
    assert titles(got) == ["Imaginary metro station study"]
    got = await find("openalex", options={"rail_words": ["metro"], "journals": ["0000-0001"]})
    assert len(got.items) == 3  # 철도 학술지의 것은 거르지 않는다


def slow_texts(seconds):
    """목록은 받고 글을 읽다가 멈춘 자료원."""
    source = make("molit", Site(), seconds=seconds)
    begun = asyncio.Event()

    async def never(url):
        begun.set()
        await asyncio.Event().wait()

    source._read = never
    return source, begun


async def test_time_is_up_but_what_came_remains():
    source, _ = slow_texts(0.05)
    got = await source.find("news", WEEK, ())
    assert len(got.items) == 4 and [f.reason for f in got.failed] == ["timeout"]


async def test_stopped_by_the_user_goes_through():
    source, begun = slow_texts(60)
    task = asyncio.create_task(source.find("news", WEEK, ()))
    await begun.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_openalex_most_relevant_first():
    """상한에 닿으면 뒤가 빠진다. 학술지 질의에는 검색어가 없어 관련도 정렬을 쓸 수 없다."""
    site = Site()
    await find("openalex", site, options={"journals": ["0000-0001"]})
    journals, words = (u.params for u in site.urls)
    assert "sort" not in journals and words["sort"] == "relevance_score:desc"


async def test_openalex_never_gives_author_names():
    """묻지 않은 저자 칸이 와도, 초록 끝의 저작권 줄에 이름이 있어도 나가지 않는다."""

    def answer(request):
        data = json.loads(text("openalex.json"))
        work = data["results"][0]
        work["authorships"] = [{"author": {"display_name": "Gaon Hong"}}]
        words = "Wear fell by 12%. © 2026 Gaon Hong. All rights reserved.".split()
        work["abstract_inverted_index"] = {w: [i] for i, w in enumerate(words)}
        return httpx.Response(200, json=data)

    got = await find("openalex", Site(change=answer))
    assert got.items[0].text == "Wear fell by 12%."
    assert "Gaon" not in "".join(i.model_dump_json() + i.text for i in got.items)


@pytest.mark.parametrize("name", [n for n in NAMES if ROWS[n][0].check_robots])
async def test_robots_is_looked_at_again_when_sent_on(name):
    def answer(request):
        if request.url.path == "/closed/page":
            return httpx.Response(200, text="closed")
        return httpx.Response(302, headers={"location": "/closed/page"})

    site = Site(robots="User-agent: *\nDisallow: /closed/\n", change=answer)
    got = await find(name, site)
    assert [f.reason for f in got.failed] == ["refused"]
    assert "/closed/page" not in [u.path for u in site.urls]


async def test_sent_on_to_an_open_place_is_followed():
    """국토교통부처럼 같은 주소로 한 번 넘기는 곳은 따라간다."""
    sent = []

    def answer(request):
        if "lst.jsp" in request.url.path and not sent:
            sent.append(1)
            return httpx.Response(307, headers={"location": str(request.url)})
        return None

    got = await find("molit", Site(robots="User-agent: *\nDisallow: /closed/\n", change=answer))
    assert sent and len(got.items) == 4 and not got.failed


@pytest.mark.parametrize("name", NAMES)
async def test_a_source_stays_on_its_own_site(name):
    """앱이 허용한 다른 자료원의 주소라도, 이 자료원이 넘겨받아 가지는 않는다."""
    other = next(h for n in NAMES for h in ROWS[n][0].hosts if h not in ROWS[name][0].hosts)
    site = Site(
        change=lambda r: httpx.Response(302, headers={"location": f"https://{other}/elsewhere"})
    )
    source = make(name, site)
    assert source.client.allowed == set(source.hosts)
    got = await source.find(FIRST[name], WEEK, ())
    assert [f.reason for f in got.failed] == ["refused"]
    assert other not in {u.host for u in site.urls}


async def test_papers_and_patents_always_have_a_number():
    """같은 논문·특허는 주소의 DOI·출원번호로 합친다 — DOI 가 없으면 OpenAlex 의 번호다."""

    def answer(request):
        data = json.loads(text("openalex.json"))
        data["results"][0]["doi"] = "https://doi.org/10.9999/GAON.1"  # 대소문자는 하나로
        data["results"][1]["doi"] = None
        return httpx.Response(200, json=data)

    got = await find("openalex", Site(change=answer))
    assert [i.url for i in got.items] == [
        "https://doi.org/10.9999/gaon.1",
        "https://openalex.org/W2",
        "https://doi.org/10.9999/gaon.3",
    ]
    dashed = text("kipris.xml").replace("1020250000001", "10-2025-0000001")
    got = await find("kipris", Site(body=dashed))
    assert [i.url for i in got.items] == [
        "https://doi.org/10.8080/1020250000001",
        "https://doi.org/10.8080/1020250000002",
    ]
