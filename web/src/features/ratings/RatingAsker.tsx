/** 물음 상자 (ADR 0131) — 화면 틀이 `globalButtons` 로 그린다. 문서 하나씩, 화면을 막지 않는 작은 상자로 묻는다.
 *  초점을 옮기지 않고, 평가가 실패해도 알리지 않는다(고쳐 보낼 수 있는 잘못된 시간만 알린다). */
import * as React from "react";
import { X } from "lucide-react";
import { isApiError } from "@/api/client";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useSessionEpoch } from "@/features/notifications/sessionTag";
import { claimPrompt, sendAnswer, type RatingPrompt } from "./api";
import { dropRatings, onAskRating, takeRating, type RatingTarget } from "./ask";

interface Shown {
  target: RatingTarget;
  prompt: RatingPrompt;
}

export default function RatingAsker() {
  const epoch = useSessionEpoch();
  const [shown, setShown] = React.useState<Shown | null>(null);
  const busy = React.useRef(false); // 묻는 중이거나 상자가 떠 있다 — 다음 문서는 그 뒤에
  const session = React.useRef(epoch);

  const next = React.useCallback(async () => {
    if (busy.current) return;
    busy.current = true;
    const started = session.current;
    for (let target = takeRating(); target; target = takeRating()) {
      const got = await claimPrompt(target).catch(() => null);
      if (session.current !== started) return; // 그 사이 다른 사람이 로그인했다
      if (got?.ask) {
        setShown({ target, prompt: got });
        return;
      }
    }
    busy.current = false;
  }, []);

  React.useEffect(() => {
    if (session.current === epoch) return;
    session.current = epoch;
    dropRatings();
    busy.current = false;
    setShown(null);
  }, [epoch]);

  React.useEffect(() => {
    const off = onAskRating(() => void next());
    void next(); // 나눠 받는 동안 온 신호
    return off;
  }, [next]);

  const close = () => {
    busy.current = false;
    setShown(null);
    void next();
  };

  return (
    <>
      {/* 상자 높이만큼 화면 끝을 늘린다 — 맨 아래 단추가 상자에 가려도 더 내려서 누를 수 있게(좁은 화면은 상자가 위쪽) */}
      {shown && <div aria-hidden="true" data-testid="rating-space" className="hidden h-80 sm:block print:hidden" />}
      <div aria-live="polite">
        {shown && <Box key={`${shown.target.source}:${shown.target.id}`} {...shown} onClose={close} />}
      </div>
    </>
  );
}

function Box({ target, prompt, onClose }: Shown & { onClose: () => void }) {
  const id = React.useId();
  const [choice, setChoice] = React.useState<string | null>(null);
  const [hours, setHours] = React.useState("");
  const [sending, setSending] = React.useState(false);
  const [problem, setProblem] = React.useState<string | null>(null);

  const skip = () => {
    void sendAnswer(target, null, null).catch(() => undefined);
    onClose();
  };
  const submit = async () => {
    if (!choice || sending) return;
    setSending(true);
    try {
      await sendAnswer(target, choice, hours.trim() === "" ? null : Number(hours));
    } catch (err) {
      if (isApiError(err) && err.status === 422) {
        setProblem(err.problem.detail ?? null);
        setSending(false);
        return;
      }
    }
    onClose();
  };

  return (
    <section
      aria-labelledby={`${id}-q`}
      data-testid="rating-box"
      className="fixed inset-x-3 top-16 z-40 rounded-xl border bg-card p-4 text-card-foreground shadow-pop sm:inset-x-auto sm:bottom-[calc(var(--stepnav-h)+1rem)] sm:left-4 sm:top-auto sm:w-80 lg:left-56 print:hidden"
    >
      {/* form 을 쓰지 않는다 — 어느 화면에나 뜨는 상자라 그 화면의 form 과 섞이지 않게 */}
      <div className="space-y-3">
        <div className="flex items-start justify-between gap-2">
          <h2 id={`${id}-q`} className="text-sm font-semibold">
            <span className="block text-xs font-normal text-muted-foreground">방금 받은 {prompt.kind_label}</span>
            {prompt.question}
          </h2>
          <button type="button" onClick={skip} aria-label="평가 닫기" className="rounded-sm p-1 text-muted-foreground hover:bg-muted hover:text-foreground">
            <X className="size-4" aria-hidden="true" />
          </button>
        </div>
        <div role="radiogroup" aria-labelledby={`${id}-q`} className="flex flex-wrap gap-2">
          {prompt.choices.map((c) => (
            <Label key={c.key} className="flex min-h-10 cursor-pointer items-center gap-1.5 rounded-md border px-3 has-[:checked]:border-primary has-[:checked]:bg-primary-soft">
              <input type="radio" name={`${id}-choice`} checked={choice === c.key} onChange={() => setChoice(c.key)} className="size-4 accent-primary" />
              {c.label}
            </Label>
          ))}
        </div>
        <div className="space-y-1">
          <Label htmlFor={`${id}-h`}>{prompt.hours_label}</Label>
          <div className="flex items-center gap-2">
            <Input
              id={`${id}-h`}
              type="number"
              inputMode="decimal"
              min={0.1}
              max={prompt.max_hours}
              step={0.1}
              value={hours}
              onChange={(e) => setHours(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") void submit();
              }}
              aria-describedby={`${id}-u`}
              className="w-28"
            />
            <span id={`${id}-u`} className="text-sm">
              시간
            </span>
          </div>
        </div>
        {problem && (
          <p role="alert" className="text-sm text-destructive">
            {problem}
          </p>
        )}
        <p className="text-xs text-muted-foreground">누가 답했는지는 저장하지 않습니다.</p>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" size="sm" onClick={skip}>
            건너뛰기
          </Button>
          <Button size="sm" disabled={!choice || sending} onClick={() => void submit()}>
            보내기
          </Button>
        </div>
      </div>
    </section>
  );
}
