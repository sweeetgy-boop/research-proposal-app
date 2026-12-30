import type { FeatureManifest } from "@/app/feature";

/** 연구보고서(최종보고서) 만들기 (ADR 0140, 서버 ADR 0137) — 과제 폴더 패널에서 시작한다.
 *  서버 스위치 이름은 `final_report`(`config/final_report.yaml enabled`). 사번 계정(과 관리자)만 만들고, 공유받은 사람은 읽기만 한다. */
export const feature: FeatureManifest = {
  id: "final_report",
  routes: [{ path: "/final-reports/:docId", auth: "staff", crumb: "연구보고서", lazy: () => import("./ReportScreen") }],
  docKinds: [{ kind: "final_report", label: "연구보고서(최종보고서)", open: (doc) => `/final-reports/${encodeURIComponent(doc.doc_id)}` }],
  projectPanels: [{ id: "final-report", lazy: () => import("./ProjectPanel"), order: 45 }],
};
