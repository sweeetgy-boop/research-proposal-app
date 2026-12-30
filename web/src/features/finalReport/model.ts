/** 연구보고서 화면의 순수 함수 — 코드의 화면 이름과 목차를 옮기는 손놀림(보낼 꼴)뿐이다.
 *  번호·진행률·불일치·출처·목차의 규칙은 서버가 정한다(ADR 0137) — 여기서 셈하거나 판정하지 않는다. */
import type { Block, Check, Job, Missing, NumberRow, Outline, OwnView, Paragraph, Plan, PlanSection, ReferenceRow, Report, ReportView, SourceEntry, TitleNotice, Unit } from "./api";

export const KIND = "final_report";
export const STAFF_ONLY = "사번 계정에서 쓸 수 있습니다.";

export const JOB_LABEL: Record<Job["status"], string> = {
  queued: "차례를 기다리는 중",
  running: "쓰는 중",
  stopping: "멈추는 중",
  done: "끝났습니다",
  stopped: "멈췄습니다",
  failed: "끝까지 쓰지 못했습니다",
  interrupted: "중단됐습니다",
};
export const RESUMABLE: Job["status"][] = ["stopped", "failed", "interrupted"];

export const CHAPTER_LABEL: Record<Report["chapters"][number]["status"], string> = {
  planned: "쓰기 전",
  writing: "쓰는 중",
  written: "다 씀",
  failed: "쓰지 못함",
};

export const MISSING_LABEL: Record<Missing["kind"], string> = {
  table: "표",
  figure: "그림",
  sentence: "문장",
  text: "글·자료",
  chapter: "장",
};

const MISSING_ORDER: Missing["kind"][] = ["chapter", "text", "sentence", "table", "figure"];
/** 옮기지 못한 것을 종류마다 — 빈 종류는 뺀다 */
export const missingGroups = (items: Missing[]): [Missing["kind"], Missing[]][] =>
  MISSING_ORDER.map((kind): [Missing["kind"], Missing[]] => [kind, items.filter((m) => m.kind === kind)]).filter(([, list]) => list.length > 0);

/** 자료의 화면 이름 — 같은 이름의 파일이 둘이면 몇 번째인지 붙인다 */
export function sourceNames(sources: Pick<SourceEntry, "id" | "name">[]): Map<string, string> {
  return new Map(
    sources.map((s, i) => {
      const same = sources.filter((x) => x.name === s.name);
      return [s.id, same.length > 1 ? `${s.name} (${sources.slice(0, i + 1).filter((x) => x.name === s.name).length}번째)` : s.name];
    }),
  );
}

/** 문단이 기다리는 것 — 고를 숫자, 사람의 손, 그 밖(모르는 값) */
export function needsOf(p: Pick<Paragraph, "needs">): { numbers: string[]; number: boolean; hand: boolean; other: boolean } {
  const numbers = p.needs.filter((n) => n.startsWith("number:")).map((n) => n.slice(7));
  // 읽기만 하는 사람에게는 번호 없이 "number" 로만 온다
  const number = numbers.length > 0 || p.needs.includes("number");
  return { numbers, number, hand: p.needs.includes("hand"), other: p.needs.some((n) => n !== "hand" && n !== "number" && !n.startsWith("number:")) };
}

/** 장 하나의 상태 글 — 도는 작업이 말한 것이 먼저, 없으면 문서에 적힌 상태 */
export function chapterState(id: string, saved: Report["chapters"][number]["status"], job: Job | null, active: boolean): string {
  if (job?.kind === "write") {
    if (active && job.current === id) return "쓰는 중";
    if (job.failed.includes(id)) return "쓰지 못함";
    if (job.skipped.includes(id)) return "직접 고친 글이 있어 그대로 둠";
    if (active && job.chapters.includes(id) && !job.done.includes(id)) return "기다리는 중";
  }
  return CHAPTER_LABEL[saved];
}

// ── 서버가 준 번호 찾기 ─────────────────────────────────────
export type Names = ReadonlyMap<string, NumberRow>;
export const namesOf = (view: Pick<ReportView, "numbers">): Names => new Map(view.numbers.flatMap((n) => ("text" in n ? [] : [[n.id, n] as const])));
/** 참고문헌 — 번호도 차례도 서버의 것. 공유 응답의 id 는 저장된 번호와 달라 본문의 목록과 잇지 않는다 */
export const referencesOf = (view: Pick<ReportView, "numbers">): ReferenceRow[] => view.numbers.filter((n) => "text" in n);

const POINTER = /\{\{\s*(표|그림)\s*:\s*([a-z][a-z0-9_-]{0,39})\s*\}\}/g;
/** 글 속의 표·그림 자리에 서버가 매긴 번호를 넣는다. 가리킨 것이 없어졌으면 번호를 지어내지 않는다 */
export function withNumbers(text: string, names: Names): string {
  return text.replace(POINTER, (_, word: string, id: string) => names.get(id)?.inline || `(지워진 ${word})`);
}

