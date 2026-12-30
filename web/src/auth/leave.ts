/** 앞사람의 내용을 창에 남기지 않는다 (ADR 0142).
 *
 *  화면마다 저장소를 하나씩 지우면 새 저장소가 생길 때 샌다. 그래서 **페이지를 통째로 새로 연다** — 메모리(조회 캐시·쓰던 글·
 *  보관함)는 그것으로 모두 사라지고, 새로 열어도 남는 sessionStorage 는 열쇠를 가리지 않고 비운다. 남겨도 되는 것(테마·메뉴 접힘)은
 *  localStorage 에만 둔다. */
import { SEEN_KEY, SHARED_KEY, getCsrf, rejoin, sessionMoved, setPendingLogout, takenElsewhere } from "./session";

/** 페이지를 옮기는 자리 — 시험이 바꿔 끼운다 */
export const page = { replace: (to: string) => window.location.replace(to) };
/** 브라우저가 낸 사건인가 — 시험은 흉내 낼 수 없어 바꿔 끼운다 */
export const exit = { real: (e: Event) => e.isTrusted };

/** 사람이 아니라 브라우저의 설정 — 로그아웃이 localStorage 까지 지워도(Clear-Site-Data) 다시 적어 둔다 */
export const SETTINGS = ["rra-theme", "rra-menu-collapsed", SEEN_KEY];

let left = false;
/** 비우고 떠나는 중 — 이 화면은 더 이상 요청을 보내지 않는다 */
export const hasLeft = (): boolean => left;

/** 이 창에서 로그아웃하는 중 — 서버의 답(Clear-Site-Data)이 저장소를 지우는 것을 다른 탭의 일로 읽지 않는다. 그동안 요청도 보내지 않는다 */
let ending = false;
export const startEnding = (): void => void (ending = true);
/** [로그아웃]을 누른 뒤 사람이 다른 주소로 떠나고 있다 */
let elsewhere = false;
export const watchExit = (): void => void (elsewhere = false);
/** 떠나던 곳이 이 시간 안에 열리지 않으면(멈춤, 내려받기 주소) 가려던 것을 잊고 창을 비운 주소를 연다 */
const EXIT_MS = 10_000;

// 떠나기로 했으면 창 닫기를 붙잡지 않는다: 이미 물었거나, 남의 글이라 물을 수 없다. 이 사건은 등록한 차례로 불려서
// 화면들보다 먼저(이 모듈을 읽을 때) 걸어 둔다. 앱이 붙잡는 화면이 있는지 물으려고 스스로 낸 사건은 떠나는 것이 아니다
window.addEventListener(
  "beforeunload",
  (e) => {
    if (exit.real(e)) elsewhere = true;
    if (left) e.stopImmediatePropagation();
  },
  true,
);

function reopen(to: string): void {
  left = true;
  document.documentElement.style.display = "none";
  page.replace(to);
}

// ── 스스로 새로 여는 횟수 ────────────────────────────────────
// 저장소가 뜻밖의 상태면 비우고 새로 연 페이지가 또 비우려 할 수 있다. 저장소와 상관없이 남는 창 이름에 시각만 적어 센다
const MARK = "rra-reopen:";
const WITHIN_MS = 10_000;
const MOST = 2;
const reopened = (): number[] =>
  window.name.startsWith(MARK) ? window.name.slice(MARK.length).split(",").map(Number).filter((t) => Date.now() - t < WITHIN_MS) : [];
/** 다른 탭의 일로 방금 비워진 창인가 — 화면이 그 까닭을 말한다 */
export const emptiedJustNow = (): boolean => reopened().length > 0;

