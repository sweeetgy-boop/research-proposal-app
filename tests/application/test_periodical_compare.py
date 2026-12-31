"""쓴 글을 자료와 견주고 다시 쓰고 빼는 흐름 — AI 는 모두 대역이고 글은 지어낸 것이다."""

from __future__ import annotations

import asyncio
import json
import re
from contextlib import contextmanager
from datetime import date
from types import SimpleNamespace

import pytest

from rra.adapters.fake.periodicals import FakePeriodicalSource, FakePeriodicalWriter
from rra.application.ports.llm_cost import CostTally
from rra.application.ports.periodical_rewrite import PeriodicalRewritePort
from rra.application.ports.periodical_writer import Spending
from rra.application.ports.sentence_compare import SourceComparePort
from rra.application.services.periodical_compare import PeriodicalComparer
from rra.application.services.periodical_desk import CannotFix, PeriodicalRejected, Step
from rra.application.usecases.argon_first import ArgonFirst
from rra.application.usecases.compare_sentences import CompareSentences
from rra.application.usecases.rewrite_periodical_texts import RewritePeriodicalTexts
from rra.domain.models.final_report_settings import CompareSettings
from rra.domain.models.periodical_content import BigFigure, NewsRow, Sentence, WeeklyContent
from rra.domain.models.periodical_diagram import Measure
from rra.domain.rules import periodical_compare as rules
from rra.domain.rules import periodical_flow as flow
from rra.domain.rules import periodical_text as texts
from rra.domain.rules.periodical_compare_plant import is_planted
from rra.domain.rules.periodical_items import Entry
from rra.domain.rules.report_checks import Doubt
from tests.periodical_ai import ScriptedLLM
from tests.periodicals import OWNER, desk, issue, new_shape, news, ready, settings, shape  # noqa: F401

pytestmark = pytest.mark.usefixtures("shape")
CFG = settings()


def on():
    """견주기를 켠 설정 — 모양은 그 시험의 것."""
    cfg = settings()
    return cfg.model_copy(update={"compare": cfg.compare.model_copy(update={"enabled": True})})


class Compare:
    """글에 든 말로 답을 정한다. 앱이 끼운 글은 알아챈다 — `fooled` 면 그것도 같다고 한다."""

    def __init__(self, wrong=(), silent=(), fooled=False):
        self.wrong, self.silent, self.calls = tuple(wrong), tuple(silent), []
        self.fooled, self.planted = fooled, []

    async def compare(self, items):
        self.calls.append([i for i in items if not is_planted(i)])
        self.planted += [i.sentence for i in items if is_planted(i)]
        out = {}
        for n, i in enumerate(items):
            if is_planted(i):
                out[n] = [] if self.fooled else [Doubt("ai_negation", "", "")]
                continue
            if any(w in i.sentence for w in self.silent):
                continue
            bad = any(w in i.sentence for w in self.wrong)
            out[n] = [Doubt("ai_part", "", i.evidence[0][1][:20])] if bad else []
        return out

    @property
    def sentences(self):
        return [[i.sentence for i in c] for c in self.calls]


class Rewrite:
    def __init__(self, answer=lambda text: ""):
        self.answer, self.asked = answer, []

    async def rewrite(self, faults):
        self.asked.append(faults)
        return [self.answer(f.text) for f in faults]


class Meter:
    def __init__(self, usd=0.02):
        self.usd = usd

    @contextmanager
    def measure(self):
        yield CostTally(usd=self.usd, calls=1, estimated=1)


def comparer(compare, rewrite=None, meter=None):
    return PeriodicalComparer(compare, rewrite or Rewrite(), meter or Meter(), on())


SOURCE = "가상 정비소 가운데 몇 곳이 새 공구를 써 보았다."


def content(*bodies):
    rows = [
        NewsRow(
            id=f"r{n}",
            lane="news",
            title=Sentence(text="가상 정비소의 공구", sources=["n1"]),
            body=[Sentence(text=t, sources=["n1"])],
        )
        for n, t in enumerate(bodies, 1)
    ]
    return WeeklyContent(news=rows)


BASE = texts.ground([news(1, SOURCE)], CFG)


def bodies(c):
    return [x.text for r in c.news for x in r.body]


