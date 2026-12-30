"""저장 모델 ↔ 공유 시험 자료 견주기 (ADR 0125) — 저장되는 pydantic 모델의 칸이 `shared_samples` 에
표식으로 들어 있는지 자동으로 본다. 모델에 칸을 더하고 시험 자료를 잊으면 `gaps` 가 그 칸을 말한다.

`STORED` 는 문서 종류 → {자료 안의 자리: 저장 모델}. 자리의 `[]` 는 모든 줄. 서식 값(`values`)은
서식 등록에서 만들어지므로 여기 없다. 모델이 없는 자리(사전 그대로 저장)는 이름만 적는다."""

from __future__ import annotations

import re
import types
from collections.abc import Iterable, Mapping
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel

from rra.domain.models import patents, promo, slides
from rra.domain.models.budget import EstimateResult
from rra.domain.models.budget_reference import BudgetReference
from rra.domain.models.feasibility import FeasibilityReview, OverlapRow, SelfCheck
from rra.domain.models.figure_job import FigureJob
from rra.domain.models.final_report import FinalReport
from rra.domain.models.final_report_work import ReportWork
from rra.domain.models.marks import VersionMarks
from rra.domain.models.outcomes import OutcomesContent
from rra.domain.models.plans import BudgetInput, BudgetResult, PlanInfo, SelfEval
from rra.domain.models.proposal_values import ParsedProposal
from rra.domain.models.refine import RefineContent
from rra.domain.models.report_upload import ReportRead
from rra.domain.models.review import DraftVersion
from rra.domain.models.run import RunState
from rra.domain.models.selection import Confirmation
from rra.domain.models.trend_report import CatalogEntry, ReportContent
from rra.domain.rules import report_upload
from rra.domain.rules.plans import BudgetContext

_AI = ("status", "reason", "dropped")
STORED: dict[str, dict[str, type[BaseModel] | tuple[str, ...]]] = {
    "proposal": {},
    "feasibility_review": {
        "content.review": FeasibilityReview,
        "content.upload": ParsedProposal,
        "content.source": ("origin", "run_id", "version", "file"),
    },
    "self_check": {
        "content.check": SelfCheck,
        "content.source": ("origin", "run_id", "version"),
    },
    "research_plan": {
        "content.budget_ctx": tuple(BudgetContext().dump()),
        "content.budget": BudgetInput,
        "content.budget_result": BudgetResult,
        "content.plan": PlanInfo,
        "content.plan.overlap_rows[]": OverlapRow,
        "content.plan.ai": _AI,
        "content.source": ("origin", "run_id", "version"),
    },
    "plan_self_eval": {
        "content.eval": SelfEval,
        "content.eval.ai": _AI,
        "content.source": ("origin", "doc_id", "version"),
    },
    "expected_outcomes": {"content": OutcomesContent},
    "refined_proposal": {"content": RefineContent},
    "trend_report": {"content": ReportContent, "meta.trends_catalog[]": CatalogEntry},
    "prior_art": {"content": patents.PriorArtContent},
    "invention_disclosure": {"content": patents.DisclosureContent},
    "patent_spec": {"content": patents.SpecContent},
    "slides": {"content": slides.SlidesContent},
    "promo": {
        "content": promo.PromoContent,
        "meta.promo_source": promo.PromoSource,
        "meta.promo_stage": promo.StageMeta,
    },
    "report": {"meta.report_upload": tuple(report_upload.summary(ReportRead()))},
    "budget_estimate": {
        "content.budget": BudgetInput,
        "content.budget_result": EstimateResult,
        "meta.budget_reference": BudgetReference,
    },
    "final_report": {"content": FinalReport, "meta.final_report": ReportWork},
}

