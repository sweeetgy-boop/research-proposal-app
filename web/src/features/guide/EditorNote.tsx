/** 작성 가이드의 편집 화면 안내 (ADR 0133·0136) — docs/pilot-guide.md §2.5 와 함께 고친다. 서버 스위치가 켜졌을 때만 쓰는 법을 보인다. */
import { useServerFeatures } from "@/app/useFeatures";

const b = (t: string) => <strong className="font-semibold text-foreground">{t}</strong>;

export function EditorNote() {
  if (useServerFeatures()?.editor !== true) return <>지금은 쓰지 않습니다. 문서마다 있는 [고치기]로 고칩니다.</>;
  return (
    <>
      한글 파일과 비슷한 모양을 보면서 바로 고칩니다. ④ 직접 수정과 연구계획서·보고서·타당성 검토서·연구동향보고서·특허 문서·홍보문·발표자료·다듬는 제안서 화면의 {b("[문서 모양으로 고치기]")}로 엽니다.
      <span className="mt-2 block">
        {b("고칠 수 있는 것")}: 글·표·고르는 칸. 회색 칸(서명·계산·앱이 넣는 칸)과 그림·사진·출처 번호는 볼 수만 있고 까닭이 적혀 있습니다. 굵은 글씨는 제안서의 글 칸에서만 씁니다.
      </span>
      <span className="mt-2 block">
        {b("자동 저장과 [저장]")}: 쓰는 동안 저절로 저장되어 다시 열면 이어 쓸 수 있습니다. 새 버전이 되고 한글 파일에 들어가는 것은 {b("[저장]")}을 눌렀을 때입니다.
      </span>
      <span className="mt-2 block">
        {b("이전 버전")}: [이전 버전]에서 골라 [되돌리기]를 하면 그 내용으로 새 버전이 생깁니다. 지금 글도 버전으로 남습니다.
      </span>
      <span className="mt-2 block">
        {b("[AI로 고치기]")}: 문단을 고르고 고칠 방법을 정하면 원래 글과 고친 글의 차이를 보입니다. 견주어 보고 {b("[적용]")}한 것만 문서에 들어갑니다. 표와 청구항, 이름 칸에는 쓸 수 없습니다.
      </span>
      <span className="mt-2 block">
        {b("두 화면에서 고칠 때")}: 먼저 저장된 글을 덮어쓰지 않고 저장을 멈춘 뒤 알립니다. [비교하고 고르기]에서 칸마다 어느 글을 쓸지 고르십시오. 고를 때까지 그 창을 닫지 마십시오.
      </span>
    </>
  );
}