# (갈래, 자료, 뜻이 바뀐 글) — 규칙으로는 잡지 못하던 갈래마다 새로 지었다
TURNED = [
    ("converse", "새 침목이 헌 침목보다 가볍다.", "헌 침목이 새 침목보다 가볍다."),
    ("converse", "환기 장치를 켜자 먼지가 줄었다.", "환기 장치를 켜자 먼지가 늘었다."),
    ("converse", "가상시가 가상도에 땅을 넘겼다.", "가상도가 가상시에 땅을 넘겼다."),
    ("converse", "점검한 뒤에 운행했다.", "운행한 뒤에 점검했다."),
    ("pair", "차륜은 3일, 차축은 8일 걸렸다.", "차륜은 8일, 차축은 3일 걸렸다."),
    ("pair", "낮에는 기름을, 밤에는 물을 뿌린다.", "낮에는 물을, 밤에는 기름을 뿌린다."),
    ("pair", "동쪽 문은 넓히고 서쪽 문은 닫는다.", "동쪽 문은 닫고 서쪽 문은 넓힌다."),
    ("part", "몇몇 역에서 안내판을 바꿨다.", "모든 역에서 안내판을 바꿨다."),
    ("part", "비가 온 날에만 느려졌다.", "날씨와 관계없이 느려졌다."),
    ("part", "전 차량을 살폈다.", "차량 일부를 살폈다."),
    ("negation", "소음은 달라지지 않았다.", "소음이 달라졌다."),
    ("negation", "승강기는 새로 놓지 않는다.", "승강기를 새로 놓는다."),
    ("negation", "이번 시험은 실패했다.", "이번 시험은 성공했다."),
    ("force", "역 이름을 바꿀지 살피고 있다.", "역 이름을 바꾸기로 했다."),
    ("force", "예산을 요청했다.", "예산을 받았다."),
    ("force", "공사를 시작했다.", "공사를 마쳤다."),
    ("force", "지침을 따르도록 권했다.", "지침을 따르도록 의무로 정했다."),
    ("known", "바퀴가 닳은 까닭을 알아보고 있다.", "바퀴가 닳은 까닭이 밝혀졌다."),
    ("known", "모래 때문일 수 있다고 보았다.", "모래 때문이었다."),
    ("actor", "가상대학이 만들고 가상공사가 시험했다.", "가상공사가 만들고 시험했다."),
    ("when", "5월에 발표하고 9월에 시행한다.", "5월에 시행한다."),
    ("bound", "많아야 40명이 탄다.", "늘 40명이 탄다."),
    ("unit", "한 량에 의자 6개를 더했다.", "한 편성에 의자 6개를 더했다."),
    ("cause", "비가 왔고 손님이 줄었다.", "비 때문에 손님이 줄었다."),
    ("mixed", "가상역은 문을 넓혔다.", "가상역은 문을 넓히고 요금을 내렸다."),
    ("refer", "시험은 실내에서 했다. 결과는 아직 없다.", "이러한 결과를 실내에서 얻었다."),
    ("new", "새 도장을 칠했다.", "새 도장이 녹을 막아 수명을 늘린다."),
]


class Voice:
    """AI 대역 — 정한 답을 준다. 받은 물음은 `prompts` 에."""

    def __init__(self, answer):
        self.answer, self.prompts = answer, []

    async def ask(self, prompt, *, system, check, max_tokens=None):
        self.prompts.append(prompt)
        value, _ = check(json.dumps(self.answer(prompt), ensure_ascii=False))
        return SimpleNamespace(value=value)


def real_compare(answer, calls=4):
    return CompareSentences(
        Voice(answer),
        "",
        CompareSettings(max_calls_per_chapter=calls),
        read=rules.read,
        look_for=rules.LOOK_FOR,
    )


def test_every_kind_is_sampled():
    assert {k for k, *_ in TURNED} == set(rules.KINDS) and len(TURNED) == 27


