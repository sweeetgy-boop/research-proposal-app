"""자료원 시험의 가짜 누리집 — 줄인 답(tests/fixtures/periodical_sources)을 주소로 나눠 준다."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import httpx
from pydantic import SecretStr

from rra.adapters.sources import periodical as p
from rra.adapters.sources._sandbox import SandboxLimits
from rra.adapters.sources.periodical._attachments import AttachmentReader
from rra.domain.models.periodical import Period
from rra.domain.models.periodical_settings import SourceSpec

FIXTURES = Path(__file__).parent / "fixtures" / "periodical_sources"
WEEK = Period(kind="weekly", start=date(2026, 12, 21), end=date(2026, 12, 27))
HWPX = b"PK\x03\x04imaginary"
RAIL = ["철도", "열차", "중앙선"]
KEY = "imaginary-key"

ROWS = {  # 자료원 → (만드는 법, 갈래, options)
    "molit": (p.MolitPressSource, ["news"], {"rail_words": RAIL, "road_words": ["국도", "도로"]}),
    "korea_kr": (
        p.KoreaKrSource,
        ["news"],
        {"rail_words": RAIL, "search_words": ["철도"], "skip_agencies": ["조달청"]},
    ),
    "us_fra": (
        p.FederalRegisterSource,
        ["news"],
        {"agencies": ["federal-railroad-administration"]},
    ),
    "jp_mlit": (p.MlitSource, ["news"], {}),
    "uk_raib": (p.GovUkSource, ["news"], {"organisation": "rail-accident-investigation-branch"}),
    "uk_orr": (p.OrrSource, ["news"], {"skip_words": ["newsletter"]}),
    "openalex": (
        p.OpenAlexPeriodSource,
        ["domestic", "overseas"],
        {
            "words": ["railway", "metro station"],
            "by_lane": {
                "domestic": {"inside_country": True, "core_only": False, "need_abstract": False},
                "overseas": {"inside_country": False},
            },
        },
    ),
    "kipris": (p.KiprisPeriodSource, ["patent"], {"ipc": ["E01B"], "words": ["철도"]}),
}


def text(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


class Site:
    """`empty` 면 0건인 답, `status` 면 그 상태 코드, `error` 면 접속 오류, `body` 면 그 글."""

    def __init__(self, *, empty=False, status=200, error=None, body=None, robots=None, change=None):
        self.empty, self.status, self.error, self.body = empty, status, error, body
        self.robots, self.change = robots, change
        self.urls: list[httpx.URL] = []
        self.headers: list[httpx.Headers] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.urls.append(request.url)
        self.headers.append(request.headers)
        if self.error is not None:
            raise self.error
        if request.url.path == "/robots.txt":
            return httpx.Response(200 if self.robots else 404, text=self.robots or "")
        if self.status != 200:
            return httpx.Response(self.status)
        if self.body is not None:
            return httpx.Response(200, text=self.body)
        if self.change and (answer := self.change(request)) is not None:
            return answer
        return self.answer(request.url)

    def answer(self, url: httpx.URL) -> httpx.Response:
        host, path, empty = url.host, url.path, self.empty
        if path.endswith(("DownloadMltm2.jsp", "DWN.jsp", "download.do")):
            return httpx.Response(200, content=HWPX)
        if host == "www.molit.go.kr":
            name = "molit_view" if "dtl.jsp" in path else "molit_empty" if empty else "molit_list"
            return httpx.Response(200, text=text(f"{name}.html"))
        if host == "www.korea.kr":
            view = "pressReleaseView" in path
            name = "korea_view" if view else "korea_empty" if empty else "korea_list"
            return httpx.Response(200, text=text(f"{name}.html"))
        if host == "www.mlit.go.jp":
            name = "mlit_list" if path.endswith("tetsudo_news.html") else "mlit_view"
            page = text(f"{name}.html")
            return httpx.Response(
                200, text=page.replace("2026/12/2", "2026/10/2") if empty else page
            )
        if host == "www.gov.uk":
            if path.startswith("/api/content"):
                found = json.loads(text("raib_content.json")).get(path.removeprefix("/api/content"))
                return httpx.Response(200, json=found) if found else httpx.Response(404)
            feed = text("raib.atom")
            return httpx.Response(
                200, text=feed.replace("2026-12-2", "2026-10-2") if empty else feed
            )
        if host == "www.orr.gov.uk":
            feed = text("orr.xml")
            return httpx.Response(200, text=feed.replace("Dec 2026", "Oct 2026") if empty else feed)
        if host == "www.federalregister.gov":
            data = json.loads(text("fra.json"))
            if path != "/api/v1/documents.json":
                return httpx.Response(200, json=data["results"][0])
            return httpx.Response(200, json={"description": "…", "count": 0} if empty else data)
        if host == "api.openalex.org":
            data = json.loads(text("openalex.json"))
            if path != "/works":
                return httpx.Response(200, json=data["results"][0])
            none = {"meta": {"count": 0}, "results": []}
            return httpx.Response(200, json=none if empty else data)
        if host == "plus.kipris.or.kr":
            page = text("kipris.xml")
            if empty:
                page = "<response><header><resultCode>20</resultCode></header><body/></response>"
            return httpx.Response(200, text=page)
        raise AssertionError(f"예상하지 않은 주소: {url}")


async def read_press(fd, fmt, limits):
    return {"text": text("press_text.txt")}


def make(name: str, site: Site, *, options=None, lanes=None, runner=read_press, sleeps=None, **kw):
    cls, own_lanes, own = ROWS[name]
    spec = SourceSpec(
        id=name, label=f"매체 {name}", lanes=lanes or own_lanes, options={**own, **(options or {})}
    )

    async def no_sleep(sec):
        if sleeps is not None:
            sleeps.append(sec)

    if name in ("molit", "korea_kr"):
        kw["reader"] = AttachmentReader(SandboxLimits(), runner=runner)
    if name == "kipris":
        kw.setdefault("api_key", SecretStr(KEY))
    kw.setdefault("allowed", {h for c, _, _ in ROWS.values() for h in c.hosts})
    return cls(
        spec,
        transport=httpx.MockTransport(site),
        resolver=lambda host: False,
        sleep=no_sleep,
        **kw,
    )
