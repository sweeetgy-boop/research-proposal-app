/** 시험 자료 — 모두 지어낸 것이다. 꼴은 계약(K2_CONTRACT 1~9)과 같고 타입이 어긋나면 typecheck 가 막는다. */
import type { About, Block, CheckResult, Job, Outline, OwnView, Paragraph, ReadView, SourcePiece } from "./api";

export const ID = "d-aaaaaaaaaaaa";
export const PROJECT = "p-aaaaaaaaaaaa";
const limits = { max_sources: 12, max_file_bytes: 50 * 1024 * 1024, max_total_bytes: 200 * 1024 * 1024 };
export const ABOUT: About = { about: "별지 제6호 연구완료보고서와 다른 문서라는 서버의 설명", formats: ["hwpx", "docx"], limits };
const ref = (source: string, block: string, page: number | null, heading: string | null = null) => ({ source, block, page, heading });
const para = (id: string, text: string, more: Partial<Paragraph> = {}): Paragraph => ({ kind: "paragraph", id, text, bold: [], refs: [], quote: false, origin: "ai", needs: [], checks: [], ...more });

const blocks: Block[] = [
  para("p1", "막힘은 {{표:t1}} 와 {{그림:gone}} 에 보인다.", { refs: [ref("src1", "b0003", 4)], bold: ["막힘"] }),
  para("p2", "기록집의 구절", { quote: true, refs: [ref("src2", "b0002", null, "점검 방법")] }),
  para("p3", "", { needs: ["number:n1"] }),
  {
    kind: "table",
    origin: "user",
    id: "t1",
    title: "막힘 건수",
    notes: ["지어낸 값"],
    refs: [ref("src1", "b0005", 6)],
    rows: [
      [{ text: "연도", rowspan: 1, colspan: 2, header: true, align: "center" }],
      [
        { text: "2031", rowspan: 1, colspan: 1, header: false, align: "left" },
        { text: "12", rowspan: 1, colspan: 1, header: false, align: "right" },
      ],
    ],
  },
  { kind: "figure", origin: "source", id: "f1", title: "추이", notes: [], refs: [], image: "abc", width_mm: 10, height_mm: 10 },
];

const front = {
  title: "지어낸 점검 연구", title_en: "", period: "", year: "", department: "", publisher: "", publish_date: "", printer: "",
  registration_no: "", classification_no: "", submit_date: "", organization: "", bibliographic: { pages: "31" },
  researchers: [{ role: "연구책임자", rank: "", name: "가나다", affiliation: "지어낸 부서" }], advisors: [], participation: [],
};

const base: Omit<ReadView, "shared" | "editable"> = {
  doc_id: ID,
  version: 5,
  title: "지어낸 점검 연구",
  kind_label: "연구보고서(최종보고서)",
  updated_at: "2031-01-01T00:00:00+00:00",
  report: {
    report_kind: "final",
    field: "technology",
    front,
    front_refs: {},
    summary: { title: [], purpose: [para("sm1", "요약의 목적")], content: [], result: [], period: [] },
    chapters: [
      { id: "c1", title: "서론", status: "written", sections: [{ id: "s1", title: "목적", level: 1, blocks }] },
      { id: "c2", title: "결론", status: "failed", sections: [{ id: "s2", title: "요약", level: 1, blocks: [] }] },
    ],
    practical: [],
    references: [
      { id: "r1", text: "나중 책", source_id: "src2", lang: "ko" },
      { id: "r2", text: "먼저 책", source_id: "src1", lang: "ko" },
    ],
    appendices: [],
  },
  numbers: [
    { id: "c1", number: "제1장", heading: "제1장 서론", caption: "", inline: "" },
    { id: "s1", number: "1.", heading: "1. 목적", caption: "", inline: "" },
    { id: "c2", number: "제2장", heading: "제2장 결론", caption: "", inline: "" },
    { id: "s2", number: "1.", heading: "1. 요약", caption: "", inline: "" },
    { id: "t1", number: "1-1", heading: "", caption: "<표 1-1> 막힘 건수", inline: "<표 1-1>" },
    { id: "f1", number: "1-1", heading: "", caption: "[그림 1-1] 추이", inline: "[그림 1-1]" },
    { id: "r2", number: "1.", text: "먼저 책" },
    { id: "r1", number: "2.", text: "나중 책" },
  ],
  notes: [
    { id: "p1", text: "[1, 4쪽]" },
    { id: "p2", text: "[2, '점검 방법']" },
    { id: "t1", text: "[1, 6쪽]" },
  ],
  labels: { front: { title: "과제명", period: "연구기간", researchers: "연구진" }, summary: { purpose: "연구목적", result: "연구결과" }, bibliographic: { pages: "4. 면수" } },
};

