/** 현황 사진 — 격자·이름표·칸 비율·자르기·번호 (ADR 0086, 계약 docs/contracts/site-photos.md 1·8.1·9.3절).
 *  src/rra/domain/rules/photos.py 와 같은 계산이다. ① 에서는 서버 없이 미리보기를 그려야 해서 여기에 그대로 둔다.
 *  두 쪽이 어긋나지 않게 tests/fixtures/photos/layout_cases.json(규칙의 출력)을 model.test.ts 가 읽어 같은 값이 나오는지 본다.
 *  반올림은 파이썬 round(짝수 쪽으로)와 같게 pyRound 를 쓴다 — Math.round 와 .5 에서 갈린다. */
import { isApiError } from "@/api/client";
import type {
  Photo,
  PhotoGroup,
  PhotoGroupIn,
  PhotoGroupKind,
} from "@/api/types-photos";
import { SECTION_TITLES } from "@/lib/sections";

export const MAX_PER_KIND: Record<PhotoGroupKind, number> = {
  side: 4,
  sequence: 6,
};
export const MAX_PHOTOS_TOTAL = 8;
export const MAX_ROW = 3;
export const MAX_CAPTION = 120;
export const MAX_LABEL = 20;
export const MAX_NOTE = 15;
export const KIND_LABEL: Record<PhotoGroupKind, string> = {
  side: "나란히",
  sequence: "순서",
};

export const SINGLE_SHARE = 0.7;
export const GAP_SHARE = 0.02;
export const ARROW_SHARE = 0.05;
export const ARROW = "→";
export const ASPECTS: readonly number[] = [16 / 9, 3 / 2, 4 / 3, 1.0, 3 / 4];
export const DEFAULT_ASPECT = 4 / 3;
export const MIN_ASPECT = 3 / 4;
export const MAX_ASPECT = 16 / 9;

/** 사진을 넣을 수 있는 항목·기본 항목 (config/photos.yaml 기본값 — 화면은 GET /v1/photos/config 값을 먼저 쓴다) */
export const PHOTO_SECTIONS = [
  "tech_importance",
  "objective",
  "method",
  "expected_management",
  "expected_technology",
  "expected_standing",
] as const;
export const DEFAULT_SECTION = "tech_importance";
/** 문서의 항목 순서 (양식 순서 = lib/sections SECTION_TITLES 순서) */
export const SECTION_ORDER: readonly string[] = Object.keys(SECTION_TITLES);

/** 파이썬 round(x) — 정확히 .5 이면 짝수 쪽으로 */
export function pyRound(x: number): number {
  const floor = Math.floor(x);
  const diff = x - floor;
  if (diff === 0.5) return floor % 2 === 0 ? floor : floor + 1;
  return Math.round(x);
}

/** 파이썬 round(x, 6) 과 같은 자리에서 자른 값 (비교·동점 판정용) */
const round6 = (x: number) => Math.round(x * 1e6) / 1e6;

// ── 이름표 ────────────────────────────────────────────────
const SIDE_MARKS = "가나다라";

/** 머리 기호 — 나란히 (가)(나)(다)(라), 순서 ①②③④⑤⑥ */
export function mark(kind: PhotoGroupKind, index: number): string {
  if (index < 0 || index >= MAX_PER_KIND[kind])
    throw new Error("이름표 순번이 범위를 벗어났습니다.");
  return kind === "side"
    ? `(${SIDE_MARKS[index]})`
    : String.fromCodePoint(0x2460 + index);
}

type LabelGroup = Pick<PhotoGroup, "kind"> & {
  photos: Pick<Photo, "label" | "note">[];
};

/** 사진 아래 이름표 한 줄. 나란히 1장에 이름이 없으면 빈 글(이름표 줄 없음). 덧붙임은 순서형에서만 보인다 */
export function labelText(group: LabelGroup, index: number): string {
  const photo = group.photos[index]!;
  const head = mark(group.kind, index);
  const label = (photo.label ?? "").trim();
  if (group.kind === "side") {
    if (group.photos.length === 1 && !label) return "";
    return `${head} ${label}`.trim();
  }
  const text = `${head} ${label}`.trim();
  const note = (photo.note ?? "").trim();
  return note ? `${text} · ${note}` : text;
}

export function hasLabels(group: LabelGroup): boolean {
  return group.photos.some((_p, i) => labelText(group, i) !== "");
}

