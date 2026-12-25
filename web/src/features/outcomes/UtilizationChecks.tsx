/** 고른 예상 성과(안) → 실용화 계획 체크 제안 (ADR 0123) — 제안서(별지 제2호)·연구계획서(별지 제3호).
 *  제안은 미리 체크하지 않는다: 사용자가 고르고 단추를 눌러야 문서에 체크된다. 이미 체크된 항목은 그대로 두고,
 *  "차. 실용화계획 있음"은 제안하지 않는다(직접 체크). 제안서에는 고른 성과를 본문에 넣는 단추도 함께 둔다.
 *  마무리 양식(<form>) 안에도 그려진다 — form 을 두지 않고 단추는 모두 type="button". */
import * as React from "react";
import { FilePlus2, ListChecks } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { ProblemBanner } from "@/components/ProblemBanner";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { useToast } from "@/components/ui/toast";
import { UntrustedText } from "@/components/UntrustedText";
import { applyToProposal, saveChecks, useAfterChecks, useChecks, type CheckTarget } from "./api";
import { toggle } from "./model";

const NAMES = { proposal: "제안서", plan: "연구계획서" } as const;

/** 전에 넣은 성과의 줄이 지금 글에 없다 — 저절로 다시 넣지 않고, 겹칠 수 있음을 알린 뒤 사용자가 누르면 넣는다 */
export function HeldNotice({ text, disabled, onAgain }: { text: string; disabled: boolean; onAgain: () => void }) {
  return (
    <div role="status" className="space-y-2 rounded-lg border border-warning/40 bg-apricot px-3 py-2 text-sm text-apricot-foreground" data-testid="body-held">
      <UntrustedText as="p" className="break-words" text={text} />
      <Button type="button" variant="outline" size="sm" disabled={disabled} onClick={onAgain}>
        그래도 다시 넣기
      </Button>
    </div>
  );
}