/** 앱이 스스로 새로 연다. 잠깐 사이에 되풀이되면 비운 채 멈추고 사람에게 맡긴다 */
function reopenByItself(to: string): void {
  const times = reopened();
  if (times.length < MOST) {
    window.name = MARK + [...times, Date.now()].join(",");
    return reopen(to);
  }
  left = true;
  const [box, note, again] = [document.createElement("main"), document.createElement("p"), document.createElement("button")];
  box.setAttribute("role", "alert");
  box.style.cssText = "padding:3rem 1.5rem;text-align:center";
  note.textContent = "다른 탭에서 로그인이 바뀌어 이 창을 비웠습니다.";
  again.textContent = "새로 고침";
  again.style.cssText = "margin-top:1rem;padding:.5rem 1rem;border:1px solid;border-radius:.5rem";
  again.onclick = () => {
    window.name = "";
    page.replace(to);
  };
  box.append(note, again);
  document.body.replaceChildren(box);
  document.documentElement.style.display = "";
}

export function emptyWindow(): void {
  try {
    sessionStorage.clear();
  } catch {
    /* 저장소 없음 */
  }
}

/** 로그아웃을 마치고 `to` 로 간다 — 사람이 이미 다른 주소로 떠나고 있으면 그 길을 막지 않는다 */
export function leaveAfterLogout(to: string, next: () => void): void {
  leaveWindow(to, next, (home) => {
    if (!elsewhere) return reopen(home);
    document.documentElement.style.display = "none";
    setTimeout(() => page.replace(home), EXIT_MS);
  });
}
/** 창을 비우고 `to` 를 새로 연다. `next` 는 비운 뒤에 남길 것(새 로그인)을 적는다.
 *  떠나는 사이에 앞 화면이 다시 적을 수 있어 페이지가 내려갈 때 한 번 더 비운다. */
export function leaveWindow(to: string, next?: () => void, go = reopen): void {
  const empty = () => {
    emptyWindow();
    next?.();
  };
  left = true;
  empty();
  window.addEventListener("pagehide", empty, { once: true });
  go(to);
}

/** 다른 탭에서 로그아웃했거나 다른 계정이 로그인했으면 이 탭도 비운다 → 비웠으면 true. 요청을 보내기 직전에도 본다 —
 *  쿠키는 탭이 함께 쓰므로, 앞사람의 탭이 뒷사람의 이름으로 요청을 보낼 수 있다 */
export function leaveIfTaken(): boolean | Promise<boolean> {
  if (ending && !left) return true; // 이 창의 로그아웃이 스스로 비우고 떠난다
  const taken = left || takenElsewhere();
  if (taken !== "unsure") return taken && leaveNow();
  asking ??= stillMine().then((mine) => {
    asking = null;
    if (ending && !left) return true;
    if (!mine || left || takenElsewhere() === true) return leaveNow();
    rejoin();
    return false;
  });
  return asking;
}
let asking: Promise<boolean> | null = null;
function leaveNow(): true {
  if (!left) leaveWindow("/", undefined, reopenByItself);
  return true;
}

const ASK_MS = 3_000;
/** 서버의 세션이 아직 이 창의 것인가. 답이 없으면 아니라고 본다 */
async function stillMine(): Promise<boolean> {
  const csrf = getCsrf();
  if (!csrf) return false;
  try {
    const out = await fetch("/v1/session", { credentials: "same-origin", headers: { accept: "application/json", "x-rra-csrf": csrf }, signal: AbortSignal.timeout(ASK_MS) });
    return out.ok && ((await out.json()) as { current?: boolean }).current === true;
  } catch {
    return false;
  }
}

/** 서버의 로그인을 끊지 못한 채 비운다 — 다음 페이지가 이어서 끊고, 그때까지 로그인 전 화면을 보이지 않는다 */
export function emptyPending(csrf: string | null): void {
  emptyWindow();
  if (csrf) setPendingLogout(csrf);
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
  window.addEventListener("storage", (e) => (e.key === null || e.key === SHARED_KEY) && void leaveIfTaken());
  document.addEventListener("visibilitychange", () => document.visibilityState === "visible" && void leaveIfTaken());
  window.addEventListener("pageshow", (e) => {
    if (e.persisted && ending) reopen(window.location.pathname + window.location.search); // 이 창에서 로그아웃한 옛 화면
    else if (e.persisted && (left || sessionMoved())) reopenByItself(window.location.pathname + window.location.search);
    else void leaveIfTaken();
  });
}
