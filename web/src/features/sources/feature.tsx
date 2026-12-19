import type { FeatureManifest } from "@/app/feature";

/** 자료 현황 — 자료원별 적재 건수 */
export const feature: FeatureManifest = {
  id: "sources",
  menu: { slot: "sources", to: "/sources", label: "자료 현황" },
  routes: [{ path: "/sources", auth: "login", crumb: "자료 현황", lazy: () => import("@/routes/Sources") }],
};
