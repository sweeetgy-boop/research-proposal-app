/** 관리자 탭 "원문공개 확인"의 화면 규칙 (ADR 0107 · ADR 0112) — 순수 함수. 켜고 끌 수 있는지·잠금·건너뛴 사유·되돌린 적 있음은
 *  서버가 정한다(`src/rra/domain/rules/promo_disclosure.py`). 여기서는 찾기·고르기·건수 다시 세기만. */
import type { DisclosureList, DisclosureRow, DisclosureSummary } from "./api";

/** 서버 상한(한 번에 켜고 끌 수 있는 수) */
export const BULK_MAX = 500;

export const rowId = (row: DisclosureRow) => row.ref.doc_id;

export function rowMeta(row: Pick<DisclosureRow, "year" | "department">): string {
  return [row.year ? String(row.year) : "", row.department].filter(Boolean).join(" · ");
}

/** 상태 한 줄 — "공개 확인 켬 (날짜) · 알리오에서 공개 확인" */
export function rowStatus(row: DisclosureRow): string {
  const base = row.on ? `공개 확인 켬${row.on_since ? ` (${row.on_since})` : ""}` : "공개 확인 끔 — 목록에서 빠짐";
  return row.note ? `${base} · ${row.note}` : base;
}

/** 알리오 항목 한 줄 — "알리오 공시 목록 · 공시 번호 F-1 · 공시 2025 · 공개" (연도에는 그 기준이 붙는다. 문서 번호는 없다) */
export function alioLine(alio: DisclosureRow["alio"]): string {
  if (!alio) return "";
  return [alio.kind_label, alio.number ? `공시 번호 ${alio.number}` : "", alio.year_label, alio.status_label].filter(Boolean).join(" · ");
}

/** 연도 견줌과 확인 안내 — 공시 연도 기준으로 맞춘 것에만(연구기간 끝 연도로 맞춘 것은 빈 글) */
export function alioCheckLine(alio: DisclosureRow["alio"]): string {
  if (!alio || !alio.check_note) return "";
  return [alio.years_line, alio.check_note].filter(Boolean).join(" — ");
}

const flat = (text: string) => text.toLowerCase().replace(/\s+/g, "");

/** 제목·연도·부서에서 찾기(띄어쓰기·대소문자 무시) — 빈 검색어는 전부 */
export function filterRows(rows: DisclosureRow[], query: string): DisclosureRow[] {
  const q = flat(query);
  if (!q) return rows;
  return rows.filter((r) => flat(`${r.title} ${r.year ?? ""} ${r.department}`).includes(q));
}

/** 고를 수 있는 줄 — 알리오에서 비공개로 확인된(잠긴) 줄은 켜고 끌 것이 없다 */
export const selectable = (row: DisclosureRow) => !row.locked;

/** 처음 상태로 되돌릴 것이 있는 줄 — 켜진 것·관리자가 끈 것·잠긴 것(이미 처음 상태인 줄은 아니다) */
export const resettable = (row: DisclosureRow) => row.locked || row.on || row.source !== null;

/** 처음 상태로 되돌리기 확인 창 — 어디서 눌렀나: 줄의 단추(row)·고른 여러 건(picked)·보이는 잠긴 줄(locked) */
export interface ResetAsk {
  ids: string[];
  from: "row" | "picked" | "locked";
}

const resetSubject = (ask: ResetAsk) => (ask.from === "row" ? "이 요약문" : ask.from === "locked" ? `보이는 잠긴 ${ask.ids.length}건` : `고른 ${ask.ids.length}건`);

export const resetTitle = (ask: ResetAsk) => `${resetSubject(ask)}을 처음 상태로 되돌릴까요?`;

export const resetDescription = (ask: ResetAsk) =>
  `${resetSubject(ask)}을 처음 상태(기본 제외)로 되돌립니다. 알리오 자료로 채우기에서는 다시 골라야 채워집니다.`;

