"""예상 연구비(안)의 되돌리기 안전 (ADR 0108·0115) — 직전 운영 버전으로 코드를 되돌려도 자료가
망가지거나 규칙이 풀리지 않는다.

직전 운영 버전(G단계 배포분)에는 이 기능도, 문서 종류 `budget_estimate` 도 없다. 그 코드에서:
1. 산출내역 문서는 **모르는 종류**라 잠긴다(제목·"잠김"만 보이고 지울 수만 있다) — 저장 규칙 없이
   아무 값으로나 고쳐지지 않는다. 파일은 한 글자도 바뀌지 않는다.
2. 제안서 요청에는 기존 칸(`budget.account`·`budget.amount_thousand_krw`)만 썼다 — 옛 코드가
   그대로 읽는다(본문 금액은 남는다).
3. 연구계획서: 엔진을 넓혔어도 저장되는 `budget`·`budget_result` 의 꼴은 그대로다 — 직전 버전의
   모델(아래에 그 꼴을 옮겨 고정)로 읽힌다.

"옛 코드"는 같은 자료 폴더로 앱을 다시 조립해 흉내 낸다(`test_rollback_safety.rollback_app`).
표식을 모르는 코드에서 잠기는 것은 그 파일의 `CASES`("budget_estimate")가 본다.
자료·숫자는 모두 지어낸 것이다.
"""

from __future__ import annotations

import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from rra.domain.models import project as project_models
from rra.domain.models.request import ProposalRequest
from rra.domain.rules import doc_lock
from tests.entrypoints.test_projects_api import client_for, new_run, staff
from tests.entrypoints.test_rollback_safety import (
    OWNER_NO,
    Made,
    assert_locked,
    doc_dir,
    folder_row,
    make_budget,
    new_code,
    rollback_app,
    runs_dir,
    stored,
    tree_hash,
)

KIND = "budget_estimate"


# ── 직전 운영 버전의 꼴 (main 26ff4290 `domain/models/plans.py` 에서 옮김 — G단계 배포분과 같다) ──
class _Old(BaseModel):
    model_config = ConfigDict(extra="forbid")  # 모르는 칸이 있으면 읽지 못한다


class OldBudgetProblem(_Old):
    field: str
    message: str


class OldBudgetLine(_Old):
    key: str
    title: str
    amount: int | None = None
    missing: list[str] = Field(default_factory=list)


class OldBudgetResult(_Old):
    months: int | None = None
    months_source: Literal["input", "project", "none"] = "none"
    internal_amounts: list[int | None] = Field(default_factory=list)
    lines: list[OldBudgetLine] = Field(default_factory=list)
    indirect_cap: int | None = None
    indirect_over: bool = False
    single_year: bool = False
    problems: list[OldBudgetProblem] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    proposal_budget: str = ""
    year_note: str = ""


OLD_INPUT_KEYS = {
    "months",
    "internal",
    "external",
    "equipment",
    "activity",
    "commissioned",
    "indirect",
    "none",
    "single_year",
}
OLD_EQUIPMENT_KEYS = {"kind", "item", "spec", "unit", "quantity", "price", "amount", "note"}
# 직전 운영 버전의 제안서 요청 칸(`domain/models/request.py` ProposalRequest·Budget)
OLD_BUDGET_KEYS = {"account", "amount_thousand_krw"}


def old_code_without_the_kind(tmp_path, monkeypatch):
    """직전 운영 버전 흉내 — 기능이 없고(꺼짐) 문서 종류 표에도 `budget_estimate` 가 없다."""
    app = rollback_app(tmp_path, off=("budget",))
    monkeypatch.delitem(project_models.DOC_KIND_LABEL, KIND)
    assert not project_models.is_known_kind(KIND)
    return app


