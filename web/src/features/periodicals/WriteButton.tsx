/** 글과 도해 초안 쓰기 — 사람이 고친 글이 있으면 서버가 막고, 그때만 한 번 더 묻는다. 월간에 모자란 묶음이 있으면 그것만
 * 이어 쓰는 단추가 먼저다: 처음부터 다시 쓰면 이미 쓴 글의 비용이 또 든다 */
import { UntrustedText } from "@/components/UntrustedText";
import { PenLine } from "lucide-react";
import { Ask } from "@/features/finalReport/Ask";
import { Act, BUSY } from "./Act";
import { codeOf, problemText, useJobAction, type MakeIssue } from "./api";
import { Refused } from "./Unsaved";

export function WriteButton({ issue, busy, why, before, unsavedText }: { issue: MakeIssue; busy: boolean; why?: string | false; /** 쓰기 전에 저장할 것 */ before?: () => Promise<boolean>; unsavedText: boolean }) {
  const action = useJobAction(issue.id);
  const asking = codeOf(action.error) === "hand_written";
  const last = action.variables;
  const filling = last?.do === "write" && last.fill === true;
  const write = async (replace: boolean, fill: boolean) => {
    if (before && !(await before())) return;
    action.mutate({ do: "write", replace, fill });
  };
  const blocked = busy ? BUSY : issue.layout === "fields6" ? "분야마다 한 쪽인 호의 글은 아직 AI가 쓰지 않습니다. [고치기]에서 직접 고쳐 주십시오." : unsavedText ? "[고치기]에 저장하지 않은 글이 있습니다. 먼저 저장해 주십시오." : why;
  const some = issue.to_write.length > 0;
  return (
    <div className="space-y-2">
      {some && (
        <>
          <Act why={blocked} disabled={action.isPending || asking} onClick={() => void write(false, true)}>
            <PenLine aria-hidden="true" />
            모자란 묶음만 이어 쓰기
          </Act>
          <p className="text-sm text-muted-foreground">
            새로 쓸 묶음: <UntrustedText text={issue.to_write.join(", ")} />. 이미 쓴 다른 글은 그대로 둡니다.
          </p>
        </>
      )}
      <Act why={some ? null : blocked} variant={some ? "outline" : "default"} disabled={!!blocked || action.isPending || asking} onClick={() => void write(false, false)}>
        <PenLine aria-hidden="true" />
        {some ? "모두 다시 쓰기" : issue.content ? "글과 도해 다시 쓰기" : "글과 도해 초안 쓰기"}
      </Act>
      {asking ? (
        <Ask label="다시 쓰기 확인" yes="새로 쓰기" onYes={() => void write(true, filling)} onNo={() => action.reset()}>
          {problemText(action.error)}
        </Ask>
      ) : (
        <Refused error={action.error} />
      )}
    </div>
  );
}
