"""가짜 모드의 산출내역 AI 제안 — 결정적 답 (ADR 0119).

프롬프트의 본문 항목을 근거로, 쓸 수 있는 제안에 **걸러져야 하는 것**을 일부러 섞는다: 숫자·한글
수사·금액 낱말이 든 제안, 금액 칸이 붙은 제안, 인건비·설정 밖 비목, 없는 근거, 지어낸 회사 이름,
겹치는 품목. 화면과 e2e 가 거르는 것까지 보이게 하려는 것이다. 조립 확장이 직접 import 한다.
"""

from __future__ import annotations

import json
import re

_ITEM = re.compile(r'<item key="([a-z_0-9]+)" name="[^"]*">(.*?)</item>', re.S)


def suggest_answer(prompt: str) -> dict:
    keys = [k for k, text in _ITEM.findall(prompt) if text.strip()]
    key = next((k for k in ("method", "objective") if k in keys), keys[0] if keys else "method")

    def item(category: str, name: str, basis: str, **more: object) -> dict:
        return {
            "category": category,
            "name": name,
            "basis": basis,
            "evidence_keys": [key],
            **more,
        }

    return {
        "items": [
            item("direct_equipment", "계측용 센서", "현장 상태를 재는 데 필요"),
            # 금액 칸이 붙었다 — 칸은 버리고 문구만 남는다
            item(
                "direct_equipment", "자료 저장 장치", "계측 자료를 모아 두는 데 필요", amount=9900
            ),
            item("direct_equipment", "계측용 센서", "같은 품목을 되풀이"),
            item("direct_equipment", "계측 장비 3대", "현장 설치용"),
            item("direct_equipment", "분석용 재료", "시험편 두 개를 만드는 데 필요"),
            item("domestic_travel", "", "현장 조사와 설치 위치 확인을 위한 출장"),
            item("domestic_travel", "", "현장 점검 출장 세 차례"),
            item("conference", "", "연구 내용과 관련된 학회에서 결과를 나누기 위한 참가"),
            item("printing", "", "인쇄비 오십만 원 예상"),
            item("advisory", "", "시험 방법의 타당성에 대한 외부 의견 청취"),
            item("commissioned", "현장 적용성 시험", "현장 조건에서 시험하고 결과를 정리하는 일"),
            item("commissioned", "시험 대행", "㈜지어낸회사에 맡기는 시험"),
            item("indirect", "연구 소개 자료", "연구 내용을 쉽게 알리는 홍보물 제작"),
            item("labor_external", "보조 인력", "자료 정리"),
            item("overseas_travel", "국외 출장", "사례 조사"),
            {**item("indirect", "체험 행사", "연구 내용을 알리는 행사"), "evidence_keys": ["none"]},
        ]
    }


class FakeBudgetLLM:
    """LLMPort — `complete(prompt, …)`."""

    async def complete(self, prompt: str, **_: object) -> str:
        return json.dumps(suggest_answer(prompt), ensure_ascii=False)