/** 유형을 바꿀 수 없는 사유 (없으면 null) — 사진 수가 새 유형의 상한을 넘을 때 */
export function switchBlocked(
  group: Pick<PhotoGroup, "photos">,
  kind: PhotoGroupKind,
): string | null {
  const limit = MAX_PER_KIND[kind];
  if (group.photos.length <= limit) return null;
  return `'${KIND_LABEL[kind]}' 묶음은 사진 ${limit}장까지입니다 — 사진을 ${limit}장 이하로 줄인 뒤 바꿔 주세요.`;
}

/** 유형 바꾸기 — 사진·이름표 글·덧붙임은 그대로 남는다. 머리 기호만 유형에 따라 붙는다 */
export function switchKind<G extends PhotoGroup>(
  group: G,
  kind: PhotoGroupKind,
): G {
  const blocked = switchBlocked(group, kind);
  if (blocked) throw new Error(blocked);
  return { ...group, kind };
}

// ── 격자 ──────────────────────────────────────────────────
export type ColumnKind = "photo" | "gap" | "arrow";
export type CellKind = ColumnKind | "empty";

export interface GroupLayout {
  kind: PhotoGroupKind;
  count: number;
  rows: number[][];
  perRow: number;
  columns: [ColumnKind, number][];
  blockShare: number;
  photoShare: number;
  cells: [CellKind, number | null][][];
}

function rowsOf(kind: PhotoGroupKind, count: number): number[][] {
  const range = (a: number, b: number) =>
    Array.from({ length: b - a }, (_v, i) => a + i);
  if (kind === "side") {
    if (count === 4)
      return [
        [0, 1],
        [2, 3],
      ];
    return [range(0, count)];
  }
  if (count <= MAX_ROW) return [range(0, count)];
  const lines = Math.ceil(count / MAX_ROW);
  const first = Math.ceil(count / lines); // 4장 → 2+2, 5장 → 3+2, 6장 → 3+3
  const out: number[][] = [];
  for (let i = 0; i < count; i += first)
    out.push(range(i, Math.min(i + first, count)));
  return out;
}

/** 유형·장수 → 격자. 나란히: 1장 70% 가운데, 2장 좌우, 3장 한 줄, 4장 2×2. 순서: 한 줄 최대 3장 + 화살표, 넘으면 다음 줄 */
export function layout(kind: PhotoGroupKind, count: number): GroupLayout {
  if (!(kind in MAX_PER_KIND) || count < 1 || count > MAX_PER_KIND[kind])
    throw new Error("묶음 유형·사진 수가 범위를 벗어났습니다.");
  const rows = rowsOf(kind, count);
  const perRow = rows[0]!.length;
  const block = count === 1 ? SINGLE_SHARE : 1.0;
  const [sepKind, sep]: [ColumnKind, number] =
    kind === "side" ? ["gap", GAP_SHARE] : ["arrow", ARROW_SHARE];
  const carry = kind === "sequence" && rows.length > 1;
  const separators = perRow - 1 + (carry ? 1 : 0);
  const photo = (block - separators * sep) / perRow;
  const columns: [ColumnKind, number][] = [];
  for (let i = 0; i < perRow; i++) {
    columns.push(["photo", photo]);
    if (i < perRow - 1 || carry) columns.push([sepKind, sep]);
  }
  const cells = rows.map((row, r) => {
    const out: [CellKind, number | null][] = [];
    let slot = 0;
    for (const [ck] of columns) {
      if (ck === "photo") {
        out.push(slot < row.length ? ["photo", row[slot]!] : ["empty", null]);
        slot += 1;
      } else if (ck === "arrow") {
        const between = slot < row.length;
        const carryArrow =
          slot === row.length && row.length === perRow && r < rows.length - 1;
        out.push(between || carryArrow ? ["arrow", null] : ["empty", null]);
      } else {
        out.push(["gap", null]);
      }
    }
    return out;
  });
  return {
    kind,
    count,
    rows,
    perRow,
    columns,
    blockShare: block,
    photoShare: photo,
    cells,
  };
}

const aspectOf = (p: Pick<Photo, "width" | "height">): number | null =>
  p.width > 0 && p.height > 0 ? p.width / p.height : null;

