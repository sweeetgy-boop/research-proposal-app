/** 오류·건의 대화상자 (ADR 0098) — 종류(오류·건의)·내용·지금 화면 이름 → [보내기] → "접수했습니다".
 *  네이티브 <dialog>(`components/ui/dialog`)라 포커스 가두기·Esc 닫기를 브라우저가 한다. 쓰는 동안은 어디에도 저장하지
 *  않는다(보낼 때만). 닫았다 다시 열어도 보내기 전의 글은 남고, 보낸 뒤에는 비운다. */
import * as React from "react";
import { CircleCheck } from "lucide-react";
import { Dialog } from "@/components/ui/dialog";
import { Button } from "@/components/ui/button";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { ProblemBanner } from "@/components/ProblemBanner";
import { cn } from "@/lib/utils";
import { MAX_TEXT, useSendFeedback, type FeedbackKind } from "./api";

export const PRIVACY_NOTE = "사번·비밀번호·제안서 본문은 적지 마십시오.";
export const DONE_TEXT = "접수했습니다.";
const KINDS: { id: FeedbackKind; label: string; hint: string }[] = [
  { id: "bug", label: "오류", hint: "화면이 깨지거나 단추가 듣지 않는 등" },
  { id: "idea", label: "건의", hint: "있었으면 하는 기능·고칠 점" },
];

export default function FeedbackDialog({ open, onClose, screen, path }: { open: boolean; onClose: () => void; screen: string; path: string }) {
  const [kind, setKind] = React.useState<FeedbackKind>("bug");
  const [text, setText] = React.useState("");
  const [done, setDone] = React.useState(false);
  const send = useSendFeedback();
  const field = React.useRef<HTMLTextAreaElement>(null);
  const inside = React.useRef<HTMLDivElement>(null);
  const ids = { text: React.useId(), note: React.useId(), count: React.useId(), kind: React.useId() };

  // 다시 열면 접수 완료 화면은 지우고 새로 쓴다(보내기 전의 글은 남는다)
  React.useEffect(() => {
    if (!open) return;
    setDone(false);
    send.reset();
    // 네이티브 대화상자는 열릴 때 첫 단추(닫기)에 포커스를 준다 — 바로 쓸 수 있게 글 칸으로 옮긴다
    const frame = window.requestAnimationFrame(() => field.current?.focus());
    return () => window.cancelAnimationFrame(frame);
  }, [open]);

  // 포커스 가두기 — 네이티브 대화상자는 뒤 화면을 막지만, 끝에서 Tab 을 누르면 브라우저 주소창으로 나간다.
  // 마지막 단추에서 Tab → 첫 단추, 첫 단추에서 Shift+Tab → 마지막 단추로 돌린다.
  React.useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Tab") return;
      const box = inside.current?.closest("dialog");
      if (!box) return;
      const items = Array.from(box.querySelectorAll<HTMLElement>("button, textarea, input, [href], [tabindex]")).filter(
        (el) => !el.hasAttribute("disabled") && el.tabIndex >= 0 && el.getClientRects().length > 0 && !(el instanceof HTMLInputElement && el.type === "radio" && !el.checked),
      );
      const first = items[0];
      const last = items[items.length - 1];
      if (!first || !last) return;
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [open]);

  const empty = text.trim() === "";
  const submit = (e?: React.FormEvent) => {
    e?.preventDefault();
    if (empty || send.isPending) return;
    send.mutate(
      { kind, text, path, screen },
      {
        onSuccess: () => {
          setDone(true);
          setText("");
          setKind("bug");
        },
      },
    );
  };

  const footer = done ? (
    <Button onClick={onClose} autoFocus>
      확인
    </Button>
  ) : (
    <>
      <Button variant="outline" onClick={onClose}>
        취소
      </Button>
      <Button type="submit" form="feedback-form" disabled={empty || send.isPending}>
        {send.isPending ? "보내는 중…" : "보내기"}
      </Button>
    </>
  );

  return (
    <Dialog open={open} onClose={onClose} title="오류·건의 보내기" description="불편한 점이나 고칠 점을 관리자에게 알립니다." footer={footer}>
      <div ref={inside}>
        {done ? (
          <p role="status" className="flex items-center gap-2 text-sm font-medium" data-testid="feedback-done">
            <CircleCheck className="size-5 text-mint-foreground" aria-hidden="true" />
            {DONE_TEXT} 관리자가 확인합니다.
          </p>
        ) : (
          <form id="feedback-form" onSubmit={submit} className="space-y-4" noValidate>
            <fieldset>
              <legend id={ids.kind} className="text-sm font-medium">
                종류
              </legend>
              <div className="mt-2 grid grid-cols-2 gap-2" role="radiogroup" aria-labelledby={ids.kind}>
                {KINDS.map((k) => (
                  <label
                    key={k.id}
                    className={cn(
                      "flex cursor-pointer items-start gap-2 rounded-lg border p-2.5 text-sm has-[:focus-visible]:outline has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-ring",
                      kind === k.id ? "border-primary bg-primary-soft/40" : "hover:bg-accent",
                    )}
                  >
                    <input type="radio" name="feedback-kind" value={k.id} checked={kind === k.id} onChange={() => setKind(k.id)} className="mt-0.5 size-4 accent-primary" />
                    <span className="min-w-0">
                      <span className="block font-semibold">{k.label}</span>
                      <span className="block text-xs text-muted-foreground">{k.hint}</span>
                    </span>
                  </label>
                ))}
              </div>
            </fieldset>

            <div className="space-y-1.5">
              <Label htmlFor={ids.text}>내용</Label>
              <Textarea
                id={ids.text}
                value={text}
                maxLength={MAX_TEXT}
                rows={5}
                onChange={(e) => setText(e.target.value)}
                aria-describedby={`${ids.note} ${ids.count}`}
                data-testid="feedback-text"
                ref={field}
              />
              <div className="flex flex-wrap items-start justify-between gap-x-3 gap-y-1 text-xs">
                <p id={ids.note} className="font-medium text-foreground">
                  {PRIVACY_NOTE}
                </p>
                <p id={ids.count} className="tabular-nums text-muted-foreground">
                  {text.length.toLocaleString()} / {MAX_TEXT.toLocaleString()}자
                </p>
              </div>
            </div>

            <div className="rounded-lg bg-muted px-3 py-2 text-xs text-muted-foreground">
              <p>
                함께 보내는 것: 지금 화면 <span className="font-semibold text-foreground" data-testid="feedback-screen">{screen}</span>, 계정 종류, 시각, 앱 버전.
              </p>
              <p className="mt-0.5">제안서 제목·본문과 사번은 함께 보내지 않습니다.</p>
            </div>

            {send.error ? <ProblemBanner error={send.error} /> : null}
          </form>
        )}
      </div>
    </Dialog>
  );
}
