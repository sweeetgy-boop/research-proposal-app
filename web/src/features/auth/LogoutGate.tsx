/** 새로 연 페이지의 문 — 서버의 로그인을 끊지 못한 로그아웃이 남아 있으면 앱을 그리기 전에 끝낸다 (ADR 0142).
 *  끝내지 못했는데 로그인 전 화면을 보이면 로그아웃된 줄 알고 자리를 뜬다. 다른 탭의 일로 비워진 창이면 그 까닭을 한 번 말한다. */
import * as React from "react";
import { Button } from "@/components/ui/button";
import { endOnServer } from "@/api/endpoints";
import { emptiedJustNow } from "@/auth/leave";
import { pendingLogout, setPendingLogout } from "@/auth/session";

export function LogoutGate({ children }: { children: React.ReactNode }) {
  const [csrf, setCsrf] = React.useState(pendingLogout);
  const [busy, setBusy] = React.useState(true);
  const [emptied, setEmptied] = React.useState(() => csrf === null && emptiedJustNow());
  const go = React.useCallback(() => {
    setPendingLogout(null);
    setCsrf(null);
  }, []);
  const end = React.useCallback(async () => {
    if (csrf === null) return;
    setBusy(true);
    if (await endOnServer(csrf)) go();
    else setBusy(false);
  }, [csrf, go]);
  React.useEffect(() => void end(), [end]);
  if (csrf !== null)
    return (
      <main className="mx-auto grid min-h-dvh max-w-md content-center gap-4 p-6 text-center">
        <h1 className="text-lg font-semibold">{busy ? "로그아웃하는 중입니다…" : "로그아웃을 끝내지 못했습니다"}</h1>
        {!busy && (
          <>
            <p role="alert" className="text-sm">
              이 창에 남은 글은 지웠지만 서버의 로그인은 아직 끊지 못했습니다. 연결을 확인하고 다시 시도해 주십시오.
            </p>
            <Button onClick={() => void end()}>다시 시도</Button>
            <Button variant="ghost" onClick={go}>
              끊지 않고 계속
            </Button>
            <p className="text-xs text-muted-foreground">끊지 않으면 서버의 로그인은 유효 시간이 지나야 풀립니다. 여럿이 쓰는 컴퓨터라면 다시 시도해 주십시오.</p>
          </>
        )}
      </main>
    );
  return (
    <>
      {emptied && (
        <div role="status" className="flex flex-wrap items-center justify-center gap-2 border-b bg-apricot/30 px-4 py-2 text-sm">
          다른 탭에서 로그아웃했거나 로그인이 바뀌어 이 창을 비웠습니다.
          <Button variant="ghost" size="sm" onClick={() => setEmptied(false)}>
            닫기
          </Button>
        </div>
      )}
      {children}
    </>
  );
}
