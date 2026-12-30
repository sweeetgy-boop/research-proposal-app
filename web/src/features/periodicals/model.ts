/** 화면의 낱말과 글 합치기. 무엇이 맞고 틀린지는 서버가 정한다 — 여기서 다시 셈하지 않는다. */
import type { About, Content, Item, Job, Kind, LaneResult, MakeIssue, Measure, NewsRow, Sentence, StepKey } from "./api";

export const JOB_NAME: Record<Job["kind"], string> = {
  find: "자료 찾기",
  plan: "핵심과 심층 주제 고르기",
  write: "글과 도해 초안 쓰기",
  topics: "표지 주제 찾기",
  paint: "표지 그림 그리기",
};
export const JOB_STATUS: Record<Job["status"], string> = {
  running: "하는 중입니다",
  stopping: "멈추는 중입니다",
  done: "끝났습니다",
  failed: "끝내지 못했습니다",
  stopped: "멈췄습니다",
  interrupted: "도중에 끊겼습니다. 다시 눌러 주십시오",
};
const WHY: Record<LaneResult["failed"][number]["reason"], string> = {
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
  ...new Set(lane.failed.map((f) => `${sourceName(about, f.source)} — ${WHY[f.reason]}`)),
];
/** 갈래 하나의 결과 한 줄 */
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
export const usd = (n: number): string => `$${n.toFixed(2)}`;

/** 그 소식에서 확인된 수 — 조건까지 */
export const factsLine = (item: Item, about: About): string =>
  item.facts
    .map((f) => {
      const said = f.conditions.map((c) => labelOf(about.conditions, c)).filter(Boolean);
      return said.length ? `${f.text}(${said.join("·")})` : f.text;
    })
    .join(", ");

/** 문제의 자리 → 고칠 수 있는 단계 */
export function stepOfSlot(slot: string, code: string): StepKey {
  if (code === "no_picks") return "pick";
  if (slot.startsWith("cover.")) return "cover";
  return "edit";
}
export const slotId = (slot: string) => `slot-${slot.replace(/[^\w-]/g, "_")}`;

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
/** 내가 쓰던 글(mine)에 그사이 저장된 글(theirs)을 얹는다. `clean` 은 고치기 전의 내 글, `base` 는 그때 저장돼 있던 글.
 *  내가 고치지 않은 자리만 저장된 글로 바꾼다 — 쓰고 있는 칸은 건드리지 않는다. 둘 다 고친 자리는 내 글을 두고 알린다. */
export function merge<T>(clean: T, mine: T, base: T, theirs: T, path: string[] = [], clashes: Clash[] = []): { merged: T; clashes: Clash[] } {
  if (same(theirs, base) || same(mine, theirs)) return { merged: mine, clashes };
  if (same(mine, clean)) return { merged: theirs, clashes };
  const all = [clean, mine, base, theirs] as Json[];
  const lists = all.every(Array.isArray);
  const deep = lists ? new Set((all as Json[][]).map((x) => x.length)).size === 1 : all.every((x) => x && typeof x === "object" && !Array.isArray(x));
  if (!deep) {
    clashes.push({ path, theirs });
    return { merged: mine, clashes };
  }
  const [c, m, b, t] = all as [Obj, Obj, Obj, Obj];
  const keys = [...new Set([...Object.keys(m), ...Object.keys(t)])];
  const out = keys.map((k) => [k, merge(c[k], m[k], b[k], t[k], [...path, k], clashes).merged] as const);
  return { merged: (lists ? out.map(([, v]) => v) : Object.fromEntries(out)) as T, clashes };
}
export function setAt<T>(root: T, path: string[], value: Json): T {
  const [head, ...rest] = path;
  if (head === undefined) return value as T;
  const copy = (Array.isArray(root) ? [...root] : { ...root }) as Record<string, Json>;
  copy[head] = setAt(copy[head], rest, value);
  return copy as T;
}
/** 비신뢰 값에서 글만 — 겹친 자리의 저장된 글을 보일 때 */
export function textsIn(value: Json): string {
  if (typeof value === "string") return value;
  if (!value || typeof value !== "object") return "";
  if (Array.isArray(value)) return value.map(textsIn).filter(Boolean).join(" ");
  const v = value as Record<string, Json>;
  return ["title", "label", "name", "text", "value", "unit", "word", "body", "sentences", "basis", "work", "use", "lines"].map((k) => textsIn(v[k])).filter(Boolean).join(" ");
}

export const pickedItems = (issue: MakeIssue): Item[] => {
  const by = new Map(issue.items.map((i) => [i.id, i]));
  return issue.picks.flatMap((id) => by.get(id) ?? []);
};
export const isWeekly = (c: Content) => c.kind === "weekly";
