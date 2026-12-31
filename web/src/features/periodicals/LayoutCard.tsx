/** 옛 모양 초안을 분야마다 한 쪽인 모양으로 — 담당자가 고를 때만 바뀐다(ADR 0149). */
import * as React from "react";
import { UntrustedText } from "@/components/UntrustedText";
import { Ask } from "@/features/finalReport/Ask";
import { Act, BUSY } from "./Act";
import { UNSAVED } from "./Compare";
import { useLayout, type MakeIssue } from "./api";
import { Refused } from "./Unsaved";

export function LayoutCard({ issue, busy, unsaved }: { issue: MakeIssue; busy: boolean; unsaved: boolean }) {
  const [asking, setAsking] = React.useState(false);
  const put = useLayout(issue.id);
  const paged = issue.layout === "fields6";
  if (!issue.can_convert && !paged) return null;
  const name = paged ? "예전 모양으로 되돌리기" : "분야별 쪽으로 바꾸기";
  const why = put.isPending ? null : busy ? BUSY : unsaved ? UNSAVED : !paged && !issue.content ? "글과 도해 초안을 쓴 뒤에 누를 수 있습니다." : null;
  return (
    <section aria-label="쪽의 모양" className="space-y-2 rounded-lg border p-3 text-sm">
      <p>{paged ? "분야마다 한 쪽씩 싣는 모양입니다." : "분야별 소식을 한데 싣는 예전 모양의 초안입니다. 분야마다 한 쪽씩 싣는 모양으로 바꿀 수 있습니다."}</p>
      {asking && !why ? (
        <Ask
          label="쪽의 모양 바꾸기 확인"
          yes={put.isPending ? "바꾸는 중…" : name}
          disabled={put.isPending}
          onYes={() => put.mutate({ base_version: issue.version, layout: paged ? "" : "fields6" }, { onSettled: () => setAsking(false) })}
          onNo={() => setAsking(false)}
        >
          지금 모양으로 쓴 글은 지워지지 않고 남습니다. 모양을 되돌리면 그 글이 다시 나옵니다.{issue.published > 0 && " 이미 발행한 판은 그대로입니다."}
        </Ask>
      ) : (
        <Act variant="outline" size="sm" why={why} onClick={() => setAsking(true)}>
          {name}
        </Act>
      )}
      <div role="status">
        {(put.data?.notices ?? []).map((n, i) => (
          <UntrustedText key={i} as="p" className="font-medium" text={n} />
        ))}
      </div>
      <Refused error={put.error} />
    </section>
  );
}
