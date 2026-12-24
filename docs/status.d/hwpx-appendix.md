# feat/hwpx-appendix (2026-12-24, ADR 0116) 전달 사항

## 전달한 것 — 별첨 틀 (연구비를 모르는 공용 자리)
- **중립 별첨 모델** `domain/models/appendix.py` — `Appendix {title, blocks[Heading | Note | Table]}`, `Table {columns[title·width_mm|weight·
  align], header_rows 1|2, rows, merges, caption}`. 격자 0 번 행 = 열 제목. 모든 글은 `rules/appendix.clean_text` 를 지난다(자르지 않고
  상한을 넘으면 거절). 상한·병합 검증·본문 항목 제목 금지는 모델이 검사.
- **어댑터** `adapters/rendering/hwpx_appendix.HwpxAppendix.attach(data, appendices)` — 렌더가 끝난 제안서 HWPX(양식 채움·생성 모드,
  그림·사진 별첨 뒤) 끝에 새 쪽으로 제목·머리글·주석·테두리 표(본문 폭, 머리 행 음영·되풀이, 병합, 열 정렬). 본문은 한 글자도 바뀌지
  않는다(섹션 끝 태그 앞에 끼워 넣기 + header 에 모양 더하기만 — 어댑터가 스스로 확인). 보안 F(다시 검증 → 정리 → escape → 재파싱 →
  글 되읽기 대조). python-hwpx 를 쓰지 않는다.
- **RunManager 별첨 훅** — `add_appendix_source(name, source, label=)`, 마무리 두 갈래·다시 만들기에서 붙인다. 원천이 없거나 빈 목록이면
  바이트 그대로. 원천 예외·붙이기 실패는 마무리를 막지 않고 `FinalizeResult.appendix_failed`·점검 알림 한 줄·`X-RRA-Check` 로 알린다.
  `GET …/render-check` 에 붙을 별첨 제목(`appendices`).
- **`RunManager.set_budget(user, run_id, *, account=None, amount_thousand_krw=KEEP)`** — 제안서 요청의 양식 칸 budget 만 저장(새 버전·
  상태 변화 없음, 이력 한 줄). 생성·검토·다시 쓰기가 잡고 있으면 `RunBusy`.
- **웹 패널 자리 `finalize`** — ⑥ 최종 마무리의 [HWPX 내려받기] 위. 패널 안의 Enter·제출 단추가 마무리를 일으키지 않게 틀이 막는다.
  마무리 뒤 "별첨 n건 포함"·붙이지 못한 별첨 경고, 점검 칸에 붙을 별첨 제목.
- 공용 파일: `composition.py` 2줄(어댑터를 RunManager 에), `application/ports/__init__.py` 내보내기, `usecases/render_check.py`
  (별첨 칸·알림 문구·`with_appendices`), `entrypoints/views.py`(점검 응답에 별첨 칸 — 별첨이 있을 때만), 웹 세 파일. `app.py` 는 고치지 않음.

## 시험
- pytest +118: `tests/domain/test_appendix.py` 58, `tests/adapters/test_hwpx_appendix.py` 35(+1 xfail), `tests/application/
  test_run_manager_appendix.py` 19, `tests/entrypoints/test_appendix_api.py` 6(가짜 원천으로 생성 → 마무리 → HWPX 다시 열기, 두 모드,
  그림·사진 함께, 원천·붙이기 실패, 남의 제안서).
- vitest +8 `routes/run/FinalizePanels.test.tsx`(자리가 비면 구조 불변, 가짜 패널, Enter·제출 막기, 별첨 알림).
- python-hwpx 6.8.0·6.12.0·7.4.0 에서 어댑터·RunManager 시험 통과. 변이 확인 35곳(서버 29·웹 6) 모두 시험이 잡음.
- e2e 전체(포트 8202): 141 통과·3 건너뜀·1 실패(`precheck-series` — 이 맥 전용 기존 실패).

- 검토 지적 반영(2026-12-24): 별첨 표를 흐르는 표로(글자처럼 취급하면 긴 표가 쪽에서 잘린다), 패널의 체크박스·라디오 Enter 막기, 원천은
  상태 확인 앞에서 묻고 붙이기는 렌더 뒤 동기로(기다리는 사이의 편집·검토와 어긋나지 않음), 원천마다 시간 상한 5초. 시험 더함: RunManager 7,
  어댑터 4, vitest 4. 변이 16곳 더(서버 12·웹 4) 모두 잡음.

## 남은 것
- **한/글로 열어 본 확인 없음** — 쪽 나눔·머리 행 되풀이·칸 높이·음영·표 오른쪽 선·새 쪽 시작(ADR "확인한 것·못 한 것").
- 생성 모드 + 제안부서 빈칸인 파일을 다시 올리면 별첨 첫 줄이 제안부서로 읽힌다(그림 별첨도 같다 — `proposal_values` 를 고쳐야 한다,
  `xfail(strict)` 시험으로 남김). 본문에 없는 항목 제목 꼴의 칸 글은 그 항목으로 읽힐 수 있다(생성 모드의 전략방향·전략과제).
- CLI·MCP·Streamlit 의 마무리에는 별첨이 없다(조립 확장이 돌지 않는다 — 설계대로, 고치지 않음).
- import-linter 계약 2건(안)은 ADR 0116 끝에 — `pyproject.toml` 은 통합 때.
