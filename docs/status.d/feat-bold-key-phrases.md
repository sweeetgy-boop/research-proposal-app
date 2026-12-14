# feat/bold-key-phrases (2026-12-14) 전달 사항

## 전달한 것
- **본문 강조** 작성 지시에 `**구절**` 표시 규칙(`domain/rules/emphasis.INSTRUCTION`) → 파싱에서 기호를 떼어 `Sentence.bold`(구절 목록)
  → 초안·버전 응답 `bold` → 웹 `UntrustedText`(`<strong>`)·HWPX(`adapters/rendering/hwpx_bold`, 굵은 글자 모양 run). ADR 0074.
- **규칙** 문단(문장)당 2곳, 한 구절 2~40자·문장의 60% 이하, 항목 전체는 문단 수 이하, 제목·과제유형·앱 확정 문장 제외 —
  `emphasis.shown` 한 곳. 생성 때 맞추고 내보낼 때 다시 건다.
- **기호 제거** `clean_sentence` 가 `**` 를 지운다(짝 안 맞는 표시 포함). 글자 수·중복·검증·검토는 기호 없는 글로 돈다.
- **스위치** `config/pipeline.yaml emphasis: true` — 이상하면 false 한 줄.
- **함께 고침** 생성 모드(양식 원본 없음)에서 그림이 든 항목의 본문이 HWPX 에서 빠지던 문제(`HwpxRenderer._table`).

## 남은 것
- 한/글에서 직접 열어 본 확인은 사람이 한다(서버에 한/글 없음).
- Streamlit·CLI·MCP 는 일반 글씨(응답에 `bold` 는 있다). 다시 쓰기 비교표·버전 비교도 일반 글씨.
- 양식 원본(`config/templates/proposal_korail.hwpx`)이 없어 운영 HWPX 는 생성 모드다 — 원본을 다시 넣으면 템플릿 모드.
