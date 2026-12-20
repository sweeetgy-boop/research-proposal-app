import type { FeatureManifest } from "@/app/feature";

/** 사용 실적 (ADR 0101) — 관리자 화면의 "사용 실적" 탭(관리자 토큰만). 서버 스위치 이름은 `usage`
 *  (`config/usage.yaml enabled`) — 서버가 끄면 탭이 숨는다. 메뉴·경로는 없다(관리자 화면 틀 `/admin?tab=usage`). */
export const feature: FeatureManifest = {
  id: "usage",
  adminTabs: [{ id: "usage", label: "사용 실적", lazy: () => import("./UsageTab"), order: 20 }],
};
