"""가짜 모드의 문구 관련도 점수 (TextScorerPort) — 받은 순서대로 높은 점수부터 내려 준다.

e2e·스키마 추출에서 재순위 모델을 올리지 않기 위한 것이다. 첫 문구는 '확실히 맞는 문구' 기준을
넘고(정책 근거 팝업의 "기본 추천" 경로), 뒤로 갈수록 낮아지지만 추천 목록에는 남는다."""

from __future__ import annotations


class ScriptedTextScorer:
    model_name = "fake/text-scorer"

    def __init__(self, top: float = 0.9, step: float = 0.15, floor: float = 0.06):
        self.top, self.step, self.floor = top, step, floor
        self.calls: list[tuple[str, int]] = []

    async def score_texts(self, query: str, texts: list[str]) -> list[float]:
        self.calls.append((query, len(texts)))
        return [max(self.floor, self.top - self.step * i) for i in range(len(texts))]