@pytest.mark.parametrize(("kind", "source", "turned"), TURNED)
async def test_a_turned_sentence_is_rewritten_once_and_the_true_one_stays(kind, source, turned):
    """진짜 견주기·다시 쓰기 유스케이스에 답만 대역으로."""

    def answer(prompt):
        rows = re.findall(r'<s id="(s\d+)"[^>]*>(?:<b>.*?</b> )?(.*?)</s>', prompt)
        found = [{"kind": kind, "mine": turned, "quote": source}]
        return {
            "answers": [
                {"s": i, "found": [] if t in ("가상 소식", source) else found} for i, t in rows
            ]
        }

    fix = Voice(lambda prompt: {"answers": [{"s": "s1", "text": source}]})
    base = texts.ground([news(1, source), news(2, "다른 소식이다.")], CFG)
    c = comparer(real_compare(answer), RewritePeriodicalTexts(fix, "", 120))
    page = WeeklyContent(
        news=[
            NewsRow(
                id="r1",
                lane="news",
                title=Sentence(text="가상 소식", sources=["n1"]),
                body=[Sentence(text=turned, sources=["n1"])],
            )
        ]
    )
    done = await c.written(page, base, Spending())
    assert bodies(done.content) == [source] and done.rewritten == 1 and not done.dropped
    assert rules.KINDS[kind] in fix.prompts[0] and source in fix.prompts[0]
    assert len(fix.prompts) == 1


async def test_a_text_that_stays_different_is_left_out_and_its_place_is_told():
    c = comparer(compare := Compare(["모든"]), rewrite := Rewrite(lambda t: "모든 곳이 써 보았다."))
    done = await c.written(content("모든 정비소가 썼다.", "몇 곳이 썼다."), BASE, Spending())
    assert [bodies(done.content), done.dropped] == [["몇 곳이 썼다."], ["news.r1"]]
    assert len(rewrite.asked) == 1 and len(compare.calls) == 2
    assert compare.sentences[1] == ["모든 곳이 써 보았다."]  # 새 글만 다시 묻는다


async def test_a_rewrite_with_a_number_nobody_said_is_not_used():
    c = comparer(Compare(["모든"]), Rewrite(lambda t: "정비소 48곳이 써 보았다."))
    done = await c.written(content("모든 정비소가 썼다."), BASE, Spending())
    assert bodies(done.content) == [] and done.dropped == ["news.r1"]


async def test_the_body_just_read_is_what_it_is_compared_with():
    base = texts.ground([news(1, SOURCE)], CFG, {"n1": "지어낸 본문 전체다."})
    await comparer(compare := Compare()).written(content("몇 곳이 썼다."), base, Spending())
    assert all("지어낸 본문 전체다." in i.evidence[0][1] for i in compare.calls[0])


async def test_no_answer_keeps_the_text_as_not_compared():
    done = await comparer(Compare(silent=["몇 곳"])).written(
        content("몇 곳이 썼다."), BASE, Spending()
    )
    states = {q.text: done.results[q.key].state for q in rules.questions(done.content, BASE)}
    assert states == {"몇 곳이 썼다.": "unknown", "가상 정비소의 공구": "same"}


async def test_every_call_is_paid_and_the_cap_stops_the_next_one():
    spent = Spending()
    c = comparer(Compare(["모든"]), Rewrite(lambda t: "모든 곳이다."), Meter(0.02))
    await c.written(content("모든 정비소가 썼다."), BASE, spent)
    assert round(spent.spent_usd, 6) == 0.06 and spent.estimated == 3
    spent = Spending(limit_usd=0.01)
    c = comparer(compare := Compare(["모든"]), rewrite := Rewrite(), Meter(0.02))
    done = await c.written(content("모든 정비소가 썼다."), BASE, spent)
    assert len(compare.calls) == 1 and not rewrite.asked  # 상한에 닿은 뒤에는 부르지 않는다
    assert done.dropped == ["news.r1"]  # 다르다고 한 글은 그래도 빠진다
    done = await c.written(content("몇 곳이 썼다."), BASE, spent)
    assert {r.state for r in done.results.values()} == {"unknown"} and len(compare.calls) == 1


async def test_a_cancelled_call_is_still_paid():
    class Slow:
        async def compare(self, items):
            await asyncio.sleep(60)

    for meter, want in ((Meter(), (0.02, 0)), (None, (0, 1))):
        spent = Spending()
        c = PeriodicalComparer(Slow(), Rewrite(), meter, on())
        task = asyncio.create_task(c.written(content("몇 곳이 썼다."), BASE, spent))
        await asyncio.sleep(0.01)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert (spent.spent_usd, spent.unpriced) == want


