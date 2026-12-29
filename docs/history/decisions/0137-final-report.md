# ADR 0137 — 자문·용역보고서로 연구보고서(최종보고서) 만들기: 규칙·저장·주소 (2026-12-30, 초안)

## 배치표
| 자리 | 파일 | 맡은 일 |
|---|---|---|
| models | `final_report.py` · `final_report_work.py` · `final_report_settings.py` | 내용의 꼴 · 올린 파일·목차·확인할 숫자·작업 상태 · 설정 |
| rules | `report_layout` · `source_outline` · `source_refs` · `report_writing` · `number_conflicts` · `citation_check` · `report_front` · `report_edit` | 구성과 번호 · 자료 단위와 목차 · 출처 풀어 쓰기 · 문단 검증 · 숫자 불일치 · 인용 · 앞붙이 값 찾기 · 사람 편집의 저장 규칙 |
| ports | `source_store.py` · `final_report_ai.py` · `final_report_renderer.py` | 올린 파일·그림·작업 기록 보관 · AI 에게 묻기 · 한글 파일 |
| usecases | `plan_report.py` · `compose_report.py` | 목차 제안 · 장·요약문 쓰기 |
| services | `final_report_desk.py` | 만들기·올리기·저장·뒤에서 도는 작업 |
| adapters | `adapters/final_report/` · `adapters/fake/final_report.py` | 문서 폴더 저장(파일·메모리) · 가짜 AI·렌더러 |
| 조립·주소 | `compose_ext/final_report.py` · `api/ext/final_report.py` · `config/final_report.yaml` | |

