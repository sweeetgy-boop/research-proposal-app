/** 위쪽 막대의 "공유받은 문서" 진입점 (ADR 0103) — 사번 계정에게만 보인다. API 를 부르지 않는다(건수 없음 — 새 공유는 알림 종으로 온다). */
import { Inbox } from "lucide-react";
import { Link } from "react-router";
import { useLoggedIn, useSessionRole } from "@/auth/useSession";
import { RECEIVED_PATH } from "./model";

export function ReceivedLink() {
  const loggedIn = useLoggedIn();
  const role = useSessionRole();
  if (!loggedIn || role !== "staff") return null;
  return (
    <Link
      to={RECEIVED_PATH}
      aria-label="공유받은 문서"
      title="공유받은 문서"
      className="relative inline-flex size-10 shrink-0 items-center justify-center rounded-full text-muted-foreground hover:bg-accent hover:text-foreground"
    >
      <Inbox className="size-5" aria-hidden="true" />
    </Link>
  );
}
