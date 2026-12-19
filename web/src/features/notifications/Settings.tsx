/** 알림 설정 (ADR 0093) — 사내 업무메일 주소와 메일 받지 않기. 치는 동안 저장하지 않고 [저장] 단추로 저장한다.
 *  메일 주소는 사번 계정만 넣을 수 있다(서버도 같은 것을 확인한다). */
import * as React from "react";
import { Info, MailX } from "lucide-react";
import { isApiError } from "@/api/client";
import { useSessionRole } from "@/auth/useSession";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Eyebrow } from "@/components/ui/eyebrow";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { ProblemBanner } from "@/components/ProblemBanner";
import { usePrefs, useSavePrefs, type NotifyPrefs } from "./api";
import { ADMIN_NOTE, GUEST_NOTE, isWorkMail, MAIL_CONTENT_NOTE, MAIL_NOT_READY_NOTE, WORK_MAIL_NOTE } from "./model";

const card = "rounded-xl border bg-card p-4 shadow-card sm:p-5";

/** 서버 값이 바뀌면(저장 뒤 정규화된 주소 등) 다시 그려진다(`key`) — "저장했습니다" 는 그래서 바깥이 쥔다 */
function Form({ prefs, saved, setSaved }: { prefs: NotifyPrefs; saved: boolean; setSaved: (saved: boolean) => void }) {
  const save = useSavePrefs();
  const [email, setEmail] = React.useState(prefs.email ?? "");
  const [mailOff, setMailOff] = React.useState(prefs.mail_off);
  const [problem, setProblem] = React.useState<string | null>(null);
  const emailId = React.useId();
  const noteId = React.useId();
  const errorId = React.useId();

  const dirty = email.trim() !== (prefs.email ?? "") || mailOff !== prefs.mail_off;
  const onSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setSaved(false);
    const text = email.trim();
    if (text && !isWorkMail(text)) {
      setProblem(WORK_MAIL_NOTE);
      return;
    }
    setProblem(null);
    save.mutate(
      { email: text || null, mail_off: mailOff },
      {
        onSuccess: (out) => {
          // 서버가 맞춘 값으로 — 같은 값이 돌아와 다시 그려지지 않을 때도 칸이 "바꾼 것 없음"이 되게
          setEmail(out.email ?? "");
          setMailOff(out.mail_off);
          setSaved(true);
        },
        onError: (err) => {
          if (isApiError(err) && err.status === 422) setProblem(WORK_MAIL_NOTE);
        },
      },
    );
  };
  const serverError = save.error && !(isApiError(save.error) && save.error.status === 422) ? save.error : null;

  return (
    <form onSubmit={onSubmit} noValidate className={`${card} space-y-4`}>
      <div className="space-y-1.5">
        <Label htmlFor={emailId}>사내 업무메일 주소</Label>
        <Input
          id={emailId}
          type="email"
          inputMode="email"
          autoComplete="email"
          placeholder="아이디@korail.com"
          value={email}
          maxLength={120}
          onChange={(e) => {
            setEmail(e.target.value);
            setSaved(false);
            setProblem(null);
          }}
          aria-invalid={problem ? true : undefined}
          aria-describedby={problem ? `${noteId} ${errorId}` : noteId}
          className="max-w-md"
        />
        <p id={noteId} className="text-xs text-muted-foreground">
          {WORK_MAIL_NOTE} 비워 두면 앱 안 알림만 받습니다.
        </p>
        {problem && (
          <p id={errorId} role="alert" className="text-sm font-medium text-destructive-soft-foreground">
            {problem}
          </p>
        )}
      </div>
      <label className="flex items-start gap-2.5 text-sm">
        <Checkbox
          checked={mailOff}
          onChange={(e) => {
            setMailOff(e.target.checked);
            setSaved(false);
          }}
          className="mt-0.5"
        />
        <span>
          <span className="font-medium">메일 알림 받지 않기</span>
          <span className="block text-xs text-muted-foreground">켜 두면 주소가 있어도 메일을 보내지 않습니다. 앱 안 알림은 그대로 받습니다.</span>
        </span>
      </label>
      {serverError ? <ProblemBanner error={serverError} /> : null}
      <div className="flex flex-wrap items-center gap-3">
        <Button type="submit" disabled={save.isPending || !dirty}>
          {save.isPending ? "저장 중…" : "저장"}
        </Button>
        <p role="status" aria-live="polite" data-testid="notify-save-status" className="text-sm text-muted-foreground">
          {saved && !dirty ? "저장했습니다." : ""}
        </p>
      </div>
    </form>
  );
}

/** 사번 계정이 아닌 사람 — 주소 칸 없이 안내만 */
function NoMailAccount({ role }: { role: string | null }) {
  return (
    <Alert variant="info" data-testid="notify-no-mail-account">
      <MailX aria-hidden="true" />
      <AlertDescription>
        <p>{role === "admin" ? ADMIN_NOTE : GUEST_NOTE}</p>
        <p className="mt-1 text-muted-foreground">앱 안 알림은 위쪽 막대의 종에서 봅니다.</p>
      </AlertDescription>
    </Alert>
  );
}

export default function NotificationSettings() {
  const q = usePrefs();
  const [saved, setSaved] = React.useState(false);
  const role = useSessionRole();
  return (
    <div className="mx-auto max-w-2xl space-y-4">
      <header>
        <Eyebrow>NOTIFICATIONS</Eyebrow>
        <h1 className="mt-1 text-xl font-semibold">알림 설정</h1>
        <p className="mt-1 text-sm text-muted-foreground">확인할 것이 생기면 앱 안 알림으로 알려 드립니다. 사내 업무메일로도 받을 수 있습니다.</p>
      </header>
      {q.isLoading ? (
        <SkeletonBlock lines={4} />
      ) : q.isError || !q.data ? (
        <ProblemBanner error={q.error} onRetry={() => void q.refetch()} />
      ) : !q.data.can_mail ? (
        <NoMailAccount role={role} />
      ) : (
        <>
          {!q.data.mail_ready && (
            <Alert variant="warning" data-testid="notify-mail-not-ready">
              <Info aria-hidden="true" />
              <AlertDescription>{MAIL_NOT_READY_NOTE}</AlertDescription>
            </Alert>
          )}
          <Form key={`${q.data.email ?? ""}|${q.data.mail_off}`} prefs={q.data} saved={saved} setSaved={setSaved} />
          <p className="text-xs text-muted-foreground">{MAIL_CONTENT_NOTE}</p>
        </>
      )}
    </div>
  );
}
