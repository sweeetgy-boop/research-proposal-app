/** fetch 래퍼 — 같은 출처, 세션 쿠키(httpOnly)로 인증. 상태 변경 요청에는 X-RRA-CSRF 를 붙인다.
 *  오류는 problem+json 을 ApiError 로 바꾼다. API 토큰은 어디에도 보관하지 않는다 (세션 한 번만). */
import { leaveIfTaken } from "@/auth/leave";
import { getCsrf, clearSession } from "@/auth/session";
import type { Problem } from "./types";

export class ApiError extends Error {
  readonly status: number;
  readonly problem: Problem;
  constructor(problem: Problem) {
    super(problem.detail || problem.title);
    this.name = "ApiError";
    this.status = problem.status;
    this.problem = problem;
  }
}

export function isApiError(e: unknown): e is ApiError {
  return e instanceof ApiError;
}

const MUTATING = new Set(["POST", "PUT", "PATCH", "DELETE"]);

async function toProblem(res: Response): Promise<Problem> {
  const fallback: Problem = {
    type: "about:blank",
    title: res.status >= 500 ? "서버 오류" : "요청 실패",
    status: res.status,
    detail: res.status >= 500 ? "서버가 요청을 처리하지 못했습니다. 잠시 뒤 다시 시도해 주세요." : "요청을 처리하지 못했습니다.",
  };
  try {
    const ct = res.headers.get("content-type") ?? "";
    if (ct.includes("json")) {
      const body = (await res.json()) as Partial<Problem>;
      return {
        type: body.type ?? fallback.type,
        title: body.title ?? fallback.title,
        status: typeof body.status === "number" ? body.status : res.status,
        detail: typeof body.detail === "string" ? body.detail : fallback.detail,
        ...(typeof body.code === "string" ? { code: body.code } : {}),
        ...(body.conflict && typeof body.conflict === "object" ? { conflict: body.conflict } : {}),
        ...(Array.isArray(body.problems) ? { problems: body.problems } : {}),
      };
    }
  } catch {
    /* 본문 없음 */
  }
  return fallback;
}

export interface RequestOptions {
  method?: string;
  body?: unknown;
  signal?: AbortSignal;
  /** 401 이어도 세션을 지우지 않는다 (로그인 시도 자체) */
  keepSessionOn401?: boolean;
  /** 몸통을 JSON 으로 바꾸지 않고 그대로 보낸다 (사진 올리기 — 계약 site-photos 5절, application/octet-stream) */
  rawBody?: Blob;
  /** 화면을 떠나는 중에도 요청을 끝까지 보낸다 (편집 화면의 자동 저장 — 브라우저 상한 64KB) */
  keepalive?: boolean;
}

export async function rawRequest(path: string, opts: RequestOptions = {}): Promise<Response> {
  const taken = leaveIfTaken();
  if (taken === true || (taken && (await taken))) return new Promise<never>(() => undefined); // 비우고 떠나는 창, 다른 탭에서 로그아웃했거나 다른 사람이 로그인한 창 — 앞사람의 요청이 다음 사람의 이름으로 가지 않게
  const method = (opts.method ?? "GET").toUpperCase();
  const headers: Record<string, string> = { accept: "application/json, application/problem+json" };
  if (opts.rawBody !== undefined) headers["content-type"] = "application/octet-stream";
  else if (opts.body !== undefined) headers["content-type"] = "application/json";
  if (MUTATING.has(method)) {
    const csrf = getCsrf();
    if (csrf) headers["x-rra-csrf"] = csrf;
  }
  const res = await fetch(path, {
    method,
    headers,
    body: opts.rawBody !== undefined ? opts.rawBody : opts.body === undefined ? undefined : JSON.stringify(opts.body),
    credentials: "same-origin",
    signal: opts.signal ?? null,
    ...(opts.keepalive ? { keepalive: true } : {}),
  });
  if (!res.ok) {
    const problem = await toProblem(res);
    if (res.status === 401 && !opts.keepSessionOn401) clearSession();
    throw new ApiError(problem);
  }
  return res;
}

export async function request<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  const res = await rawRequest(path, opts);
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}
