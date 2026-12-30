# ADR 0140 — 연구보고서(최종보고서) 만들기 화면 (2026-12-30, feat/final-report-web)

서버는 ADR 0137, 한글 파일은 ADR 0138. 스위치 `config/final_report.yaml enabled` 는 이 PR 에서도 꺼져 있다.

## 배치표
| 자리 | 파일 (`web/src/features/finalReport/`) | 맡은 일 | 하지 않는 일 |
|---|---|---|---|
| 등록 | `feature.tsx` | 과제 폴더 패널·주소·문서 종류 | 화면 코드(모두 lazy) |
| 주소와 꼴 | `api.ts`, `schema.d.ts`(만든 파일) | 요청, 캐시, 진행 조회 | 판정 |
| 문구·모양 | `model.ts` | 코드 → 화면 이름, 목차 옮기기(보낼 꼴) | 번호·진행률·불일치·출처 판정 |
| 시작 | `ProjectPanel.tsx` | 과제 폴더의 [연구보고서(최종보고서) 만들기] | |
| 틀 | `ReportScreen.tsx` | 한 건을 불러 단계마다 아래 조각을 놓는다 | |
| 1 자료 | `Sources.tsx` | 여러 파일 올리기, 파일마다 상태·까닭 | 스캔본 판정(서버) |
| 2 목차 | `OutlineEditor.tsx` | 이름·차례·더하기·빼기·자료 옮기기 | 규칙 검사(서버 422 문구 그대로) |
| 3 쓰기 | `Progress.tsx` | 장마다 상태, 멈추기, 이어서 쓰기 | 저절로 다시 시작 |
| 4 확인 | `Checks.tsx` | 확인할 숫자·찾은 값·못 옮긴 것·출처 없는 문단·한글 파일 알림 | 미리 고르기 |
| 5 읽기 | `ReportBody.tsx`, `SourcePane.tsx` | 본문·출처 글, 누르면 옆에 원문 조각 | 본문 고치기(편집 화면) |

서버 쪽 도메인·포트·어댑터는 손대지 않는다. 화면은 서버 주소만 부르고 다른 기능의 화면 코드 가운데 쓰는 것은 `askRating`·`EditorLink`·`projectKeys` 뿐이다.
