/** ④ 직접 수정 — 다른 창이 먼저 저장했거나 임시 저장한 글이 있을 때의 안내 (ADR 0143) */
import * as React from "react";
import { GitBranch } from "lucide-react";
import type { VersionSection, WorkingOut } from "@/api/types";
import { UntrustedText } from "@/components/UntrustedText";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { sectionTitle } from "@/lib/sections";
import { formatDate } from "@/lib/utils";
import type { LeftEdit } from "./moveEdits";

export function NewerVersion({ version, base, busy, onMove }: { version: number; base: number; busy: boolean; onMove: () => void }) {
  return (
    <Alert variant="warning" data-testid="newer-version">
      <GitBranch aria-hidden="true" />
      <div>
        <AlertTitle>다른 창에서 v{version} 버전이 저장되었습니다</AlertTitle>
        <AlertDescription>
          지금 고치는 글은 v{base} 기준이라 그대로는 저장되지 않습니다. 고친 글은 그대로 있습니다. 최신 버전으로 옮기면 두 창이 함께 고친 칸만 묻습니다.
        </AlertDescription>
        <Button size="sm" className="mt-2" disabled={busy} onClick={onMove}>
          최신 버전으로 옮기기
        </Button>
      </div>
    </Alert>
  );
}

const Text = ({ title, text }: { title: string; text: string }) => (
  <div className="min-w-0 flex-1 basis-64">
    <p className="text-xs font-semibold text-muted-foreground">{title}</p>
    <div className="whitespace-pre-wrap break-words rounded-md border bg-card p-2">{text ? <UntrustedText text={text} /> : "(글 없음)"}</div>
  </div>
);

export function LeftEdits({ left, disabled, onChoose }: { left: LeftEdit[]; disabled: boolean; onChoose: (key: string, useMine: boolean) => void }) {
  const [copied, setCopied] = React.useState("");
  const copy = (text: string) =>
    void navigator.clipboard.writeText(text).then(
      () => setCopied("복사했습니다."),
      () => setCopied("복사하지 못했습니다. 글을 끌어 직접 복사해 주십시오."),
    );
  if (left.length === 0) return null;
  return (
    <Alert variant="warning" data-testid="left-edits">
      <GitBranch aria-hidden="true" />
      <div className="min-w-0 flex-1 space-y-3">
        <AlertTitle>두 창이 함께 고친 칸이 {left.length}개 있습니다</AlertTitle>
        <AlertDescription>칸마다 어느 글을 쓸지 고르면 저장할 수 있습니다. 두 글을 합치려면 [내 글로 바꾸기]를 누른 뒤 고치십시오.</AlertDescription>
        {left.map((x) => {
          const name = sectionTitle(x.key);
          return (
            <section key={x.key} aria-label={name} className="space-y-2">
              <h3 className="font-semibold">{name}</h3>
              <div className="flex flex-wrap gap-2">
                <Text title="지금 저장된 글" text={x.theirs} />
                <Text title="이 창에서 고친 글" text={x.mine} />
              </div>
              <div className="flex flex-wrap gap-2">
                <Button size="sm" disabled={disabled} aria-label={`${name} 내 글로 바꾸기`} onClick={() => onChoose(x.key, true)}>
                  내 글로 바꾸기
                </Button>
                <Button size="sm" variant="outline" aria-label={`${name} 저장된 글 그대로 두기`} onClick={() => onChoose(x.key, false)}>
                  저장된 글 그대로 두기
                </Button>
                <Button size="sm" variant="outline" aria-label={`${name} 내 글 복사`} onClick={() => copy(x.mine)}>
                  내 글 복사
                </Button>
              </div>
            </section>
          );
        })}
        <p role="status">{copied}</p>
      </div>
    </Alert>
  );
}

export function OtherWorking({ other, sections, onReplace }: { other: WorkingOut; sections: VersionSection[]; onReplace: () => void }) {
  const changed = other.working.sections
    .map((w) => ({ key: w.section, text: (w.texts ?? [w.text ?? ""]).join("\n") }))
    .filter((w) => w.text !== (sections.find((s) => s.key === w.key)?.sentences ?? []).map((s) => s.text).join("\n"));
  return (
    <Alert variant="warning" data-testid="other-working">
      <GitBranch aria-hidden="true" />
      <div className="min-w-0 flex-1 space-y-2">
        <AlertTitle>먼저 임시 저장된 글이 있습니다 ({formatDate(other.working.saved_at)})</AlertTitle>
        <AlertDescription>
          다른 창에서, 또는 전에 쓰던 글입니다. 그 글을 덮지 않으려고 이 창의 글은 임시 저장하지 않았습니다. 이 창의 글로 바꾸거나, 새 버전으로 저장하십시오(그러면 두 글이 모두 남습니다).
        </AlertDescription>
        <details>
          <summary className="cursor-pointer">먼저 저장된 글 보기</summary>
          <div className="mt-2 space-y-2">
            {changed.map((w) => (
              <Text key={w.key} title={sectionTitle(w.key)} text={w.text} />
            ))}
          </div>
        </details>
        <Button size="sm" variant="outline" onClick={onReplace}>
          이 창의 글로 임시 저장
        </Button>
      </div>
    </Alert>
  );
}
