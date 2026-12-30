/** 로그아웃하면 지워질 글이 있을 때 묻는 창 — 까닭이 둘(저장하지 못한 글, 새 제안서에 쓰던 글)이어도 창은 하나다 (ADR 0142) */
import * as React from "react";
import type { Leftovers } from "@/auth/beforeLogout";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { ideaText } from "@/features/idea/draftText";

export function LogoutAsk({ left, onLeave, onStay }: { left: Leftovers; onLeave: () => void; onStay: () => void }) {
  const [refused, setRefused] = React.useState(false);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(ideaText());
    } catch {
      return setRefused(true); // 복사하지 못했으면 지우지 않는다
    }
    onLeave();
  };
  const { unsaved, idea } = left;
  return (
    <Dialog
      open
      onClose={onStay}
      title={unsaved ? "저장하지 못한 글이 있습니다" : "새 제안서에 쓰던 글이 있습니다"}
      description={unsaved ? "로그아웃하면 저장하지 못한 글은 지워지고 되돌릴 수 없습니다." : "로그아웃하면 이 글은 지워집니다."}
      footer={
        <>
          {idea === "here" && (
            <Button variant="outline" onClick={() => void copy()}>
              글 복사하고 로그아웃
            </Button>
          )}
          <Button variant="outline" onClick={onLeave}>
            {idea ? "지우고 로그아웃" : "글을 버리고 로그아웃"}
          </Button>
          <Button onClick={onStay}>{idea ? "취소" : "머물기"}</Button>
        </>
      }
    >
      <div className="space-y-2 text-sm">
        {unsaved && <p>{unsaved === "here" ? "" : "다른 탭에 남은 글입니다. "}머물러서 저장하거나 글을 복사해 두십시오.</p>}
        {unsaved && idea && <p>{idea === "here" ? "새 제안서에 쓰던 글도 함께 지워집니다. [글 복사하고 로그아웃]은 새 제안서의 글만 복사합니다." : "다른 탭의 새 제안서에 쓰던 글도 함께 지워집니다."}</p>}
        {!unsaved && idea === "elsewhere" && <p>다른 탭에 남은 글입니다. 필요하면 취소하고 그 탭에서 복사해 두십시오.</p>}
        {!unsaved && idea === "here" && <p>아직 제안서로 만들지 않아 서버에는 없는 글입니다. 현황 사진은 복사되지 않습니다.</p>}
        {refused && (
          <p role="alert" className="text-destructive">
            글을 복사하지 못해 로그아웃하지 않았습니다. 글은 그대로 있습니다. 취소하고 새 제안서 화면에서 직접 복사해 주십시오.
          </p>
        )}
      </div>
    </Dialog>
  );
}
