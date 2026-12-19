/** 접근 제어 부품 (ADR 0091) — 등록된 화면을 `auth` 에 따라 감싼다.
 *  로그인 전이면 다른 보호 화면과 같이 그 자리에 로그인 창, 종류가 맞지 않으면 오류가 아니라 안내를 보인다. */
import type { ReactNode } from "react";
import { Link } from "react-router";
import { IdCard, Power, ShieldAlert, TriangleAlert, type LucideIcon } from "lucide-react";
import { LoginGate } from "@/auth/RequireAuth";
import { useLoggedIn, useSessionLabel, useSessionRole } from "@/auth/useSession";
import { buttonVariants } from "@/components/ui/button";
import type { RouteAuth } from "./feature";
import { HOME_LABEL, roleAllows } from "./registry";

export const STAFF_ONLY_NOTICE = "사번 계정으로 로그인하면 쓸 수 있습니다.";
export const ADMIN_ONLY_NOTICE = "관리자만 볼 수 있는 화면입니다.";
export const FEATURE_OFF_NOTICE = "지금은 쓸 수 없는 기능입니다.";
export const SCREEN_FAILED_NOTICE = "이 화면을 불러오지 못했습니다.";

function Notice({ icon: Icon, title, description, testId }: { icon: LucideIcon; title: string; description?: string; testId: string }) {
  return (
    <section aria-labelledby={`${testId}-title`} data-testid={testId} className="mx-auto max-w-md py-10 text-center">
      <Icon className="mx-auto size-8 text-muted-foreground" aria-hidden="true" />
      <h1 id={`${testId}-title`} className="mt-3 text-lg font-semibold">
        {title}
      </h1>
      {description && <p className="mt-2 text-sm text-muted-foreground">{description}</p>}
      <Link to="/" className={buttonVariants({ variant: "outline", className: "mt-4" })}>
        {HOME_LABEL}로
      </Link>
    </section>
  );
}

/** 사번 계정 전용·관리자 전용 화면에 다른 계정으로 들어왔을 때 */
export function AccessNotice({ auth }: { auth: RouteAuth }) {
  const label = useSessionLabel();
  const now = label ? `현재 로그인: ${label}` : undefined;
  if (auth === "admin") return <Notice icon={ShieldAlert} title={ADMIN_ONLY_NOTICE} description={now} testId="access-admin" />;
  return <Notice icon={IdCard} title={STAFF_ONLY_NOTICE} description={now} testId="access-staff" />;
}

/** 서버가 꺼 둔 기능의 주소로 들어왔을 때 */
export function FeatureOffNotice() {
  return <Notice icon={Power} title={FEATURE_OFF_NOTICE} description="관리자가 이 기능을 꺼 두었습니다." testId="feature-off" />;
}

/** 등록된 화면의 코드를 받지 못했거나 그리다가 오류가 났을 때 — 화면 틀은 그대로 두고 그 자리에만 */
export function ScreenFailedNotice() {
  return (
    <Notice
      icon={TriangleAlert}
      title={SCREEN_FAILED_NOTICE}
      description="화면을 새로 고쳐 보시고, 같으면 관리자에게 알려 주십시오."
      testId="screen-failed"
    />
  );
}

/** `auth` 대로 화면을 감싼다 — public: 그대로 / login: 로그인 / staff: 사번 계정·관리자 / admin: 관리자 */
export function Guard({ auth, children }: { auth: RouteAuth; children: ReactNode }) {
  const loggedIn = useLoggedIn();
  const role = useSessionRole();
  if (auth === "public") return <>{children}</>;
  if (!loggedIn) return <LoginGate />;
  if (!roleAllows(auth, role)) return <AccessNotice auth={auth} />;
  return <>{children}</>;
}