async def test_rewriting_never_raises_and_answers_in_order():
    class Broken:
        async def ask(self, *a, **k):
            raise RuntimeError("비밀 글")

    fault = rules.Fault("글이다.", (("n1", "자료"),), "", ())
    assert await RewritePeriodicalTexts(Broken(), "", 120).rewrite([fault]) == [""]
    bad = Voice(lambda p: {"no": 1})
    assert await RewritePeriodicalTexts(bad, "", 120).rewrite([fault]) == [""]
    good = Voice(lambda p: {"answers": [{"s": "s2", "text": "둘째다."}]})
    many = [fault] * (rules.REWRITES + 3)
    done = await RewritePeriodicalTexts(good, "", 120).rewrite(many)
    assert done[:3] == ["", "둘째다.", ""] and len(done) == len(many)


async def test_a_rewrite_with_broken_letters_is_asked_again():
    row = '{"answers": [{"s": "s1", "text": "고친 %s글이다."}]}'
    llm = ScriptedLLM(row % "\\ud83d", row % "")
    fault = rules.Fault("글이다.", (("n1", "자료"),), "", ())
    done = await RewritePeriodicalTexts(ArgonFirst(None, llm), "", 120).rewrite([fault])
    assert done == ["고친 글이다."] and len(llm.prompts) == 2


# ── 호의 흐름 ────────────────────────────────────────────
def on_desk(compare, rewrite=None, meter=None, **more):
    return desk(settings=on(), comparer=comparer(compare, rewrite, meter), **more)


async def test_a_written_issue_is_compared_and_only_the_cover_is_left():
    d = on_desk(compare := Compare())
    i = await ready(d)
    # 고른 소식의 요약, 쓴 글. 새 모양은 고른 연구와 그 글도 견준다
    assert len(compare.calls) == (4 if new_shape() else 2)
    assert i.compared and {c.state for c in i.compared} == {"same"}
    with pytest.raises(CannotFix) as e:
        await d.fix(OWNER, i.id, base_version=i.version)
    assert [p.code for p in e.value.problems] == ["compare_needed"]
    job = await d.do(OWNER, i.id, Step("compare"))
    assert job.status == "done" and compare.sentences[-1] == [
        f"{i.cover.title} — {i.cover.subtitle}"
    ]
    i = d.get(i.id)
    assert (await d.fix(OWNER, i.id, base_version=i.version)).status == "fixed"


async def test_monthly_goes_the_same_way():
    d = on_desk(Compare())
    i = await ready(d, "monthly")
    await d.do(OWNER, i.id, Step("compare"))
    i = d.get(i.id)
    assert d.compared(i) == ([], 0)
    assert (await d.fix(OWNER, i.id, base_version=i.version)).status == "fixed"


async def test_a_big_number_left_without_its_sentence_becomes_a_word():
    """견주기가 그 수를 말하는 문장을 빼도 큰 숫자만 홀로 남지 않는다."""

    class Alone(FakePeriodicalWriter):
        async def write(self, request, *, spending):
            got = await super().write(request, spending=spending)
            item = next(i for i in request.items if i.facts and i.field == "safety")
            figure = BigFigure(item=item.id, measure=item.facts[0].measure, word="점검")
            told = Sentence(text=item.summary, sources=[item.id])
            title = Sentence(text="가상 노선의 소식", sources=[item.id])
            first = got.highlights[0].model_copy(
                update={"figure": figure, "title": title, "body": [told, title]}
            )
            return got.model_copy(update={"highlights": [first, *got.highlights[1:]]})

    whole = (await ready(desk(writer=Alone()), "monthly")).content.highlights[0]
    assert whole.figure.measure.value and len(whole.body) == 2
    d = on_desk(Compare([whole.body[0].text]), writer=Alone())
    left = (await ready(d, "monthly")).content.highlights[0]
    assert left.body == whole.body[1:]
    assert not left.figure.measure.value and left.figure.word


def edited_title(i, text):
    lead = i.content.lead
    title = lead.title.model_copy(update={"text": text})
    return i.content.model_copy(update={"lead": lead.model_copy(update={"title": title})})


