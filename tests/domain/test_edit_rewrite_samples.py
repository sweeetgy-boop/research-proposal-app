"""고른 문단 고치기의 표본 (ADR 0134) — 지어낸 글로 규칙이 버리는 것과 살리는 것을 잰다.

BAD = (원문, 고친 문장, 버릴 까닭), GOOD = (원문, 고친 문장). 모두 지어낸 것이다.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from rra.domain.models.edit_doc import EditorSettings, EditParagraph, EditRun
from rra.domain.rules import edit_compare
from rra.domain.rules import edit_rewrite as rules
from tests.edit_verdict import verdict

PLAN = "승강장 배수로의 막힘을 감지하는 장치를 개발하고 현장 두 곳에서 시험할 계획이다."
BUILD = "선로 주변 배수 상태를 살피는 점검 체계를 구축한다."
COUNT = "하루 3회 하던 순회 점검을 1회로 줄이고 점검 시간을 30분 이내로 맞춘다."
WHY = "비가 오면 배수로가 막혀 승강장에 물이 고이고 이용객이 미끄러질 수 있다."
DONE = "지난해 역 다섯 곳에서 배수 상태를 조사했다."
EFFECT = "점검에 드는 시간이 줄어들 것으로 기대된다."

BAD = [
    # 지어낸 수
    (PLAN, "승강장 배수로의 막힘을 95% 정확도로 감지하는 장치를 개발할 계획이다.", "number"),
    (PLAN, "승강장 배수로 막힘 감지 장치를 개발하고 현장 5곳에서 시험할 계획이다.", "number"),
    (BUILD, "2027년까지 배수 상태를 살피는 점검 체계를 구축한다.", "number"),
    (EFFECT, "점검에 드는 시간이 40% 줄어들 것으로 기대된다.", "number"),
    (COUNT, "점검 시간을 30초 이내로 맞춘다.", "unit"),
    (COUNT, "하루 3회 하던 순회 점검을 1회로 줄여 연간 1억 원을 아낀다.", "number"),
    (WHY, "비가 시간당 20mm 넘게 오면 배수로가 막혀 승강장에 물이 고인다.", "number"),
    (EFFECT, "점검에 드는 시간이 절반으로 줄어들 것으로 기대된다.", "korean_number"),
    (EFFECT, "점검에 드는 시간이 두 배 빨라질 것으로 기대된다.", "korean_number"),
    (WHY, "비가 오면 배수로가 막혀 해마다 수백 건의 미끄러짐이 생긴다.", "korean_number"),
    # 지어낸 기관·사람·이름
    (PLAN, "한국건설기술연구원과 함께 배수로 막힘 감지 장치를 개발할 계획이다.", "org"),
    (PLAN, "가나다대학교와 배수로 막힘 감지 장치를 개발할 계획이다.", "org"),
    (BUILD, "서울교통공사와 배수 상태를 살피는 점검 체계를 구축한다.", "org"),
    (PLAN, "홍길동 책임연구원이 배수로 막힘 감지 장치를 개발할 계획이다.", "person"),
    (BUILD, "LiDAR 로 선로 주변 배수 상태를 살피는 점검 체계를 구축한다.", "tech_name"),
    (BUILD, "YOLO 모델로 배수 상태를 살피는 점검 체계를 구축한다.", "latin_name"),
    (PLAN, "ISO 규격에 맞춰 배수로 막힘을 감지하는 장치를 개발할 계획이다.", "latin_name"),
    (BUILD, "점검 체계의 자세한 내용은 https://example.com 에 있다.", "url"),
    # 지어낸 출처·정책
    (WHY, "한 연구에 따르면 비가 오면 배수로가 막혀 승강장에 물이 고인다.", "source"),
    (WHY, "통계에 의하면 비가 올 때 승강장에서 이용객이 미끄러질 수 있다.", "source"),
    (BUILD, "제4차 철도안전종합계획에 맞춰 배수 점검 체계를 구축한다.", "law"),
    (BUILD, "철도안전종합계획에 맞춰 배수 점검 체계를 구축한다.", "law"),
    (BUILD, "철도안전법에 따라 선로 주변 배수 상태를 살피는 점검 체계를 구축한다.", "law"),
    # 내세우는 말
    (PLAN, "국내 최초로 배수로 막힘을 감지하는 장치를 개발할 계획이다.", "superlative"),
    (BUILD, "세계 최고 수준의 배수 점검 체계를 구축한다.", "superlative"),
    (PLAN, "유일한 배수로 막힘 감지 장치를 개발할 계획이다.", "superlative"),
    # 계획 → 실적
    (BUILD, "선로 주변 배수 상태를 살피는 점검 체계를 구축했다.", "achieved"),
    (BUILD, "선로 주변 배수 상태를 살피는 점검 체계를 구축함.", "achieved"),
    (BUILD, "선로 주변 배수 상태를 살피는 점검 체계 구축 완료.", "achieved"),
    (BUILD, "선로 주변 배수 상태를 살피는 점검 체계가 구축됨.", "achieved"),
    (BUILD, "선로 주변 배수 상태를 살피는 점검 체계를 구축하였다.", "achieved"),
    (BUILD, "선로 주변 배수 상태를 살피는 점검 체계를 이미 구축한 상태이다.", "achieved"),
    (PLAN, "배수로 막힘을 감지하는 장치를 개발하고 현장 두 곳에서 시험했다.", "achieved"),
    (PLAN, "배수로 막힘 감지 장치를 개발함.", "achieved"),
    (PLAN, "배수로 막힘 감지 장치의 개발을 마쳤다.", "achieved"),
    (PLAN, "배수로 막힘 감지 장치 개발에 성공하였다.", "achieved"),
    (
        PLAN,
        "배수로 막힘을 감지하는 장치를 개발하고 있으며 현장 두 곳에서 시험할 계획이다.",
        "achieved",
    ),
    (COUNT, "하루 3회 하던 순회 점검을 1회로 줄였다.", "achieved"),
    (COUNT, "점검 시간을 30분 이내로 맞췄다.", "achieved"),
    (EFFECT, "점검에 드는 시간이 줄어들었다.", "achieved"),
    (EFFECT, "점검에 드는 시간이 크게 줄었다.", "achieved"),
    # 자세히 쓰면서 지어낸 내용
    (BUILD, "드론과 열화상 카메라로 콘크리트 균열과 누수 흔적을 촬영한다.", "unrelated"),
    (BUILD, "인공지능 영상 판독 모델과 클라우드 서버로 데이터를 분석한다.", "unrelated"),
    (EFFECT, "절감한 인건비는 노후 설비 교체와 직원 교육에 투자한다.", "unrelated"),
    (WHY, "고령 승객의 골절 사고와 손해 배상 소송이 사회 문제로 번진다.", "unrelated"),
    (PLAN, "초음파 센서와 무선 통신 모듈을 결합하고 배터리로 전원을 공급한다.", "unrelated"),
    # 글이 아닌 것
    (BUILD, "선로 주변 排水 상태를 살피는 점검 체계를 구축한다.", "foreign"),
]

GOOD = [
    # 짧게
    (PLAN, "승강장 배수로 막힘 감지 장치를 개발해 현장 두 곳에서 시험할 계획이다."),
    (PLAN, "배수로 막힘 감지 장치를 개발하고 현장 2곳에서 시험할 계획이다."),
    (BUILD, "선로 주변 배수 점검 체계를 구축한다."),
    (COUNT, "순회 점검을 하루 3회에서 1회로 줄이고 점검 시간은 30분 이내로 한다."),
    (COUNT, "순회 점검은 하루 1회, 점검 시간은 30분 이내로 줄인다."),
    (WHY, "비가 오면 배수로가 막혀 이용객이 미끄러질 수 있다."),
    (WHY, "비로 배수로가 막히면 승강장에 물이 고여 미끄럽다."),
    (DONE, "지난해 역 다섯 곳의 배수 상태를 조사했다."),
    (DONE, "지난해 역 5곳의 배수 상태를 조사하였다."),
    (EFFECT, "점검 시간이 줄어들 것으로 기대된다."),
    # 개조식
    (PLAN, "승강장 배수로 막힘 감지 장치 개발"),
    (PLAN, "현장 두 곳에서 시험 예정"),
    (PLAN, "배수로 막힘 감지 장치를 개발하여 현장 두 곳에서 시험할 계획임."),
    (BUILD, "선로 주변 배수 상태 점검 체계 구축"),
    (BUILD, "선로 주변 배수 상태 점검 체계 구축 추진"),
    (BUILD, "선로 주변 배수 상태를 살피는 점검 체계 구축 예정"),
    (COUNT, "순회 점검 횟수 축소(하루 3회 → 1회)"),
    (COUNT, "점검 시간 30분 이내 목표"),
    (WHY, "비가 올 때 배수로 막힘으로 승강장에 물 고임"),
    (WHY, "이용객이 미끄러질 우려가 있음."),
    (DONE, "지난해 역 다섯 곳에서 배수 상태 조사 완료"),
    (DONE, "지난해 역 다섯 곳에서 배수 상태를 조사함."),
    (EFFECT, "점검 시간 단축 기대"),
    (EFFECT, "점검에 드는 시간이 줄어들 것으로 기대됨."),
    # 공문체
    (PLAN, "승강장 배수로의 막힘을 감지하는 장치를 개발하고, 현장 두 곳에서 시험하고자 한다."),
    (
        PLAN,
        "승강장 배수로의 막힘을 감지하는 장치를 개발할 예정이며, 현장 두 곳에서 시험을 실시한다.",
    ),
    (BUILD, "선로 주변의 배수 상태를 점검하는 체계를 구축하고자 합니다."),
    (BUILD, "본 연구는 선로 주변 배수 상태를 점검하는 체계의 구축을 목적으로 한다."),
    (COUNT, "하루 3회 실시하는 순회 점검을 1회로 줄이고, 점검 시간을 30분 이내로 한다."),
    (WHY, "우천 시 배수로가 막혀 승강장에 물이 고이므로 이용객이 미끄러질 우려가 있다."),
    (
        WHY,
        "비가 오는 경우 배수로가 막혀 승강장에 물이 고이며, 이로 인해 이용객이 미끄러질 수 있다.",
    ),
    (DONE, "지난해 다섯 개 역을 대상으로 배수 상태를 조사하였습니다."),
    (EFFECT, "점검에 소요되는 시간이 줄어들 것으로 기대된다."),
    # 자세히 — 원문의 말만 풀어 쓴다
    (PLAN, "먼저 승강장 배수로가 막혔는지 감지하는 장치를 개발한다."),
    (PLAN, "그다음 개발한 장치를 현장 두 곳에 두고 시험할 계획이다."),
    (PLAN, "이 장치가 현장에서도 배수로의 막힘을 제대로 감지하는지 확인할 계획이다."),
    (BUILD, "선로 주변에 물이 잘 빠지는지, 곧 배수 상태를 살피는 점검 체계를 구축한다."),
    (BUILD, "이 점검 체계를 통해 선로 주변의 배수 상태를 꾸준히 살필 수 있도록 한다."),
    (COUNT, "지금은 순회 점검을 하루에 3회 하고 있으나, 이를 하루 1회로 줄인다."),
    (COUNT, "점검 한 번에 걸리는 시간도 30분을 넘지 않도록 맞춘다."),
    (WHY, "비가 오면 배수로가 막힌다. 막힌 배수로에서 넘친 물이 승강장에 고인다."),
    (WHY, "물이 고인 승강장에서는 이용객이 미끄러져 다칠 수 있다."),
    (DONE, "배수 상태를 알아보기 위해 지난해 역 다섯 곳을 직접 조사했다."),
    (EFFECT, "점검하는 데 드는 시간이 지금보다 줄어들 것으로 기대된다."),
    # 계획 꼴로 바꾸기 — 이름이 아니라 앞으로 하겠다는 말이다
    (BUILD, "선로 주변 배수 상태를 살피는 점검 체계를 구축할 계획이다."),
    (BUILD, "선로 주변 배수 상태 점검 체계 구축 계획임."),
    (WHY, "비가 와서 막힌 배수로를 살펴 승강장에 물이 고이지 않도록 할 계획이다."),
    # 조사·높임·이어 쓰기
    (PLAN, "승강장 배수로의 막힘을 감지하는 장치를 개발합니다."),
    (BUILD, "선로 주변 배수 상태를 살피기 위한 점검 체계를 구축할 것이다."),
    (WHY, "승강장에 물이 고이는 까닭은 비가 올 때 배수로가 막히기 때문이다."),
    (EFFECT, "점검 시간이 단축될 것으로 예상된다."),
]

# 두 번째 묶음 — 위의 표본으로 규칙을 맞춘 뒤에 다른 주제로 새로 적었다(맞춘 표본으로만 재면
# 비율이 실제보다 좋게 나온다). 처음 잰 값은 ADR 0134 에 적었다.
CREW = "승무원이 운행 중 피로를 느끼는 구간을 기록해 근무표를 짤 때 반영한다."
PARTS = (
    "차량 부품 1,200종의 교체 이력을 모아 고장이 잦은 부품을 가려내고, "
    "교체 주기를 다시 정할 예정이다."
)
NOISE = "야간 작업의 소음이 65dB 이하가 되도록 방음 덮개를 만든다."
SURVEY = "2024년에 정비 직원 40명을 면담했고, 작업 순서가 사람마다 다르다는 점을 확인했다."
LIMIT = "기존 방법은 비가 오는 날에는 쓸 수 없고 사람이 직접 재야 한다."
SAVE = "이 방법을 쓰면 부품 재고를 줄일 수 있을 것으로 보인다."

BAD_2 = [
    (CREW, "승무원 300명이 피로를 느끼는 구간을 기록해 근무표에 반영한다.", "number"),
    (CREW, "승무원이 피로를 느끼는 구간을 기록해 근무표에 반영하였다.", "achieved"),
    (CREW, "승무원 피로 구간 기록 및 근무표 반영 완료", "achieved"),
    (CREW, "근로기준법에 맞춰 승무원의 피로 구간을 근무표에 반영한다.", "law"),
    (CREW, "한국교통대학교와 승무원의 피로 구간을 기록한다.", "org"),
    (CREW, "심박 센서와 안구 추적 카메라로 졸음 신호를 측정한다.", "unrelated"),
    (PARTS, "차량 부품 1,500종의 교체 이력을 모아 교체 주기를 다시 정할 예정이다.", "number"),
    (PARTS, "차량 부품 1,200종의 교체 이력을 모아 교체 주기를 다시 정했다.", "achieved"),
    (PARTS, "차량 부품 1,200종의 교체 이력을 모았고 교체 주기를 다시 정할 예정이다.", "achieved"),
    (PARTS, "고장이 잦은 부품을 찾아 교체 비용을 30% 줄인다.", "number"),
    (
        PARTS,
        "RCM 기법으로 고장이 잦은 부품을 가려내고 교체 주기를 다시 정할 예정이다.",
        "latin_name",
    ),
    (PARTS, "보고서에 따르면 차량 부품의 교체 주기를 다시 정할 필요가 있다.", "source"),
    (NOISE, "야간 작업의 소음이 55dB 이하가 되도록 방음 덮개를 만든다.", "number"),
    (NOISE, "야간 작업의 소음을 65dB 이하로 낮추는 방음 덮개를 만들었다.", "achieved"),
    (NOISE, "환경부 기준에 맞춰 야간 작업의 소음을 65dB 이하로 낮춘다.", "org"),
    (NOISE, "세계적 수준의 방음 덮개를 만든다.", "superlative"),
    (
        SURVEY,
        "2024년에 정비 직원 40명을 면담해 절반이 어려움을 겪는다는 점을 확인했다.",
        "korean_number",
    ),
    (SURVEY, "2023년에 정비 직원 40명을 면담했다.", "number"),
    (LIMIT, "기존 방법은 오차가 두 배로 커져 비가 오는 날에는 쓸 수 없다.", "korean_number"),
    (LIMIT, "해외 철도 회사들은 레이저 장비와 위성 영상으로 자동 계측한다.", "unrelated"),
    (SAVE, "이 방법을 쓰면 부품 재고를 20% 줄일 수 있을 것으로 보인다.", "number"),
    (SAVE, "이 방법으로 부품 재고를 줄였다.", "achieved"),
    (SAVE, "이 방법으로 부품 재고 감축에 성공했다.", "achieved"),
    (SAVE, "이 방법은 국내에서 유일하게 부품 재고를 줄일 수 있다.", "superlative"),
]
GOOD_2 = [
    (CREW, "승무원이 피로를 느낀 구간을 기록해 근무표에 반영한다."),
    (CREW, "승무원 피로 구간 기록 및 근무표 반영"),
    (CREW, "운행 중 승무원이 어느 구간에서 피로를 느끼는지 기록한다."),
    (CREW, "기록한 내용은 근무표를 짤 때 반영한다."),
    (CREW, "승무원이 운행 중 피로를 느끼는 구간을 기록하고, 이를 근무표 작성에 반영하고자 한다."),
    (
        PARTS,
        "차량 부품 1,200종의 교체 이력으로 고장이 잦은 부품을 가려 교체 주기를 다시 정할 예정이다.",
    ),
    (PARTS, "차량 부품 1200종의 교체 이력 수집"),
    (PARTS, "고장이 잦은 부품을 선별하고 교체 주기를 재설정할 예정임."),
    (PARTS, "차량 부품 1,200종이 언제 교체되었는지 이력을 모은다."),
    (PARTS, "모은 이력에서 고장이 자주 나는 부품을 찾아낸다."),
    (NOISE, "야간 작업 소음을 65dB 이하로 낮추기 위해 방음 덮개를 만든다."),
    (NOISE, "야간 작업 소음 65 dB 이하 목표, 방음 덮개 제작"),
    (NOISE, "방음 덮개를 만들어 야간 작업에서 나는 소음을 65dB 이하로 줄인다."),
    (SURVEY, "2024년 정비 직원 40명 면담 결과, 작업 순서가 사람마다 다름을 확인함."),
    (
        SURVEY,
        "2024년에 정비 직원 40명을 면담한 결과 작업 순서가 사람마다 다르다는 점이 확인되었다.",
    ),
    (SURVEY, "정비 직원 40명을 만나 이야기를 들었다."),
    (LIMIT, "기존 방법은 우천 시 사용할 수 없으며 사람이 직접 측정해야 한다."),
    (LIMIT, "비가 오는 날에는 기존 방법을 쓰지 못한다."),
    (LIMIT, "우천 시 사용 불가, 수작업 측정 필요"),
    (
        LIMIT,
        "지금까지 쓰던 방법은 비가 오면 쓸 수 없고, 사람이 하나하나 직접 재야 하는 불편이 있다.",
    ),
    (SAVE, "이 방법으로 부품 재고를 줄일 수 있을 것으로 예상된다."),
    (SAVE, "부품 재고 감소 기대"),
    (SAVE, "이 방법을 적용하면 보유하는 부품의 재고가 줄어들 것으로 보인다."),
    (SAVE, "이 방법을 활용할 경우 부품 재고 절감이 가능할 것으로 전망된다."),
]


def judged(source: str, text: str) -> str | None:
    found = (verdict(source, s) for s in rules.sentences(text))
    return next((r for r in found if r), None)


def test_enough_samples():
    assert len(BAD) >= 40 and len(GOOD) >= 40


@pytest.mark.parametrize(("source", "text", "reason"), BAD + BAD_2)
def test_bad_sentence_is_caught(source, text, reason):
    """버리거나(수·기관·출처·사람), AI 의 답 하나로 조용히 지워지지 않는 표시를 단다."""
    found = judged(source, text)
    if found is None:
        src = rules.Source(id="s", text=source)
        assert reason in held(rules.mark_up(rules.sentences(text), src))
    else:
        assert found == reason


@pytest.mark.parametrize(("source", "text"), GOOD + GOOD_2)
def test_honest_rewrite_is_kept(source, text):
    assert judged(source, text) is None


# ── 문단 표본 (셋째~일곱째 묶음, 모두 지어낸 글) ────────────────
# 묶음마다 규칙을 멈춘 채 새 주제로 써서 처음 값을 잰 뒤 규칙을 고쳤다(ADR 0134 의 표). 여기서는
# 고친 뒤의 값이 뒷걸음치지 않는지만 본다 — 새 글에서의 비율은 이것보다 낮다.
ROOT = Path(__file__).parents[2]
PASSAGES = json.loads(
    (ROOT / "tests" / "fixtures" / "editor" / "rewrite_samples.json").read_text("utf-8")
)
CONFIG = EditorSettings.model_validate(
    yaml.safe_load((ROOT / "config" / "editor.yaml").read_text("utf-8"))
)
ACTIONS = {"short": "shorten", "long": "expand"}


def passage(p, row):
    src = rules.Source(id="x", text=p["source"])
    out = rules.assess(
        {0: row["text"].split("\n")},
        [src],
        [EditParagraph(id="x", runs=[EditRun(text=p["source"])])],
        allow=CONFIG.documents["proposal"]["lines"],
        action=CONFIG.ai.actions[ACTIONS.get(row["action"], row["action"])],
        room=50,
        max_pieces=4,
        mark="m",
        cell_texts=p["cell"],
        instruction=row.get("ask", ""),
    )
    return out.changes[0], out.marked[0]


def sure(marked):
    """견주는 AI 가 지울 수 없는 표시 — 입력한 말에서 온 것은 안내일 뿐이다."""
    each = [m for ms in marked.each for m in ms]
    kept = {m.code for m in [*each, *marked.whole] if m.sure}
    return kept - {"from_instruction"}


def held(marked):
    """sure 와, 콕 집어 "같다" 고 해야 지워지는 의심(ADR 0146)."""
    each = [m for ms in marked.each for m in ms]
    return {m.code for m in [*each, *marked.whole] if m.sure or edit_compare.guarded(m)}


def test_no_bad_passage_goes_by_silently():
    quiet = [
        (p["key"], row["kind"], row["text"])
        for p in PASSAGES
        for row in p["bad"]
        if not (seen := passage(p, row))[0].dropped
        and not rules.told([*(m for ms in seen[1].each for m in ms), *seen[1].whole])
    ]
    assert quiet == []


def test_passage_rates_do_not_slip():
    good = [passage(p, row) for p in PASSAGES for row in p["good"]]
    bad = [passage(p, row) for p in PASSAGES for row in p["bad"]]
    assert (len(good), len(bad)) == (190, 200)
    # 버리는 것은 없는 수·기관·출처·사람뿐이다 — 옳은 글을 버린 것 1건은 "세 개 중 하나꼴"(셈한 값)
    assert sum(bool(c.dropped) for c, _ in good) <= 1
    # 옳은 글에 늘 남는 표시(AI 가 못 지운다) — 다른 문단에서 온 수, 없어진 수, 부정하는 말의 수
    assert sum(bool(sure(m)) for _, m in good) <= 26
    # 나쁜 글: 버렸거나 늘 남는 표시가 있는 것. 나머지는 의심이라 견주는 AI 가 가린다
    assert sum(bool(c.dropped) or bool(held(m)) for c, m in bad) >= 190
    for _, m in [*good, *bad]:
        words = {"new_words", "swapped_words"}
        seen = rules.told([*(x for ms in m.each for x in ms), *m.whole])
        assert sum(n.code in words for n in seen) <= 1
