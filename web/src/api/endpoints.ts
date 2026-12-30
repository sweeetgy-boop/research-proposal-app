/** 경로별 호출 함수 — docs/openapi.json 28 경로 중 화면이 쓰는 것. */
import { rawRequest, request } from "./client";
import { tellLogin } from "@/auth/beforeLogout";
import { emptyPending, keepSettings, leaveAfterLogout, leaveWindow, startEnding, watchExit } from "@/auth/leave";
import { endLogin, getCsrf, leftBySomeoneElse, setPendingLogout, setSession } from "@/auth/session";
import { filenameFromDisposition } from "./endpoints-format";
import type {
  ClarifyOut,
  ConfirmIn,
  ConfirmOut,
  DiffOut,
  DraftOut,
  EditRequest,
  FigureActionIn,
  FigureAddIn,
  FiguresOut,
  FinalizeIn,
  HealthOut,
  NtisOutcomesOut,
  OutlineOut,
  PrecheckOut,
  ProposalRequest,
  RecommendationPreview,
  RenderCheckOut,
  ReviewOut,
  RunIn,
  RunList,
  RunState,
  SearchOut,
  SessionIn,
  SessionInfo,
  SessionOut,
  SourcesOut,
  VersionOut,
  VersionsOut,
  WorkingIn,
  WorkingOut,
} from "./types";

const V = "/v1";
const LOGOUT_WAIT_MS = 5_000;
const enc = encodeURIComponent;

// ── 세션 ─────────────────────────────────────
/** 로그인 — 관리 토큰(kind=token)·직원 사번(staff)·공용 계정(guest). 값은 본문으로만 보내고
 *  어디에도 보관하지 않는다. 세션에는 CSRF 와 로그인 종류만 남긴다. */
export async function login(body: SessionIn | string): Promise<SessionOut> {
  const payload: SessionIn = typeof body === "string" ? { kind: "token", token: body } : body;
  const out = await request<SessionOut>(`${V}/session`, {
    method: "POST",
    body: payload,
    keepSessionOn401: true,
  });
  if (leftBySomeoneElse(out.account)) {
    // 이 창에 남은 것은 다른 사람의 것이다 — 그리기 전에 비우고 같은 주소를 새 창처럼 연다
    leaveWindow(window.location.pathname + window.location.search, () => setSession(out.csrf, out.kind, out.label, out.account));
    return new Promise<never>(() => undefined);
  }
  setSession(out.csrf, out.kind, out.label, out.account);
  tellLogin();
  return out;
}

export const getSession = () => request<SessionInfo>(`${V}/session`);
export const getHealth = () => request<HealthOut>("/healthz");

/** 서버의 로그인을 끊는다 → 끊겼으면(이미 끊겨 있었어도) true. 창을 비운 뒤에도 부르므로 csrf 를 받아 쓴다 */
export async function endOnServer(csrf: string | null): Promise<boolean> {
  const ask = (method: string) =>
    fetch(`${V}/session`, { method, keepalive: true, credentials: "same-origin", headers: { accept: "application/json", ...(csrf ? { "x-rra-csrf": csrf } : {}) } });
  const end = async () => {
    try {
      const out = await ask("DELETE");
      if (out.ok || out.status === 401) return true;
      return (await ask("GET")).status === 401;
    } catch {
      return false;
    }
  };
  return Promise.race([end(), new Promise<boolean>((done) => setTimeout(() => done(false), LOGOUT_WAIT_MS))]);
}

/** [로그아웃]을 누른 뒤에는 저장을 기다리는 동안 주소를 옮기거나 창을 닫아도 로그아웃된다 → 그만두는 함수(저장하지 못한 글이 있어 물을 때) */
export function logoutOnExit(): () => void {
  watchExit();
  const go = () => {
    startEnding();
    const csrf = getCsrf();
    void endOnServer(csrf);
    endLogin();
    emptyPending(csrf);
  };
  window.addEventListener("pagehide", go, { once: true });
  return () => window.removeEventListener("pagehide", go);
}

/** 로그아웃 — 창을 비우고 `to` 를 새로 연다. 서버에 닿지 못했으면 새 페이지가 그렇다고 말하고 다시 시도한다(`LogoutGate`).
 *  저장하지 않은 글은 부르는 쪽이 먼저 묻는다 */
export async function logout(to = "/"): Promise<void> {
  const csrf = getCsrf();
  startEnding();
  const putBack = keepSettings(); // 서버의 답이 브라우저 저장소를 지운다(Clear-Site-Data)
  endLogin();
  const early = () => emptyPending(csrf); // 답을 기다리는 동안 떠나면 다음 페이지가 이어서 끊는다
  window.addEventListener("pagehide", early, { once: true });
  const done = await endOnServer(csrf);
  window.removeEventListener("pagehide", early);
  leaveAfterLogout(to, () => {
    putBack();
    if (!done) setPendingLogout(csrf);
  });
}

