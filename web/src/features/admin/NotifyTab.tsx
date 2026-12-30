/** 관리자 화면의 기본 탭 "알림·설정" (ADR 0093) — 메일 설정 상태("메일 설정 필요" + 빠진 항목의 이름),
 *  관리자 알림함, 메일 실패 기록, 하루 한 번 할 일. 설정의 값(주소·서버 이름)은 서버가 주지 않는다. */
import { CircleCheck, MailWarning, Send } from "lucide-react";
import { Link } from "react-router";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { ProblemBanner } from "@/components/ProblemBanner";
import { safeLink, whenText } from "@/features/notifications/model";
import { cn } from "@/lib/utils";
import { markAllAdminRead, sendTestNotification, useAdminAction, useMarkAdminRead, useOverview, type AdminOverview } from "./api";

const card = "rounded-xl border bg-card p-4 shadow-card sm:p-5";

export const MAIL_NEEDED_TITLE = "메일 설정 필요";

function MailStatus({ mail }: { mail: AdminOverview["mail"] }) {
  if (mail.ready && mail.admin_ready) {
    return (
      <Alert variant="success" data-testid="mail-ready">
        <CircleCheck aria-hidden="true" />
        <div>
          <AlertTitle>메일을 보낼 수 있습니다</AlertTitle>
          <AlertDescription>직원 알림 메일과 관리자 알림 메일이 모두 나갑니다.</AlertDescription>
        </div>
      </Alert>
    );
  }
  return (
    <Alert variant="warning" data-testid="mail-needed">
      <MailWarning aria-hidden="true" />
      <div className="min-w-0">
        <AlertTitle>{MAIL_NEEDED_TITLE}</AlertTitle>
        <AlertDescription>
          <p>
            {mail.ready
              ? "직원 알림 메일은 나가지만, 관리자 알림 메일은 받을 주소가 없어 아래 알림함에만 남습니다."
              : "메일은 보내지 않고 앱 안 알림만 보냅니다."}
          </p>
          {mail.missing.length > 0 && (
            <>
              <p className="mt-2">서버 설정에서 빠졌거나 꼴이 맞지 않는 항목:</p>
              <ul className="mt-1 flex flex-wrap gap-1.5" aria-label="빠진 메일 설정 항목">
                {mail.missing.map((name) => (
                  <li key={name}>
                    <code className="rounded bg-card px-1.5 py-0.5 text-xs font-semibold">{name}</code>
                  </li>
                ))}
              </ul>
            </>
          )}
        </AlertDescription>
      </div>
    </Alert>
  );
}

