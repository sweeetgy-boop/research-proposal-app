/** 보고서 [내용 넣기·고치기] 화면의 순수 규칙 (ADR 0114) — 시험이 이 함수들을 바로 본다.
 *  값의 꼴은 서버 서식 규칙(`domain/rules/forms.normalize_value`)이 정한다: 글 → 한 줄 · 문단 → 글 목록 ·
 *  선택 → 고른 선택지 key 목록(선택지 순서) · 표 → 행 목록(행 = {열 key: 글}, 빈 칸은 뺀다).
 *  화면이 만드는 값이 서버 규칙을 지나도 그대로인지는 시험 표 `tests/fixtures/reports/edit_cases.json` 을
 *  파이썬·웹 시험이 함께 읽어 맞춘다. */
import type { ReportSection } from "./api";

/** 줄을 더하는 표의 행 수 상한 — 서버 `forms.MAX_TABLE_ROWS` 와 같다(시험 표가 견준다) */
export const MAX_TABLE_ROWS = 200;
/** 표 칸 하나의 글자 수 상한 — 서버 `report_phase.MAX_FIELD_CHARS` 와 같다(시험 표가 견준다) */
export const MAX_CELL_CHARS = 5000;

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
  /** 저장된 값이 서식과 맞지 않아 빈칸으로 보이는 칸 — 저장하면 보이는 대로(빈칸 또는 새 값) 바뀐다 */
  misfit: Record<string, true>;
}

const isText = (v: unknown): v is string | number => typeof v === "string" || (typeof v === "number" && Number.isFinite(v));
const isPlain = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const isFixed = (s: ReportSection) => (s.rows?.length ?? 0) > 0;

/** 표의 행 수 상한 — 정해진 행이 있으면 그 수, 아니면 서버 상한 */
export const rowLimit = (s: ReportSection) => (isFixed(s) ? s.rows!.length : MAX_TABLE_ROWS);

function readText(value: unknown): string | null {
  if (value === undefined || value === null) return "";
  if (isText(value)) return String(value);
  if (Array.isArray(value) && value.every(isText)) return value.map(String).join("\n");
  return null;
}

function readChoice(s: ReportSection, value: unknown): string[] | null {
  if (value === undefined || value === null || value === "") return [];
  const items = Array.isArray(value) ? value : [value];
  const order = (s.options ?? []).map((o) => o.key);
  if (!items.every((v) => typeof v === "string" && order.includes(v))) return null;
  const picked = order.filter((k) => items.includes(k));
  return picked.length > 1 && !s.multiple ? null : picked;
}

function readTable(s: ReportSection, value: unknown): TableRow[] | null {
  if (value === undefined || value === null || value === "") return [];
  if (isFixed(s) && isPlain(value)) {
    // 정해진 행은 {행 key: 행} 꼴도 서버가 받는다 — 행 순서의 목록으로 읽는다
    const names = s.rows!.map((r) => r.key);
    const given = value;
    if (!Object.keys(given).every((k) => names.includes(k))) return null;
    value = names.map((k) => given[k]);
  }
  if (!Array.isArray(value) || value.length > rowLimit(s)) return null;
  const known = (s.columns ?? []).map((c) => c.key);
  const rows: TableRow[] = [];
  for (const raw of value) {
    if (raw === null || raw === undefined) {
      rows.push({});
      continue;
    }
    if (!isPlain(raw)) return null;
    const row: TableRow = {};
    for (const [k, v] of Object.entries(raw)) {
      if (!known.includes(k) || !(v === null || isText(v))) return null;
      if (v !== null) row[k] = String(v);
    }
    rows.push(row);
  }
  return rows;
}

/** 저장된 값 → 화면 값. 서식과 맞지 않는 값(모르는 선택지·모르는 열·모양이 다른 값)은 빈칸으로 두고 `misfit` 에 적는다 */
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
      const got = readText(v);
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

/** 저장할 값 — **고친 칸만** 화면 값으로 바꾸고 손대지 않은 칸은 저장된 값 그대로 둔다(손대지 않고 저장하면 값이 바뀌지 않는다).
 *  서식과 맞지 않아 빈칸으로 보인 칸(`misfit`)은 보이는 대로 보낸다 — 그대로 보내면 서버가 받지 않는다. 화면에 없는 칸은 그대로 */
export function valuesFrom(sections: ReportSection[], state: EditorState, loaded: Loaded, old: Values): Values {
  const out: Values = { ...old };
  for (const s of sections) {
    if (loaded.misfit[s.key] || touched(s, state, loaded.state)) out[s.key] = valueOf(s, state);
  }
  return out;
}

/** 서식 순서 그대로 이웃한 같은 묶음끼리 — 머리글은 서식 등록의 `group` */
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
