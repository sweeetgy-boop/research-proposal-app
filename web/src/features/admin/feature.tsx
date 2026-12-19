import type { FeatureManifest } from "@/app/feature";
import { ADMIN_PATH, AdminLink } from "./AdminLink";

/** 관리자 화면 틀 (ADR 0093) — `/admin`(관리자 토큰만)과 기본 탭 "알림·설정". 서버 스위치 이름은 `admin`
 *  (`config/admin.yaml enabled`). 다른 기능은 자기 `feature.tsx` 의 `adminTabs` 로 탭을 더한다(이 파일을 고치지 않는다). */
export const feature: FeatureManifest = {
  id: "admin",
  topBarItems: [AdminLink],
  routes: [{ path: ADMIN_PATH, auth: "admin", crumb: "관리자 화면", lazy: () => import("./AdminScreen") }],
  adminTabs: [{ id: "notify", label: "알림·설정", lazy: () => import("./NotifyTab"), order: 0 }],
};
