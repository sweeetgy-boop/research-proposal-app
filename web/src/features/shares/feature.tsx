import type { FeatureManifest } from "@/app/feature";
import { RECEIVED_PATH } from "./model";
import { ReceivedLink } from "./ReceivedLink";

/** 공유와 의견 (ADR 0103). 서버 스위치 이름은 `shares`(`config/shares.yaml enabled`). 메뉴 자리는 없다 —
 *  공유하는 사람은 과제 폴더의 "문서 공유와 의견" 패널에서, 받은 사람은 알림이나 위쪽 막대의 [공유받은 문서]에서 들어온다.
 *  사번 계정만(공용 계정은 공유하는 사람도 받는 사람도 아니다 — 서버도 403). 받은 사람의 화면에는 본문 고치기 단추가 없다. */
export const feature: FeatureManifest = {
  id: "shares",
  topBarItems: [ReceivedLink],
  routes: [
    { path: RECEIVED_PATH, auth: "staff", crumb: "공유받은 문서", lazy: () => import("./ReceivedList") },
    { path: "/shares/docs/:docId", auth: "staff", crumb: "공유 문서", lazy: () => import("./SharedDoc") },
  ],
  projectPanels: [{ id: "shares", lazy: () => import("./SharesPanel"), order: 40, staffOnly: true }],
};