// ── 자료원·검색·사전 점검 ──────────────────────
export const getSources = () => request<SourcesOut>(`${V}/sources/status`);
export const search = (q: string, k = 10) =>
  request<SearchOut>(`${V}/search?q=${enc(q)}&k=${k}`);
export const precheck = (req: ProposalRequest) =>
  request<PrecheckOut>(`${V}/precheck`, { method: "POST", body: req });
export const clarify = (req: ProposalRequest) =>
  request<ClarifyOut>(`${V}/precheck/clarify`, { method: "POST", body: req });
export const recommend = (req: ProposalRequest) =>
  request<PrecheckOut>(`${V}/precheck/recommendations`, { method: "POST", body: req });
/** 고른 과제안의 미리보기 — `req`(지금 선택)를 함께 보내면 서버가 세션의 갈래와 대조해 바뀌었으면 409 code=mode_changed */
export const applyRecommendation = (id: string, index: number, req?: ProposalRequest) =>
  request<RecommendationPreview>(`${V}/precheck/recommendations/${enc(id)}/apply`, {
    method: "POST",
    body: req ? { index, request: req } : { index },
  });
export const differentiate = (req: ProposalRequest) =>
  request<PrecheckOut>(`${V}/precheck/differentiate`, { method: "POST", body: req });
/** ② NTIS 과제 주요 성과(참고용)·NTIS 추천 — 알림에 tier national_rnd 가 있을 때만 1회. 키 없으면 503. */
export const ntisOutcomes = (req: ProposalRequest) =>
  request<NtisOutcomesOut>(`${V}/precheck/ntis-outcomes`, { method: "POST", body: req });

// ── run ───────────────────────────────────────
export const submitRun = (body: RunIn) => request<RunState>(`${V}/runs`, { method: "POST", body });
export const listRuns = (limit = 50) => request<RunList>(`${V}/runs?limit=${limit}`);
export const getRun = (id: string) => request<RunState>(`${V}/runs/${enc(id)}`);
export const resumeRun = (id: string) =>
  request<RunState>(`${V}/runs/${enc(id)}/resume`, { method: "POST" });
export const getDraft = (id: string) => request<DraftOut>(`${V}/runs/${enc(id)}/draft`);
export const getVersion = (id: string, version: number) =>
  request<VersionOut>(`${V}/runs/${enc(id)}/draft?version=${version}`);
export const getDraftReview = (id: string) =>
  request<ReviewOut>(`${V}/runs/${enc(id)}/draft-review`);
export const getOutline = (id: string) => request<OutlineOut>(`${V}/runs/${enc(id)}/outline`);
export const getVersions = (id: string) => request<VersionsOut>(`${V}/runs/${enc(id)}/versions`);
/** `seen` = 이 창이 아는 임시 저장의 표식 — 다르면 서버가 다른 창의 글로 보고 덮지도 지우지도 않는다 (ADR 0143) */
const seenBy = (seen?: string) => (seen === undefined ? "" : `?seen=${enc(seen)}`);
export const saveVersion = (id: string, body: EditRequest, seen?: string) =>
  request<VersionOut>(`${V}/runs/${enc(id)}/versions${seenBy(seen)}`, { method: "POST", body });
export const getDiff = (id: string, from: number, to: number) =>
  request<DiffOut>(`${V}/runs/${enc(id)}/versions/diff?from=${from}&to=${to}`);
export const restoreVersion = (id: string, version: number) =>
  request<VersionOut>(`${V}/runs/${enc(id)}/versions/${version}/restore`, { method: "POST" });
export const getWorking = (id: string) => request<WorkingOut>(`${V}/runs/${enc(id)}/draft/working`);
export const putWorking = (id: string, body: WorkingIn, seen?: string) =>
  request<{ run_id: string; saved: boolean; mark?: string }>(`${V}/runs/${enc(id)}/draft/working${seenBy(seen)}`, {
    method: "PUT",
    body,
  });
export const deleteWorking = (id: string, seen?: string) =>
  request<void>(`${V}/runs/${enc(id)}/draft/working${seenBy(seen)}`, { method: "DELETE" });
export const startFinalReview = (id: string) =>
  request<RunState>(`${V}/runs/${enc(id)}/final-review`, { method: "POST" });
export const getFinalReview = (id: string, round?: number) =>
  request<ReviewOut>(
    `${V}/runs/${enc(id)}/final-review${round ? `?round=${round}` : ""}`,
  );
export const getRenderCheck = (id: string) =>
  request<RenderCheckOut>(`${V}/runs/${enc(id)}/render-check`);
export const confirmChoices = (id: string, body: ConfirmIn) =>
  request<ConfirmOut>(`${V}/runs/${enc(id)}/confirm`, { method: "POST", body });
export const reopenRun = (id: string) =>
  request<RunState>(`${V}/runs/${enc(id)}/reopen`, { method: "POST" });

