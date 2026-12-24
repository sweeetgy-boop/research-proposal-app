/** 보고서 [내용 넣기·고치기] 화면의 순수 규칙 (ADR 0114) — 시험이 이 함수들을 바로 본다.
 *  값의 꼴은 서버 서식 규칙(`domain/rules/forms.normalize_value`)이 정한다: 글 → 한 줄 · 문단 → 글 목록 ·
 *  선택 → 고른 선택지 key 목록(선택지 순서) · 표 → 행 목록(행 = {열 key: 글}, 빈 칸은 뺀다).
 *  **읽기는 서버가 받는 값을 모두 받는다**(목록 속 null·숫자·하나짜리 글·끝의 빈 행 …) — 화면이 서버보다 엄격하면
 *  멀쩡한 칸을 '안 맞음'으로 읽는다. 화면이 만드는 값이 서버 규칙을 지나도 그대로인지, 서버가 받는 경계 값을 화면도
 *  받는지는 시험 표 `tests/fixtures/reports/edit_cases.json` 을 파이썬·웹 시험이 함께 읽어 맞춘다. */
import type { ReportSection } from "./api";

/** 줄을 더하는 표의 행 수 상한 — 서버 `forms.MAX_TABLE_ROWS` 와 같다(시험 표가 견준다) */
export const MAX_TABLE_ROWS = 200;
/** 글 칸·표 칸 하나의 글자 수 상한 — 서버 `report_phase.MAX_FIELD_CHARS` 와 같다(시험 표가 견준다) */
export const MAX_CELL_CHARS = 5000;
/** 문단 칸의 문단 수 상한 — 서버 `forms.MAX_LINES` 와 같다(시험 표가 견준다) */
export const MAX_LINES = 400;

type Values = Record<string, unknown>;
export type TableRow = Record<string, string>;
/** 화면에 보이는 값 — 글 칸은 글(문단 칸은 한 줄에 한 문단), 선택 칸은 고른 key, 표는 행 목록 */
export interface EditorState {
  texts: Record<string, string>;
  choices: Record<string, string[]>;
  tables: Record<string, TableRow[]>;
}
export interface Loaded {
  state: EditorState;
  /** 저장된 값이 서식과 맞지 않아 빈칸으로 보이는 칸 — 그 칸을 고치거나 비우기를 고를 때만 바뀐다 */
  misfit: Record<string, true>;
}

const isText = (v: unknown): v is string | number => typeof v === "string" || (typeof v === "number" && Number.isFinite(v));
const isNone = (v: unknown): v is null | undefined => v === null || v === undefined;
const isPlain = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const isFixed = (s: ReportSection) => (s.rows?.length ?? 0) > 0;
const LINE_BREAK = /\r\n|[\n\r\v\f\u0085\u2028\u2029]/;
/** 글자 수 — 서버(파이썬 `len`)처럼 글자 단위로 센다 */
const chars = (text: string) => Array.from(text).length;

/** 표의 행 수 상한 — 정해진 행이 있으면 그 수, 아니면 서버 상한 */
export const rowLimit = (s: ReportSection) => (isFixed(s) ? s.rows!.length : MAX_TABLE_ROWS);

/** 서버 `_lines` — 목록(또는 값 하나)의 글을 줄로 펴고 빈 줄·빈 값(null)을 뺀다. 글이 아닌 것이 있거나 너무 많으면 null */
function readLines(value: unknown): string[] | null {
  if (isNone(value)) return [];
  const out: string[] = [];
  for (const item of Array.isArray(value) ? value : [value]) {
    if (isNone(item)) continue;
    if (!isText(item)) return null;
    out.push(
      ...String(item)
        .split(LINE_BREAK)
        .map((l) => l.trim())
        .filter(Boolean),
    );
  }
  return out.length > MAX_LINES ? null : out;
}

function readText(s: ReportSection, value: unknown): string | null {
  if (s.kind === "paragraphs") return readLines(value)?.join("\n") ?? null;
  if (Array.isArray(value)) return readLines(value)?.join(" ") ?? null; // 한 줄 칸의 목록은 이어 붙인다
  if (isNone(value)) return "";
  return isText(value) ? String(value).split(/\s+/).filter(Boolean).join(" ") : null;
}

function readChoice(s: ReportSection, value: unknown): string[] | null {
  if (isNone(value) || value === "") return [];
  const items = Array.isArray(value) ? value : [value];
  const order = (s.options ?? []).map((o) => o.key);
  if (!items.every((v) => typeof v === "string" && order.includes(v))) return null;
  const picked = order.filter((k) => items.includes(k));
  return picked.length > 1 && !s.multiple ? null : picked;
}

