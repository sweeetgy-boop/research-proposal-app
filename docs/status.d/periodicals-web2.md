# feat/periodicals-web2 (2026-12-31, ADR 0147) 전달 사항

#333(화면)·#335(예약)·#336(자료와 견주기)을 합치고 화면을 붙였다. 스위치는 모두 꺼진 채다.

## 전달한 것
- 확정 단계의 "원문과 견주기"(`Compare.tsx`): 글·까닭·자료 구절·원문 링크를 나란히 보이고, 줄마다 표시한 것만 [확인함] 이 된다(모두 고르는 단추는 없다). `compare.enabled` 가 꺼져 있으면 아무것도 보이지 않는다. AI 는 단추를 눌렀을 때만 부른다.
- 목록의 "자동으로 만드는 초안"(`Schedule.tsx`): 다음 시각(한국 시간)·지난 결과(직원·관리자), [초안 알림 받기](직원). 예약이 만든 호는 "자동으로 만든 초안"으로 표시한다.
- 서버의 작은 더하기: `/about limits.pictures_per_round`·`picture_usd`(llm.yaml `periodical_image.price.estimate_usd`), 견준 줄의 `sources`, 직원·관리자에게만 `scheduled`. `created_by` 는 여전히 내보내지 않는다.
- 합치며 맞춘 것: `SCHEDULE_OWNER` 는 `periodical_flow` 하나, 견주기의 비용은 글쓰기와 같은 단가표(`_periodical_parts.cost_meter`), `composition._gemini_images` 의 모델별 제한(#326 과 #335 가 같은 함수를 고쳤다).

## 남은 것
- 실제 AI 로 견준 결과를 화면에서 본 적은 없다. 지난 결과 칸은 단위 시험으로만 확인했다(launchd 실행 없음).
