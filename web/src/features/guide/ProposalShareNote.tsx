/** 작성 가이드의 제안서 공유 안내 (ADR 0128) — 서버 스위치가 켜졌을 때만 쓰는 법을 보인다(꺼져 있으면 종전 문구). */
import { useServerFeatures } from "@/app/useFeatures";
import { proposalsOn } from "@/features/shares/model";

export function ProposalShareNote() {
  if (!proposalsOn(useServerFeatures())) return <>작업 문서만 공유되고 제안서는 아직 공유할 수 없습니다.</>;
  return (
    <>
      제안서도 초안이 나온 뒤에 같은 패널에서 공유합니다. 받은 사람은 저장된 지금 본문(문장·고른 항목·[확인함]을 누른 그림·사진)만 읽고 의견을 남깁니다 — 근거·검토 의견·점수·임시 저장한 글은
      보이지 않고 한글 파일도 내려받을 수 없습니다. 본문은 만든 사람이 [제안서 화면에서 고치기]로 고치고, 새로 저장해도 의견은 그 항목에 남습니다.
    </>
  );
}
