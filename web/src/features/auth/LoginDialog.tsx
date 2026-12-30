import * as React from "react";
import { useLocation, useNavigate } from "react-router";
import { Dialog } from "@/components/ui/dialog";
import { logout, logoutOnExit } from "@/api/endpoints";
import { Button } from "@/components/ui/button";
import { settled } from "@/auth/beforeLogout";
import { firstLoginHere, isLoggedIn, windowOwner } from "@/auth/session";
import { useLoggedIn } from "@/auth/useSession";
import { LOGIN_DESCRIPTION } from "./LoginCard";
import { LoginForm } from "./LoginForm";
import { LoginDialogContext, type LoginNext } from "./loginContext";

const OWNER_NOTE = {
  account: "다른 계정으로 로그인하면 이 창에 남은 글은 지워집니다.",
  always: "다시 로그인하면 이 창에 남은 글은 지워집니다. 필요한 글은 먼저 복사해 두십시오.",
};

/** 로그인 창 — 지금 화면 위에 띄운다. 닫아도 화면은 그대로. */
export function LoginDialog({ open, onClose, onSuccess }: { open: boolean; onClose: () => void; onSuccess?: () => void }) {
  const owner = windowOwner();
  return (
    <Dialog open={open} onClose={onClose} title="로그인" description={LOGIN_DESCRIPTION}>
      {open && owner && <p className="mb-3 text-sm text-muted-foreground">{OWNER_NOTE[owner]}</p>}
      {open && firstLoginHere() && (
        <p className="mb-3 text-sm text-muted-foreground">다른 탭에 쓰던 글이 있으면 먼저 저장하거나 복사해 두십시오. 로그인하면 그 탭의 글은 지워질 수 있습니다.</p>
      )}
      {open && <LoginForm onSuccess={onSuccess} />}
    </Dialog>
  );
}

/** 화면 틀(Layout) 안에 둔다. 로그인 창 하나를 앱 전체가 함께 쓴다.
 *  주소 상태 `{ login: true }`(옛 /login 주소에서 넘어옴)이면 창을 연다. */
export function LoginDialogProvider({ children }: { children: React.ReactNode }) {
  const [isOpen, setOpen] = React.useState(false);
  const [again, setAgain] = React.useState(false);
  const nextRef = React.useRef<LoginNext>(undefined);
  const navigate = useNavigate();
  const location = useLocation();
  const loggedIn = useLoggedIn();

  const open = React.useCallback((next?: LoginNext, opts?: { again?: boolean }) => {
    nextRef.current = next;
    setAgain(opts?.again === true);
    setOpen(true);
  }, []);
  // 로그인 성공으로 창이 닫힐 때(브라우저 close 이벤트)는 이어 갈 곳을 지우지 않는다 — onSuccess 가 쓴다
  const close = React.useCallback(() => {
    if (!isLoggedIn()) nextRef.current = undefined;
    setOpen(false);
  }, []);

  const loggingOut = React.useRef(false);
  /** 저장하지 못한 글이 있어 로그아웃을 멈추고 묻는 중 — 가려던 주소 */
  const [unsaved, setUnsaved] = React.useState<{ path: string; where: "here" | "elsewhere" } | null>(null);
  /** 로그아웃하는 중 — 화면을 가려 더 쓰거나 다른 것을 누르지 않게 한다 */
  const [going, setGoing] = React.useState(false);
  const goOut = React.useCallback(async (path: string) => {
    loggingOut.current = true;
    setGoing(true);
    nextRef.current = undefined;
    setOpen(false);
    await logout(path); // 창을 비우고 path 를 새로 연다
  }, []);
  const logoutTo = React.useCallback(
    async (path = "/") => {
      if (loggingOut.current) return;
      loggingOut.current = true;
      setGoing(true);
      (document.activeElement as HTMLElement | null)?.blur?.();
      const stopWaiting = logoutOnExit();
      const where = await settled();
      stopWaiting();
      if (where === "ok") return goOut(path);
      loggingOut.current = false;
      setGoing(false);
      setUnsaved({ path, where });
    },
    [goOut],
  );
  const isLoggingOut = React.useCallback(() => loggingOut.current, []);

  const wantsLogin = (location.state as { login?: boolean } | null)?.login === true;
  React.useEffect(() => {
    if (!wantsLogin) return;
    navigate(location.pathname + location.search, { replace: true, state: null });
    if (!loggedIn) open();
  }, [wantsLogin, loggedIn, location.pathname, location.search, navigate, open]);

  const onSuccess = () => {
    const next = nextRef.current;
    nextRef.current = undefined;
    setOpen(false);
    if (typeof next === "string") navigate(next);
    else if (typeof next === "function") next();
  };

  const value = React.useMemo(
    () => ({ open, close, isOpen, logoutTo, isLoggingOut }),
    [open, close, isOpen, logoutTo, isLoggingOut],
  );
  return (
    <LoginDialogContext.Provider value={value}>
      {children}
      <LoginDialog open={isOpen && (!loggedIn || again)} onClose={close} onSuccess={onSuccess} />
      {going && (
        <div role="status" className="fixed inset-0 z-[100] grid place-items-center bg-background/80 text-sm">
          로그아웃하는 중입니다…
        </div>
      )}
      {unsaved !== null && (
        <Dialog
          open
          onClose={() => setUnsaved(null)}
          title="저장하지 못한 글이 있습니다"
          description="로그아웃하면 저장하지 못한 글은 지워지고 되돌릴 수 없습니다."
          footer={
            <>
              <Button variant="outline" onClick={() => void goOut(unsaved.path)}>
                글을 버리고 로그아웃
              </Button>
              <Button onClick={() => setUnsaved(null)}>머물기</Button>
            </>
          }
        >
          <p className="text-sm">{unsaved.where === "here" ? "" : "다른 탭에 남은 글입니다. "}머물러서 저장하거나 글을 복사해 두십시오.</p>
        </Dialog>
      )}
    </LoginDialogContext.Provider>
  );
}
