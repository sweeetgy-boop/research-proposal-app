/** 현황 사진 (ADR 0086, 계약 docs/contracts/site-photos.md 1·5절) — src/rra/entrypoints/api/schemas_photos.py 와 같은 모양.
 *  요청 모델(PhotoIn·PhotoGroupIn …)은 모르는 칸을 거부한다 — 픽셀 크기는 보내지 않는다(서버가 채운다).
 *  ① 의 묶음(`ProposalRequest.photos`)은 도메인 모델 PhotoGroup 이라 width·height 를 함께 실어도 된다(서버가 덮는다). */

export type PhotoGroupKind = "side" | "sequence";

/** 도메인 Photo (domain/models/photo.py) — ① 화면 상태·ProposalRequest.photos 에 실리는 꼴 */
export interface Photo {
  /** 서버가 만든 32자리 16진수 */
  id: string;
  /** 이름표 글 (≤20자) — 나란히: 이름 / 순서: 단계 이름 */
  label: string;
  /** 순서형의 짧은 덧붙임 (≤15자) */
  note: string;
  focus_x: number;
  focus_y: number;
  /** 저장본 픽셀 (0 = 모름). 서버가 저장소 기록으로 덮는다 */
  width: number;
  height: number;
}

/** 도메인 PhotoGroup — "사진 n" 하나 */
export interface PhotoGroup {
  /** ^pg[0-9a-z]{4,16}$ — ① 에서는 화면이 만든다 */
  id: string;
  kind: PhotoGroupKind;
  caption: string;
  /** 넣을 항목(섹션 키). null = 앱이 정한다(기본 항목) */
  section: string | null;
  /** 항목 안 위치 — 이 수만큼의 문단 뒤. 0 = 맨 앞, null = 항목 끝 */
  after: number | null;
  photos: Photo[];
}

// ── 요청 ──────────────────────────────────────────────────
export interface PhotoIn {
  id: string;
  label?: string;
  note?: string;
  focus_x?: number;
  focus_y?: number;
}

export interface PhotoGroupIn {
  /** 비우면(추가할 때) 서버가 만든다 */
  id?: string | null;
  kind?: PhotoGroupKind;
  caption?: string;
  section?: string | null;
  after?: number | null;
  photos: PhotoIn[];
}

/** POST /v1/runs/{id}/photos */
export interface PhotoGroupAddIn {
  base_version: number;
  group: PhotoGroupIn;
  /** 본문에 "(사진 n)" 표시를 넣을지 — 화면이 물은 답(필수) */
  insert_ref: boolean;
  ref_sentence_id?: string | null;
}

/** PUT /v1/runs/{id}/photos/{group_id} */
export interface PhotoGroupPutIn {
  base_version: number;
  group: PhotoGroupIn;
}

/** POST /v1/runs/{id}/photos/order */
export interface PhotoOrderIn {
  base_version: number;
  order: string[];
}

/** POST /v1/runs/{id}/photos/{group_id}/ref */
export interface PhotoRefIn {
  base_version: number;
  action: "insert" | "remove";
  sentence_id?: string | null;
}

// ── 응답 ──────────────────────────────────────────────────
export interface PhotoMetaOut {
  id: string;
  width: number;
  height: number;
  bytes: number;
  format: "jpeg" | "png";
  source_format: "jpeg" | "png" | "heic";
  url: string;
  expires_at?: string | null;
}

/** POST /v1/photos (201) */
export interface PhotoUploadOut {
  photo: PhotoMetaOut;
}

/** GET /v1/photos?ids= */
export interface PhotoListOut {
  photos: PhotoMetaOut[];
  missing: string[];
}

export interface SectionRefOut {
  key: string;
  title: string;
}

/** GET /v1/photos/config */
export interface PhotoLimitsOut {
  enabled: boolean;
  formats: string[];
  accept: string;
  max_upload_mb: number;
  max_side_px: number;
  max_total: number;
  max_side: number;
  max_sequence: number;
  max_caption: number;
  max_label: number;
  max_note: number;
  staging_hours: number;
  sections: SectionRefOut[];
  default_section: string;
  privacy_notice: string;
}

export type GridColumnKind = "photo" | "gap" | "arrow";
export type GridCellKind = GridColumnKind | "empty";

export interface GridOut {
  rows: number[][];
  per_row: number;
  columns: [GridColumnKind, number][];
  cells: [GridCellKind, number | null][][];
  block_share: number;
  photo_share: number;
  /** 사진 칸의 가로÷세로 */
  aspect: number;
}

export interface PhotoOut {
  id: string;
  label: string;
  note: string;
  label_text: string;
  focus_x: number;
  focus_y: number;
  width: number;
  height: number;
  url: string;
}

export interface PhotoGroupOut {
  id: string;
  number: number;
  kind: PhotoGroupKind;
  kind_label: string;
  caption: string;
  caption_line: string;
  section: string;
  section_title: string;
  after: number | null;
  referenced: boolean;
  grid: GridOut;
  photos: PhotoOut[];
}

/** GET /v1/runs/{id}/photos — 초안·버전 응답의 `photos` 에도 같은 모양이 실린다(views.version_payload) */
export interface RunPhotosOut {
  run_id: string;
  version: number;
  editable: boolean;
  total: number;
  groups: PhotoGroupOut[];
}

export interface PhotoRefOut {
  number: number;
  inserted: boolean;
  sentence_id?: string | null;
  removed?: number;
}

/** 사진을 바꾸는 요청의 응답 */
export interface PhotoChangeOut {
  run_id: string;
  status: string;
  version: number;
  created: boolean;
  photos: RunPhotosOut;
  ref?: PhotoRefOut | null;
}

/** 버전 비교의 사진 변경 줄 (계약 6절 `photos_changed` — 모양은 통합 때 확인) */
export interface PhotoChangedOut {
  number?: number | null;
  change?: string;
  change_label?: string;
  caption?: string;
}