export const SHARED: ReadView = { ...base, shared: true, editable: false };
export const OWN: OwnView = {
  ...base,
  shared: false,
  editable: true,
  project_id: PROJECT,
  broken: [{ paragraph: "p1", word: "그림" }],
  sources: [
    { id: "src1", name: "가.hwpx", title: "첫째 자료", format: "hwpx", pages: 32, size: 10, blocks: 9, tables: 2, figures: 1, issues: ["그림 1개를 옮기지 못했습니다."] },
    { id: "src2", name: "나.docx", title: "둘째 자료", format: "docx", pages: null, size: 10, blocks: 9, tables: 0, figures: 0, issues: [] },
  ],
  outline_ready: true,
  number_conflicts: [
    {
      id: "n1", item: "막힘 건수", sure: false, chosen: null, applied: false, hidden: false, cleared: false,
      sides: [
        { value: "12건", note: "[1, 4쪽]", refs: [ref("src1", "b0003", 4)] },
        { value: "15건", note: "[2, 9쪽]", refs: [ref("src2", "b0009", 9)] },
      ],
    },
  ],
  numbers_pending: 0,
  checks_pending: 0,
  displaced: [],
  missing: [
    { kind: "figure", name: "흐린 그림", reason: "그림 파일이 없습니다.", where: "s1", source: "src1", block: "b0007" },
    { kind: "chapter", name: "결론", reason: "AI 응답을 받지 못했습니다.", where: "s2", source: null, block: null },
  ],
  found: [
    { id: "f-1", key: "period", label: "연구기간", value: "2031.1 ~ 2031.12", role: "", ref: ref("src1", "b0001", 1), note: "[1, 1쪽]" },
    { id: "f-2", key: "period", label: "연구기간", value: "2030.1 ~ 2031.12", role: "", ref: ref("src2", "b0001", 1), note: "[2, 1쪽]" },
  ],
  limits,
};
export const FRESH: OwnView = {
  ...OWN,
  version: 1,
  report: { ...OWN.report, chapters: [], references: [], summary: { title: [], purpose: [], content: [], result: [], period: [] } },
  numbers: [], notes: [], broken: [], sources: [], outline_ready: false, number_conflicts: [], missing: [], found: [],
};

const unit = (id: string, title: string, objects: string[] = []) => ({ id, source: "src1", title, level: 1, path: ["본론"], chars: 100, role: "body" as const, page: 3, objects });
export const OUTLINE: Outline = {
  version: 2,
  plan: {
    chapters: [
      { id: "c1", title: "서론", role: "intro", sections: [{ id: "s1", title: "목적", level: 1, units: ["u1"], objects: [] }] },
      { id: "c2", title: "원인", role: "body", sections: [{ id: "s2", title: "분석", level: 1, units: ["u2"], objects: [] }, { id: "s3", title: "대책", level: 1, units: [], objects: [] }] },
      { id: "c3", title: "결론", role: "conclusion", sections: [{ id: "s4", title: "요약", level: 1, units: [], objects: [] }] },
    ],
    appendices: [{ id: "a1", title: "점검표", units: ["u4"] }],
    practical: [],
    by: "ai",
    note: "",
  },
  units: [unit("u1", "배경"), unit("u2", "막힘 원인", ["o1"]), unit("u3", "남은 글", ["o2"]), unit("u4", "점검표 원본")],
  objects: [
    { id: "o1", kind: "table", title: "원인 표", page: 8 },
    { id: "o2", kind: "figure", title: "남은 그림", page: 9 },
  ],
  unused_units: ["u3"],
  unused_objects: ["o2"],
};

export const job = (more: Partial<Job> = {}): Job => ({
  id: "j1", kind: "write", status: "running", chapters: ["c1", "c2"], done: ["c1"], skipped: [], failed: [], current: "c2", step: 1, steps: 4, calls: 3, message: "",
  started_at: "", updated_at: "", progress: { done: 1, total: 2, percent: 47 }, ...more,
});
export const CHECK: CheckResult = {
  paragraphs: 3,
  unsourced: [{ paragraph: "p1", where: "s1", text: "출처가 없는 글" }],
  copied: [],
  unsourced_count: 7,
  copied_count: 0,
};
export const PIECE: SourcePiece = {
  source: { id: "src1", name: "가.hwpx", title: "첫째 자료" },
  block: { id: "b0003", kind: "paragraph", text: "원문의 구절", level: null, marker: "", page: 4, page_end: 4, path: ["본론"], table: null, figure: null, label: null, caption: null, targets: [] },
};
