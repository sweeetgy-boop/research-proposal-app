/** 위쪽 막대의 알림 종 (ADR 0093) — 안 읽은 수, 누르면 최근 알림 목록. 항목을 누르면 읽음으로 하고 그 화면으로 간다.
 *  로그인 전에는 그리지 않고 API 도 부르지 않는다. 목록은 좁은 화면(360px)에서 화면 폭에 맞춘다. */
import * as React from "react";
import { Bell, Settings } from "lucide-react";
import { Link, useLocation, useNavigate } from "react-router";
import { useLoggedIn } from "@/auth/useSession";
import { askedToLeave } from "@/lib/useLeaveGuard";
import { cn } from "@/lib/utils";
import { NOTIFY_ROOT, useMarkAllRead, useMarkRead, useNotifications, type NotificationItem } from "./api";
import { badgeText, bellLabel, safeLink, whenText } from "./model";
import { useDropOtherSessions } from "./sessionTag";

export const SETTINGS_PATH = "/notifications/settings";

function Row({ item, onOpen }: { item: NotificationItem; onOpen: (item: NotificationItem) => void }) {
  return (
    <li>
      <button
        type="button"
        onClick={() => onOpen(item)}
        className={cn("flex w-full items-start gap-2 px-4 py-3 text-left hover:bg-accent", !item.read && "bg-primary-soft/40")}
      >
        <span
          aria-hidden="true"
          className={cn("mt-1.5 size-2 shrink-0 rounded-full", item.read ? "bg-transparent" : "bg-primary")}
        />
        <span className="min-w-0 flex-1">
          <span className="block break-words text-sm text-foreground">
            {!item.read && <span className="sr-only">안 읽음 · </span>}
            {item.title}
          </span>
          <span className="mt-0.5 block text-xs text-muted-foreground">
            {item.kind_label} · {whenText(item.created_at)}
          </span>
        </span>
      </button>
    </li>
  );
}

function Panel({ onClose }: { onClose: () => void }) {
  const q = useNotifications(true);
  const read = useMarkRead();
  const readAll = useMarkAllRead();
  const navigate = useNavigate();
  const items = q.data?.items ?? [];
  const unread = q.data?.unread ?? 0;
  const open = (item: NotificationItem) => {
    if (!item.read) read.mutate(item.id);
    onClose();
    const to = safeLink(item.link);
    if (!askedToLeave(to)) void navigate(to); // 쓰던 것이 있는 화면은 떠나기 전에 묻는다
  };
  return (
    <div
      role="dialog"
      aria-label="알림"
      data-testid="notification-panel"
      className="fixed inset-x-3 top-14 z-40 mt-1 overflow-hidden rounded-xl border bg-card shadow-lg sm:absolute sm:inset-x-auto sm:right-0 sm:top-full sm:w-88"
    >
      <div className="flex items-center justify-between gap-2 border-b px-4 py-2.5">
        <h2 className="text-sm font-semibold">알림</h2>
        <button
          type="button"
          onClick={() => readAll.mutate()}
          disabled={unread === 0 || readAll.isPending}
          className="min-h-9 rounded-md px-2 text-xs font-medium text-primary-soft-foreground hover:bg-accent disabled:text-muted-foreground disabled:hover:bg-transparent"
        >
          모두 읽음
        </button>
      </div>
      {q.isError ? (
        <p role="alert" className="px-4 py-6 text-center text-sm text-muted-foreground">
          알림을 불러오지 못했습니다.
        </p>
      ) : q.isLoading ? (
        <p className="px-4 py-6 text-center text-sm text-muted-foreground">불러오는 중…</p>
      ) : items.length === 0 ? (
        <p className="px-4 py-6 text-center text-sm text-muted-foreground">새 알림이 없습니다.</p>
      ) : (
        <ul className="max-h-[60vh] divide-y overflow-y-auto">
          {items.map((item) => (
            <Row key={item.id} item={item} onOpen={open} />
          ))}
        </ul>
      )}
      <div className="border-t px-2 py-1.5">
        <Link
          to={SETTINGS_PATH}
          onClick={onClose}
          className="inline-flex min-h-9 items-center gap-1.5 rounded-md px-2 text-xs font-medium text-muted-foreground hover:bg-accent hover:text-foreground"
        >
          <Settings className="size-3.5" aria-hidden="true" />
          알림 설정
        </Link>
      </div>
    </div>
  );
}

export function NotificationBell() {
  const loggedIn = useLoggedIn();
  useDropOtherSessions(NOTIFY_ROOT); // 로그아웃·다른 사람 로그인 — 앞사람의 알림·설정 캐시를 지운다
  const q = useNotifications(loggedIn);
  const [open, setOpen] = React.useState(false);
  const wrap = React.useRef<HTMLDivElement>(null);
  const button = React.useRef<HTMLButtonElement>(null);
  const { pathname } = useLocation();

  React.useEffect(() => setOpen(false), [pathname, loggedIn]); // 다른 화면으로 가거나 로그아웃하면 닫는다
  React.useEffect(() => {
    if (!open) return;
    const onDown = (e: MouseEvent) => {
      if (wrap.current && !wrap.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      setOpen(false);
      button.current?.focus();
    };
    document.addEventListener("mousedown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  if (!loggedIn) return null;
  const unread = q.data?.unread ?? 0;
  const badge = badgeText(unread);
  return (
    <div ref={wrap} className="relative shrink-0">
      <button
        ref={button}
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-label={bellLabel(unread)}
        aria-haspopup="dialog"
        aria-expanded={open}
        title="알림"
        className="relative inline-flex size-10 items-center justify-center rounded-full text-muted-foreground hover:bg-accent hover:text-foreground"
      >
        <Bell className="size-5" aria-hidden="true" />
        {badge && (
          <span
            aria-hidden="true"
            data-testid="notification-badge"
            className="absolute right-0.5 top-0.5 inline-flex min-w-4.5 items-center justify-center rounded-full bg-destructive px-1 text-[0.65rem] font-bold leading-4.5 text-destructive-foreground"
          >
            {badge}
          </span>
        )}
      </button>
      {open && <Panel onClose={() => setOpen(false)} />}
    </div>
  );
}
