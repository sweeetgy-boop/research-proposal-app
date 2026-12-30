/** 글과 도해 초안 쓰기 — 사람이 고친 글이 있으면 서버가 막고, 그때만 한 번 더 묻는다 */
import { PenLine } from "lucide-react";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Ask } from "@/features/finalReport/Ask";
import { Act, BUSY } from "./Act";
import { codeOf, useJobAction, type MakeIssue } from "./api";

export function WriteButton({ issue, busy, why, before, unsavedText }: { issue: MakeIssue; busy: boolean; why?: string | false; /** 쓰기 전에 저장할 것 */ before?: () => Promise<boolean>; unsavedText: boolean }) {
  const action = useJobAction(issue.id);
  const asking = codeOf(action.error) === "hand_written";
  const write = async (replace: boolean) => {
    if (before && !(await before())) return;
    action.mutate({ do: "write", replace });
  };
  return (
    <div className="space-y-2">
      <Act why={busy ? BUSY : unsavedText ? "[고치기]에 저장하지 않은 글이 있습니다. 먼저 저장해 주십시오." : why} disabled={action.isPending || asking} onClick={() => void write(false)}>
        <PenLine aria-hidden="true" />
        {issue.content ? "글과 도해 다시 쓰기" : "글과 도해 초안 쓰기"}
      </Act>
      {asking ? (
        <Ask label="다시 쓰기 확인" yes="새로 쓰기" onYes={() => void write(true)} onNo={() => action.reset()}>
          직접 고친 글이 있습니다. 새로 쓰면 고친 글이 사라집니다.
        </Ask>
      ) : (
        <ProblemBanner error={action.error} />
      )}
    </div>
  );
}
