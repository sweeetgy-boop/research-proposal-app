/** 연구과제 홍보문 화면 규칙 (ADR 0106, 덧붙임 — 시작·중간·종료) — 순수 함수. 서버 규칙은 `src/rra/domain/rules/promo.py`.
 *  요약문에 없는 수치가 든 글은 서버가 422 로 막는다(화면은 그 안내를 그대로 보인다). */
import type { NewsDraft, PressDraft, Promo, PromoEdit, PromoKind, PromoSourceRow, PromoStage, StageOptions, VideoDraft } from "./api";

export const SHOWN_NAME = "연구과제 홍보문";
export const STAGES: { key: PromoStage; label: string; help: string }[] = [
  { key: "start", label: "시작", help: "연구계획서(없으면 제안서)의 추진 배경·목표·기간·기대효과 — 결과는 쓰지 않고 '~할 계획' 꼴로" },
  { key: "interim", label: "중간", help: "중간보고서·중간보고회 발표자료의 진행 상황과 중간 결과 — '최종 성과'처럼 쓰지 않음" },
  { key: "final", label: "종료", help: "공시 요약문(또는 그 과제의 연구완료보고서)에 있는 결과" },
];
export const CONFIRM_NOTE = "시작·중간 홍보문(과제 문서로 만든 종료 홍보문도)은 만든 뒤 '홍보해도 되는 과제임'을 확인해야 한글 파일을 내려받을 수 있습니다.";

export const stageLabel = (stage: PromoStage) => STAGES.find((s) => s.key === stage)?.label ?? "종료";

/** 과제 폴더에서 왔으면 서버가 정한 기본 단계, 아니면 종료(공시 요약문) */
export function initialStage(opts: StageOptions | undefined, hasProject: boolean): PromoStage {
  if (opts) return opts.default_stage;
  return hasProject ? "start" : "final";
}

/** 과제 문서 기반 초안 입력의 문제 — 없으면 null */
export function projectDraftProblem(stage: PromoStage, projectId: string, picked: string[], kinds: PromoKind[]): string | null {
  if (!projectId) return stage === "final" ? "공시 요약문을 하나 고르십시오." : "시작·중간 홍보문은 과제를 골라야 만들 수 있습니다.";
  if (picked.length === 0) return "자료를 하나 이상 고르십시오.";
  if (kinds.length === 0) return "만들 글을 하나 이상 고르십시오.";
  return null;
}

/** 한글 파일 내려받기를 막는 이유 — 없으면 null */
export function downloadBlocked(promo: Pick<Promo, "confirm">): string | null {
  return promo.confirm.needed && !promo.confirm.confirmed ? "홍보해도 되는 과제인지 확인한 뒤 내려받을 수 있습니다." : null;
}

export const QUERY_MAX = 60;
export const KINDS: { key: PromoKind; label: string; help: string }[] = [
  { key: "press", label: "보도자료", help: "제목·부제·본문 (문의처는 빈칸)" },
  { key: "news", label: "사내 소식", help: "짧은 글" },
  { key: "video", label: "영상 대본", help: "장면·자막·내레이션 표" },
];
export const SENTENCE_MAX = 300;
export const TITLE_MAX = 120;
export const SCENE_MAX = 200;

/** 고르기 목록 한 줄의 덧말 — "2024 · 기술연구처 · 연구책임자 …" */
export function sourceMeta(row: Pick<PromoSourceRow, "year" | "department" | "pi">): string {
  const parts = [row.year ? String(row.year) : "", row.department];
  if (row.pi && row.pi !== row.department) parts.push(`연구책임자 ${row.pi}`);
  return parts.filter(Boolean).join(" · ");
}

/** 새 초안 입력의 문제 — 없으면 null */
export function draftProblem(picked: string | null, kinds: PromoKind[]): string | null {
  if (!picked) return "공시 요약문을 하나 고르십시오.";
  if (kinds.length === 0) return "만들 글을 하나 이상 고르십시오.";
  return null;
}

/** 여러 줄 입력 → 문장 목록(빈 줄 뺌) */
export function linesOf(text: string): string[] {
  return text
    .split("\n")
    .map((l) => l.trim().replace(/\s+/g, " "))
    .filter(Boolean);
}

/** 고치는 글의 길이 문제 — 없으면 null */
export function lengthProblem(fields: { label: string; text: string; max: number }[]): string | null {
  for (const f of fields) if (f.text.trim().length > f.max) return `${f.label}은(는) ${f.max}자까지입니다.`;
  return null;
}

export interface PressForm {
  title: string;
  subtitle: string;
  body: string;
}
export interface NewsForm {
  title: string;
  body: string;
}
export type SceneForm = { scene: string; caption: string; narration: string };

export const pressForm = (p: PressDraft): PressForm => ({ title: p.title, subtitle: p.subtitle, body: p.body.join("\n") });
export const newsForm = (n: NewsDraft): NewsForm => ({ title: n.title, body: n.body.join("\n") });
export const sceneForms = (v: VideoDraft): SceneForm[] => v.scenes.map((s) => ({ ...s }));

export function pressEdit(f: PressForm): PromoEdit {
  return { press: { title: f.title.trim(), subtitle: f.subtitle.trim(), body: linesOf(f.body) } };
}
export function newsEdit(f: NewsForm): PromoEdit {
  return { news: { title: f.title.trim(), body: linesOf(f.body) } };
}
export function videoEdit(scenes: SceneForm[]): PromoEdit {
  return {
    video: {
      scenes: scenes
        .map((s) => ({ scene: s.scene.trim(), caption: s.caption.trim(), narration: s.narration.trim() }))
        .filter((s) => s.scene || s.caption || s.narration),
    },
  };
}

/** 갈래에 글이 하나라도 있는가 */
export function kindHasText(promo: Promo, kind: PromoKind): boolean {
  if (kind === "press") return !!promo.press && (promo.press.body.length > 0 || !!promo.press.title);
  if (kind === "news") return !!promo.news && (promo.news.body.length > 0 || !!promo.news.title);
  return !!promo.video && promo.video.scenes.length > 0;
}

/** 홍보문 화면에서 중간·완료를 고른 보고서 가운데 지금 단계(중간 → 중간 보고서, 종료 → 완료 보고서)의 자료가 되는 것 */
export function askedSources(stage: PromoStage, answers: Record<string, "interim" | "final">): string[] {
  const want = stage === "interim" ? "interim" : stage === "final" ? "final" : null;
  return want ? Object.entries(answers).filter(([, v]) => v === want).map(([k]) => k) : [];
}
