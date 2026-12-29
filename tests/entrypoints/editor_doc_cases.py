"""편집 화면이 여는 작업 문서의 전 종류 시험표 (ADR 0136). **종류를 더하면 `CASES` 에 한 줄** —
없으면 `test_every_kind_is_in_the_table` 이 실패한다. 자료는 모두 지어낸 것이다."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from rra.domain.rules import trend_report as trend


@dataclass(frozen=True)
class Refused:
    """저장 규칙이 거절하는 글 — 새 문단으로 덧붙이거나(new) 표의 첫 줄에 적는다."""

    cell: str
    text: str
    says: str


@dataclass(frozen=True)
class Case:
    content: dict[str, Any]
    path: str  # 내려받는 주소
    editable: frozenset[str]
    locked: frozenset[str]
    refused: tuple[Refused, ...]
    meta: dict[str, Any] = field(default_factory=dict)
    form_id: str | None = None
    # 저장할 때 앱이 함께 바꾸는 내용의 이름 (그 밖의 것은 한 글자도 달라지지 않는다)
    touched: frozenset[str] = frozenset()
    top: frozenset[str] = frozenset({"values"})  # 고치는 글이 들어 있는 내용의 이름
    no_new: frozenset[str] = frozenset()  # 새 문단을 덧붙일 수 없는 칸


REPORT_VALUES = {
    "field": ["technology"],
    "category": [],
    "project_title": "배수 상태 점검 방법 연구",
    "lead": "",
    "period": "지어낸 기간",
    "conduct_method": ["self", "advisory"],
    "background": ["배수가 늦어지는 곳을 눈으로만 살핀다.", "점검 기록이 흩어져 있다."],
    "goal": ["배수 상태를 살피는 방법을 만든다."],
    "results": ["현장에서 방법을 써 보았다."],
    "outcome_technical": ["점검 절차를 정리했다."],
    "papers": [{"title": "지어낸 논문", "journal": "지어낸 학술지"}],
}
PROPOSAL_VALUES = {
    "title": "배수 상태 점검 방법 연구",
    "department": "지어낸 부서",
    "task_type": ["applied"],
    "policy_importance": ["배수 관리가 필요하다."],
    "tech_importance": ["지금은 눈으로만 살핀다.", "기록이 흩어져 있다."],
    "objective": ["점검 방법을 만든다."],
    "method": ["현장에서 자료를 모은다."],
    "utilization": ["점검 지침에 넣는다."],
}
REFS = [
    trend.CatalogEntry(ref=f"ref{i}", title=f"지어낸 자료 {name}", source_label="지어낸 자료원")
    for i, name in enumerate(("가", "나", "다"), start=1)
]
AI = {"ok": True, "called": True, "reason": None}
FORM_KEYS = frozenset(
    "field category project_title lead members period fund_government fund_korail fund_total "
    "conduct_method conduct_detail background goal main_content plan_changes results "
    "outcome_economic outcome_technical outcome_other task_type utilization_methods "
    "utilization_plan dissemination utilization_record obstacles suggestions "
    "intellectual_property licenses papers promotion prototype other_outcomes".split()
)
PERSONAL = frozenset(
    "proposed_on proposer_rank proposer_name proposer_phone head_rank head_name head_phone "
    "seal".split()
)

CASES: dict[str, Case] = {
    "report": Case(
        form_id="bylaw_annex06",
        content={"values": REPORT_VALUES, "report_phase": "interim"},
        path="/v1/docs/{id}/hwpx",
        editable=FORM_KEYS,
        locked=frozenset(),
        refused=(
            Refused("goal", "가" * 4990, "칸 하나는 5,000자까지입니다"),
            Refused("papers", "가" * 5001, "너무 깁니다"),
        ),
    ),
    "feasibility_review": Case(
        form_id="standard_annex02",
        content={
            "values": {
                "project_title": "배수 상태 점검 방법 연구",
                "review_background": ["지어낸 부서에서 제안한 과제의 검토"],
                "research_objective": ["점검 방법을 만든다."],
                "proposal_reason": ["지금은 눈으로만 살핀다."],
                "prior_research": ["겹치는 과제를 찾지 못했다."],
                "necessity": ["점검 기록이 흩어져 있어 필요하다."],
                "grade": "",
            },
            "generated": {"necessity": ["점검 기록이 흩어져 있어 필요하다."]},
            "review": {"suggested_grade": "B", "grade_reason": "지어낸 참고 사유"},
            "source": {"origin": "run", "run_id": "r-x", "version": 1},
        },
        path="/v1/docs/{id}/hwpx",
        editable=frozenset(
            "project_title reviewer reviewed_on contact review_background research_objective "
            "proposer_department proposal_reason prior_research necessity rd_cost result_reason "
            "other_opinion".split()
        ),
        locked=frozenset({"grade"}),
        refused=(Refused("necessity", "가" * 4001, "너무 깁니다"),),
    ),
    "trend_report": Case(
        content={
            "topic": "배수 상태 점검",
            "search": {"searched_at": "2026-12-01T00:00:00+00:00", "queries": ["배수 점검"]},
            "sections": [
                {
                    "key": "summary",
                    "sentences": [{"text": "배수 상태를 살피는 연구가 있다.", "sources": [1, 2]}],
                },
                {
                    "key": "domestic",
                    "found": 2,
                    "sentences": [
                        {"text": "수위를 재는 방법을 다룬 연구가 있다.", "sources": [2]},
                        {"text": "영상으로 살피는 방법을 다룬 연구도 있다.", "sources": [3]},
                    ],
                },
                {"key": "foreign", "status": "no_material"},
                {"key": "patents", "status": "no_material"},
                {"key": "own", "status": "no_material"},
                {
                    "key": "implications",
                    "sentences": [{"text": "두 방법을 함께 볼 수 있다.", "sources": [1]}],
                },
            ],
            "sources": [{**e.model_dump(), "n": n} for n, e in enumerate(REFS, start=1)],
            "ai": AI,
        },
        meta={trend.META_KEY: [e.model_dump() for e in REFS]},
        path="/v1/trends/{id}/hwpx",
        editable=frozenset({"summary", "domestic", "implications"}),
        locked=frozenset({"topic", "searched", "notice", "foreign", "patents", "own", "sources"}),
        refused=(Refused("domestic", "새로 쓴 문장이다.", "출처 번호가 없는 문장"),),
        touched=frozenset({"edited"}),
        top=frozenset({"sections", "sources"}),
        no_new=frozenset({"summary", "domestic", "implications"}),
    ),
    "prior_art": Case(
        content={
            "source": {"title": "배수 상태 점검 방법 연구"},
            "summary": ["배수 상태를 살피는 기술이다."],
            "search": {"searched_at": "2026-12-01T00:00:00+00:00", "queries": ["배수 점검"]},
            "patents": [
                {"ref": "p1", "title": "수위를 재는 장치", "gist": "수위를 잰다"},
                {"ref": "p2", "title": "영상으로 살피는 장치", "gist": "영상을 본다"},
            ],
            "comparisons": [{"ref": "p1", "common": "수위를 본다", "difference": "장소가 다르다"}],
            "ai": AI,
        },
        path="/v1/patents/{id}/hwpx",
        editable=frozenset({"summary", "comparisons"}),
        locked=frozenset({"banner", "project", "searched", "queries", "patents"}),
        refused=(Refused("summary", "가" * 2001, "너무 깁니다"),),
        top=frozenset({"summary", "comparisons"}),
    ),
    "invention_disclosure": Case(
        content={
            "values": {
                "invention_title": "배수 상태 점검 장치",
                "tech_field": ["배수 상태를 살피는 장치에 관한 것이다."],
                "background": ["지금은 눈으로만 살핀다."],
                "solution": ["수위를 재서 알린다.", "기록을 남긴다."],
                "prior_art": ["수위를 재는 장치"],
                "related_project": "배수 상태 점검 방법 연구",
            },
            "ai": AI,
        },
        path="/v1/patents/{id}/hwpx",
        editable=frozenset(
            "invention_title tech_field background problem solution effects embodiment "
            "disclosure_status".split()
        ),
        locked=frozenset({"banner", "prior_art", "related_project", "inventors", "contribution"}),
        refused=(Refused("solution", "가" * 2001, "너무 깁니다"),),
    ),
    "patent_spec": Case(
        content={
            "basis": ["수위를 재는 감지부와 기록부를 둔다."],
            "sections": {
                "tech_field": ["배수 상태를 살피는 장치에 관한 것이다."],
                "embodiment": ["감지부(10)가 수위를 잰다.", "기록부(20)가 값을 남긴다."],
            },
            "reference_signs": [{"sign": "10", "name": "감지부"}, {"sign": "20", "name": "기록부"}],
            "claims": [
                {"n": 1, "kind": "independent", "refers": None, "text": "감지부를 둔 점검 장치."},
                {"n": 2, "kind": "dependent", "refers": 1, "text": "기록부를 더 둔 점검 장치."},
                {"n": 3, "kind": "dependent", "refers": 2, "text": "값을 알리는 점검 장치."},
            ],
            "check": [],
            "ai": AI,
        },
        path="/v1/patents/{id}/hwpx",
        editable=frozenset(
            "tech_field background problem solution effects drawings embodiment reference_signs "
            "claims".split()
        ),
        locked=frozenset({"banner", "check"}),
        refused=(
            Refused("claims", "제9항에 있어서, 덮개를 둔 장치.", "앞의 청구항만 인용"),
            Refused("claims", "제1항 또는 제2항에 있어서, 덮개를 둔 장치.", "한 항만 적어"),
            Refused("reference_signs", "가나", "부호는 숫자"),
        ),
        touched=frozenset({"check", "checked_at"}),
        top=frozenset({"sections", "reference_signs", "claims"}),
    ),
    "promo": Case(
        content={
            "stage": "final",
            "kinds": ["press", "news", "video"],
            "press": {
                "title": "배수 상태를 살피는 방법을 만들었다",
                "subtitle": "점검 기록을 한곳에 모은다",
                "body": ["배수 상태를 살피는 방법을 만들었다.", "점검 시간이 20% 줄었다."],
            },
            "news": {"title": "배수 점검 방법 소식", "body": ["새 점검 방법을 알린다."]},
            "video": {
                "scenes": [
                    {"scene": "배수로 모습", "caption": "배수로를 살핀다", "narration": "살펴본다"}
                ]
            },
            "ai": AI,
        },
        meta={"promo_source": {"title": "배수 상태 점검 방법 연구", "year": 2025}},
        path="/v1/promo/{id}/hwpx",
        editable=frozenset(
            "press_title press_subtitle press_body news_title news_body video_scenes".split()
        ),
        locked=frozenset({"banner", "press_contact"}),
        refused=(
            Refused("press_body", "점검 시간이 35% 줄었다.", "요약문에 없는 수치"),
            Refused("press_body", "문의처는 지어낸 부서다.", "연락처(전화·메일·문의처)"),
            Refused("video_scenes", "“좋다”라고 말했다.", "누구의 말(인용)"),
        ),
        touched=frozenset({"edited"}),
        top=frozenset({"press", "news", "video"}),
    ),
    "slides": Case(
        content={
            "meeting": "kickoff",
            "title": "배수 상태 점검 방법 연구",
            "slides": [
                {
                    "key": "period_scope",
                    "title": "연구기간 및 연구범위",
                    "basis": [
                        {
                            "ref": "s1",
                            "source": "research_plan",
                            "key": "final_goal",
                            "title": "최종목표",
                            "text": "배수 상태를 12곳에서 살핀다.",
                        }
                    ],
                    "bullets": [
                        {"text": "배수 상태를 살핀다", "origin": "ai", "basis": ["s1"]},
                        {"text": "현장 12곳을 본다", "origin": "ai", "basis": ["s1"]},
                    ],
                    "table": {
                        "title": "추진 일정",
                        "source": "research_plan",
                        "key": "schedule",
                        "columns": ["내용", ""],
                        "rows": [["자료 모으기", "앞 분기"]],
                    },
                },
                {
                    "key": "cooperation",
                    "title": "관계부서의 협조가 필요한 사항",
                    "placeholder": "문서에 아직 이 내용이 없습니다 — 직접 채워 주십시오",
                },
            ],
            "ai": AI,
        },
        path="/v1/slides/{id}/pptx",
        editable=frozenset({"period_scope", "cooperation"}),
        locked=frozenset({"banner", "presenter", "period_scope_table"}),
        refused=(Refused("cooperation", "부서 7곳에 묻는다", "없는 수치"),),
        top=frozenset({"slides"}),
    ),
    "refined_proposal": Case(
        content={
            "original": PROPOSAL_VALUES,
            "check": {},
            "final": PROPOSAL_VALUES,
            "source": {"project_title": "배수 상태 점검 방법 연구"},
        },
        path="/v1/refine/{id}/hwpx",
        editable=frozenset(
            "title budget_account budget_amount task_type policy_importance tech_importance "
            "strategy_alignment strategy_direction strategy_task objective method "
            "expected_management expected_technology expected_standing utilization_methods "
            "utilization overlap_review department".split()
        ),
        locked=PERSONAL,
        refused=(Refused("objective", "가" * 4001, "너무 깁니다"),),
        touched=frozenset({"decisions"}),
        top=frozenset({"final"}),
    ),
}
