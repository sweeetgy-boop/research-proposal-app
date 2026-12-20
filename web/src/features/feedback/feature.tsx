import type { FeatureManifest } from "@/app/feature";
import { FeedbackButton } from "./LazyButton";
import { openFeedback } from "./openBus";

/** 오류·건의 (ADR 0098) — 모든 화면 오른쪽 아래의 단추, 메뉴의 "오류·건의", 관리자 화면 탭. 서버 스위치 이름은 `feedback`
 *  (`config/feedback.yaml enabled`). 로그인 전에 누르면 로그인 창을 먼저 띄운다. */
export const feature: FeatureManifest = {
  id: "feedback",
  menu: { slot: "feedback", label: "오류·건의", onSelect: (ctx) => ctx.requireLogin(openFeedback) },
  globalButtons: [FeedbackButton],
  adminTabs: [{ id: "feedback", label: "오류·건의", lazy: () => import("./AdminTab"), order: 10 }],
};