function cropped(aspect: number, target: number): number {
  return 1 - (aspect > target ? target / aspect : aspect / target);
}

/** 묶음 칸의 가로÷세로 — 1장은 제 비율(3:4~16:9 로 자름), 여러 장은 가장 많이 잘리는 사진의 잘림이 가장 작은 후보 */
export function cellAspect(photos: Pick<Photo, "width" | "height">[]): number {
  const known = photos.map(aspectOf).filter((a): a is number => a !== null);
  if (known.length === 0) return DEFAULT_ASPECT;
  if (photos.length === 1)
    return Math.min(Math.max(known[0]!, MIN_ASPECT), MAX_ASPECT);
  let best = ASPECTS[0]!;
  let bestCost: [number, number, number] | null = null;
  for (const target of ASPECTS) {
    const cuts = known.map((a) => cropped(a, target));
    const cost: [number, number, number] = [
      round6(Math.max(...cuts)),
      round6(cuts.reduce((s, c) => s + c, 0)),
      -target,
    ];
    if (
      bestCost === null ||
      cost[0] < bestCost[0] ||
      (cost[0] === bestCost[0] &&
        (cost[1] < bestCost[1] ||
          (cost[1] === bestCost[1] && cost[2] < bestCost[2])))
    ) {
      best = target;
      bestCost = cost;
    }
  }
  return best;
}

/** 저장본(width×height)에서 칸 비율에 맞춰 보일 상자 (left, top, width, height) — CSS object-position 과 같은 뜻 */
export function cropBox(
  width: number,
  height: number,
  aspect: number,
  focusX = 0.5,
  focusY = 0.5,
): [number, number, number, number] {
  if (width <= 0 || height <= 0 || aspect <= 0)
    throw new Error("사진 크기를 알 수 없습니다.");
  const fx = Math.min(Math.max(focusX, 0), 1);
  const fy = Math.min(Math.max(focusY, 0), 1);
  if (width / height > aspect) {
    const w = Math.max(1, Math.min(width, pyRound(height * aspect)));
    return [pyRound((width - w) * fx), 0, w, height];
  }
  const h = Math.max(1, Math.min(height, pyRound(width / aspect)));
  return [0, pyRound((height - h) * fy), width, h];
}

export interface GroupSize {
  width: number;
  height: number;
  photoWidth: number;
  photoHeight: number;
  columnWidths: number[];
}

/** 격자 → 크기 (HWPX 와 같은 계산 — 화면은 비율만 쓰지만 공용 시험 표로 같은지 본다) */
export function measure(
  grid: GroupLayout,
  aspect: number,
  bodyWidth: number,
  scale = 1,
  labelHeight = 0,
  rowGap = 0,
): GroupSize {
  const widths = grid.columns.map(([, share]) =>
    pyRound(bodyWidth * share * scale),
  );
  const photoW = pyRound(bodyWidth * grid.photoShare * scale);
  const photoH = Math.max(1, pyRound(photoW / aspect));
  const lines = grid.rows.length;
  return {
    width: widths.reduce((s, w) => s + w, 0),
    height: lines * (photoH + labelHeight) + (lines - 1) * rowGap,
    photoWidth: photoW,
    photoHeight: photoH,
    columnWidths: widths,
  };
}

// ── 넣을 항목·번호 ────────────────────────────────────────
type Placed = Pick<PhotoGroup, "id" | "section" | "after">;

/** 넣을 항목을 비웠거나 넣을 수 없는 항목이면 기본 항목으로(위치는 항목 끝) */
export function resolve<G extends Placed>(
  groups: G[],
  allowed: readonly string[] = PHOTO_SECTIONS,
  fallback: string = DEFAULT_SECTION,
): G[] {
  return groups.map((g) =>
    g.section && allowed.includes(g.section)
      ? g
      : { ...g, section: fallback, after: null },
  );
}

/** 문서에 나오는 순서 — 항목 순서 → 항목 안 위치(끝이 가장 뒤) → 목록에 넣은 순서 */
export function ordered<G extends Placed>(
  groups: G[],
  sectionOrder: readonly string[] = SECTION_ORDER,
  fallback: string = DEFAULT_SECTION,
): G[] {
  const rank = new Map(sectionOrder.map((k, i) => [k, i]));
  const last = rank.size;
  return groups
    .map((g, i) => ({
      g,
      i,
      r: rank.get(g.section || fallback) ?? last,
      a: g.after === null || g.after === undefined ? Infinity : g.after,
    }))
    .sort((x, y) => x.r - y.r || x.a - y.a || x.i - y.i)
    .map((x) => x.g);
}

