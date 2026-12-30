/** 편집 화면 API — 모양은 `docs/contracts/editor.md`(서버 `domain/models/edit_doc.py`). 편집기의 JSON·HTML 은 보내지 않는다. */
import { isApiError, rawRequest, request, type RequestOptions } from "@/api/client";

const V = "/v1";
const enc = encodeURIComponent;

export interface Run { text: string; bold: boolean }
export interface ParagraphBlock { kind: "paragraph"; id: string; runs: Run[]; from?: string | null; locked?: boolean; /** 문단 뒤에 보이는 출처 번호 — 보기만 */ mark?: string }
export interface HeadingBlock { kind: "heading"; id: string; level: number; runs: Run[] }
export interface ListBlock { kind: "list"; id: string; ordered: boolean; items: Run[][] }
export interface TableRow { key: string; title: string; cells: Record<string, string> }
export interface TableBlock {
  kind: "table";
  id: string;
  columns: { key: string; title: string }[];
  rows: TableRow[];
  fixed_rows: boolean;
  max_rows: number;
}
export interface ChoiceBlock { kind: "choice"; id: string; options: { key: string; label: string }[]; multiple: boolean; selected: string[] }
export interface FigureBlock { kind: "figure"; id: string; source: "figure" | "photo"; caption: string; figure_id: string }
export type TextBlock = ParagraphBlock | HeadingBlock | ListBlock;
export type Block = TextBlock | TableBlock | ChoiceBlock | FigureBlock;
export type BlockKind = Block["kind"];

export interface Allow { blocks: BlockKind[]; bold: boolean; max_blocks: number; max_chars: number; /** false = 이 칸의 문단은 AI 로 고치지 않는다 */ ai?: boolean }
export interface Cell {
  key: string;
  title: string;
  group: string;
  state: "editable" | "fixed" | "computed" | "signature";
  reason: string;
  shape: "line" | "lines" | "table" | "choice" | "blank";
  /** 문단 앞에 파일이 붙이는 것. `{n}` = 문단 순서 */
  bullet?: string;
  /** 비워 두면 파일에 대신 나가는 글 */
  empty?: string;
  required: boolean;
  allow: Allow;
  blocks: Block[];
  /** 표에서 합쳐진 칸 — 왼쪽 위 자리와 크기 */
  spans?: Span[];
  /** 문서 안 요소의 번호 → 이 칸의 문단 번호 */
  places?: Record<string, string>;
}
export interface Span { row: number; col: number; rows: number; cols: number }
export interface Notice { code: string; cell: string; block: string; text: string; message: string }
export interface Leftover { id: string; base_version: number; saved_at: string; cells: { key: string; title: string; text: string }[] }
export interface EditDoc {
  ref: string;
  kind: string;
  kind_label: string;
  title: string;
  version: number;
  rev: number;
  saved_at: string;
  editable: boolean;
  /** [AI로 고치기]가 켜져 있는가 — 꺼져 있으면 그 주소를 부르지 않는다 */
  ai: boolean;
  reason: string;
  notices: Notice[];
  working: { saved_at: string; cells: string[] } | null;
  /** 더는 문서 위에 얹을 수 없게 된 자동 저장 글 — 새 것 먼저 */
  leftover: Leftover[];
  cells: Cell[];
}

export interface CellPatch { key: string; blocks: Block[] }
export interface SaveBody { base_version: number; base_rev: number; screen: string; seq: number; cells: CellPatch[] }
export interface Saved {
  version: number;
  rev: number;
  saved: boolean;
  /** true = 늦게 닿아 이 요청으로는 아무것도 저장하지 않았다 */
  late: boolean;
  saved_at: string;
  rebased: boolean;
  id_map: Record<string, string>;
  notices: Notice[];
}
export interface Conflict {
  kind: "version" | "working";
  version: number;
  rev: number;
  saved_at: string;
  by: "person" | "ai" | "unknown";
  cells: { key: string; title: string }[];
}

const base = (ref: string) => `${V}/editor/${enc(ref)}`;

/** 편집 화면의 요청은 로그인이 풀려도(401) 세션을 지우지 않는다 — 지우면 화면이 로그인 창으로 바뀌며 쓰던 글이 내려간다. 화면이
 *  스스로 "다시 로그인"을 보인다. 서버에 닿지 못한 오류는 브라우저의 영어 문구 대신 우리말로 바꾼다. */
async function call<T>(path: string, opts: RequestOptions = {}): Promise<T> {
  try {
    return await request<T>(path, { keepSessionOn401: true, ...opts });
  } catch (e) {
    throw isApiError(e) ? e : new Error("서버에 닿지 않았습니다. 연결을 확인하고 다시 해 보십시오.");
  }
}