export function UtilizationChecks({
  docId,
  target,
  hold,
  body = false,
  onForm,
}: {
  docId: string;
  target: CheckTarget;
  /** 지금 저장하면 안 되는 까닭(고른 것·계획서에 저장하지 않은 고침) — 있으면 단추를 막고 그대로 보인다 */
  hold?: string | null;
  /** 제안서 본문에 넣는 단추도 보인다 */
  body?: boolean;
  /** 같은 화면의 체크 칸(⑥)에 지금 보이는 항목 — 저장된 것과 다르면 "아직 저장 전"을 보인다 */
  onForm?: string[];
}) {
  const kind = "run_id" in target ? "proposal" : "plan";
  const q = useChecks(docId, target);
  const after = useAfterChecks(docId, target);
  const { toast } = useToast();
  const [picked, setPicked] = React.useState<string[]>([]);
  const [busy, setBusy] = React.useState<"check" | "body" | null>(null);
  const [error, setError] = React.useState<unknown>(null);
  const [over, setOver] = React.useState<string[]>([]);
  const titleId = React.useId();
  const view = q.data?.checks;
  const send = (view?.rows ?? []).filter((r) => !r.checked && picked.includes(r.key)).map((r) => r.key);

  const act = async (what: "check" | "body", work: () => Promise<void>) => {
    setBusy(what);
    setError(null);
    try {
      await work();
    } catch (e) {
      setError(e);
      void q.refetch(); // 그 사이 바뀐 문서(409) — 새로 읽어 다시 고르게 한다
    } finally {
      setBusy(null);
    }
  };
  const onCheck = () =>
    act("check", async () => {
      const out = await saveChecks(docId, target, send);
      await after(out.outcomes);
      setPicked([]);
      toast(out.added > 0 ? `${NAMES[kind]}의 실용화 계획에 ${out.added}개 항목을 체크했습니다.` : "이미 체크된 항목입니다.", "success");
    });
  const onBody = (again = false) =>
    act("body", async () => {
      if (!view || !("run_id" in target)) return;
      const out = await applyToProposal(docId, target.run_id, view.version, again);
      setOver(out.over.map((o) => `${o.title} ${o.chars}자(상한 ${o.limit}자)`));
      await after();
      toast(out.added > 0 ? "고른 예상 성과(안)를 제안서에 넣어 새 버전으로 저장했습니다." : "이미 넣은 내용입니다.", "success");
    });

  return (
    <section aria-labelledby={titleId} className="space-y-3 rounded-lg border p-3" data-testid={`checks-${kind}`}>
      <div className="space-y-1">
        <h3 id={titleId} className="text-base font-semibold">
          {NAMES[kind]}의 실용화 계획 — 체크할 항목 제안
        </h3>
        <p className="text-sm text-muted-foreground">고른 예상 성과(안)와 이어지는 항목입니다. 직접 고른 것만 체크되고, 이미 체크된 항목은 그대로입니다.</p>
      </div>
      {q.isPending ? (
        <SkeletonBlock lines={3} />
      ) : (
        view && (
          <>
            {view.rows.length === 0 && (
              <p className="text-sm text-muted-foreground" data-testid="checks-empty">
                저장한 예상 성과(안)가 없어 제안할 항목이 없습니다.
              </p>
            )}
            {view.rows.length > 0 && (
              <ul className="space-y-2" aria-label="체크할 항목 제안">
                {view.rows.map((r) => (
                  <li key={r.key} className="space-y-1" data-testid="check-row">
                    <label className="flex min-h-10 items-start gap-2 text-sm">
                      <Checkbox
                        className="mt-0.5"
                        checked={r.checked || picked.includes(r.key)}
                        disabled={r.checked || busy !== null || !!view.blocked || !!hold}
                        onChange={() => setPicked(toggle(picked, r.key))}
                      />
                      <span className="min-w-0 break-words">
                        {r.label}
                        {r.checked && <span className="text-muted-foreground"> (체크됨)</span>}
                        {onForm && onForm.includes(r.key) !== r.checked && (
                          <span className="text-muted-foreground" data-testid="check-unsaved">
                            {" "}
                            {r.checked ? "(위 체크 칸에서 풀었습니다 — 아직 저장 전)" : "(위 체크 칸에서 체크했습니다 — 아직 저장 전)"}
                          </span>
                        )}
                        <UntrustedText as="span" className="block text-xs text-muted-foreground" text={`제안한 까닭: ${r.because.join(", ")}`} />
                      </span>
                    </label>
                  </li>
                ))}
              </ul>
            )}
            {view.left_notice && (
              <p role="status" className="break-words rounded-lg border border-warning/40 bg-apricot px-3 py-2 text-sm text-apricot-foreground" data-testid="checks-left">
                {view.left_notice}
              </p>
            )}
            {(view.blocked || hold) && (
              <p role="status" className="break-words text-sm text-muted-foreground" data-testid="checks-blocked">
                {view.blocked || hold}
              </p>
            )}
            {view.rows.length > 0 && (
              <div className="flex flex-wrap gap-2">
                <Button type="button" variant="outline" disabled={send.length === 0 || busy !== null || !!view.blocked || !!hold} onClick={() => void onCheck()}>
                  <ListChecks aria-hidden="true" />
                  {busy === "check" ? "체크하는 중…" : "고른 항목 체크하기"}
                </Button>
                {body && (
                  <Button type="button" disabled={busy !== null || !!view.body_blocked || !!hold || view.to_add === 0} onClick={() => void onBody()}>
                    <FilePlus2 aria-hidden="true" />
                    {busy === "body" ? "넣는 중…" : "제안서 기대효과·활용계획에 넣기"}
                  </Button>
                )}
              </div>
            )}
            {body && view.rows.length > 0 && !view.blocked && !hold && (
              <p className="break-words text-xs text-muted-foreground" data-testid="body-note">
                {view.body_blocked ??
                  (view.to_add === 0 ? (view.held_notice ? "새로 넣을 것이 없습니다." : "고른 것은 이미 제안서에 들어 있습니다.") : "넣으면 기술혁신 측면·실용화 계획 끝에 한 줄씩 붙고 새 버전이 됩니다.")}
              </p>
            )}
            {body && view.held_notice && !view.blocked && !hold && (
              <HeldNotice text={view.held_notice} disabled={busy !== null || !!view.body_blocked} onAgain={() => void onBody(true)} />
            )}
            {over.length > 0 && (
              <p role="status" className="break-words text-sm text-destructive" data-testid="body-over">
                글자 수 상한을 넘은 항목이 있습니다: {over.join(", ")}. 직접 수정 화면에서 줄여 주십시오.
              </p>
            )}
          </>
        )
      )}
      <ProblemBanner error={error ?? q.error} />
    </section>
  );
}
