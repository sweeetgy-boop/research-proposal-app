/** 앞사람의 내용을 창에 남기지 않는다 (ADR 0142).
 *
 *  화면마다 저장소를 하나씩 지우면 새 저장소가 생길 때 샌다. 그래서 **페이지를 통째로 새로 연다** — 메모리(조회 캐시·쓰던 글·
 *  보관함)는 그것으로 모두 사라지고, 새로 열어도 남는 sessionStorage 는 열쇠를 가리지 않고 비운다. 남겨도 되는 것(테마·메뉴 접힘)은
 *  localStorage 에만 둔다. */
import { SHARED_KEY, sessionMoved, takenElsewhere } from "./session";

/** 페이지를 옮기는 자리 — 시험이 바꿔 끼운다 */
export const page = { replace: (to: string) => window.location.replace(to) };

/** 사람이 아니라 브라우저의 설정 — 로그아웃이 localStorage 까지 지워도(Clear-Site-Data) 다시 적어 둔다 */
export const SETTINGS = ["rra-theme", "rra-menu-collapsed"];

let left = false;
/** 비우고 떠나는 중 — 이 화면은 더 이상 요청을 보내지 않는다 */
export const hasLeft = (): boolean => left;

// 떠나기로 했으면 창 닫기를 붙잡지 않는다: 이미 물었거나, 남의 글이라 물을 수 없다. 이 사건은 등록한 차례로 불려서
// 화면들보다 먼저(이 모듈을 읽을 때) 걸어 둔다
window.addEventListener("beforeunload", (e) => left && e.stopImmediatePropagation(), true);

function reopen(to: string): void {
  left = true;
  document.documentElement.style.display = "none";
  page.replace(to);
}

export function emptyWindow(): void {
  try {
    sessionStorage.clear();
  } catch {
    /* 저장소 없음 */
  }
}

/** 창을 비우고 `to` 를 새로 연다. `next` 는 비운 뒤에 남길 것(새 로그인)을 적는다.
 *  떠나는 사이에 앞 화면이 다시 적을 수 있어 페이지가 내려갈 때 한 번 더 비운다. */
export function leaveWindow(to: string, next?: () => void): void {
  const empty = () => {
    emptyWindow();
    next?.();
  };
  left = true;
  empty();
  window.addEventListener("pagehide", empty, { once: true });
  reopen(to);
}

/** 다른 탭에서 로그아웃했거나 다른 계정이 로그인했으면 이 탭도 비운다 → 비웠으면 true. 요청을 보내기 직전에도 본다 —
 *  쿠키는 탭이 함께 쓰므로, 앞사람의 탭이 뒷사람의 이름으로 요청을 보낼 수 있다 */
export function leaveIfTaken(): boolean {
  if (!left && takenElsewhere()) leaveWindow("/");
  return left;
}

/** 브라우저의 설정을 들고 있다가 되돌리는 함수를 준다 */
export function keepSettings(): () => void {
  try {
    const kept = SETTINGS.map((k) => [k, localStorage.getItem(k)] as const);
    return () => kept.forEach(([k, v]) => v !== null && localStorage.setItem(k, v));
  } catch {
    return () => undefined;
  }
}

/** 창이 살아 있는 동안 세션이 남의 것이 되는지 지켜본다: 다른 탭의 로그아웃·로그인, 잠들었다 깨어남, 뒤로 가기로 되살아난
 *  페이지(bfcache). 되살아난 것이 이 탭의 옛 페이지면 지금 로그인한 사람의 저장소는 건드리지 않고 새로 열기만 한다 */
export function watchWindow(): void {
  window.addEventListener("storage", (e) => (e.key === null || e.key === SHARED_KEY) && leaveIfTaken());
  document.addEventListener("visibilitychange", () => document.visibilityState === "visible" && leaveIfTaken());
  window.addEventListener("pageshow", (e) => {
    if (e.persisted && (left || sessionMoved())) reopen(window.location.pathname + window.location.search);
    else leaveIfTaken();
  });
}
