import type { FeatureManifest } from "@/app/feature";
import { RatingAsker } from "./LazyAsker";

/** 문서 한 줄 평가 (ADR 0131) — 문서를 마무리하거나 내려받은 뒤 문서마다 한 번 뜨는 물음 상자와 관리자 화면 탭.
 *  서버 스위치 이름은 `ratings`(`config/ratings.yaml enabled`). 내려받기 자리는 `askRating(…)` 한 줄만 부른다(`ask.ts`). */
export const feature: FeatureManifest = {
  id: "ratings",
  globalButtons: [RatingAsker],
  adminTabs: [{ id: "ratings", label: "한 줄 평가", lazy: () => import("./AdminTab"), order: 30 }],
};