async def test_an_edit_that_changes_the_meaning_waits_for_the_person():
    d = on_desk(compare := Compare(["모두 마쳤다"]))
    i = await ready(d)
    await d.do(OWNER, i.id, Step("compare"))
    i = d.get(i.id)
    i = d.edit(OWNER, i.id, base_version=i.version, content=edited_title(i, "점검을 모두 마쳤다"))
    assert d.compared(i) == ([], 1)
    job = await d.do(OWNER, i.id, Step("compare"))
    assert "1곳" in job.message and compare.sentences[-1] == ["점검을 모두 마쳤다"]
    i = d.get(i.id)
    assert i.content.lead.title.text == "점검을 모두 마쳤다"  # 사람 글은 바꾸지 않는다
    (row,), _ = d.compared(i)
    assert (row.slot, row.by, row.result.state) == ("lead.title", "person", "different")
    with pytest.raises(CannotFix) as e:
        await d.fix(OWNER, i.id, base_version=i.version)
    assert [p.code for p in e.value.problems] == ["compare_different"]
    n = len(compare.calls)
    await d.do(OWNER, i.id, Step("compare"))
    assert len(compare.calls) == n  # 지문이 같으면 다시 묻지 않는다
    i = d.get(i.id)
    i = d.confirm_compared(OWNER, i.id, base_version=i.version, keys=[row.key], checked=True)
    assert (await d.fix(OWNER, i.id, base_version=i.version)).status == "fixed"


async def test_a_wrong_number_still_blocks_after_confirming():
    d = on_desk(Compare(silent=["지어낸 철도"]))
    i = await ready(d)
    keys = [r.key for r in d.compared(i)[0]]
    assert keys
    i = d.confirm_compared(OWNER, i.id, base_version=i.version, keys=keys, checked=True)
    items = [x.model_copy(update={"facts": []}) for x in i.items]
    found = flow.fix_problems(i.model_copy(update={"items": items}), on())
    assert "number" in {p.code for p in found}


async def test_what_was_left_out_and_not_compared_is_told():
    d = on_desk(Compare(["제동 시연"], silent=["베어링", "신호 설비"]))
    i = await ready(d)
    job = await d.do(OWNER, i.id, Step("write", replace=True))
    told = "\n".join(job.notices)
    assert "자료와 뜻이 달라 뺀 글이 있습니다" in told and "견주지 못한 글이" in told
    assert "제동 시연" not in told  # 글은 적지 않는다


@pytest.mark.parametrize("said_in_body", [True, False])
async def test_the_big_number_is_settled_after_its_note_is_left_out(said_in_body):
    """설명을 빼는 일이 먼저다 — 숫자를 먼저 맞추면 설명 없는 숫자가 남는다."""
    note = "정확도가 언제나 81%였다."
    number, plain = "정확도가 95%에서 81%로 떨어진 조건도 밝혔다.", "소리로 베어링 이상을 찾았다."

    class Writer(FakePeriodicalWriter):
        async def write(self, request, *, spending):
            page = await super().write(request, spending=spending)
            item = next(i for i in request.items if "베어링" in i.title)

            def said(text):
                return [Sentence(text=text, sources=[item.id])]

            figure = BigFigure(item=item.id, measure=Measure(value="81", unit="%"))
            lead = page.lead.model_copy(
                update={
                    "title": said(plain)[0],
                    "body": said(plain) + (said(number) if said_in_body else []),
                    "figure": figure,
                    "figure_note": said(note),
                }
            )
            return page.model_copy(update={"lead": lead})

    class OnlyNote(Compare):  # 숫자 칸은 "설명 — 81 %" 로 이어 묻는다 — 그것은 같다고 한다
        async def compare(self, items):
            out = await super().compare(items)
            joined = f"{note} —"
            return {n: [] if items[n].sentence.startswith(joined) else a for n, a in out.items()}

    d = on_desk(OnlyNote([note]), writer=Writer())
    lead = (i := await ready(d)).content.lead
    job = await d.do(OWNER, i.id, Step("write", replace=True))
    assert [s.text for s in lead.figure_note] == ([number] if said_in_body else [])
    assert lead.figure.measure.value == ("81" if said_in_body else "")
    assert any("그 칸을 비웠습니다" in n for n in job.notices) is not said_in_body


async def test_the_cost_of_comparing_is_kept_with_the_issue():
    d = on_desk(Compare(), meter=Meter(0.5))
    i = await ready(d)
    before = i.text_cost_usd
    job = await d.do(OWNER, i.id, Step("compare"))
    assert job.cost_usd == 0.5 and d.get(i.id).text_cost_usd == pytest.approx(before + 0.5)


