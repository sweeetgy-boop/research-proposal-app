/** 위쪽 막대의 관리자 화면 진입점 (ADR 0093) — 관리자 토큰으로 로그인한 사람에게만 보인다.
 *  그 밖의 사람에게는 그리지 않고 API 도 부르지 않는다. 안 읽은 관리자 알림이 있으면 점으로 알린다. */
import { ShieldCheck } from "lucide-react";
import { Link } from "react-router";
import { useIsAdmin, useLoggedIn } from "@/auth/useSession";
import { useDropOtherSessions } from "@/features/notifications/sessionTag";
import { ADMIN_ROOT, useOverview } from "./api";

export const ADMIN_PATH = "/admin";

export function AdminLink() {
  const admin = useIsAdmin();
  const loggedIn = useLoggedIn();
  const on = admin && loggedIn;
  useDropOtherSessions(ADMIN_ROOT); // 관리자가 로그아웃하면 캐시를 지운다
  const q = useOverview(on);
  if (!on) return null;
  const unread = q.data?.notifications.unread ?? 0;
  const label = unread > 0 ? `관리자 화면, 안 읽은 관리자 알림 ${unread}건` : "관리자 화면";
  return (
    <Link
      to={ADMIN_PATH}
      aria-label={label}
      title="관리자 화면"
      className="relative inline-flex size-10 shrink-0 items-center justify-center rounded-full text-muted-foreground hover:bg-accent hover:text-foreground"
    >
      <ShieldCheck className="size-5" aria-hidden="true" />
      {unread > 0 && <span aria-hidden="true" data-testid="admin-unread-dot" className="absolute right-1.5 top-1.5 size-2 rounded-full bg-destructive" />}
    </Link>
  );
}
