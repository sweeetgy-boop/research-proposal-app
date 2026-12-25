"""예상 성과의 종류 — 유스케이스 (ADR 0122). 종류를 나눠 동시에 묻기, 일부 실패·잘린 응답,
쓸 부서, 분야 짐작, 고르기·넣기. 가짜 AI 만 쓴다. 자료는 지어낸 것."""

from __future__ import annotations

import asyncio
import json
import re

import pytest

from rra.config_loader import feature_config
from rra.domain.models.outcomes import OutcomesSettings
from rra.domain.rules import outcomes as rules
from rra.settings import Settings
from tests.application.test_outcomes_usecase import GOOD, IDEA, OWNER, Doc, make

KIND = re.compile(r'<kind key="([^"]+)"')


class KindsLLM:
    """특허·논문 호출에는 GOOD, 종류 호출에는 `replies[종류]`(없으면 빈 목록)."""

    def __init__(self, replies=None, raw=None):
        self.replies, self.raw = replies or {}, raw
        self.prompts: list[str] = []
        self.running = self.most = 0

    async def complete(self, prompt, *, system=None, max_tokens=None, json_mode=False):
        self.prompts.append(prompt)
        self.running += 1
        self.most = max(self.most, self.running)
        await asyncio.sleep(0.01)
        self.running -= 1
        keys = KIND.findall(prompt)
        if not keys:
            return GOOD
        if self.raw is not None and "manual" in keys:
            if isinstance(self.raw, Exception):
                raise self.raw
            return self.raw
        return json.dumps({k: self.replies.get(k, []) for k in keys}, ensure_ascii=False)


def row(title="배수로 막힘 매뉴얼", **kw):
    return {"title": title, "basis": ["goal"], "quote": "막힘을 영상으로 조기에 감지한다", **kw}


def desk_with(llm):
    desk, projects = make(llm)
    desk.settings = feature_config(Settings(), "outcomes", OutcomesSettings)
    return desk, projects


async def content_of(llm, idea=IDEA):
    desk, _ = desk_with(llm)
    doc = await desk.suggest(OWNER, idea=idea)
    return desk, doc, rules.read_content(doc.content)


async def test_kinds_are_asked_together_and_saved_apart():
    llm = KindsLLM({"manual": [row()], "software": [row("배수로 막힘 감지 프로그램")]})
    _, doc, c = await content_of(llm)
    assert len(llm.prompts) == 3 and llm.most == 3  # 특허·논문 1 + 여덟 종류를 넷씩, 동시에
    asked = [k for p in llm.prompts for k in KIND.findall(p)]
    assert len(asked) == len(set(asked)) == 8 and not {"patent", "paper"} & set(asked)
    told = [p for p in llm.prompts if "다른 곳에서 따로 묻는 종류" in p]
    assert len(told) == 1 and "other" in KIND.findall(told[0])
    assert [m.id for m in c.more] == ["manual-1", "software-1"]
    assert {x.branch for x in c.candidates} == {"patent", "paper"}
    assert len(c.asked) == 10 and all(a.ok for a in c.asked)
    # 특허·논문 후보는 종전과 같다
    plain, _ = make()
    before = rules.read_content((await plain.suggest(OWNER, idea=IDEA)).content)
    assert c.candidates == before.candidates
    assert set(before.model_dump()["dropped"].items()) <= set(c.dropped.items())


@pytest.mark.parametrize(
    "raw",
    [
        # 길이 상한에 걸려 잘린 응답 — 앞부분만 조용히 보이지 않아야 한다
        json.dumps({"manual": [row(), row("배수로 막힘 지침")]}, ensure_ascii=False)[:-40],
        "글로 답했습니다",
        '{"result": []}',
        TimeoutError("x"),
    ],
)
async def test_unanswered_kinds_are_not_shown_as_nothing(raw):
    _, _, c = await content_of(KindsLLM(raw=raw))
    failed = {a.key for a in c.asked if not a.ok}
    assert failed == {"manual", "software", "regulation", "prototype"}
    assert all(a.reason for a in c.asked if not a.ok)
    assert c.ai.ok and c.candidates and not c.more