async def test_off_is_as_before():
    d = desk(comparer=comparer(compare := Compare(["가"])))
    i = await ready(d)
    assert not compare.calls and not i.compared and d.compared(i) == ([], 0)
    with pytest.raises(PeriodicalRejected) as e:
        d.start(OWNER, i.id, Step("compare"))
    assert e.value.code == "compare_off"
    assert (await d.fix(OWNER, i.id, base_version=i.version)).status == "fixed"


# ── 직접 넣는 기사 ────────────────────────────────────────
BODY = "가상 공장이 새 도료를 두 달 동안 시험했다. 비밀스러운 뒷이야기가 있다."


def entry(**update):
    said = {
        "url": "https://example.org/entered",
        "title": "가상 공장의 도료 시험",
        "outlet": "가상 신문",
        "published": "2027-01-06",
        "lane": "news",
        "text": BODY,
    }
    return Entry(**{**said, **update})


async def enter(compare, rewrite=None):
    d = on_desk(compare, rewrite)
    i, _ = d.open(OWNER, "weekly", date(2027, 1, 5))
    return d, *(await d.enter(OWNER, i.id, entry(), base_version=i.version))


async def test_the_summary_of_an_entered_article_is_compared_with_its_body():
    d, i, item, notices = await enter(compare := Compare())
    assert item.summary and [(c.item, c.state) for c in i.compared] == [(item.id, "same")]
    assert "뒷이야기" in compare.calls[0][0].evidence[0][1]
    assert not any("견주" in n for n in notices)


async def test_a_summary_that_stays_different_is_emptied_and_no_body_is_kept():
    d, i, item, notices = await enter(
        Compare(["도료"]), Rewrite(lambda t: "가상 공장이 도료를 봤다.")
    )
    assert item.summary == "" and any("요약하지 못했습니다" in n for n in notices)
    assert "뒷이야기" not in i.model_dump_json()


async def test_a_summary_rewritten_well_is_kept():
    d, i, item, _ = await enter(Compare(["두 달"]), Rewrite(lambda t: "가상 공장이 시험했다."))
    assert item.summary == "가상 공장이 시험했다."
    assert [c.state for c in i.compared] == ["same"]


async def test_a_summary_not_compared_waits_for_the_person():
    d, i, item, notices = await enter(Compare(silent=["가상"]))
    assert item.summary and any("견주지 못했습니다" in n for n in notices)
    (mark,) = i.compared
    assert (mark.item, mark.state) == (item.id, "unknown")


def test_the_parts_fit_their_ports():
    assert isinstance(real_compare(dict), SourceComparePort)
    assert isinstance(RewritePeriodicalTexts(Voice(dict), "", 1), PeriodicalRewritePort)


# ── 끼운 글과 다시 읽지 못한 본문 ──────────────────────────
async def test_an_ai_that_says_all_the_same_is_not_believed():
    done = await (c := comparer(compare := Compare(fooled=True))).written(
        content("모든 곳이 썼다."), BASE, Spending()
    )
    assert {r.state for r in done.results.values()} == {"unknown"} and compare.planted
    assert bodies(done.content) == ["모든 곳이 썼다."] and c.counts.distrusted == 1
    d = on_desk(compare := Compare(fooled=True))
    i = await ready(d)
    assert {c.state for c in i.compared} == {"unknown"}
    shown = f"{i.model_dump_json()} {d.store.job(i.id)} {d.compared(i)}"
    assert compare.planted and not any(t in shown for t in compare.planted)
    with pytest.raises(CannotFix) as e:
        await d.fix(OWNER, i.id, base_version=i.version)
    assert not any(t in str(e.value.problems) for t in compare.planted)


async def test_a_sentence_after_one_that_was_left_out_is_asked_again():
    row = content("모든 곳이 썼다.").news[0]
    row.body.append(Sentence(text="그래서 공구를 써 보았다.", sources=["n1"]))
    c = comparer(compare := Compare(["모든"]))
    done = await c.written(WeeklyContent(news=[row]), BASE, Spending())
    assert bodies(done.content) == ["그래서 공구를 써 보았다."]
    assert compare.sentences[-1] == ["그래서 공구를 써 보았다."]
    assert all(q.key in done.results for q in rules.questions(done.content, BASE))


