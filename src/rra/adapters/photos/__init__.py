"""현황 사진 어댑터 (ADR 0086) — 저장소(file_store)·격리 올리기(intake → _intake_worker)·올리기
횟수 기록.

이 패키지는 외부 모델·HTTP 를 import 하지 않는다(import-linter 계약) — 사진 파일이 밖으로 나갈 길이
없다.
"""
