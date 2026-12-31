/** 화면의 낱말과 글 합치기. 무엇이 맞고 틀린지는 서버가 정한다 — 여기서 다시 셈하지 않는다. */
import type { About, AiProposal, Content, Diagram, FieldPage, Item, Job, Kind, LaneResult, MakeIssue, Measure, NewsRow, Sentence, StepKey, Week } from "./api";

export const JOB_NAME: Record<Job["kind"], string> = {
  find: "자료 찾기",
  plan: "핵심과 심층 주제 고르기",
  write: "글과 도해 초안 쓰기",
  topics: "표지 주제 찾기",
  paint: "표지 그림 그리기",
  compare: "원문과 견주기",
  studies: "연구 후보 찾기",
  study_text: "고른 연구의 글 쓰기",
  implied: "시사점 후보 찾기",
};
export const JOB_STATUS: Record<Job["status"], string> = {
  running: "하는 중입니다",
  stopping: "멈추는 중입니다",
  done: "끝났습니다",
  failed: "끝내지 못했습니다",
  stopped: "멈췄습니다",
  interrupted: "도중에 끊겼습니다. 다시 눌러 주십시오",
};
export const FAILED_WHY: Record<LaneResult["failed"][number]["reason"], string> = {
  connection: "연결하지 못함",
  timeout: "제때 답하지 않음",
  refused: "접속을 받아 주지 않음",
  quota: "오늘 쓸 수 있는 횟수를 다 씀",
  no_key: "이용 신청이 아직 안 됨",
  bad_answer: "답을 읽지 못함",
};

export const labelOf = (rows: { id: string; label: string }[], id: string, other = ""): string => rows.find((r) => r.id === id)?.label ?? other;
const sourceName = (about: About, id: string) => labelOf(about.sources, id, "그 밖의 자료원");

/** 연결하지 못한 자료원 — "없음"과 섞이지 않게 따로 보인다 */
export const failuresOf = (lane: LaneResult, about: About): string[] => [
  ...new Set(lane.failed.map((f) => `${sourceName(about, f.source)} — ${FAILED_WHY[f.reason]}`)),
];
/** 갈래 하나의 결과 한 줄 */
/** 월간에서 한 주의 주간호가 지금 어떤지 — 고를 때 보는 말. */
export function weekLine(w: Week): string {
  if (w.state === "fixed") return `주간 제${w.number}호${(w.edition ?? 1) > 1 ? `(${w.edition}판)` : ""}를 씁니다`;
  return w.state === "draft" ? "주간호를 아직 확정하지 않았습니다" : "주간호가 없습니다";
}

export function laneLine(lane: LaneResult): string {
  const reached = lane.asked.some((s) => !lane.failed.some((f) => f.source === s));
  if (!lane.found && !reached) return "확인하지 못함";
  const left = [
    [lane.outside, "기간 밖"],
    [lane.no_date, "날짜 모름"],
    [lane.merged, "같은 소식"],
    [lane.over, "상한 넘음"],
  ].filter(([n]) => n);
  const partly = lane.failed.length ? " — 확인하지 못한 자료원이 있음" : "";
  return `${lane.found}건${partly}${left.length ? ` (뺀 것: ${left.map(([n, why]) => `${why} ${n}`).join(", ")})` : ""}`;
}

/** 표지 제목의 글자 수 상한 — 빈칸도 센다 */
export const titleLimit = ({ limits }: About, kind: Kind): number => (kind === "weekly" ? limits.cover_title_weekly : undefined) ?? limits.cover_title;