// ── [G] 그림 카드 ───────────────────────────────
export const getFigures = (id: string) => request<FiguresOut>(`${V}/runs/${enc(id)}/figures`);
/** 그림 한 장에 동작(words·texts·baseline·regenerate·include·exclude·confirm) → 새 버전. 409 = base_version 불일치·실패 */
export const figureAction = (id: string, fid: string, body: FigureActionIn) =>
  request<VersionWithStatus>(`${V}/runs/${enc(id)}/figures/${enc(fid)}`, { method: "POST", body });
/** [다른 그림 추가] → 새 버전 */
export const addFigure = (id: string, body: FigureAddIn) =>
  request<VersionWithStatus>(`${V}/runs/${enc(id)}/figures`, { method: "POST", body });

export interface FinalizeResult {
  blob: Blob;
  filename: string;
  version: string | null;
  status: string | null;
  check: RenderCheckOut | null;
}

/** HWPX 파일 응답. 제안자 정보는 이 요청 본문에만 실리고 어디에도 저장하지 않는다. */
export async function finalizeRun(id: string, body: FinalizeIn): Promise<FinalizeResult> {
  const res = await rawRequest(`${V}/runs/${enc(id)}/finalize`, { method: "POST", body });
  const blob = await res.blob();
  const cd = res.headers.get("content-disposition");
  let check: RenderCheckOut | null = null;
  const raw = res.headers.get("x-rra-check");
  if (raw) {
    try {
      check = JSON.parse(raw) as RenderCheckOut;
    } catch {
      check = null;
    }
  }
  return {
    blob,
    filename: filenameFromDisposition(cd, `proposal-${id}.hwpx`), // 항목 2 — "<과제 제목>_v<번호>.hwpx"
    version: res.headers.get("x-rra-version"),
    status: res.headers.get("x-rra-status"),
    check,
  };
}

// ── U1~U8 (feat/usability) ─────────────────────────
import type {
  BriefOut,
  ComparisonOut,
  EvidenceDecisionRequest,
  EvidenceOut,
  FeedbackIn,
  RewriteApplyIn,
  RewriteOut,
  SectionAnswersOut,
  SectionQuestionsOut,
  StructureMergeIn,
  StructureOut,
  SubmitCheckOut,
  UsageOut,
  VersionWithStatus,
} from "./types";

/** U2 간편 입력 — 자유 문장(+가제) → 4칸. 서버는 본문을 저장하지 않는다. 꺼짐·LLM 없음이면 503. */
export const structureIdea = (text: string, title = "") =>
  request<StructureOut>(`${V}/ideas/structure`, { method: "POST", body: { text, title } });
export const mergeStructure = (body: StructureMergeIn) =>
  request<StructureOut>(`${V}/ideas/structure/merge`, { method: "POST", body });
/** U4 차별성 비교표 (화면·API 표만) */
export const comparison = (req: ProposalRequest) =>
  request<ComparisonOut>(`${V}/precheck/comparison`, { method: "POST", body: req });
/** U5 선행연구 브리핑 */
export const brief = (req: ProposalRequest, signal?: AbortSignal) =>
  request<BriefOut>(`${V}/precheck/brief`, { method: "POST", body: req, signal });
/** U1 문장 근거 원문·적합성·판단 */
export const sentenceEvidence = (id: string, sid: string) =>
  request<EvidenceOut>(`${V}/runs/${enc(id)}/sentences/${enc(sid)}/evidence`);
export const decideEvidence = (id: string, body: EvidenceDecisionRequest) =>
  request<VersionWithStatus>(`${V}/runs/${enc(id)}/evidence-decisions`, { method: "POST", body });
/** U3 섹션 다시 쓰기·반영·보완 질문·답 */
export const rewriteSection = (id: string, key: string) =>
  request<RewriteOut>(`${V}/runs/${enc(id)}/sections/${enc(key)}/rewrite`, { method: "POST" });
export const applyRewrite = (id: string, key: string, body: RewriteApplyIn) =>
  request<VersionWithStatus>(`${V}/runs/${enc(id)}/sections/${enc(key)}/rewrite/apply`, { method: "POST", body });
export const sectionQuestions = (id: string, key: string) =>
  request<SectionQuestionsOut>(`${V}/runs/${enc(id)}/sections/${enc(key)}/questions`);
export const saveSectionAnswers = (id: string, key: string, answers: Record<string, string>) =>
  request<SectionAnswersOut>(`${V}/runs/${enc(id)}/sections/${enc(key)}/answers`, { method: "POST", body: { answers } });
/** U7 제출 전 점검 · U8 측정·만족도 */
export const getSubmitCheck = (id: string) => request<SubmitCheckOut>(`${V}/runs/${enc(id)}/submit-check`);
export const getUsage = (id: string) => request<UsageOut>(`${V}/runs/${enc(id)}/usage`);
export const sendFeedback = (id: string, body: FeedbackIn) =>
  request<UsageOut>(`${V}/runs/${enc(id)}/feedback`, { method: "POST", body });