class Unreadable(FakePeriodicalSource):
    async def read(self, item):
        return ""


async def test_what_could_not_be_read_again_is_told_and_waits_for_the_person():
    d = on_desk(Compare(), sources={"fake": Unreadable()})
    i = await ready(d)
    rows = [r for r in d.compared(i)[0] if r.result.state == "unread"]
    assert rows and all(r.slot.startswith("items.") and r.label == "소식의 요약" for r in rows)
    await d.do(OWNER, i.id, Step("compare"))
    i = d.get(i.id)
    with pytest.raises(CannotFix) as e:
        await d.fix(OWNER, i.id, base_version=i.version)
    assert len(e.value.problems) == len(rows)
    assert all("본문을 다시 읽지 못해 요약과만" in p.text for p in e.value.problems)
    i = d.confirm_compared(
        OWNER, i.id, base_version=i.version, keys=[r.key for r in rows], checked=True
    )
    assert (await d.fix(OWNER, i.id, base_version=i.version)).status == "fixed"
    job = await on_and_write(d, i)
    assert any(f"{len(rows)}건" in n and "다시 읽지 못해" in n for n in job.notices)


async def on_and_write(d, i):
    d = on_desk(Compare(), sources={"fake": Unreadable()})
    i = await ready(d)
    return await d.do(OWNER, i.id, Step("write", replace=True))


async def test_the_summaries_of_picked_items_are_compared_with_the_body_before_writing():
    d = on_desk(Compare())
    base, _ = d.open(OWNER, "weekly", date(2027, 1, 5))
    await d.do(OWNER, base.id, Step("find"))
    base = d.get(base.id)
    said = {x.id: x.summary for x in base.items if x.id in base.picks and x.summary}
    first, *_ = said.values()
    # 한 번 다시 써도 다르면 비운다
    d = on_desk(compare := Compare([first]), Rewrite(lambda t: first))
    i = await ready(d)
    picked = {x for x in compare.sentences[0]}
    assert picked == set(said.values())  # 고른 소식만, 글보다 먼저
    assert first not in {x.summary for x in i.items if x.id in i.picks}
    job = await d.do(OWNER, i.id, Step("write", replace=True))
    assert first not in str(job.notices)
    # 다시 쓴 요약이 맞으면 그것을 남긴다
    d = on_desk(Compare([first]), Rewrite(lambda t: "지어낸 안전 지침은 기록 방식도 정했다."))
    i = await ready(d)
    assert "지어낸 안전 지침은 기록 방식도 정했다." in {x.summary for x in i.items}
    # 답이 없으면 담당자가 본다
    d = on_desk(Compare(silent=[first]))
    i = await ready(d)
    assert first in {r.text for r in d.compared(i)[0] if r.slot.startswith("items.")}


async def test_the_counts_for_measuring():
    c = comparer(Compare(["모든"]), Rewrite(lambda t: "모든 곳이다."), Meter(0.02))
    await c.written(content("모든 정비소가 썼다."), BASE, Spending())
    n = c.counts
    assert (n.asked, n.different, n.rewritten, n.dropped, n.unknown) == (3, 2, 1, 1, 0)
    assert (n.packs, n.distrusted) == (2, 0) and n.usd == pytest.approx(0.06)


def news_of(page):
    """고쳐 볼 소식 하나 — 종전 모양은 분야별 소식의 첫 줄, 새 모양은 첫 분야 쪽의 대표 소식."""
    return page.news[0] if page.news else next(p for p in page.field_pages if p.title.text)


def with_body(page, body):
    old = news_of(page)
    new = old.model_copy(update={"body": body})
    key = "news" if page.news else "field_pages"
    return {key: [new if r is old else r for r in getattr(page, key)]}


class Loose(FakePeriodicalWriter):
    """첫 문장이 앞말을 받거나 본문이 빈 월간호를 쓴다."""

    async def write(self, request, *, spending):
        got = await super().write(request, spending=spending)
        first = news_of(got).body[0]
        news = with_body(got, [first.model_copy(update={"text": f"또한 {first.text}"})])
        notes = [n.model_copy(update={"body": []}) for n in got.deep.notes]
        deep = got.deep.model_copy(update={"notes": notes})
        return got.model_copy(update={**news, "deep": deep})