async def test_estimate_is_locked_as_an_unknown_kind_under_the_previous_code(tmp_path, monkeypatch):
    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        made = await make_budget(c, h, tmp_path)
        rid = stored(tmp_path, made.doc_id)["meta"]["run_id"]
        request_before = (await c.get(f"/v1/runs/{rid}/request", headers=h)).json()["request"]
        assert request_before["budget"] == {
            "account": "지어낸 예산과목",
            "amount_thousand_krw": 3750,
        }
    folder = doc_dir(tmp_path, made.doc_id)
    before = tree_hash(folder)

    async with client_for(old_code_without_the_kind(tmp_path, monkeypatch)) as c:
        h = await staff(c, OWNER_NO)
        bare = Made(made.doc_id, made.project_id, made.secrets)
        # 읽기·고치기·버전·내려받기가 모두 409 — 응답에 표의 내용(품명·예산과목)이 없다
        await assert_locked(c, h, bare, label=doc_lock.UNKNOWN_DOC_LABEL)
        row = await folder_row(c, h, made)
        assert (row["locked"], row["kind_label"]) == (True, doc_lock.UNKNOWN_DOC_LABEL)
        assert row["title"].startswith("연구개발비 산출내역(안)")
        # 기능 경로는 없다(옛 코드에는 그 모듈이 없다)
        assert (await c.get(f"/v1/budget/{made.doc_id}", headers=h)).status_code == 404
        # 그 종류로 새 문서를 만들 수 없다(규칙 없이 만들어지지 않는다)
        r = await c.post(
            f"/v1/projects/{made.project_id}/docs", headers=h, json={"kind": KIND, "title": "x"}
        )
        assert r.status_code == 422
        # 제안서는 그대로 열리고 본문 금액도 남아 있다
        request_after = (await c.get(f"/v1/runs/{rid}/request", headers=h)).json()["request"]
        assert request_after == request_before
        assert (await c.get(f"/v1/runs/{rid}/draft", headers=h)).status_code == 200
        project = (await c.get(f"/v1/projects/{made.project_id}", headers=h)).json()["project"]
        assert [d["kind"] for d in project["documents"]] == ["proposal", KIND]
    assert tree_hash(folder) == before  # 파일은 한 글자도 바뀌지 않았다

    monkeypatch.undo()
    async with client_for(new_code(tmp_path)) as c:  # 다시 새 코드 — 그대로 열린다
        h = await staff(c, OWNER_NO)
        view = (await c.get(f"/v1/budget/{made.doc_id}", headers=h)).json()["budget"]
        assert view["summary"]["net"]["amount"] == 3750 and view["body"]["state"] == "matched"
    assert tree_hash(folder) == before

    async with client_for(old_code_without_the_kind(tmp_path, monkeypatch)) as c:
        h = await staff(c, OWNER_NO)  # 옛 코드에서도 주인은 지울 수 있다
        assert (await c.delete(f"/v1/docs/{made.doc_id}", headers=h)).status_code == 204
    assert not folder.exists()


async def test_a_locked_estimate_is_not_replaced_by_a_new_one(tmp_path):
    """기능은 켜져 있는데 그 문서의 규칙을 모르는 코드 — 산출내역이 없는 것처럼 새로 만들지 않고
    잠겼다고 알린다(제안서 하나에 산출내역 하나)."""
    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        made = await make_budget(c, h, tmp_path)
        rid = stored(tmp_path, made.doc_id)["meta"]["run_id"]
    async with client_for(rollback_app(tmp_path, forget=("budget.estimate",))) as c:
        h = await staff(c, OWNER_NO)
        r = await c.post("/v1/budget", headers=h, json={"run_id": rid})
        assert r.status_code == 409 and r.json()["code"] == doc_lock.LOCKED_CODE
        assert r.json()["doc"]["doc_id"] == made.doc_id
        shown = await c.get(f"/v1/budget/runs/{rid}", headers=h)
        assert shown.status_code == 200 and shown.json()["budget"] is None
        locked = shown.json()["locked"]
        assert locked["locked"] is True and locked["lock_message"] == doc_lock.LOCKED_MESSAGE
        for secret in made.secrets:
            assert secret not in shown.text and secret not in r.text
        docs = (await c.get(f"/v1/projects/{made.project_id}", headers=h)).json()["project"]
        assert [d["kind"] for d in docs["documents"]].count(KIND) == 1
        # 다른 제안서의 산출내역은 그대로 만들 수 있는 길이 막히지 않는다(이 코드는 표식을 몰라
        # 새 문서도 만들지 못하지만, 까닭이 "이미 잠긴 산출내역"은 아니다)
        other = await new_run(c, h)
        r = await c.get(f"/v1/budget/runs/{other}", headers=h)
        assert r.json() == {"budget": None}
    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        again = await c.post("/v1/budget", headers=h, json={"run_id": rid})
        assert again.status_code == 200 and again.json()["budget"]["doc_id"] == made.doc_id


