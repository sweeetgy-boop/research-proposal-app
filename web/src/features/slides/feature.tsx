import type { FeatureManifest } from "@/app/feature";
import { hasSourceDoc, SLIDES_KIND, startPath } from "./model";

/** 보고회 발표자료 초안 (ADR 0105) — 과제 폴더의 문서에서만 슬라이드 목록을 만들고 PPTX 로 내려받는다.
 *  서버 스위치 이름은 `slides`(`config/slides.yaml enabled`). 메뉴 자리는 없다 — 과제 폴더 단추로 연다.
 *  로그인한 누구나(사번·공용 계정) 자기 과제에서. 화면은 lazy 로만 가리킨다(이 파일은 첫 화면 묶음에 들어간다). */
export const feature: FeatureManifest = {
  id: "slides",
  routes: [
    { path: "/slides/new", auth: "login", crumb: "보고회 발표자료 만들기", lazy: () => import("./SlidesStart") },
    { path: "/slides/:docId", auth: "login", crumb: "발표자료", lazy: () => import("./SlidesDoc") },
  ],
  docKinds: [{ kind: SLIDES_KIND, label: "보고회 발표자료", open: (doc) => `/slides/${doc.doc_id}` }],
  projectActions: [{ id: "slides-new", label: "보고회 발표자료 만들기", to: startPath, when: hasSourceDoc, order: 60 }],
};