function readTable(s: ReportSection, value: unknown): TableRow[] | null {
  if (isNone(value) || value === "") return [];
  if (isFixed(s) && isPlain(value)) {
    // 정해진 행은 {행 key: 행} 꼴도 서버가 받는다 — 행 순서의 목록으로 읽는다
    const names = s.rows!.map((r) => r.key);
    const given = value;
    if (!Object.keys(given).every((k) => names.includes(k))) return null;
    value = names.map((k) => given[k]);
  }
  if (!Array.isArray(value)) return null;
  const known = (s.columns ?? []).map((c) => c.key);
  const rows: TableRow[] = [];
  for (const raw of value) {
    if (isNone(raw)) {
      rows.push({});
      continue;
    }
    if (!isPlain(raw)) return null;
    const row: TableRow = {};
    for (const [k, v] of Object.entries(raw)) {
      if (!known.includes(k) || !(isNone(v) || isText(v))) return null;
      const text = isNone(v) ? "" : String(v).trim();
      if (text) row[k] = text;
    }
    rows.push(row);
  }
  while (rows.length > 0 && Object.keys(rows[rows.length - 1]!).length === 0) rows.pop(); // 끝의 빈 행은 없는 것
  return rows.length > rowLimit(s) ? null : rows; // 줄 수는 끝의 빈 행을 뗀 뒤에 센다(서버와 같다)
}

/** 저장된 값 → 화면 값. 서버가 받지 않는 값(모르는 선택지·모르는 열·모양이 다른 값)만 빈칸으로 두고 `misfit` 에 적는다 */
export function load(sections: ReportSection[], values: Values): Loaded {
  const state: EditorState = { texts: {}, choices: {}, tables: {} };
  const misfit: Record<string, true> = {};
  for (const s of sections) {
    const v = values[s.key];
    if (s.kind === "choice") {
      const got = readChoice(s, v);
      state.choices[s.key] = got ?? [];
      if (got === null) misfit[s.key] = true;
    } else if (s.kind === "table") {
      const got = readTable(s, v);
      state.tables[s.key] = got ?? [];
      if (got === null) misfit[s.key] = true;
    } else {
      const got = readText(s, v);
      state.texts[s.key] = got ?? "";
      if (got === null) misfit[s.key] = true;
    }
  }
  return { state, misfit };
}

/** 화면에 그릴 행 — 정해진 행이 있는 표는 늘 그 행 수만큼(모자라면 빈 행) */
export function shownRows(s: ReportSection, rows: TableRow[]): TableRow[] {
  if (!isFixed(s)) return rows;
  return s.rows!.map((_, i) => rows[i] ?? {});
}

function cleanRow(s: ReportSection, row: TableRow): TableRow {
  const out: TableRow = {};
  for (const c of s.columns ?? []) {
    const t = (row[c.key] ?? "").trim();
    if (t) out[c.key] = t;
  }
  return out;
}

/** 화면 값 → 서식 값(서버 `normalize_value` 를 지나도 그대로인 꼴) */
export function valueOf(s: ReportSection, state: EditorState): unknown {
  if (s.kind === "choice") {
    const picked = state.choices[s.key] ?? [];
    return (s.options ?? []).map((o) => o.key).filter((k) => picked.includes(k));
  }
  if (s.kind === "table") {
    const rows = (state.tables[s.key] ?? []).map((r) => cleanRow(s, r));
    if (!isFixed(s)) return rows.filter((r) => Object.keys(r).length > 0); // 빈 줄은 없는 것
    const kept = rows.slice(0, s.rows!.length); // 정해진 행은 자리를 지킨다 — 끝의 빈 행만 뺀다
    while (kept.length > 0 && Object.keys(kept[kept.length - 1]!).length === 0) kept.pop();
    return kept;
  }
  const t = state.texts[s.key] ?? "";
  if (s.kind === "paragraphs") {
    return t
      .split("\n")
      .map((l) => l.trim())
      .filter(Boolean);
  }
  return t.trim();
}

/** 그 칸이 비었는가(선택 없음·적힌 줄 없음·글 없음) */
export function isEmpty(s: ReportSection, state: EditorState): boolean {
  const v = valueOf(s, state);
  return Array.isArray(v) ? v.length === 0 : v === "";
}

/** 사용자가 그 칸을 고쳤는가 — 처음 값과 서식 값으로 견준다(빈 줄을 더했다 지운 것은 고친 것이 아니다) */
export function touched(s: ReportSection, state: EditorState, first: EditorState): boolean {
  return JSON.stringify(valueOf(s, state)) !== JSON.stringify(valueOf(s, first));
}

/** 저장할 때 바꿔 보낼 칸 — 사용자가 고친 칸과 [이 칸 비우기]를 고른 칸뿐 */
export function changedKeys(sections: ReportSection[], state: EditorState, loaded: Loaded, cleared: Record<string, true> = {}): string[] {
  return sections.filter((s) => cleared[s.key] || touched(s, state, loaded.state)).map((s) => s.key);
}

/** 저장할 값 — **고친 칸만** 화면 값으로 바꾸고 손대지 않은 칸은 `onto`(저장된 값) 그대로 둔다. 서식과 맞든 안 맞든
 *  손대지 않은 칸은 건드리지 않는다(화면이 못 읽은 값을 조용히 비우지 않는다). `onto` 는 그 문서의 가장 새 값 —
 *  버전 충돌 뒤에는 다시 읽은 최신 값 위에 내 고침만 얹는다. 화면에 없는 칸은 그대로 */
