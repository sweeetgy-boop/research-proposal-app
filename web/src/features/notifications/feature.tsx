import type { FeatureManifest } from "@/app/feature";
import { NotificationBell, SETTINGS_PATH } from "./NotificationBell";

/** 알림 (ADR 0093) — 위쪽 막대의 종(앱 안 알림함)과 알림 설정 화면. 서버 스위치 이름은 `notifications`
 *  (`config/notify.yaml enabled`). 알림을 보내는 쪽은 서버의 다른 기능이다(기한·공유·오류·건의 …). */
export const feature: FeatureManifest = {
  id: "notifications",
  topBarItems: [NotificationBell],
  routes: [{ path: SETTINGS_PATH, auth: "login", crumb: "알림 설정", lazy: () => import("./Settings") }],
};