/** 절·요약문 칸의 화면 이름 */
export function placeName(where: string, view: ReportView, names: Names): string {
  const heading = names.get(where)?.heading;
  if (heading) return heading;
  if (where.startsWith("summary.")) return `요약문 — ${view.labels.summary[where.slice(8)] ?? ""}`;
  if (where === "practical") return "실용화 추진제안서";
  return "";
}

/** 고르지 않은 숫자가 남은 제목의 화면 이름 */
export function titleName(id: string, view: ReportView, names: Names): string {
  return id === "front" ? `표지 제목 — ${view.report.front.title}` : placeName(id, view, names) || "제목";
}
export const titleNote = (t: Pick<TitleNotice, "value" | "chosen">): string => [t.value && `남은 값 ${t.value}`, t.chosen && `고른 값 ${t.chosen}`].filter(Boolean).join(" · ");
/** 표·그림의 화면 이름 */
export const objectName = (id: string, names: Names): string => names.get(id)?.caption || "이름 없는 표·그림";

// ── 본문 나누기 ─────────────────────────────────────────────
export type PartId = string;
export interface Part {
  id: PartId;
  title: string;
}
export function partsOf(view: ReportView, names: Names): Part[] {
  const r = view.report;
  return [
    { id: "front", title: "표지와 제출문" },
    { id: "summary", title: "요약문" },
    ...r.chapters.map((c) => ({ id: c.id, title: names.get(c.id)?.heading || c.title })),
    ...(r.practical.length ? [{ id: "practical", title: "실용화 추진제안서" }] : []),
    ...(referencesOf(view).length ? [{ id: "references", title: "참고문헌" }] : []),
    ...r.appendices.map((a) => ({ id: a.id, title: names.get(a.id)?.heading || a.title })),
  ];
}

/** 문단·절이 든 부분 — [자리로 가기]에 쓴다 */
export function partWith(report: Report, id: string): PartId | null {
  const has = (blocks: Block[]) => blocks.some((b) => b.id === id);
  if (id === "front") return "front";
  if (id.startsWith("summary.") || Object.values(report.summary).some(has)) return "summary";
  if (id === "practical" || has(report.practical)) return "practical";
  const chapter = report.chapters.find((c) => c.id === id || c.sections.some((s) => s.id === id || has(s.blocks)));
  return (chapter ?? report.appendices.find((a) => a.id === id || has(a.blocks)))?.id ?? null;
}

// ── 원문과 견주어 볼 문장 ───────────────────────────────────
export interface Piece {
  text: string;
  bold: string[];
  check: Check | null;
}
/** 문단을 견주어 볼 문장과 나머지로 나눈다. 이어 붙이면 원래 글과 같다. 굵은 구절은 처음 나온 자리의 조각에만 준다 */
export function piecesOf(p: Pick<Paragraph, "text" | "bold" | "checks">): Piece[] {
  const spans = p.checks
    .map((check) => ({ check, from: check.text ? p.text.indexOf(check.text) : -1 }))
    .filter((s) => s.from >= 0)
    .sort((a, b) => a.from - b.from);
  const out: Piece[] = [];
  let pos = 0;
  const push = (to: number, check: Check | null) => {
    if (to <= pos) return;
    const from = pos;
    out.push({ text: p.text.slice(from, to), bold: p.bold.filter((b) => p.text.indexOf(b) >= from && p.text.indexOf(b) < to), check });
    pos = to;
  };
  for (const { check, from } of spans) {
    if (from < pos) continue;
    push(from, null);
    push(from + check.text.length, check);
  }
  push(p.text.length, null);
  return out;
}

type Json = unknown;
/** [확인했습니다] — 그 문단의 표시 하나만 뺀 내용. 나머지는 받은 그대로 돌려보낸다 */
export function withoutCheck(report: Report, paragraph: string, check: Check): Report {
  const walk = (node: Json): Json => {
    if (Array.isArray(node)) return node.map(walk);
    if (!node || typeof node !== "object") return node;
    const row = node as Record<string, Json>;
    if (row.kind === "paragraph" && row.id === paragraph) return { ...row, checks: (row.checks as Check[]).filter((c) => c.text !== check.text || c.reason !== check.reason) };
    return Object.fromEntries(Object.entries(row).map(([k, v]) => [k, walk(v)]));
  };
  return walk(report) as Report;
}