export function valuesFrom(sections: ReportSection[], state: EditorState, loaded: Loaded, onto: Values, cleared: Record<string, true> = {}): Values {
  const out: Values = { ...onto };
  const changed = changedKeys(sections, state, loaded, cleared);
  for (const s of sections) if (changed.includes(s.key)) out[s.key] = valueOf(s, state);
  return out;
}

/** 그 칸의 글이 5,000자를 넘는가(앞뒤 공백은 서버가 떼고 센다) */
export const isLongCell = (text: string) => chars(text.trim()) > MAX_CELL_CHARS;
/** 표에서 5,000자를 넘는 칸이 있는 줄(0부터) — 서버 `report_phase.long_cell_rows` 와 같은 판정 */
export function longRows(rows: TableRow[]): number[] {
  return rows.flatMap((r, i) => (Object.values(r).some(isLongCell) ? [i] : []));
}

/** 저장하기 전에 화면의 표를 보내는 꼴로 접는다 — 줄을 더하는 표의 빈 줄을 뺀다(칸의 글은 그대로). 서버는 빈 줄을 뺀 뒤의
 *  줄 번호로 알리므로("n번째 줄"), 화면의 줄 번호가 그와 어긋나지 않게 보내기 전에 화면도 같은 줄로 맞춘다. 정해진 행은 자리를 지킨다 */
export function tidy(sections: ReportSection[], state: EditorState): EditorState {
  const tables = { ...state.tables };
  for (const s of sections) {
    if (s.kind !== "table" || isFixed(s)) continue;
    const rows = state.tables[s.key] ?? [];
    const kept = rows.filter((r) => Object.keys(cleanRow(s, r)).length > 0);
    if (kept.length !== rows.length) tables[s.key] = kept;
  }
  return { ...state, tables };
}

/** 저장이 거절됐을 때 확인할 칸 — 어느 칸 때문인지 화면이 짚어 준다(서버 문구는 한 칸만 알린다).
 *  `hasForm`: 서식이 붙은 문서인가 — 서식과 맞지 않는 값이 남은 칸은 그때만 짚는다(서식 없이 붙인 보고서에서 서버는
 *  바뀌지 않은 값을 거절하지 않는다 — 거절의 까닭이 아닌 칸을 짚지 않는다). 표의 줄은 화면에 보이는 그 줄 번호다 */
export interface Problem {
  key: string;
  title: string;
  why: string;
}
export function problemsOf(sections: ReportSection[], state: EditorState, loaded: Loaded, cleared: Record<string, true> = {}, hasForm = true): Problem[] {
  const out: Problem[] = [];
  for (const s of sections) {
    const changed = !!cleared[s.key] || touched(s, state, loaded.state);
    if (loaded.misfit[s.key] && !changed) {
      if (hasForm) out.push({ key: s.key, title: s.title, why: "저장된 값이 서식과 맞지 않습니다. 이 칸을 고치거나 [이 칸 비우기]를 누른 뒤 다시 저장해 주십시오." });
    } else if (s.kind === "table") {
      const long = changed ? longRows(shownRows(s, state.tables[s.key] ?? [])) : [];
      const name = (i: number) => (isFixed(s) ? `${i + 1}번째 줄(${s.rows![i]?.title ?? ""})` : `${i + 1}번째 줄`);
      if (long.length > 0) out.push({ key: s.key, title: s.title, why: `${long.map(name).join("·")}의 칸이 5,000자를 넘습니다. 줄여 주십시오.` });
    } else if (s.kind !== "choice") {
      const v = valueOf(s, state);
      const n = Array.isArray(v) ? v.reduce((sum, l) => sum + chars(String(l)), 0) : chars(String(v));
      if (n > MAX_CELL_CHARS) out.push({ key: s.key, title: s.title, why: "칸 하나는 5,000자까지입니다. 줄여 주십시오." });
    }
  }
  return out;
}

/** 서식 순서 그대로 이웃한 같은 묶음끼리 — 머리글은 서식 등록의 `group`. 같은 이름이 떨어져 다시 나오면 따로 묶는다(순서를 지킨다) */
export function grouped(sections: ReportSection[]): { name: string; items: ReportSection[] }[] {
  const out: { name: string; items: ReportSection[] }[] = [];
  for (const s of sections) {
    const last = out[out.length - 1];
    if (last && last.name === s.group) last.items.push(s);
    else out.push({ name: s.group, items: [s] });
  }
  return out;
}

/** 표 칸의 줄 수 — 짧은 글은 한 줄, 길거나 줄이 나뉜 글은 여러 줄(최대 6) */
export function cellRows(text: string): number {
  const lines = text.split("\n").length + Math.floor(text.length / 40);
  return Math.min(6, Math.max(1, lines));
}
