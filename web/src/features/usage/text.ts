/** 사용 실적 화면 문구 (ADR 0101) — 화면과 시험이 함께 쓴다. */
export const PRIVACY_NOTE = "건수만 보입니다. 사람별 내용·제목은 없습니다.";
export const NO_WORK_DOCS = "과제 폴더가 꺼져 있어 작업 문서는 세지 않았습니다.";
export const NO_FEEDBACK = "오류·건의 기능이 꺼져 있습니다.";
/** 기능별 표의 세는 법 안내 — 숫자를 잘못 읽지 않게 */
export const FEATURE_NOTES: { feature: string; text: string }[] = [
  { feature: "similar", text: "유사과제 확인: 제안자가 행을 직접 고른 [선택 적용]·생성 요청 묶음의 수입니다(② 실행 횟수가 아닙니다)." },
  { feature: "deadlines", text: "기한 관리: 착수일·완료예정일이 있는 과제를 그 과제의 마지막 저장 날짜로 센 대체 지표입니다." },
];