/** 읽는 차례로 처음 나오는 견주어 볼 문단 — [그 문장으로 가기]에 쓴다 */
/** 편집 화면에서 제목이 있는 자리 (`?at=`) */
export const titlePlace = (id: string): string => (id === "front" ? "front.title" : id);
/** 그 부분에서 처음 고칠 자리 — 장은 첫 절부터(서론·결론의 제목은 고칠 수 없다) */
export function partPlace(id: string, view: ReportView): string {
  if (id === "references") return referencesOf(view)[0]?.id ?? "references";
  return view.report.chapters.find((c) => c.id === id)?.sections[0]?.id ?? titlePlace(id);
}

export function firstChecked(report: Report): string | null {
  const blocks: Block[] = [
    ...Object.values(report.summary).flat(),
    ...report.chapters.flatMap((c) => c.sections.flatMap((s) => s.blocks)),
    ...report.practical,
    ...report.appendices.flatMap((a) => a.blocks),
  ];
  return blocks.find((b) => b.kind === "paragraph" && b.checks.length > 0)?.id ?? null;
}

// ── 목차 고치기 ─────────────────────────────────────────────
type Keyed<T> = T & { key: string };
export type DraftSection = Keyed<PlanSection>;
export type DraftChapter = Keyed<Omit<Plan["chapters"][number], "sections"> & { sections: DraftSection[] }>;
export type DraftAppendix = Keyed<Plan["appendices"][number]>;
export interface Draft {
  chapters: DraftChapter[];
  appendices: DraftAppendix[];
  practical: string[];
  /** 어디에도 두지 않은 자료 */
  unused: string[];
}
/** 자료를 둘 자리 — 절·부록의 key, 실용화 추진제안서, 쓰지 않음 */
export const PRACTICAL = "practical";
export const UNUSED = "unused";

let made = 0;
const newKey = () => `new-${(made += 1)}`;

export function draftOf(outline: Outline): Draft | null {
  const { plan } = outline;
  if (!plan) return null;
  return {
    chapters: plan.chapters.map((c) => ({ ...c, key: c.id, sections: c.sections.map((s) => ({ ...s, key: s.id })) })),
    appendices: plan.appendices.map((a) => ({ ...a, key: a.id })),
    practical: plan.practical,
    unused: outline.unused_units,
  };
}

export function planOf(draft: Draft): Plan {
  /** 화면에서만 쓰는 key 를 뗀다 */
  const bare = <T extends { key: string }>(item: T): Omit<T, "key"> => {
    const { key, ...rest } = item;
    void key;
    return rest;
  };
  return {
    chapters: draft.chapters.map((c) => ({ ...bare(c), sections: c.sections.map(bare) })),
    appendices: draft.appendices.map(bare),
    practical: draft.practical,
    by: "user",
    note: "",
  };
}

export function moved<T>(list: T[], from: number, step: -1 | 1): T[] {
  const to = from + step;
  if (to < 0 || to >= list.length) return list;
  const out = [...list];
  [out[from], out[to]] = [out[to]!, out[from]!];
  return out;
}

const emptySection = (): DraftSection => ({ key: newKey(), id: "", title: "", level: 1, units: [], objects: [] });

/** 결론 앞에 새 장 */
export function addChapter(draft: Draft): Draft {
  const chapter: DraftChapter = { key: newKey(), id: "", title: "", role: "body", sections: [emptySection()] };
  const end = draft.chapters.findIndex((c) => c.role === "conclusion");
  const spot = end < 0 ? draft.chapters.length : end;
  return { ...draft, chapters: [...draft.chapters.slice(0, spot), chapter, ...draft.chapters.slice(spot)] };
}

export function editChapter(draft: Draft, key: string, change: (c: DraftChapter) => DraftChapter): Draft {
  return { ...draft, chapters: draft.chapters.map((c) => (c.key === key ? change(c) : c)) };
}
export const addSection = (draft: Draft, chapter: string): Draft => editChapter(draft, chapter, (c) => ({ ...c, sections: [...c.sections, emptySection()] }));
export function editSection(draft: Draft, key: string, change: Partial<PlanSection>): Draft {
  return { ...draft, chapters: draft.chapters.map((c) => ({ ...c, sections: c.sections.map((s) => (s.key === key ? { ...s, ...change } : s)) })) };
}

/** 장·절·부록을 뺀다 — 거기 있던 자료는 말없이 사라지지 않고 "쓰지 않는 자료"로 간다 */
export function removeSpot(draft: Draft, key: string): Draft {
  const freed: string[] = [];
  const keep = <T extends { key: string }>(list: T[], units: (item: T) => string[]) =>
    list.filter((item) => {
      if (item.key !== key) return true;
      freed.push(...units(item));
      return false;
    });
  const chapters = keep(draft.chapters, (c) => c.sections.flatMap((s) => s.units)).map((c) => ({ ...c, sections: keep(c.sections, (s) => s.units) }));
  const appendices = keep(draft.appendices, (a) => a.units);
  return { ...draft, chapters, appendices, unused: [...draft.unused, ...freed] };
}