/** first = 화면을 처음 열 때 — 아직 쓴 글이 없으니 로그인이 풀렸으면 보통 화면처럼 로그인부터 */
export const openDoc = (ref: string, { version, first = false }: { version?: number; first?: boolean } = {}) =>
  call<EditDoc>(`${base(ref)}${version ? `?version=${version}` : ""}`, { keepSessionOn401: !first });

export const autosave = (ref: string, body: SaveBody, opts: { keepalive?: boolean } = {}) =>
  call<Saved>(`${base(ref)}/working`, { method: "PUT", body, ...opts });
export const saveVersion = (ref: string, body: SaveBody) =>
  call<Saved>(`${base(ref)}/versions`, { method: "POST", body });
/** 자동 저장해 둔 글만, 또는 남은 이전 글 하나만 버린다 */
export const discard = (ref: string, at: { version: number; rev: number }, leftoverId?: string) => {
  const what = leftoverId ? `what=leftover&id=${enc(leftoverId)}` : "what=working";
  return call<{ version: number; rev: number }>(`${base(ref)}/working?base_version=${at.version}&base_rev=${at.rev}&${what}`, { method: "DELETE" });
};
export const restoreVersion = (ref: string, version: number, at: { version: number; rev: number }) =>
  call<{ version: number; rev: number; saved: boolean }>(`${base(ref)}/restore`, {
    method: "POST",
    body: { version, base_version: at.version, base_rev: at.rev },
  });

// ── 버전 목록은 기존 주소 (계약 4절) ─────────────────────────
export interface VersionLine { version: number; at: string; note: string }

export async function listVersions(doc: Pick<EditDoc, "ref" | "kind">): Promise<VersionLine[]> {
  if (doc.kind === "proposal") {
    const out = await call<{ versions: { version: number; created_at?: string; description?: string; note?: string }[] }>(`${V}/runs/${enc(doc.ref)}/versions`);
    return out.versions.map((v) => ({ version: v.version, at: v.created_at ?? "", note: v.description ?? v.note ?? "" })).reverse();
  }
  const out = await call<{ versions: { version: number; updated_at?: string }[] }>(`${V}/docs/${enc(doc.ref)}/versions`);
  return out.versions.map((v) => ({ version: v.version, at: v.updated_at ?? "", note: "" })).sort((a, b) => b.version - a.version);
}

// ── 그림·사진 (보기만) ────────────────────────────────────
/** 화면에 보일 그림·사진 — 주소와 설명 줄. 그림을 받지 못하면 설명만 보인다 */
export interface Picture { urls: string[]; caption: string }
export type Pictures = ReadonlyMap<string, Picture>;
export const pictureKey = (b: Pick<FigureBlock, "source" | "figure_id">) => `${b.source}/${b.figure_id}`;

const FIGURE_AT: Record<string, (doc: EditDoc, id: string) => string> = {
  proposal: (doc, id) => `${V}/runs/${enc(doc.ref)}/figures/${enc(id)}/image?version=${doc.version}`,
  final_report: (doc, id) => `${V}/final-reports/${enc(doc.ref)}/images/${enc(id)}`,
};

export async function loadPictures(doc: EditDoc): Promise<Pictures> {
  const out = new Map<string, Picture>();
  const blocks = doc.cells.flatMap((c) => c.blocks).filter((b): b is FigureBlock => b.kind === "figure");
  for (const b of blocks) {
    const url = b.source === "figure" && b.figure_id ? FIGURE_AT[doc.kind]?.(doc, b.figure_id) : undefined;
    if (b.source === "figure") out.set(pictureKey(b), { urls: url ? [url] : [], caption: b.caption });
  }
  if (!blocks.some((b) => b.source === "photo")) return out;
  try {
    const res = await rawRequest(`${V}/runs/${enc(doc.ref)}/photos?version=${doc.version}`, { keepSessionOn401: true });
    const body = (await res.json()) as { groups?: { id: string; caption_line?: string; caption: string; photos: { url: string | null }[] }[] };
    for (const g of body.groups ?? []) {
      const urls = g.photos.flatMap((p) => (p.url ? [p.url] : []));
      out.set(pictureKey({ source: "photo", figure_id: g.id }), { urls, caption: g.caption_line || g.caption });
    }
  } catch {
    /* 사진을 못 받아도 글은 고칠 수 있다 — 설명만 보인다 */
  }
  return out;
}