/** 묶음 id → "사진 n" 의 n */
export function numbering(
  groups: Placed[],
  sectionOrder: readonly string[] = SECTION_ORDER,
  fallback: string = DEFAULT_SECTION,
): Record<string, number> {
  const out: Record<string, number> = {};
  ordered(groups, sectionOrder, fallback).forEach(
    (g, i) => (out[g.id] = i + 1),
  );
  return out;
}

export function captionLine(number: number, caption: string): string {
  return `사진 ${number}. ${caption}`.trim();
}

/** 설명이 빈 묶음의 번호 (작은 것부터) */
export function missingCaptions(
  groups: PhotoGroup[],
  sectionOrder: readonly string[] = SECTION_ORDER,
): number[] {
  const n = numbering(groups, sectionOrder);
  return groups
    .filter((g) => !g.caption.trim())
    .map((g) => n[g.id]!)
    .sort((a, b) => a - b);
}

export const captionMissingMessage = (n: number) =>
  `사진 설명을 적어 주세요 (사진 ${n}).`;

export function totalPhotos(groups: { photos: unknown[] }[]): number {
  return groups.reduce((s, g) => s + g.photos.length, 0);
}

/** 이 묶음에 더 넣을 수 있는 장수 — 묶음 상한과 제안서 전체 8장 가운데 작은 쪽. others = 이 묶음을 뺀 나머지 묶음 */
export function slotsLeft(
  group: Pick<PhotoGroup, "kind" | "photos">,
  others: { photos: unknown[] }[],
  maxTotal = MAX_PHOTOS_TOTAL,
): number {
  const inGroup = MAX_PER_KIND[group.kind] - group.photos.length;
  const overall = maxTotal - totalPhotos(others) - group.photos.length;
  return Math.max(0, Math.min(inGroup, overall));
}

// ── 묶음 다루기 (순수) ────────────────────────────────────
export function newGroupId(): string {
  const chars = "0123456789abcdefghijklmnopqrstuvwxyz";
  const bytes = new Uint8Array(8);
  crypto.getRandomValues(bytes);
  return "pg" + Array.from(bytes, (b) => chars[b % 36]).join("");
}

export function emptyGroup(section: string | null = null): PhotoGroup {
  return {
    id: newGroupId(),
    kind: "side",
    caption: "",
    section,
    after: null,
    photos: [],
  };
}

export function newPhoto(meta: {
  id: string;
  width: number;
  height: number;
}): Photo {
  return {
    id: meta.id,
    label: "",
    note: "",
    focus_x: 0.5,
    focus_y: 0.5,
    width: meta.width,
    height: meta.height,
  };
}

/** 사진 순서 바꾸기 — 머리 기호는 순서에서 다시 붙는다(저장하는 것은 글뿐) */
export function movePhoto<G extends PhotoGroup>(
  group: G,
  index: number,
  delta: -1 | 1,
): G {
  const to = index + delta;
  if (to < 0 || to >= group.photos.length) return group;
  const photos = [...group.photos];
  [photos[index], photos[to]] = [photos[to]!, photos[index]!];
  return { ...group, photos };
}

export function removePhoto<G extends PhotoGroup>(group: G, index: number): G {
  return { ...group, photos: group.photos.filter((_p, i) => i !== index) };
}

export function updatePhoto<G extends PhotoGroup>(
  group: G,
  index: number,
  patch: Partial<Photo>,
): G {
  return {
    ...group,
    photos: group.photos.map((p, i) => (i === index ? { ...p, ...patch } : p)),
  };
}

/** 항목 안 위치 한 칸 옮기기 — sentences = 그 항목의 문단 수. 위로: 끝(null) → 마지막 문단 앞. 아래로: 마지막 → 끝(null) */
export function stepAfter(
  after: number | null,
  sentences: number,
  dir: -1 | 1,
): number | null {
  const at = after === null ? sentences : Math.min(after, sentences);
  const next = Math.min(Math.max(at + dir, 0), sentences);
  return next >= sentences ? null : next;
}

