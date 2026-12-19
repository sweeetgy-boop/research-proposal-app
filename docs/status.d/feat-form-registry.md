# feat/form-registry (2026-12-19, ADR 0090) 전달 사항

## 전달한 것
- **서식 등록** `config/forms/<id>.yaml` 10종(세칙 별지 제2·3·6·7·8·9호, 수행기준 별지 제2·4·8·38호). 모델
  `domain/models/form.py`, 규칙 `domain/rules/forms.py`(`missing_required`·`carry_over`·`normalize`·등록 정보 검증),
  읽기 `config_loader.forms_config`(모르는 키 거절, 파일 이름 = id).
- **렌더** 포트 `application/ports/form_renderer.py FormRendererPort`(`render`·`has_original`·`unfilled`), 어댑터
  `adapters/rendering/form_fill.py`(원본 모드 = 원본의 칸만, 정리본 모드 = 항목별 표), 조립
  `composition.build_forms`·`build_form_renderer`·`build_list_forms`.
- **CLI** `rra forms list [--json]` — id·번호·이름·근거·개정일·항목 수·양식 원본 있음/없음("양식 원본 필요"), 원본이
  있으면 등록 정보로 못 찾는 칸.
- **변하지 않은 것** 제안서 흐름(별지 제2호는 `renderer: proposal` — 기존 `HwpxRenderer` 가 만든다), REST·웹.

## 사람·메인이 할 일
- 양식 원본 9종(`data/templates/<id>_original.hwpx`)은 2026-12-19 에 준비돼 로컬에서 대조했다 — 10종 모두 못 찾은 칸
  0건, 표식 값을 넣어 본 자리도 맞았다. 운영 서버의 `data/templates/` 에도 같은 파일을 두어야 원본 모드로 나온다
  (없으면 항목 정리본). 양식이 바뀌면 `rra forms list` 로 "칸 확인 필요" 를 보고 `config/forms/*.yaml` 만 고친다.
- 개정일: 서식 머리에 개정 표시가 있는 것은 별지 제2호(세칙)·제6호(세칙)뿐 — 나머지는 빈칸으로 두었다.

## 남은 것
- 한/글에서 열어 확인한 적이 없다(원본 모드·정리본 모드 모두, 다시 만든 양식 원본 자체도).
- 합계 행(연구계획서 소요명세서 표의 합계)은 등록하지 않았다 — 원본의 합계 칸은 빈 채로 나온다.
- 과제 폴더의 문서 종류와 서식의 연결(`doc_kind`)은 제안서·타당성 검토서·연구계획서·보고서만 적었다.