/** 화면에 거는 주소는 http·https 만 */
export const webLink = (url: string): string | null => (/^https?:\/\//i.test(url) ? url : null);
/** [AI로 그림 그리기] 옆 — 한 번에 몇 장, 대략 얼마. 서버가 알려 주는 것만 적는다 */
export function pictureOffer({ limits }: About, left: number): string {
  const n = Math.min(limits.pictures_per_round ?? 0, left);
  return n ? `한 번에 ${n}장${limits.picture_usd ? `, 약 ${usd(n * limits.picture_usd)}` : ""}` : "";
}
/** 한국 시간으로 — "2031. 3. 17. (월) 01:00". 읽을 수 없으면 빈칸 */
export function kstTime(at: string | null): string {
  const day = new Date(at ?? "");
  if (Number.isNaN(day.getTime())) return "";
  return day.toLocaleString("ko-KR", { timeZone: "Asia/Seoul", year: "numeric", month: "numeric", day: "numeric", weekday: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
}
export const usd = (n: number): string => `$${n.toFixed(2)}`;

/** 직접 넣은 기사의 요약 — 고치지 못하고 빼거나 다시 넣는다. 찾은 소식의 요약은 출처 목록에서 원문을 본다 */
export const isEntered = (slot: string, code: string, items: Pick<Item, "id" | "origin">[]) =>
  code.startsWith("compare_") && items.some((i) => i.origin === "entered" && slot === `items.${i.id}`);
/** 문제의 자리 → 고칠 수 있는 단계 */
export function stepOfSlot(slot: string, code: string, items: Pick<Item, "id" | "origin">[] = []): StepKey {
  if (code === "no_picks") return "pick";
  if (slot.startsWith("cover.")) return "cover";
  if (isEntered(slot, code, items)) return "find";
  return "edit";
}
export const slotId = (slot: string) => `slot-${slot.replace(/[^\w-]/g, "_")}`;
export const enteredId = (item: string) => slotId(`entered.${item}`);
/** 그 문제를 고칠 칸의 id */
export const anchorOf = (slot: string, code: string, items: Pick<Item, "id" | "origin">[] = []) => (isEntered(slot, code, items) ? enteredId(slot.slice("items.".length)) : slotId(slot));

export const emptyMeasure = (): Measure => ({ value: "", unit: "" });
export const newSentence = (sources: string[] = []): Sentence => ({ text: "", sources, by: "person", bold: [] });
/** 글을 고치면 이제 그 글에 없는 굵은 구절은 뺀다 */
export const withText = (s: Sentence, text: string): Sentence => ({ ...s, text, bold: s.bold.filter((b) => text.includes(b)) });

const nextId = (rows: { id: string }[], letter: string) =>
  `${letter}${1 + Math.max(0, ...rows.map((r) => Number(new RegExp(`^${letter}(\\d+)$`).exec(r.id)?.[1] ?? 0)))}`;
export const newNews = (rows: NewsRow[], item: Item): NewsRow => ({
  id: nextId(rows, "r"),
  lane: item.lane,
  field: item.field,
  title: { ...newSentence([item.id]), text: item.title },
  body: [{ ...newSentence([item.id]), text: item.summary }],
});
export const newProposalId = (rows: { id: string }[]) => nextId(rows, "p");

// ── 쓰던 글과 저장된 글 합치기 ─────────────────────────────
type Json = unknown;
type Obj = Record<string, Json>;
export const same = (a: Json, b: Json): boolean => {
  if (Object.is(a, b)) return true;
  if (typeof a !== "object" || typeof b !== "object" || !a || !b || Array.isArray(a) !== Array.isArray(b)) return false;
  const [x, y] = [a as Record<string, Json>, b as Record<string, Json>];
  const keys = Object.keys(x);
  return keys.length === Object.keys(y).length && keys.every((k) => same(x[k], y[k]));
};

/** 두 사람이 함께 고친 자리 */
export interface Clash {
  path: string[];
  theirs: Json;
}
/** 자리마다 짝지어 견줄 수 있는 모양인가 — 줄 수나 도해의 틀이 달라졌으면 추측하지 않고 통째로 본다 */
function alike(all: Json[]): boolean {
  if (all.every(Array.isArray)) return new Set((all as Json[][]).map((x) => x.length)).size === 1;
  return all.every((x) => x && typeof x === "object" && !Array.isArray(x)) && new Set((all as Obj[]).map((x) => x.kind)).size === 1;
}
/** 내가 쓰던 글(mine)에 그사이 저장된 글(theirs)을 얹는다. `clean` 은 고치기 전의 내 글, `base` 는 그때 저장돼 있던 글.
 *  내가 고치지 않은 자리만 저장된 글로 바꾼다 — 쓰고 있는 칸은 건드리지 않는다. 둘 다 고친 자리는 내 글을 두고 알린다. */
export function merge<T>(clean: T, mine: T, base: T, theirs: T, path: string[] = [], clashes: Clash[] = []): { merged: T; clashes: Clash[] } {
  // 저장된 쪽에 없어진 것(뺀 자료)은 고를 수도 없다
  if (same(mine, clean) || theirs === undefined) return { merged: theirs, clashes };
  if (same(theirs, base) || same(mine, theirs)) return { merged: mine, clashes };
  const all = [clean, mine, base, theirs] as Json[];
  if (!alike(all)) {
    clashes.push({ path, theirs });
    return { merged: mine, clashes };
  }
  const [c, m, b, t] = all as [Obj, Obj, Obj, Obj];
  const keys = [...new Set([...Object.keys(m), ...Object.keys(t)])];
  const out = keys.map((k) => [k, merge(c[k], m[k], b[k], t[k], [...path, k], clashes).merged] as const).filter(([, v]) => v !== undefined);
  return { merged: (Array.isArray(mine) ? out.map(([, v]) => v) : Object.fromEntries(out)) as T, clashes };
}
export const getAt = (root: Json, path: string[]): Json => path.reduce<Json>((x, k) => (x as Obj | undefined)?.[k], root);
export function setAt<T>(root: T, path: string[], value: Json): T {
  const [head, ...rest] = path;
  if (head === undefined) return value as T;
  const copy = (Array.isArray(root) ? [...root] : { ...root }) as Obj;
  copy[head] = setAt(copy[head], rest, value);
  return copy as T;
}
/** 겹친 뒤에 내 글의 줄 수가 달라졌으면, 짝을 지을 수 있는 데까지만 들어간다 */
export function settledPath(mine: Json, stored: Json, path: string[]): string[] {
  const end = path.findIndex((_, i) => !alike([getAt(mine, path.slice(0, i)), getAt(stored, path.slice(0, i))]));
  return end < 0 ? path : path.slice(0, end);
}

// ── 겹친 자리를 사람의 말로 ────────────────────────────────
export const DIAGRAMS: Record<Diagram["kind"], string> = { before_after: "전후 비교", flow: "흐름", principle: "원리", bars: "막대" };
export const SHAPES = { straight: "곧음", bent: "휨", gap: "벌어짐" };
export const ARROWS = { none: "없음", in: "안으로", out: "밖으로", left: "왼쪽", right: "오른쪽" };
export const TONES = { neutral: "보통", warm: "따뜻한 색", cool: "차가운 색" };
const OPTIONS: Record<string, Record<string, string>> = { kind: DIAGRAMS, shape: SHAPES, arrows: ARROWS, tone: TONES };
/** 자리 이름의 마지막 마디들 — 여기 없는 마디(글 자체)는 적지 않는다 */
const PARTS: Record<string, string> = {
  title: "제목", heading: "소제목", body: "글", sentences: "글", lead: "머리글", lines: "줄", sources: "출처", item: "출처", figure: "큰 숫자", figure_note: "숫자의 설명", value: "수", unit: "단위",
  word: "낱말", kind: "도해의 틀", caption: "제목 옆 설명", condition: "조건", before: "왼쪽", after: "오른쪽", steps: "단계", bars: "막대", rows: "상태", label: "이름", name: "이름", note: "설명", state: "일어나는 일",
  shape: "모양", arrows: "화살표", tone: "색", strong: "굵게·강조색", limit: "한계를 적은 글 표시", cases: "사례", basis: "근거", facts: "사실", reading: "뜻하는 바", topic: "주제어", point: "굵게 찍는 문장", work: "할 일", use: "쓰임",
};
const WHOLE: Record<string, string> = { highlights: "한눈에", accent: "강조색으로 보일 소식", news: "분야별 소식", insights: "시사점", proposals: "과제 제안", implications: "시사점", research: "연구 칸", lead: "핵심 기사", flow: "한 달의 흐름", others: "그 밖의 소식", elsewhere: "다른 쪽에 실은 소식", meaning: "우리 연구원에 주는 의미", deep: "심층 주제" };

/** 종이의 자리 이름(서버의 `slots`)과 그 안에서 어디인지 */
export function placeOf(path: string[], content: Content, slots: Record<string, string>): string {
  const idAt = (n: number) => {
    const row = getAt(content, path.slice(0, n)) as { id?: string; start?: string } | undefined;
    return row?.id ?? row?.start ?? "";
  };
  const [a = "", b = ""] = path;
  if (a === "field_pages") return fieldPlace(path, content, slots);
  const tries: [string, number][] = [
    [a === "deep" && b === "diagrams" ? `deep.diagram${Number(path[2]) + 1}` : `${a}.${b}.${idAt(3)}`, 3],
    [`${a}.${idAt(3)}`, 3],
    [`${a}.${idAt(2)}`, 2],
    [`${a}.${b === "figure_note" ? "figure" : b}`, 2],
    [a, 1],
  ];
  const [slot, used] = tries.find(([key, n]) => path.length >= n && slots[key]) ?? ["", 1];
  const rest = path.slice(used).flatMap((k) => (/^\d+$/.test(k) ? [String(Number(k) + 1)] : (PARTS[k] ?? [])));
  if (/^\d/.test(rest[0] ?? "")) rest.unshift("글");
  return [slots[slot] ?? WHOLE[a] ?? "글", rest.join(" ")].filter(Boolean).join(" · ");
}
/** 분야 쪽 안의 자리 — 대표 소식의 제목과 글은 한 자리(`main`)다 */
function fieldPlace(path: string[], content: Content, slots: Record<string, string>): string {
  const [, at = "", part = "", n = ""] = path;
  const page = content.field_pages[Number(at)];
  if (!page) return "분야별 쪽";
  const row = part === "others" && n ? page.others[Number(n)] : undefined;
  const main = part === "title" || part === "body";
  const slot = `fields.${page.field}.${row ? `others.${row.id}` : main ? "main" : part === "figure_note" ? "figure" : part}`;
  const rest = path.slice(row ? 4 : main || part === "figure_note" ? 2 : 3).flatMap((k) => (/^\d+$/.test(k) ? [String(Number(k) + 1)] : (PARTS[k] ?? [])));
  if (/^\d/.test(rest[0] ?? "")) rest.unshift("글");
  return [slots[slot] ?? `${page.label || "분야별 쪽"}${WHOLE[part] ? ` ${WHOLE[part]}` : ""}`, rest.join(" ")].filter(Boolean).join(" · ");
}
/** 겹친 자리의 값 — 글, 체크, 고른 것 */
export function valueOf(value: Json, path: string[], names: (id: string) => string | undefined): string {
  const key = path.findLast((k) => !/^\d+$/.test(k)) ?? "";
  if (typeof value === "boolean") return value ? "표시함" : "표시하지 않음";
  const ids = [value].flat();
  if (["sources", "item", "accent", "lead", "topic"].includes(key) && ids.every((x) => typeof x === "string")) return ids.filter(Boolean).map((id) => names(String(id)) ?? "없어진 소식").join(", ") || "(없음)";
  if (typeof value === "string") return OPTIONS[key]?.[value] ?? (value || "(비어 있음)");
  return textsIn(value) || "(비어 있음)";
}
/** 비신뢰 값에서 글만 — 겹친 자리가 여러 칸일 때 */
export function textsIn(value: Json): string {
  if (typeof value === "string") return value;
  if (!value || typeof value !== "object") return "";
  if (Array.isArray(value)) return value.map(textsIn).filter(Boolean).join(" ");
  const v = value as Obj;
  const keys = ["title", "heading", "label", "name", "text", "value", "unit", "word", "note", "caption", "condition", "state", "figure", "measure", "body", "sentences", "basis", "facts", "reading", "entries", "topic", "point", "work", "use", "lines", "cases", "before", "after", "steps", "bars", "rows"];
  return keys.map((k) => textsIn(v[k])).filter(Boolean).join(" ");
}

export const pickedItems = (issue: MakeIssue): Item[] => {
  const by = new Map(issue.items.map((i) => [i.id, i]));
  return issue.picks.flatMap((id) => by.get(id) ?? []);
};

/** 분야 한 쪽에서 소식을 쓴 문장들 — 어느 소식이 이미 실렸는지 볼 때 */
export const pageSentences = (p: FieldPage): Sentence[] => [p.title, ...p.body, ...p.others.flatMap((r) => [r.title, ...r.body]), ...p.elsewhere.map((e) => e.text)];

/** 담당자가 읽고 확인할 AI 제안 하나 — `slot` 은 확인을 보낼 자리 */
export interface ToConfirm {
  slot: string;
  heading: string;
  sentences: Sentence[];
  /** 과제 제안의 할 일과 쓰임 */
  notes: { name: string; text: string }[];
  /** 그 분야의 소식 — 제안이 맞는지 볼 때 */
  about: Sentence[];
  checked: boolean;
}
/** 종이에 나오는 차례 그대로 */
export function toConfirm(c: Content): ToConfirm[] {
  const one = (slot: string, m: AiProposal, about: Sentence[]): ToConfirm => ({ slot, heading: m.heading, sentences: m.sentences, notes: [], about, checked: m.checked });
  const all = [
    ...(c.kind === "weekly" ? [one("lead.meaning", c.lead.meaning, [c.lead.title, ...c.lead.body])] : []),
    ...c.field_pages.flatMap((p) => (p.meaning ? [one(`fields.${p.field}.meaning`, p.meaning, [p.summary, p.title, ...p.body])] : [])),
    ...(c.kind === "monthly"
      ? [
          ...(c.insights.length ? [{ slot: "insights", heading: "", sentences: c.insights, notes: [], about: [], checked: c.insights_checked }] : []),
          ...c.proposals.map((p) => ({ slot: `proposals.${p.id}`, heading: p.title, sentences: p.basis, notes: [{ name: "할 일", text: p.work }, { name: "쓰임", text: p.use }], about: [], checked: p.checked })),
          ...(c.implications?.rows ?? []).map((r) => ({ slot: `implications.${r.id}`, heading: r.title, sentences: r.facts.map((f) => f.text), notes: [{ name: "뜻하는 바", text: r.reading }], about: [], checked: r.checked })),
        ]
      : []),
  ];
  // 아직 쓰지 않은 것은 읽을 것이 없다
  return all.filter((x) => [x.heading, ...x.sentences.map((s) => s.text)].some(Boolean));
}
export const isWeekly = (c: Content) => c.kind === "weekly";