/** 제안서 묶음 요청 몸통 — PhotoIn 은 id·이름표·자르기만 받는다(모르는 칸 거부) */
export function toGroupIn(group: PhotoGroup, keepId = true): PhotoGroupIn {
  return {
    ...(keepId ? { id: group.id } : {}),
    kind: group.kind,
    caption: group.caption,
    section: group.section,
    after: group.after,
    photos: group.photos.map((p) => ({
      id: p.id,
      label: p.label,
      note: p.note,
      focus_x: p.focus_x,
      focus_y: p.focus_y,
    })),
  };
}

/** 사진을 뗀 입력 — 사진은 판정·보강 질문·브리핑에 쓰이지 않는다(FORM_ONLY). 화면 캐시 키에 넣지 않으려고 */
export function withoutPhotos<T extends { photos?: unknown }>(
  req: T,
): Omit<T, "photos"> {
  const { photos: _drop, ...rest } = req;
  void _drop;
  return rest;
}

// ── 올리기 검사·오류 문구 ─────────────────────────────────
const UPLOAD_CODES: Record<string, string> = {
  photo_too_large: "사진 파일이 너무 큽니다.",
  photo_type: "JPG·PNG·HEIC 사진만 올릴 수 있습니다.",
  photo_heic_unavailable:
    "HEIC 사진은 지금 받을 수 없습니다. JPG 로 바꿔 올려 주세요.",
  photo_unreadable: "사진을 읽지 못했습니다. 다른 사진으로 올려 주세요.",
  photo_rate: "짧은 시간에 너무 많이 올렸습니다. 잠시 뒤 다시 올려 주세요.",
  photo_disk:
    "서버 저장 공간이 모자라 지금은 올릴 수 없습니다. 관리자에게 알려 주세요.",
  photo_staging_full:
    "올려 둔 사진이 너무 많습니다. 쓰지 않는 사진을 지운 뒤 올려 주세요.",
  photos_off: "지금은 사진 기능이 꺼져 있습니다.",
  photo_missing: "지워진 사진이 있습니다. 다시 올려 주세요.",
  photo_caption: "사진 설명을 적어 주세요.",
  photo_unsaved_edits:
    "저장하지 않은 편집이 있습니다. 먼저 저장하거나 버린 뒤 사진을 바꿔 주세요.",
  photo_run_full: "이 제안서에 넣을 수 있는 사진 파일 수를 넘었습니다.",
};
const UPLOAD_STATUS: Record<number, string> = {
  411: "사진 크기를 알 수 없어 올리지 못했습니다. 다시 올려 주세요.",
  413: UPLOAD_CODES.photo_too_large!,
  415: UPLOAD_CODES.photo_type!,
  422: UPLOAD_CODES.photo_unreadable!,
  429: UPLOAD_CODES.photo_rate!,
  507: UPLOAD_CODES.photo_disk!,
  409: UPLOAD_CODES.photo_staging_full!,
};

/** 사진 요청 오류 → 사람 말. 서버 detail(한국어)이 있으면 그것, 없으면 code·상태 번호로 고른 문구 */
export function photoErrorMessage(e: unknown): string {
  if (isApiError(e)) {
    const detail = e.problem.detail?.trim();
    const generic =
      !detail ||
      detail === "요청을 처리하지 못했습니다." ||
      detail.startsWith("서버가 요청을");
    if (!generic) return detail;
    if (e.problem.code && UPLOAD_CODES[e.problem.code])
      return UPLOAD_CODES[e.problem.code]!;
    if (UPLOAD_STATUS[e.status]) return UPLOAD_STATUS[e.status]!;
    return detail || "사진을 올리지 못했습니다.";
  }
  if (e instanceof DOMException && e.name === "AbortError")
    return "올리기를 취소했습니다.";
  return "사진을 올리지 못했습니다. 연결을 확인한 뒤 다시 올려 주세요.";
}

/** 올리기 전 화면 검사 — 크기 상한. 형식은 서버가 내용으로 본다(이름·확장자는 믿지 않는다) */
export function fileRefusal(
  file: { size: number },
  maxMb: number,
): string | null {
  if (file.size > maxMb * 1024 * 1024)
    return `사진 한 장은 ${maxMb}MB 까지입니다 (이 파일 ${(file.size / 1024 / 1024).toFixed(1)}MB).`;
  if (file.size === 0) return "빈 파일입니다.";
  return null;
}