# 표식을 넣을 수 없어 정해진 값을 쓰는 글 칸 — 자리에 놓인 값이 규칙을 지나야 읽히는 것들
FIXED_TEXT = {
    "id": "문서 안의 번호(고르기와 짝)",
    "ref": "자료 지문(짝을 맞춘다)",
    "key": "항목·종류 이름",
    "chosen": "고른 번호",
    "more_chosen": "고른 번호",
    "ids": "고른 번호",
    "keys": "체크 항목 이름",
    "kind": "종류 이름",
    "sign": "도면 부호",
    "searched_at": "시각",
    "checked_at": "시각",
    "contact": "늘 빈칸",
    "code": "점검 이름",
    "status": "상태 이름",
    "live_status": "상태 이름",
    "placeholder": "글머리가 있으면 빈칸",
    "image": "그림 지문(모양이 정해져 있다)",
    "sections": "명세서 항목(값마다 표식)",
    "values": "서식 값",
    "original": "서식 값",
    "final": "서식 값",
    "proposal": "서식 값",
}
# 산출내역 입력의 숫자 글 — 계산이 되어야 해서 서로 다른 정해진 값
NUMBER_TEXT = frozenset({"base", "rate", "amount", "quantity", "price", "months", "total"})
NUMBER_TEXT |= {"start", "end", "type"}
# 순번·버전·눈금처럼 뜻 있는 값이라야 하는 정수 칸
FIXED_NUMBER = frozenset(
    {"n", "sources", "schema_version", "plan_version", "refers", "points", "score", "scored"}
    | {"level", "max_total", "sentence", "months", "indirect_rate_percent"}
)
MARK = re.compile(r"ZQ\d+K|7301\d{5}|0\.7301\d+")


def at(value: Any, path: str) -> list[Any]:
    """자리 → 그 자리의 값 모두."""
    found = [value]
    for name in path.replace("[]", ".[]").split("."):
        if name == "[]":
            found = [x for v in found if isinstance(v, list) for x in v]
        else:
            found = [v[name] for v in found if isinstance(v, Mapping) and name in v]
    return found


# 제안서(ADR 0128)는 작업 문서가 아니라 제안서 폴더의 여러 파일이다
# (`tests/shared_proposal_samples`)
STORED_PROPOSAL: dict[str, type[BaseModel]] = {
    "version": DraftVersion,
    "confirmation": Confirmation,
    "state": RunState,
    "marks": VersionMarks,
    "job": FigureJob,
}


def gaps(kind: str, content: Mapping[str, Any], meta: Mapping[str, Any]) -> list[str]:
    """시험 자료에 없거나 표식이 없는 저장 칸."""
    return gaps_in(STORED[kind], {"content": content, "meta": meta})


def gaps_in(shapes: Mapping[str, Any], root: Mapping[str, Any]) -> list[str]:
    out: list[str] = []
    for path, shape in shapes.items():
        rows = at(root, path)
        if isinstance(shape, tuple):
            out += [f"{path}.{n}" for n in shape if not any(n in r for r in rows)]
        else:
            out += _missing(shape, rows, path)
    return out


def _missing(model: type[BaseModel], rows: list[Any], path: str) -> Iterable[str]:
    rows = [r for r in rows if isinstance(r, Mapping)]
    out: list[str] = []
    for name, info in model.model_fields.items():
        if info.exclude:  # 저장되지 않는 칸 (만드는 동안만 나르는 값)
            continue
        here = f"{path}.{name}"
        values = [r[name] for r in rows if r.get(name) is not None]
        nested, leaf = _parts(info.annotation)
        if nested is not None:
            inner = [x for v in values for x in _instances(v, nested)]
            out += _missing(nested, inner, here) if inner else [here]
        elif not values:
            out.append(here)
        elif leaf is str and name not in FIXED_TEXT and name not in NUMBER_TEXT:
            out += [] if MARK.search(str(values)) else [f"{here} (표식 없음)"]
        elif leaf in (int, float) and name not in FIXED_NUMBER:
            out += [] if MARK.search(str(values)) else [f"{here} (표식 없음)"]
    return out


def _instances(value: Any, model: type[BaseModel]) -> list[Mapping[str, Any]]:
    """목록·사전으로 싸인 모델 값을 꺼낸다."""
    if isinstance(value, list):
        return [x for v in value for x in _instances(v, model)]
    if not isinstance(value, Mapping):
        return []
    if value and not set(value) & set(model.model_fields):  # {이름: 모델}
        return [x for v in value.values() for x in _instances(v, model)]
    return [value]


def _parts(annotation: Any) -> tuple[type[BaseModel] | None, Any]:
    """칸의 형 → (안에 든 모델, 잎의 형). 열거값(Literal)·참거짓은 잎의 형이 None."""
    origin = get_origin(annotation)
    if origin is Literal:
        return None, None
    if origin in (Union, types.UnionType, list, tuple):
        for arg in get_args(annotation):
            nested, leaf = _parts(arg)
            if nested is not None or leaf is not None:
                return nested, leaf
        return None, None
    if origin is dict:
        return _parts(get_args(annotation)[1])
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        return annotation, None
    if annotation in (str, int, float):
        return None, annotation
    return None, None