/** 자료 하나를 다른 자리로. 이미 있는 자리면 그대로 */
export function placeUnit(draft: Draft, unit: string, to: string): Draft {
  if (spotOfUnit(draft, unit) === to) return draft;
  const put = (list: string[], here: boolean) => [...list.filter((u) => u !== unit), ...(here ? [unit] : [])];
  return {
    chapters: draft.chapters.map((c) => ({ ...c, sections: c.sections.map((s) => ({ ...s, units: put(s.units, s.key === to) })) })),
    appendices: draft.appendices.map((a) => ({ ...a, units: put(a.units, a.key === to) })),
    practical: put(draft.practical, to === PRACTICAL),
    unused: put(draft.unused, to === UNUSED),
  };
}
/** 표·그림을 어느 절에 따로 둔다. to 가 null 이면 원래 자료를 따라간다 */
export function placeObject(draft: Draft, object: string, to: string | null): Draft {
  return {
    ...draft,
    chapters: draft.chapters.map((c) => ({
      ...c,
      sections: c.sections.map((s) => ({ ...s, objects: [...s.objects.filter((o) => o !== object), ...(s.key === to ? [object] : [])] })),
    })),
  };
}

const sectionsOf = (draft: Draft) => draft.chapters.flatMap((c) => c.sections);
export function spotOfUnit(draft: Draft, unit: string): string | null {
  if (draft.practical.includes(unit)) return PRACTICAL;
  if (draft.unused.includes(unit)) return UNUSED;
  return [...sectionsOf(draft), ...draft.appendices].find((s) => s.units.includes(unit))?.key ?? null;
}
export const spotOfObject = (draft: Draft, object: string): string | null => sectionsOf(draft).find((s) => s.objects.includes(object))?.key ?? null;

/** 서버가 쓰이지 않는다고 한 표·그림 가운데 그 뒤로도 자리를 주지 않은 것. 쓰지 않는 자료에 든 것은 그 자료 밑에 보인다 */
export function looseObjects(draft: Draft, outline: Outline): string[] {
  const owner = new Map(outline.units.flatMap((u: Unit) => u.objects.map((o) => [o, u.id] as const)));
  return outline.unused_objects.filter((o) => {
    const unit = owner.get(o);
    return spotOfObject(draft, o) === null && (unit === undefined || spotOfUnit(draft, unit) === null);
  });
}

export const sameOutline = (a: Outline, b: Outline): boolean =>
  JSON.stringify([a.plan, a.units, a.unused_units, a.unused_objects]) === JSON.stringify([b.plan, b.units, b.unused_units, b.unused_objects]);

const skeleton = (plan: Plan) => JSON.stringify([plan.chapters.map((c) => [c.id, c.title, c.role, c.sections.map((s) => [s.id, s.title, s.level])]), plan.appendices.map((a) => [a.id, a.title])]);
/** 자료만 달라졌는지 — 그러면 고치던 목차를 새 자료에 맞춰 이어 쓴다. 장·절이 달라졌으면 사람에게 묻는다 */
export const onlySourcesChanged = (base: Outline, latest: Outline): boolean =>
  !latest.plan || (!!base.plan && skeleton(base.plan) === skeleton(latest.plan) && JSON.stringify(base.units.map((u) => u.id)) !== JSON.stringify(latest.units.map((u) => u.id)));

/** 고치던 목차를 지금 자료에 맞춘다 — 없어진 자료는 빼고, 새 자료는 "어디에도 들어가지 않은 자료"에 둔다 */
export function follow(draft: Draft, latest: Outline): Draft {
  const units = new Set(latest.units.map((u) => u.id));
  const objects = new Set(latest.objects.map((o) => o.id));
  const known = (list: string[]) => list.filter((u) => units.has(u));
  return {
    chapters: draft.chapters.map((c) => ({ ...c, sections: c.sections.map((s) => ({ ...s, units: known(s.units), objects: s.objects.filter((o) => objects.has(o)) })) })),
    appendices: draft.appendices.map((a) => ({ ...a, units: known(a.units) })),
    practical: known(draft.practical),
    unused: [...known(draft.unused), ...latest.units.map((u) => u.id).filter((u) => spotOfUnit(draft, u) === null)],
  };
}

/** 확정하지 않은 제안인지 — 확정한 목차에는 서버가 사람이 정했다고 적는다 */
export const isProposal = (outline: Outline | undefined): boolean => !!outline?.plan && outline.plan.by !== "user";

export const hasText = (view: OwnView): boolean => view.report.chapters.some((c) => c.sections.some((s) => s.blocks.length > 0));
export const megabytes = (bytes: number): string => `${Math.floor(bytes / 1024 / 1024)}MB`;
