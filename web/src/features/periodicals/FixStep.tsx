/** 확정하고 발행 — 막는 까닭을 모두 보이고, 없으면 한 번 더 묻고 확정한다. 확정하면 로그인한 모두가 본다. */
import * as React from "react";
import { BadgeCheck } from "lucide-react";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Ask } from "@/features/finalReport/Ask";
import { Act, BUSY } from "./Act";
import { Compare, UNSAVED } from "./Compare";
import { codeOf, problemsOf, useCheck, useFix, useNotName, type Problem } from "./api";
import type { StepProps } from "./Maker";
import { Meanings } from "./Meanings";
import { ProblemList } from "./ProblemList";
import { Refused } from "./Unsaved";

export function FixStep({ issue, busy, unsaved, goToProblem }: StepProps & { unsaved: boolean; goToProblem: (p: Pick<Problem, "slot" | "code">) => void }) {
  const check = useCheck(issue.id);
  const fix = useFix(issue.id);
  const name = useNotName(issue.id);
  const setName = (key: string, checked: boolean) => name.mutate({ base_version: issue.version, key, checked });
  const locked = busy || unsaved || name.isPending;
  const [asking, setAsking] = React.useState(false);
  const [at, setAt] = React.useState(0);
  // 점검한 뒤 고쳤으면 그 결과는 옛것이다
  const checked = check.data && at === issue.version ? check.data : null;
  const refused = codeOf(fix.error) === "cannot_fix" && fix.variables?.base_version === issue.version ? problemsOf(fix.error) : [];
  const problems = checked?.problems ?? (refused.length ? refused : issue.problems);
  // 견준 결과는 까닭과 자료를 나란히 보이는 칸이 따로 있다
  const others = issue.compare.enabled ? problems.filter((p) => !p.code.startsWith("compare_")) : problems;
  const advice = checked?.advice ?? issue.advice;
  const why = busy && !fix.isPending ? BUSY : unsaved ? UNSAVED : problems.length > 0 && (others.length ? "위의 것을 모두 고치면 누를 수 있습니다." : "원문과 견주기를 마치면 누를 수 있습니다.");
  return (
    <div className="space-y-4">
      <p className="text-sm text-muted-foreground">확정할 때 모든 수와 조건을 출처와 다시 견주고, 칸을 넘친 글이 있는지 봅니다. 하나라도 있으면 확정되지 않습니다.</p>
      {issue.layout === "fields6" && issue.content && <Meanings issue={issue} content={issue.content} busy={busy} dirty={unsaved} goToProblem={goToProblem} />}
      {issue.compare.enabled && issue.content && <Compare issue={issue} busy={busy} unsaved={unsaved} goToProblem={goToProblem} />}
      <ProblemList problems={others} onGo={goToProblem} onNotName={(key) => setName(key, true)} busy={locked} label="확정을 막는 것" />
      {issue.not_names.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 text-sm" role="group" aria-label="이름이 아니라고 확인한 말">
          <span className="text-muted-foreground">사람 이름이 아니라고 확인한 말</span>
          {issue.not_names.map((w) => (
            <Button key={w.key} size="sm" variant="outline" disabled={locked} onClick={() => setName(w.key, false)}>
              {w.label} ‘<UntrustedText text={w.word} />’ 되돌리기
            </Button>
          ))}
        </div>
      )}
      <Refused error={name.error} />
      {advice.length > 0 && (
        <Alert variant="warning">
          <AlertDescription>
            <p className="font-semibold">막지는 않지만 살펴볼 것</p>
            <ul className="list-disc pl-5" aria-label="살펴볼 것">
              {advice.map((a, i) => (
                <UntrustedText key={i} as="li" text={a} />
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      )}
      {checked && !problems.length && (
        <p role="status" className="text-sm font-semibold text-success">
          점검했습니다. 막는 것이 없습니다.
        </p>
      )}
      <Button
        variant="outline"
        disabled={busy || check.isPending}
        onClick={() => {
          setAt(issue.version);
          check.mutate();
        }}
      >
        {check.isPending ? "점검하는 중…" : "넘친 칸까지 점검하기"}
      </Button>
      <ProblemBanner error={check.error} />
      <p className="text-sm">확정하기 전에 쪽을 한 번 끝까지 읽어 주십시오. 수가 출처와 맞아도 뜻이 다를 수 있습니다.</p>
      {asking && !why ? (
        <Ask
          label="확정 확인"
          yes={fix.isPending ? "확정하는 중…" : "확정하고 발행"}
          disabled={fix.isPending}
          onYes={() => fix.mutate({ base_version: issue.version }, { onSettled: () => setAsking(false) })}
          onNo={() => setAsking(false)}
        >
          확정하면 호수가 붙고 로그인한 모두가 볼 수 있습니다.
        </Ask>
      ) : (
        <Act why={why} onClick={() => setAsking(true)}>
          <BadgeCheck aria-hidden="true" />
          확정하고 발행
        </Act>
      )}
      {refused.length === 0 && <Refused error={fix.error} />}
    </div>
  );
}
