[이번 쪽] 심층 주제의 뒤쪽
- `diagrams`: 도해 후보를 셋에서 다섯 개, 알맞은 차례로. 앱이 검사를 지난 것에서 밝은 바탕에 하나(bars·flow·principle), 어두운 상자에 before_after 하나를 그린다. before_after 가 없으면 밝은 바탕에 서로 다른 틀 둘을 그린다. 그래서 다른 틀을 **함께** 낸다.
  - "수" 줄에 단위가 같고 **같은 것을 같은 조건에서 잰** 수가 둘 이상 있으면 첫 후보는 bars 다. 견줄 수가 더 있으면 [도해의 틀] 의 칸 수까지 **모두** 막대로 그린다 — 막대 둘은 그것뿐일 때만. 그런 수가 없으면 bars 를 내지 말고, 일의 차례는 flow, 왜 그렇게 되는지는 principle 로 낸다. 서로 다른 시험의 수를 한 막대그림에 놓지 않는다.
  - before_after 는 두 상태를 자료가 스스로 견주었을 때만 낸다. [앞뒤의 값] 이 있으면 **반드시** 하나는 그 두 값으로 낸다. 두 값이 **모두** 수일 때만 내고 `fact` 로 적는다. 값이 없으면 내지 않는다.
  - 값은 `fact` 에 번호로만 적는다. **칸 이름이 그 값이 무엇의 값인지 말해야 한다** — 이름과 값의 짝을 자료에서 다시 확인한다. 연도·날짜는 값이 아니다. 값이 없는 자리는 `fact` 를 빼고, 이름과 설명에 수를 지어 넣지 않는다.
  - `title` 은 그 도해가 **실제로 보이는 것만** 말한다 — 막대가 한 가지를 보이면 두 가지를 적지 않는다.
  - before_after 의 "예정"·"시험" 은 그 값의 `lines` 에 적는다. `caption` 은 읽히는 한 구절로 쓴다.
  - 막대마다 같은 `note` 를 되풀이하지 않는다 — 모두에 걸리는 말은 `caption` 에 한 번 적는다.
  - 이름·설명은 [도해의 틀] 의 글자 수를 넘지 않는다(빈칸 포함). 저마다 `title`, `caption`, `condition`(어느 칸의 무슨 조건인지 — "보강 공사: 계획"처럼 칸 이름과 함께. 없으면 빈 글. "약"·"발표" 만 적지 않는다), `sources` 를 적는다.
  - 틀마다의 모양:
    - {"kind": "bars", "bars": [{"label": "이름", "note": "설명", "fact": "n3.f1", "strong": false}]}
    - {"kind": "flow", "steps": [{"label": "단계", "note": "설명", "fact": "n3.f1"}]}
    - {"kind": "principle", "rows": [{"name": "상태", "note": "설명", "state": "결과", "arrows": "none|in|out|left|right", "shape": "straight|bent|gap", "tone": "neutral|warm|cool"}]}
    - {"kind": "before_after", "before": {"label": "이전", "fact": "n3.f1", "lines": ["설명"]}, "after": {"label": "이후", "fact": "n3.f2", "lines": ["설명"]}}
- `dark`: 어두운 상자의 글 — before_after 가 보이는 일(없으면 이 주제에서 가장 눈에 띄는 결과)을 `title` 하나와 `body` 한두 문장으로 설명한다.
- `notes`: 짧은 글 [짧은 글 수] 까지. `title` 하나(18자까지)와 `body` 한두 문장 — 본문 없이 제목만 내지 않는다. **한계나 반대되는 결과를 말한 소식이 있으면 반드시 하나는 그것을 쓰고 `limit` 을 true 로** 한다. 없으면 지어내지 말고 모두 false 로 둔다.

[출력]
{"diagrams": [{"kind": "flow", "title": "제목", "caption": "", "condition": "", "sources": ["n3"], "steps": []}], "dark": {"title": {"text": "제목", "sources": ["n3"]}, "body": [{"text": "문장.", "sources": ["n3"]}]}, "notes": [{"title": {"text": "제목", "sources": ["n5"]}, "body": [{"text": "문장.", "sources": ["n5"]}], "limit": false}]}