async def test_a_kind_left_out_of_the_answer_is_not_nothing_found():
    answer = {"manual": [row()], "software": None, "regulation": "없음"}
    raw = json.dumps(answer, ensure_ascii=False)
    _, _, c = await content_of(KindsLLM(raw=raw))
    asked = {a.key: (a.ok, a.reason) for a in c.asked}
    assert asked["manual"] == asked["software"] == (True, None)  # null 도 "추천 없음"
    assert asked["regulation"] == asked["prototype"] == (False, "invalid")
    assert asked["facility"] == (True, None)  # 다른 호출
    assert [m.id for m in c.more] == ["manual-1"]


async def test_a_searched_kind_left_out_is_not_nothing_found():
    class OnlyPatent(KindsLLM):
        async def complete(self, prompt, **kw):
            out = await super().complete(prompt, **kw)
            if KIND.findall(prompt):
                return out
            data = json.loads(out)
            return json.dumps({"patent": data["patent"]}, ensure_ascii=False)

    _, _, c = await content_of(OnlyPatent())
    asked = {a.key: a.ok for a in c.asked}
    assert (asked["patent"], asked["paper"], c.ai.ok) == (True, False, True)


@pytest.mark.parametrize("slow", ["manual", "other"])
async def test_the_same_outcome_stays_in_the_first_kind_whichever_call_ends_first(slow):
    class Uneven(KindsLLM):
        async def complete(self, prompt, **kw):
            out = await super().complete(prompt, **kw)
            await asyncio.sleep(0.05 if slow in KIND.findall(prompt) else 0)
            return out

    title = "배수로 막힘 감지 기준"
    reply = {
        "regulation": [row(title)],
        "facility": [row(f"{title} 개정(안)"), row("배수로 막힘 감지 방법")],
        "other": [row(f"{title}안"), row("배수로 막힘 감지 자료집")],
    }
    # 특허와 이름이 같은 시제품은 그대로 둔다
    patent = json.loads(GOOD)["patent"][0]["title"]
    reply["prototype"] = [row(patent)]
    _, doc, c = await content_of(Uneven(reply))
    assert [(m.id, m.title) for m in c.more] == [
        ("regulation-1", title),
        ("prototype-1", patent),
        ("facility-1", "배수로 막힘 감지 방법"),
        ("other-1", "배수로 막힘 감지 자료집"),
    ]
    assert patent in [x.title for x in c.candidates]
    _, _, none = await content_of(KindsLLM())
    assert c.dropped.get("duplicate", 0) - none.dropped.get("duplicate", 0) == 2
    assert c.candidates == none.candidates
    assert "다른 후보와 같은 내용 2개" in rules.dropped_notice({"duplicate": 2})


async def test_other_is_asked_last_even_when_written_first():
    llm = KindsLLM()
    desk, _ = desk_with(llm)
    first = tuple(sorted(desk.settings.kinds, key=lambda k: k.key != "other"))
    desk.settings = desk.settings.model_copy(update={"kinds": first})
    await desk.suggest(OWNER, idea=IDEA)
    (last,) = [p for p in llm.prompts if "other" in KIND.findall(p)]
    assert KIND.findall(last)[-1] == "other"
    assert "컴퓨터 프로그램" in last.split("다른 곳에서 따로 묻는 종류")[1]


async def test_saved_documents_are_not_filtered_again():
    """이 규칙이 생기기 전에 저장한 문서 — 겹친 추천도 그대로 열리고 고를 수 있다."""
    desk, _ = desk_with(KindsLLM({"regulation": [row("배수로 막힘 감지 기준")]}))
    doc = await desk.suggest(OWNER, idea=IDEA)
    first = doc.content["more"][0]
    twin = {**first, "id": "other-1", "kind": "other", "kind_label": "기타"}
    doc.content["more"].append(twin)
    assert [m.id for m in rules.read_content(doc.content).more] == ["regulation-1", "other-1"]