async def test_proposal_request_file_keeps_the_previous_shape(tmp_path):
    """본문 금액은 제안서 요청의 기존 칸에만 쓴다 — 새 칸이 없다(옛 코드가 다시 저장해도 잃지
    않는다)."""
    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        made = await make_budget(c, h, tmp_path)
        rid = stored(tmp_path, made.doc_id)["meta"]["run_id"]
    (path,) = runs_dir(tmp_path).glob(f"*/{rid}/request.json")
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert set(raw) <= set(ProposalRequest.model_fields)
    assert set(raw["budget"]) == OLD_BUDGET_KEYS
    assert raw["budget"] == {"account": "지어낸 예산과목", "amount_thousand_krw": 3750}
    assert "budget_estimate" not in path.read_text(encoding="utf-8")
    assert ProposalRequest.model_validate(raw).budget.amount_thousand_krw == 3750


async def test_plan_saved_by_the_new_code_reads_with_the_previous_models(tmp_path):
    """엔진을 넓힌 뒤 저장한 연구계획서의 `budget`·`budget_result` 는 직전 버전의 꼴 그대로다 —
    수량·단가만 넣은 줄도 연구계획서에서는 종전대로 금액 칸만 읽는다(빈칸)."""
    async with client_for(new_code(tmp_path)) as c:
        h = await staff(c, OWNER_NO)
        rid = await new_run(c, h)
        r = await c.post("/v1/plans/ai/from-proposal", headers=h, json={"run_id": rid})
        assert r.status_code == 201, r.text
        did = r.json()["doc"]["doc_id"]
        doc = (await c.get(f"/v1/docs/{did}", headers=h)).json()["doc"]
        budget = {
            "months": "12",
            "internal": [{"kind": "책임연구원", "base": "5,000", "rate": "50"}],
            "external": [{"kind": "공동연구원", "base": "3000", "rate": "50"}],  # 금액이 비었다
            "equipment": [
                {"item": "센서", "quantity": "3", "price": "1250"},  # 금액이 비었다
                {"item": "계측기", "amount": "5,000"},
            ],
            "none": ["activity", "commissioned"],
            "indirect": [{"item": "성과 홍보물", "amount": "1,000"}],
        }
        r = await c.put(
            f"/v1/docs/{did}",
            headers=h,
            json={"base_version": doc["version"], "content": {**doc["content"], "budget": budget}},
        )
        assert r.status_code == 200, r.text
    content = stored(tmp_path, did)["content"]
    old = OldBudgetResult.model_validate(content["budget_result"])  # 모르는 칸이 있으면 실패한다
    assert set(content["budget_result"]) == set(OldBudgetResult.model_fields)
    assert set(content["budget"]) == OLD_INPUT_KEYS
    assert all(set(row) == OLD_EQUIPMENT_KEYS for row in content["budget"]["equipment"])
    amounts = {ln.key: ln.amount for ln in old.lines}
    # 연구계획서는 종전대로다: 금액이 빈 외부인건비·장비 줄은 산식으로 채우지 않는다
    assert amounts["labor_internal"] == 30_000
    assert amounts["labor_external"] is None and amounts["direct_equipment"] is None
    assert amounts["total"] is None and old.problems == []
    assert content["values"]["cost_equipment"][0].get("amount", "") == ""
