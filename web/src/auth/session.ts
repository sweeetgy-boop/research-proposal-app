/** 세션 상태 — CSRF 토큰과 로그인 종류(직원/공용 계정/관리자 라벨)만 sessionStorage 에 둔다(새로고침
 *  유지). API 토큰·사번·비밀번호는 절대 저장하지 않는다. 세션 쿠키(rra_session)는 httpOnly 라 JS 가
 *  볼 수 없고, 만료는 401 로 안다.
 *  `rra-session-who` 는 이 창에 마지막으로 로그인한 계정의 뜻 없는 표식이다(ADR 0142). 로그인이 풀려도 남겨 두었다가,
 *  다음에 로그인한 계정과 다르면 이 창에 남은 글을 비운다. */
const KEY = "rra-csrf";
const KIND_KEY = "rra-session-kind";
const ROLE_KEY = "rra-session-role";
const WHO_KEY = "rra-session-who";
const LOGIN_KEY = "rra-session-login";
const KEYS = new Set([KEY, KIND_KEY, ROLE_KEY, WHO_KEY, LOGIN_KEY]);
/** 이 브라우저의 지금 로그인 `<계정 표식>/<뜻 없는 번호>` — 탭이 함께 본다(쿠키를 함께 쓰므로). 글도 세션 값도 아니다 */
export const SHARED_KEY = "rra-login";
/** 누구의 창인지 가릴 수 없다 — 공용 계정(여럿이 쓴다)과 표식이 생기기 전의 로그인. 어느 계정과도 같지 않다 */
const UNKNOWN = "?";
type Listener = () => void;
const listeners = new Set<Listener>();
let csrf: string | null = readStored(KEY);
let kindLabel: string | null = readStored(KIND_KEY);
let role: string | null = readStored(ROLE_KEY);
/** 이 탭이 쓰는 로그인. 다른 탭에서 로그아웃하거나 로그인하면 `SHARED_KEY` 와 달라진다 */
let login: string | null = readStored(LOGIN_KEY);
let who: string | null = readStored(WHO_KEY) ?? (csrf === null && !hasContent() ? null : UNKNOWN);

function readStored(key: string): string | null {
  try {
    return sessionStorage.getItem(key);
  } catch {
    return null;
  }
}

/** 세션 말고 다른 것(쓰던 글)이 이 창의 저장소에 있는가 */
function hasContent(): boolean {
  try {
    return Object.keys(sessionStorage).some((k) => !KEYS.has(k));
  } catch {
    return false;
  }
}

function emit() {
  for (const l of listeners) l();
}

export function getCsrf(): string | null {
  return csrf;
}

export function isLoggedIn(): boolean {
  return csrf !== null;
}

/** 상단에 보일 로그인 종류 라벨 ("직원" | "공용 계정" | "관리자"). 사번은 절대 오지 않는다. */
export function getSessionLabel(): string | null {
  return kindLabel;
}

/** 로그인 종류 코드 (admin | staff | guest). 화면 표시가 아니라 관리자 전용 문구를 가릴 때만 쓴다.
 *  종류 코드를 저장하기 전(ADR 0055 이전 배포)에 로그인한 세션은 라벨로 짐작한다. */
export function getSessionRole(): string | null {
  if (role) return role;
  if (kindLabel === "관리자") return "admin";
  return null;
}

/** 이 창에 남은 것이 지금 로그인한 계정의 것이 아닐 수 있는가. 아무도 쓰지 않은 창이면 false */
export function leftBySomeoneElse(account: string | null | undefined): boolean {
  return who !== null && (!account || who !== account);
}

/** 다시 로그인할 때의 안내 — null 이면 아무도 쓰지 않은 창, "account" 는 같은 계정이면 글이 남는다, "always" 는 늘 비운다 */
export function windowOwner(): "account" | "always" | null {
  return who === null ? null : who === UNKNOWN ? "always" : "account";
}

function shared(): string | null {
  try {
    return localStorage.getItem(SHARED_KEY);
  } catch {
    return login; // 저장소를 못 쓰면 가릴 수 없다
  }
}

/** 다른 탭에서 로그아웃했거나 **다른 계정**이 로그인했다 — 이 탭에 남은 것은 지금 로그인한 사람의 것이 아니다 */
export function takenElsewhere(): boolean {
  const now = shared();
  if (now === login || who === null) return false;
  if (now === null) return true;
  const account = now.slice(0, now.lastIndexOf("/"));
  return account === UNKNOWN || account !== who;
}

/** 같은 사람이 다른 탭에서 다시 로그인했다 — 쿠키가 바뀌었으니 이 탭도 새 세션으로 잇는다. 그러지 않으면 저장과 로그아웃이 거절된다.
 *  공용 계정은 같은 사람인지 알 수 없어 잇지 않는다 */
export function followLogin(s: LoginNews): void {
  if (who === null || who === UNKNOWN || s.account !== who || csrf === null) return;
  csrf = s.csrf;
  login = s.login;
  try {
    sessionStorage.setItem(KEY, csrf);
    sessionStorage.setItem(LOGIN_KEY, login);
  } catch {
    /* 메모리만 */
  }
}
export interface LoginNews { csrf: string; account: string; login: string }
export const loginNews = (): LoginNews | null => (csrf && who && login ? { csrf, account: who, login } : null);

/** 이 탭이 모르는 로그인이 이 브라우저에 있다 — 다른 탭이 열려 있을 수 있다 */
export const othersMayBeOpen = (): boolean => shared() !== null && shared() !== login;

/** 로그아웃한다고 다른 탭에 알린다(저장소 사건). 이 탭은 이제 어느 로그인의 것도 아니다 */
export function endLogin(): void {
  login = null;
  try {
    localStorage.removeItem(SHARED_KEY);
  } catch {
    /* 저장소 없음 */
  }
}

/** 저장소의 세션이 이 화면이 아는 세션과 다르다 — 이 화면을 띄운 뒤에 다른 화면에서 로그아웃하거나 로그인했다 */
export function sessionMoved(): boolean {
  return readStored(KEY) !== csrf;
}

export function setSession(token: string, kind?: string, label?: string, account?: string | null): void {
  csrf = token;
  who = account || UNKNOWN;
  login = `${who}/${Date.now().toString(36)}${Math.random().toString(36).slice(2)}`;
  kindLabel = label ?? (kind ?? null);
  role = kind ?? null;
  try {
    sessionStorage.setItem(KEY, token);
    sessionStorage.setItem(WHO_KEY, who);
    sessionStorage.setItem(LOGIN_KEY, login);
    localStorage.setItem(SHARED_KEY, login);
    if (kindLabel) sessionStorage.setItem(KIND_KEY, kindLabel);
    else sessionStorage.removeItem(KIND_KEY);
    if (role) sessionStorage.setItem(ROLE_KEY, role);
    else sessionStorage.removeItem(ROLE_KEY);
  } catch {
    /* 저장소 없음 — 메모리만 */
  }
  emit();
}

/** 로그인이 풀렸다(401). 누구의 창이었는지는 남긴다 */
export function clearSession(): void {
  csrf = null;
  kindLabel = null;
  role = null;
  try {
    sessionStorage.removeItem(KEY);
    sessionStorage.removeItem(KIND_KEY);
    sessionStorage.removeItem(ROLE_KEY);
  } catch {
    /* ignore */
  }
  emit();
}

export function subscribeSession(listener: Listener): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}