class Leaning(FakePeriodicalWriter):
    """둘째 문장이 첫 문장을 받는 소식."""

    async def write(self, request, *, spending):
        got = await super().write(request, spending=spending)
        first = news_of(got).body[0]
        more = first.model_copy(update={"text": f"또한 이번에 {first.text}"})
        bad = first.model_copy(update={"text": f"모든 {first.text}"})
        return got.model_copy(update=with_body(got, [bad, more]))


@pytest.mark.parametrize("writer", [Loose(), Leaning()])
async def test_a_month_polished_after_writing_has_nothing_left_to_compare(writer):
    d = on_desk(Compare(["모든"]), writer=writer)
    i = await ready(d, "monthly")
    assert not news_of(i.content).body[0].text.startswith("또한")
    assert all(n.body for n in i.content.deep.notes)
    _, left = rules.review(i, d._ground(i))
    # 표지와, 새 모양에서 담당자가 막 고른 시사점만
    assert {q.slot.split(".")[0] for q in left} - {"implications"} == {"cover"}


# ── 월간 — 주간호에서 이미 견준 요약 ─────────────────────────
async def month_from(compare, *, weekly_compared):
    """1주의 주간호를 그 설정으로 확정하고, 견주기를 켠 채 나머지 주를 빼고 월간을 쓴다."""
    d = on_desk(compare)
    comparing, compared = d._comparer, d.settings
    if not weekly_compared:
        d._comparer, d.settings = None, settings()
    week = await ready(d)
    if d._comparer:
        await d.do(OWNER, week.id, Step("compare"))
        week = d.get(week.id)
    await d.fix(OWNER, week.id, base_version=week.version)
    d._comparer, d.settings = comparing, compared
    compare.calls.clear()
    i, _ = d.open(OWNER, "monthly", date(2027, 1, 5))
    weeks = [w.model_copy(update={"choice": "skip"}) for w in d.week_choices(i)]
    i = d.choose_weeks(OWNER, i.id, base_version=i.version, weeks=weeks)
    for step in ("find", "plan"):
        await d.do(OWNER, i.id, Step(step))
    i = d.get(i.id)
    plan = {"picks": i.plan.picks, "topic": i.plan.topics[0].id}
    i = d.choose_plan(OWNER, i.id, base_version=i.version, **plan)
    job = await d.do(OWNER, i.id, Step("write"))
    assert job.status == "done", job.message
    return d, d.get(i.id)


async def test_a_summary_compared_in_its_weekly_is_not_asked_again_in_the_month():
    d, i = await month_from(compare := Compare(), weekly_compared=True)
    said = {x.summary for x in i.items if x.id in i.picks}
    assert said and all(set(call) != said for call in compare.sentences)
    calls = len(compare.calls)  # 월간에서 새로 쓴 글만 — 한 번에 묻는 양에 따라 나뉠 수 있다
    assert sum(map(len, compare.calls)) == len({c.key for c in i.compared if not c.item})
    assert d.compared(i) == ([], 0)
    marks = {c.item: c.state for c in i.compared if c.item}
    assert marks == dict.fromkeys(i.picks, "same")
    await d.do(OWNER, i.id, Step("write", replace=True))
    assert len(compare.calls) == 2 * calls


async def test_a_summary_from_a_weekly_fixed_without_comparing_is_asked():
    d, i = await month_from(compare := Compare(), weekly_compared=False)
    said = {x.summary for x in i.items if x.id in i.picks}
    assert set(compare.sentences[0]) == said and len(compare.calls) > 1


def test_an_entered_summary_never_compared_waits_for_the_person_in_the_month():
    entered = news(1, "가상 공장이 시험했다.", origin="entered")
    week = issue(items=[entered], picks=["n1"])
    now = issue("monthly", items=[entered], picks=["n1"])
    assert rules.carried(now, [week]) == []
    marked = week.model_copy(update={"compared": rules.with_summary(week, entered, "same")})
    assert [c.state for c in rules.carried(now, [marked])] == ["same"]
    other = marked.model_copy(update={"items": [entered.model_copy(update={"summary": "딴 글."})]})
    assert rules.carried(now, [other]) == []
    doubted = now.model_copy(update={"compared": [rules.item_mark(entered, "unknown")]})
    assert [c.state for c in rules.carried(doubted, [marked])] == ["same"]  # 하나만 남는다