/** 되돌리면 무엇이 바뀌나 — 켜진 줄은 꺼지고 목록에서 빠진다, 잠긴 줄은 잠금이 풀린다(켜지지는 않는다), 꺼져 있던 줄은 계속 빠진다 */
export function resetEffects(rows: DisclosureRow[], ids: string[]): string[] {
  const chosen = new Set(ids);
  const picked = rows.filter((r) => chosen.has(rowId(r)));
  const locked = picked.filter((r) => r.locked).length;
  const on = picked.filter((r) => !r.locked && r.on).length;
  const off = picked.length - locked - on;
  const out: string[] = [];
  if (on > 0) out.push(`공개 확인이 켜진 ${on}건은 꺼지고 연구과제 홍보문 종료 단계 목록에서 빠집니다.`);
  if (locked > 0) out.push(`알리오에서 원문 비공개로 확인돼 잠긴 ${locked}건의 잠금을 풉니다 — 되돌린 뒤에는 손으로 켤 수 있게 됩니다.`);
  if (off > 0) out.push(`꺼져 있던 ${off}건은 종료 단계 목록에서 계속 빠집니다(관리자가 끈 기록만 지워집니다).`);
  out.push("되돌린다고 공개 확인이 켜지지는 않습니다.");
  return out;
}

/** 되돌린 적 있는 줄 수 */
export const resetCount = (rows: DisclosureRow[]) => rows.filter((r) => r.reset === true).length;

/** 줄 하나가 바뀐 뒤의 목록 — 건수를 다시 센다 */
export function withRow(list: DisclosureList, row: DisclosureRow): DisclosureList {
  const rows = list.rows.map((r) => (rowId(r) === rowId(row) ? row : r));
  return { ...list, rows, ...recount(rows), reset_count: resetCount(rows) };
}

export function recount(rows: DisclosureRow[]): Pick<DisclosureSummary, "count" | "on_count" | "hidden_count" | "auto_on_count" | "alio_closed_count"> {
  const on = rows.filter((r) => r.on);
  return {
    count: rows.length,
    on_count: on.length,
    hidden_count: rows.length - on.length,
    auto_on_count: on.filter((r) => r.source === "alio").length,
    alio_closed_count: rows.filter((r) => r.locked).length,
  };
}

/** 건수 줄 — 처음 세 값(뜻 그대로) */
export function countsLine(s: Pick<DisclosureSummary, "count" | "on_count" | "hidden_count">): string {
  return `모두 ${s.count}건 · 공개 확인 켬 ${s.on_count}건 · 목록에서 빠짐 ${s.hidden_count}건`;
}

/** 알리오 자료 줄 — 자동으로 채운 수·비공개로 확인된 수·맞출 상대 수 */
export function alioCountsLine(s: Pick<DisclosureSummary, "auto_on_count" | "alio_closed_count" | "alio_items">): string {
  return `알리오 자료로 켬 ${s.auto_on_count}건 · 알리오에서 비공개 확인 ${s.alio_closed_count}건 · 공개 여부가 적힌 알리오 자료 ${s.alio_items}건`;
}

/** 되돌린 적 있는 줄 수 한 줄 — 없으면 빈 글 */
export function resetCountsLine(s: Pick<DisclosureSummary, "reset_count">): string {
  const n = s.reset_count ?? 0;
  return n > 0 ? `처음 상태로 되돌린 적 있음 ${n}건 — 알리오 자료로 채울 때 골라야 채워집니다` : "";
}

/** 확인 창에 보일 고른 제목 — 앞에서 5개까지와 나머지 건수("외 n건") */
export const CONFIRM_TITLES = 5;
export function pickedTitles(rows: DisclosureRow[], ids: string[], limit = CONFIRM_TITLES): { titles: string[]; more: number } {
  const chosen = new Set(ids);
  const titles = rows.filter((r) => chosen.has(rowId(r))).map((r) => r.title || "제목 없는 요약문");
  return { titles: titles.slice(0, limit), more: Math.max(0, titles.length - limit) };
}