async def test_choosing_a_design_turns_the_filing_caution_on():
    """실용신안·디자인 추천 → 고르기 → 홍보문이 읽는 `chose_patent` 까지."""
    cover = row("배수로 막힘 감지 덮개")  # 이름이 같은 시제품이 있어도 권리는 남는다
    reply = {"prototype": [cover], "utility_design": [cover], "other": [cover], "manual": [row()]}
    desk, _ = desk_with(KindsLLM(reply))
    doc = await desk.suggest(OWNER, idea=IDEA, project_id="p-1")
    ids = [m["id"] for m in doc.content["more"]]
    assert ids == ["manual-1", "prototype-1", "utility_design-1"]
    assert desk.chose_patent(OWNER, "p-1") is False  # 추천만으로는 아니다
    saved = desk.save_choices(OWNER, doc, base_version=1, chosen=["manual-1"]).doc
    assert desk.chose_patent(OWNER, "p-1") is False
    desk.save_choices(OWNER, saved, base_version=2, chosen=["utility_design-1"])
    assert desk.chose_patent(OWNER, "p-1") is True


async def test_nothing_fits_is_a_normal_answer():
    _, _, c = await content_of(KindsLLM())
    assert c.more == [] and all(a.ok for a in c.asked)


async def test_department_comes_from_the_request():
    idea = IDEA.model_copy(update={"beneficiaries": "시설처·전기처"})
    llm = KindsLLM({"manual": [row(department="시설처"), row("배수로 지침", department="차량처")]})
    _, _, c = await content_of(llm, idea)
    assert [m.department for m in c.more] == ["시설처", ""]
    assert all("시설처·전기처" in p for p in llm.prompts)


async def test_field_guess_is_saved_from_the_text():
    idea = IDEA.model_copy(update={"method": "센서와 영상으로 감지하는 장치"})
    _, _, c = await content_of(KindsLLM(), idea)
    assert c.field_guess is not None and c.field_guess.field == "technology"


async def test_plan_source_reads_user_department_and_field():
    values = {
        "project_title": "선로 배수 막힘 영상 감지",
        "dept_user": "시설처",
        "utilization_methods": ["regulation"],
        "task_type": ["development"],
    }
    plan = Doc("d-plan", OWNER, "research_plan", "계획", "p-1", {"values": values})
    reply = row("배수 막힘 매뉴얼", basis=["project_title"], quote="배수 막힘 영상 감지")
    desk, _ = desk_with(KindsLLM({"manual": [{**reply, "department": "시설처"}]}))
    c = rules.read_content((await desk.suggest(OWNER, plan_doc=plan)).content)
    assert c.more[0].department == "시설처"
    assert c.field_guess.field == "management"  # 확정한 체크가 과제유형보다 먼저


async def test_choices_are_split_and_every_kind_goes_into_the_plan():
    desk, doc, c = await content_of(KindsLLM({"manual": [row()]}))
    saved = desk.save_choices(OWNER, doc, base_version=1, chosen=["manual-1"]).doc
    now = rules.read_content(saved.content)
    assert (now.chosen, now.more_chosen) == ([], ["manual-1"])
    plan = Doc("d-plan", OWNER, "research_plan", "계획", "p-1", {"values": {}})
    desk.projects.docs["d-plan"] = plan
    out = desk.apply(OWNER, saved, plan, base_version=1, guard=lambda x: x)
    values = out.plan.doc.content["values"]
    assert values["effect_technical"] == ["예상 성과(안): 매뉴얼·지침 「배수로 막힘 매뉴얼」"]
    assert values["dissemination"][0].endswith("작성·배포 검토") and out.added == 2
    saved = out.outcomes
    with pytest.raises(rules.OutcomesInputError):
        desk.save_choices(OWNER, saved, base_version=saved.version, chosen=["manual-9"])


async def test_old_documents_get_no_new_field_when_saved():
    desk, projects = desk_with(KindsLLM())
    old = {"candidates": [{"id": "patent-1", "branch": "patent", "title": "배수 장치"}]}
    doc = projects.create_doc(OWNER, kind="expected_outcomes", content=old)
    saved = desk.save_choices(OWNER, doc, base_version=1, chosen=["patent-1"]).doc
    assert saved.content == {**old, "chosen": ["patent-1"]}


async def test_cancel_stops_every_call():
    llm = KindsLLM()
    desk, projects = desk_with(llm)
    task = asyncio.create_task(desk.suggest(OWNER, idea=IDEA))
    async with asyncio.timeout(5):  # 함께 묻지 않으면 셋이 되지 않는다 — 멈춰 있지 않게
        while llm.running < 3:
            await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert projects.docs == {}