function Inbox({ data }: { data: AdminOverview["notifications"] }) {
  const read = useMarkAdminRead();
  const readAll = useAdminAction(markAllAdminRead);
  return (
    <section aria-labelledby="admin-inbox-title" className={card}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="admin-inbox-title" className="text-base font-semibold">
          관리자 알림함
          {data.unread > 0 && <span className="ml-2 text-sm font-medium text-muted-foreground">안 읽음 {data.unread}건</span>}
        </h2>
        <Button variant="outline" size="sm" onClick={() => readAll.mutate()} disabled={data.unread === 0 || readAll.isPending}>
          모두 읽음
        </Button>
      </div>
      {!data.enabled ? (
        <p className="mt-3 text-sm text-muted-foreground">알림 기능이 꺼져 있습니다.</p>
      ) : data.items.length === 0 ? (
        <p className="mt-3 text-sm text-muted-foreground">관리자 알림이 없습니다.</p>
      ) : (
        <ul className="mt-3 divide-y">
          {data.items.map((item) => (
            <li key={item.id} className="flex flex-wrap items-start gap-x-3 gap-y-1 py-2.5">
              <span aria-hidden="true" className={cn("mt-1.5 size-2 shrink-0 rounded-full", item.read ? "bg-transparent" : "bg-primary")} />
              <div className="min-w-0 flex-1">
                <Link to={safeLink(item.link)} className="break-words text-sm text-foreground hover:underline">
                  {!item.read && <span className="sr-only">안 읽음 · </span>}
                  {item.title}
                </Link>
                <p className="mt-0.5 text-xs text-muted-foreground">
                  {item.kind_label} · {whenText(item.created_at)}
                </p>
              </div>
              {!item.read && (
                <Button variant="ghost" size="sm" onClick={() => read.mutate(item.id)} disabled={read.isPending}>
                  읽음<span className="sr-only"> — {item.title}</span>
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function TestSend({ enabled }: { enabled: boolean }) {
  const send = useAdminAction(sendTestNotification);
  return (
    <section aria-labelledby="admin-test-title" className={card}>
      <h2 id="admin-test-title" className="text-base font-semibold">
        시험 알림
      </h2>
      <p className="mt-1 text-sm text-muted-foreground">
        관리자 알림함에 시험 알림 한 건을 넣고, 메일 설정이 있으면 관리자 주소로 한 통 보냅니다. 메일은 뒤에서 나갑니다 — 실패하면 아래 메일 실패
        기록에 남습니다. 설정을 바꾼 뒤 확인할 때 씁니다.
      </p>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <Button variant="outline" onClick={() => send.mutate()} disabled={!enabled || send.isPending}>
          <Send className="mr-1.5 size-4" aria-hidden="true" />
          {send.isPending ? "보내는 중…" : "시험 알림 보내기"}
        </Button>
        <p role="status" aria-live="polite" className="text-sm">
          {send.data ? send.data.message : ""}
        </p>
      </div>
      {send.error ? <ProblemBanner error={send.error} className="mt-3" /> : null}
    </section>
  );
}

function Failures({ data }: { data: AdminOverview["mail_failures"] }) {
  return (
    <section aria-labelledby="admin-failures-title" className={card}>
      <h2 id="admin-failures-title" className="text-base font-semibold">
        메일 실패 기록 <span className="text-sm font-medium text-muted-foreground">{data.count}건</span>
      </h2>
      {data.recent.length === 0 ? (
        <p className="mt-3 text-sm text-muted-foreground">실패한 메일이 없습니다.</p>
      ) : (
        <ul className="mt-3 divide-y text-sm">
          {data.recent.map((row, i) => (
            <li key={`${row.at}-${i}`} className="flex flex-wrap gap-x-3 gap-y-0.5 py-2">
              <span className="text-muted-foreground">{whenText(row.at)}</span>
              <span>
                {row.to_admin ? "관리자 알림" : "직원 알림"}({row.kind_label})
              </span>
              <span className="min-w-0 flex-1 break-words">{row.error_label}</span>
              <span className="text-muted-foreground">{row.note_label ?? (row.final ? "더 보내지 않았습니다" : "잠시 뒤 한 번 다시 보냅니다")}</span>
            </li>
          ))}
        </ul>
      )}
      <p className="mt-2 text-xs text-muted-foreground">받는 주소와 메일 내용은 기록하지 않습니다.</p>
    </section>
  );
}

function Jobs({ rows }: { rows: AdminOverview["daily_jobs"] }) {
  if (rows.length === 0) return null;
  return (
    <section aria-labelledby="admin-jobs-title" className={card}>
      <h2 id="admin-jobs-title" className="text-base font-semibold">
        하루 한 번 보내는 알림
      </h2>
      <ul className="mt-3 divide-y text-sm">
        {rows.map((row, i) => (
          <li key={`${row.label}-${i}`} className="flex flex-wrap justify-between gap-x-3 py-2">
            <span>{row.label || "예약된 알림"}</span>
            <span className="text-muted-foreground">
              {row.date ? `${row.date} · ` : ""}
              {row.status_label}
            </span>
          </li>
        ))}
      </ul>
    </section>
  );
}

function PhotoCheck({ text }: { text: string }) {
  return (
    <section aria-labelledby="admin-photos-title" className={card}>
      <h2 id="admin-photos-title" className="text-base font-semibold">
        사진 점검
      </h2>
      <p className="mt-1 text-sm text-muted-foreground">일주일에 한 번 원본과 백업의 사진을 처음 저장한 기록과 견줍니다. 다르면 알리기만 합니다.</p>
      <p className="mt-3 text-sm">{text}</p>
    </section>
  );
}

export default function NotifyTab() {
  const q = useOverview();
  if (q.isLoading) return <SkeletonBlock lines={5} />;
  if (q.isError || !q.data) return <ProblemBanner error={q.error} onRetry={() => void q.refetch()} />;
  const data = q.data;
  return (
    <div className="space-y-4">
      <MailStatus mail={data.mail} />
      <Inbox data={data.notifications} />
      <TestSend enabled={data.notifications.enabled} />
      <Failures data={data.mail_failures} />
      <Jobs rows={data.daily_jobs} />
      {data.photo_check && <PhotoCheck text={data.photo_check} />}
    </div>
  );
}
