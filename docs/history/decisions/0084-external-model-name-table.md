# ADR 0084 — 외부 모델 이름표: gemini-4-argon 종료에 맞춰 작업별 모델을 설정 한 곳에서 (2026-12-15, feat/model-refresh)

## 맥락
- gemini-4-argon 이 2026-12-15 종료되고 요청은 gemini-4-carbon 으로 자동 연결된다(공식 문서 확인 — `docs/model-refresh-2026-12-15.md` §1).
  소유자 지시: 자동 연결에 맡기지 말고 직접 지정, 작업별로 모델을 바꿀 수 있게, 코드에 박힌 이름 없애기, 화면 "Argon" 표기 정리, 문제가 생기면 이름만 되돌리기.
- 종전: `providers.gemini.model` 한 값을 모든 외부 단계가 썼고, 그림 모델 이름은 코드 기본값(`image_gen.DEFAULT_MODEL`·composition)에도 있었다.
  화면·서버 문구 60여 곳에 "Argon" 이 박혀 있었다.

## 결정
1. **이름표** `config/llm.yaml providers.gemini.models: {main, fast}` — 칸마다 `model`·`label`(화면 이름)·`reasoning_effort`.
   단계(`stages.<이름>`)는 `tier` 로 칸을 고른다(없으면 main). 단계에 `model`·`reasoning_effort` 를 적으면 그쪽이 이긴다.
   이름표가 없는 provider(로컬 mlx)는 종전 그대로. `llm_config` 가 `tier`·`label` 을 함께 돌려준다.
2. 짧은 작업에 단계를 따로 둔다: `stages.keywords`(검색어, `live_search.yaml keywords.stage`), `stages.judge`(유사과제 같음 판정,
   `overlap.yaml judgment.stage`), `stages.diagnose`(문제 정의 카드) — 셋 다 `tier: fast`.
3. 측정 결과(§5) 지금은 **main·fast 모두 gemini-4-carbon**, 추론 low. neon 은 짧은 작업에서도 carbon 보다 느리고 비싸 쓰지 않는다.
4. 코드에서 외부 모델 이름을 없앤다 — 그림 생성기는 `image_model` 이 비면 만들지 않고 경고(`figures.image_model_missing`), 시험
   `test_no_external_model_name_is_written_in_the_code` 가 src 의 `gemini-<숫자>…` 를 막는다.
5. **화면 표기**: 화면·서버 문구의 "Argon" 은 "AI" 로. 실제 모델 이름은 설정의 label 을 `/healthz llm.models` 로 내려 화면 맨 아래 한 줄
   ("AI 모델 Gemini 4 Carbon")에만 보인다(`web/src/lib/aiModels.ts`). 모델이 또 바뀌면 llm.yaml 만 고친다.
   내부 식별자(`origin: argon`, `ArgonStatusBanner`, 열거값)는 저장된 기록과 맞추려고 그대로 둔다.

## 되돌리기
`config/llm.yaml` 의 `models.*.model` 이름만 바꾸고 API 를 다시 시작한다. 이름표 구조를 되돌릴 필요는 없다.

## 결과
- 한 건당 외부 모델 비용 $0.56 → $0.565(+1%), 응답은 작업마다 20~40% 빨라졌다(중앙값). carbon 은 약 3% 호출에서 몇 분 지연이 있었다.
