# feat/form-original-fill (2026-12-14) 전달 사항

## 전달한 것
- **양식 채움 복구** `tools/build_form_template.py` 를 다시 받은 원본에 맞춤(표는 순서로, 과제유형 괄호는 빈칸 수 무관).
  원본 `data/templates/proposal_form_original.hwpx` → 템플릿 `config/templates/proposal_korail.hwpx` (둘 다 미커밋).
- **양식 그대로** `hwpx_format` `keep_form`(템플릿 모드 기본): 양식의 제목·※ 안내·표 칸 라벨·서명란은 그대로, 앱이 넣은
  본문·그림·캡션만 내어쓰기. 글자·줄 간격은 양식의 것.
- **빈칸 유지** `slots.yaml blanks` + `fill_blank`: 예산과목·금액·연락처·성명·제안일자를 모르면 원본 빈칸 그대로.
- **체크** 괄호 안 전체가 표시 자리(`marks`).
- **백업** `rra db backup` 이 `data/templates/*.hwpx` 를 DB 사본 옆에 함께 둔다.
- **문구** 생성 모드 제목을 원본 문구로, 화면 "2-가-(3) … 정합성 등".

## 남은 것
- 한/글에서 직접 열어 보는 확인은 사람이.
- 원본이 바뀌면 변환 도구를 다시 돌리고 API 를 다시 띄운다 (`deploy/README.md` §1-5).
