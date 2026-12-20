import type { FeatureManifest } from "@/app/feature";
import { REFINED_KIND } from "./model";

/** 문서 다듬기 (ADR 0099). 서버 스위치 이름은 `refine`(`config/refine.yaml enabled`). 로그인한 누구나(자기 문서만).
 *  내가 쓴 제안서 한글 파일을 올리면 별지 제2호서식 항목으로 옮겨 문제를 표시하고, 받아들인 보완 초안만 최종 글에 넣는다. */
export const feature: FeatureManifest = {
  id: "refine",
  menu: { slot: "refine", to: "/refine", label: "문서 다듬기" },
  routes: [
    {
      path: "/refine",
      auth: "login",
      crumb: "문서 다듬기",
      lazy: () => import("./RefineList"),
    },
    {
      path: "/refine/:docId",
      auth: "login",
      crumb: "항목별 비교",
      lazy: () => import("./RefineDoc"),
    },
  ],
  docKinds: [
    {
      kind: REFINED_KIND,
      label: "다듬은 제안서",
      open: (doc) => `/refine/${doc.doc_id}`,
    },
  ],
  projectActions: [
    {
      id: "refine-upload",
      label: "내 제안서 파일 다듬기",
      to: (project) => `/refine?project=${encodeURIComponent(project.id)}`,
      order: 40,
    },
  ],
};
