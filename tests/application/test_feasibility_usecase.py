"""타당성 검토서 유스케이스 (ADR 0094) — 가짜 AI·가짜 유사과제 엔진. 자료는 모두 지어낸 것이다."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from rra.application.ports.proposal_reader import ProposalUnreadable
from rra.application.usecases.argon_first import ArgonFirst
from rra.application.usecases.feasibility import (
    NOTICE_NO_BUDGET,
    NOTICE_OVERLAP_FAILED,
    FeasibilityReviewer,
)
from rra.application.usecases.proposal_values import ProposalValues
from rra.application.usecases.read_proposal_hwpx import ReadProposalHwpx
from rra.config_loader import forms_config
from rra.domain.models import OverlapAlert
from rra.domain.models.draft import Section, Sentence
from rra.domain.models.feasibility import SelfCheck
from rra.domain.models.proposal_values import ParsedProposal
from rra.domain.models.request import Budget, ProposalRequest, SimilarChoice
from rra.domain.models.selection import Confirmation
from rra.domain.rules import forms as form_rules
from rra.settings import Settings
from tests.fakes import FakeLLM

ROOT_CONFIG = Path(__file__).parents[2] / "config"
GRADE_KEYS = {"suggested_grade", "grade_reason", "grade_basis"}


@pytest.fixture(scope="module")
def forms():
    return forms_config(Settings(_env_file=None, config_dir=ROOT_CONFIG))


def parsed(forms, **over) -> ParsedProposal:
    values = {
        "title": "시험 배수 개선 연구",
        "budget_amount": "12,000",
        "tech_importance": ["배수로가 자주 막혀 노반이 젖는다."],
        "objective": ["배수 상태를 미리 알아낸다."],
        "method": ["현장 조사 뒤 시험 구간에 센서를 둔다."],
        "utilization": ["시설 점검 계획에 넣는다."],
        "department": "시험연구처",
    }
    values.update(over)
    spec = forms["bylaw_annex02"]
    return ParsedProposal(
        origin="run", values=form_rules.normalize(spec, values), title=values["title"]
    )


def request(**over) -> ProposalRequest:
    base = {"current_state": "현황", "root_cause": "원인", "limitation": "한계", "goal": "목표"}
    base.update(over)
    return ProposalRequest(**base)


ENGINE = [
    OverlapAlert(doc_id="own:a", title="지어낸 과제 가", tier="own", similarity=0.9, blocking=True),
    OverlapAlert(
        doc_id="ntis:b",
        title="지어낸 과제 나",
        tier="national_rnd",
        similarity=0.8,
        blocking=False,
        judgment="partial",
    ),
    OverlapAlert(
        doc_id="alio:c",
        title="지어낸 과제 다",
        tier="external",
        similarity=0.7,
        blocking=False,
        judgment="different",
    ),
]


class Engine:
    def __init__(self, alerts=ENGINE, fail: bool = False):
        self.alerts, self.fail, self.calls = list(alerts), fail, []

    async def __call__(self, req, principal):
        self.calls.append((req, principal))
        if self.fail:
            raise RuntimeError("검색 실패")
        return self.alerts


GOOD = {
    "necessity": [
        {"text": "노반이 젖는 문제를 줄일 연구가 필요함.", "basis": ["tech_importance"]},
        {"text": "사고가 40% 줄어듦.", "basis": ["tech_importance"]},  # 지어낸 수치
        {"text": "다른 칸을 봄.", "basis": ["made_up_key"]},  # 없는 항목
    ],
    "rd_cost": [
        {
            "text": "소요예산 12,000천원의 산출 근거를 확인할 필요가 있음.",
            "basis": ["budget_amount", "method"],
        }
    ],
    "criteria": {
        "scope": {"verdict": "met", "reason": "목적과 방법의 범위가 맞음.", "basis": ["objective"]},
        "overlap": {"verdict": "partly", "reason": "확인 필요 과제가 있음.", "rows": ["S1"]},
        "method": {
            "verdict": "partly",
            "reason": "검증 방법이 더 필요함.",
            "basis": ["method"],
            "rows": ["S7"],
        },  # 없는 행
        "practical": {"verdict": "met", "reason": "활용 계획이 있음.", "basis": ["utilization"]},
    },
    "grade": {"value": "B", "reason": "중복 여부를 세부 검토할 필요가 있음.", "rows": ["S1"]},
    "advice": [{"text": "유사과제와 다른 점을 밝히면 좋음.", "basis": ["method"], "rows": ["S2"]}],
}


def reviewer(forms, llm, engine=None) -> FeasibilityReviewer:
    return FeasibilityReviewer(
        ask=ArgonFirst(None, llm) if llm is not None else None,
        system="시험 지시문",
        proposal_spec=forms["bylaw_annex02"],
        review_spec=forms["standard_annex02"],
        overlap=engine if engine is not None else Engine(),
    )


async def test_ai_opinions_are_checked_before_they_are_kept(forms):
    llm = FakeLLM([json.dumps(GOOD, ensure_ascii=False)])
    out = await reviewer(forms, llm).review(parsed(forms), request=request())
    review = out.review
    assert [o.text for o in review.necessity] == ["노반이 젖는 문제를 줄일 연구가 필요함."]
    assert [r.key for r in review.criteria] == ["scope", "overlap", "method", "practical"]
    by_key = {r.key: r for r in review.criteria}
    assert by_key["method"].verdict == "unknown" and by_key["method"].reason == ""  # 버림
    # '중복 여부' 는 엔진 결과로 — AI 가 "partly" 를 써도 엔진의 확인 필요 행으로 정한다
    assert by_key["overlap"].verdict == "needs_check" and by_key["overlap"].rows == [
        "own:a",
        "ntis:b",
    ]
    assert review.suggested_grade == "B" and review.grade_reason
    assert review.ai.status == "ok" and review.ai.dropped == 3
    assert any("3개를 뺐습니다" in n for n in review.notices)
    assert out.values["necessity"] == ["노반이 젖는 문제를 줄일 연구가 필요함."]
    assert out.values["rd_cost"][0] == "제안서 소요예산(추정액): 12,000천원"
    assert out.values["grade"] == "" and out.values["result_reason"] == []  # 확정 칸은 검토자 몫
    # 프롬프트에는 내부 문서 번호가 가지 않는다 — 행 번호(S1 …)만
    prompt = llm.calls[0]
    assert "own:a" not in prompt and 'id="S1"' in prompt and "지어낸 과제 가" in prompt


async def test_overlap_rows_are_the_engine_result_with_proposer_choices(forms):
    engine = Engine()
    req = request(similar_choices=[SimilarChoice(doc_id="alio:c", choice="similar")])
    out = await reviewer(forms, FakeLLM(["{}"]), engine).review(parsed(forms), request=req)
    assert [r.doc_id for r in out.review.overlap] == ["own:a", "ntis:b", "alio:c"]
    # [유사함] = 제안자 선택, 없으면 AI 판정 기본 선택(일부 겹침 → 유사함, 다름 → 아님)
    assert [r.similar for r in out.review.overlap] == [False, True, True]
    assert engine.calls[0][0] is req  # 앱 제안서는 그 ② 입력을 그대로 엔진에 넘긴다
    assert out.review.overlap_status == "checked"
    assert out.values["prior_research"][0].startswith("유사과제 검색 결과 3건")


async def test_ai_failure_fills_only_what_rules_can(forms):
    llm = FakeLLM([], fail_at={0})
    out = await reviewer(forms, llm).review(parsed(forms), request=request())
    review = out.review
    assert review.ai.status == "failed" and review.ai.reason
    assert review.necessity == [] and review.rd_cost == [] and review.suggested_grade is None
    assert any(n.startswith("AI 검토 의견을 받지 못했습니다") for n in review.notices)
    by_key = {r.key: r for r in review.criteria}
    assert [r.verdict for r in review.criteria] == ["unknown", "needs_check", "unknown", "unknown"]
    assert by_key["overlap"].reason.startswith("유사과제 검색 결과 3건")  # 엔진 결과(규칙)
    assert by_key["scope"].reason == ""
    values = out.values
    assert values["project_title"] == "시험 배수 개선 연구"
    assert values["research_objective"] == ["배수 상태를 미리 알아낸다."]
    assert values["proposal_reason"] == ["배수로가 자주 막혀 노반이 젖는다."]
    assert values["proposer_department"] == ["시험연구처"]
    assert values["prior_research"]  # 중복성 표는 규칙으로
    assert values["necessity"] == [] and values["rd_cost"] == [
        "제안서 소요예산(추정액): 12,000천원"
    ]
    assert len(review.required) == 6


async def test_invalid_json_twice_is_a_failure_not_a_guess(forms):
    llm = FakeLLM(["형식 아님", "여전히 아님"])
    out = await reviewer(forms, llm).review(parsed(forms), request=request())
    assert out.review.ai.status == "failed" and len(llm.calls) == 2  # 교정 재요청 1회


async def test_no_budget_leaves_cost_blank_with_a_notice(forms):
    llm = FakeLLM([json.dumps(GOOD, ensure_ascii=False)])
    out = await reviewer(forms, llm).review(parsed(forms, budget_amount=""), request=request())
    assert out.values["rd_cost"] == [] and out.review.rd_cost == []
    assert NOTICE_NO_BUDGET in out.review.notices
    assert {c.key: c.status for c in out.review.required}["budget"] == "missing"
    assert any("필요한 예산" in a.text for a in out.review.advice)


async def test_search_failure_and_upload_inputs(forms):
    out = await reviewer(forms, FakeLLM(["{}"]), Engine(fail=True)).review(
        parsed(forms), request=request()
    )
    assert out.review.overlap_status == "failed" and NOTICE_OVERLAP_FAILED in out.review.notices
    assert out.values["prior_research"] == []
    engine = Engine(alerts=[])
    up = parsed(forms).model_copy(update={"origin": "upload", "not_found": ["policy_importance"]})
    out = await reviewer(forms, FakeLLM(["{}"]), engine).review(up, request=None)
    sent = engine.calls[0][0]
    assert sent.title_hint == "시험 배수 개선 연구" and "노반" in sent.current_state
    assert out.review.overlap == [] and out.review.overlap_status == "checked"
    assert any("찾지 못한 항목: 정책적 중요도" in n for n in out.review.notices)
    empty = parsed(forms).model_copy(update={"values": {}})
    out = await reviewer(forms, FakeLLM(["{}"]), Engine()).review(empty, request=None)
    assert out.review.overlap_status == "skipped"


async def test_self_check_has_no_grade_even_when_ai_gave_one(forms):
    llm = FakeLLM([json.dumps(GOOD, ensure_ascii=False)])
    out = await reviewer(forms, llm).review(parsed(forms), request=request())
    assert out.review.suggested_grade == "B"
    check = out.self_check()
    assert isinstance(check, SelfCheck)
    assert not GRADE_KEYS & set(check.model_dump(mode="json"))
    assert check.criteria == out.review.criteria and check.overlap == out.review.overlap


# ── 공용 입구 ───────────────────────────────────────────
class Runs:
    async def get_draft(self, user, run_id):
        class View:
            sections = [
                Section(key="title", sentences=[Sentence(text="입구 시험 과제")]),
                Section(key="method", sentences=[Sentence(text="방법.")]),
            ]
            confirmation = Confirmation(choices={"task_type": ["basic"]})
            version = 3

        return View()

    async def load_request(self, user, run_id):
        return request(budget=Budget(amount_thousand_krw=500))


async def test_proposal_values_entry(forms):
    got = await ProposalValues(Runs(), forms["bylaw_annex02"])("staff-x", "r1")
    assert got.origin == "run" and got.run_id == "r1" and got.version == 3
    assert got.title == "입구 시험 과제" and got.values["task_type"] == ["basic"]
    assert got.values["budget_amount"] == "500" and got.not_found == []


class Reader:
    def __init__(self):
        self.seen = []

    async def read(self, data):
        self.seen.append(data)
        return ParsedProposal(origin="upload")


async def test_read_hwpx_entry_checks_before_spawning_a_parser():
    reader = Reader()
    entry = ReadProposalHwpx(reader, max_bytes=100)
    for data, code in ((b"", "empty"), (b"x" * 101, "too_large"), (b"%PDF-1.7", "not_hwpx")):
        with pytest.raises(ProposalUnreadable) as err:
            await entry(data)
        assert err.value.code == code
    assert reader.seen == []
    assert (await entry(b"PK\x03\x04rest")).origin == "upload"


# ── 자가 점검·빈 제안서·초안 전 ─────────────────────────
async def test_self_check_uses_its_own_prompt_and_drops_grade_talk(forms):
    answer = dict(GOOD) | {
        "advice": [
            {"text": "B등급 수준이라 보완이 필요함.", "basis": ["method"]},
            {"text": "방법을 구체화하면 좋음.", "basis": ["method"]},
        ]
    }
    llm = FakeLLM([json.dumps(answer, ensure_ascii=False)])
    rv = FeasibilityReviewer(
        ask=ArgonFirst(None, llm),
        system="검토서 지시문",
        self_check_system="자가 점검 지시문",
        proposal_spec=forms["bylaw_annex02"],
        review_spec=forms["standard_annex02"],
        overlap=Engine(),
    )
    out = await rv.review(parsed(forms), request=request(), self_check=True)
    assert llm.systems == ["자가 점검 지시문"]
    assert out.review.suggested_grade is None  # 등급 칸을 읽지 않는다
    check = out.self_check()
    assert [o.text for o in check.advice if "B등급" in o.text] == []
    assert "방법을 구체화하면 좋음." in [o.text for o in check.advice]


async def test_no_body_means_no_ai_call(forms):
    llm = FakeLLM([json.dumps(GOOD, ensure_ascii=False)])
    title_only = parsed(forms).model_copy(
        update={
            "values": form_rules.normalize(
                forms["bylaw_annex02"], {"title": "제목만", "department": "시험연구처"}
            )
        }
    )
    out = await reviewer(forms, llm).review(title_only, request=request())
    assert llm.calls == [] and out.review.ai.status == "skipped"
    assert out.review.suggested_grade is None
    assert [c.status for c in out.review.required] == ["missing"] * 6


class NotReadyRuns(Runs):
    def __init__(self, status: str, sections=None):
        self.status, self.sections = status, sections

    async def get_draft(self, user, run_id):
        view = await super().get_draft(user, run_id)
        view.state = type("S", (), {"status": self.status})()
        if self.sections is not None:
            view.sections = self.sections
        return view


async def test_proposal_values_refuses_proposals_without_a_draft(forms):
    from rra.application.usecases.proposal_values import ProposalNotReady

    for status in ("queued", "running", "failed", "invalid", "interrupted"):
        with pytest.raises(ProposalNotReady):
            await ProposalValues(NotReadyRuns(status), forms["bylaw_annex02"])("u", "r1")
    title_only = [Section(key="title", sentences=[Sentence(text="제목만")])]
    with pytest.raises(ProposalNotReady):
        await ProposalValues(NotReadyRuns("drafted", title_only), forms["bylaw_annex02"])("u", "r1")
    ok = await ProposalValues(NotReadyRuns("editing"), forms["bylaw_annex02"])("u", "r1")
    assert ok.title == "입구 시험 과제"


async def test_reproduced_grade_leak_is_closed_in_review_and_self_check(forms):
    """검토자 재현 — 본문 'C등급 수준' + AI advice 'C등급 수준의 제안이므로…' → 둘 다에서 빠진다."""
    body = "대상 교량은 현재 C등급 수준으로 보수가 시급하다."
    leak = "C등급 수준의 제안이므로 연구 방법을 보완하면 좋음."
    answer = dict(GOOD) | {"advice": [{"text": leak, "basis": ["method"]}]}
    proposal = parsed(forms, tech_importance=[body])
    for self_check in (False, True):
        llm = FakeLLM([json.dumps(answer, ensure_ascii=False)])
        out = await reviewer(forms, llm).review(proposal, request=request(), self_check=self_check)
        texts = [o.text for o in out.review.advice] + [o.text for o in out.self_check().advice]
        assert leak not in texts


async def test_proposal_values_passes_unclear_items(forms):
    class ManyRuns(Runs):
        async def get_draft(self, user, run_id):
            view = await super().get_draft(user, run_id)
            view.sections = [
                Section(key="title", sentences=[Sentence(text="제목")]),
                Section(key="method", sentences=[Sentence(text=f"문장 {i}.") for i in range(401)]),
                Section(key="objective", sentences=[Sentence(text="목적.")]),
            ]
            return view

    got = await ProposalValues(ManyRuns(), forms["bylaw_annex02"])("u", "r1")
    assert got.unclear == {"method": "bad_value"} and got.values["method"] == []
    assert got.values["objective"] == ["목적."]


def test_stored_unclear_codes_are_filtered_when_reread(forms):
    from rra.application.usecases.feasibility_docs import FeasibilityDesk
    from rra.domain.models.project import WorkDoc

    desk = FeasibilityDesk(
        projects=None,
        reviewer=None,
        proposal_values=None,
        read_hwpx=None,
        review_spec=forms["standard_annex02"],
        proposal_spec=forms["bylaw_annex02"],
        settings=None,
    )
    doc = WorkDoc(
        id="d-aaaaaaaaaaaa",
        user="u",
        kind="feasibility_review",
        form_id="standard_annex02",
        content={
            "upload": {
                "values": {"method": ["방법."]},
                "not_found": [],
                "unclear": {
                    "task_type": "multiple_marks",
                    "objective": "<b>evil</b>",  # 모르는 코드
                    "no_such_item": "bad_value",  # 서식에 없는 항목
                },
            }
        },
    )
    assert desk.uploaded(doc).unclear == {"task_type": "multiple_marks"}
