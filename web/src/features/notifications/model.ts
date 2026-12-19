/** 알림 화면의 순수 규칙 (ADR 0093). 서버가 같은 검사를 다시 한다 — 여기는 안내를 빨리 보이는 용도다. */

export const WORK_MAIL_DOMAIN = "@korail.com";
export const WORK_MAIL_NOTE = "사내 업무메일(@korail.com) 주소만 넣을 수 있습니다.";
export const GUEST_NOTE = "공용 계정은 메일 알림을 받지 않습니다.";
export const ADMIN_NOTE = "관리자 알림 메일은 서버에 정해 둔 주소로 갑니다.";
export const MAIL_NOT_READY_NOTE = "메일 알림은 아직 준비되지 않았습니다. 앱 안 알림은 그대로 받습니다.";
export const MAIL_CONTENT_NOTE = "메일에는 “확인할 것이 있습니다”라는 안내와 앱 주소만 담깁니다. 문서 내용·제목은 담기지 않습니다.";

const WORK_MAIL = /^[a-z0-9](?:[a-z0-9._-]{0,62}[a-z0-9])?@korail\.com$/;

/** 사내 업무메일 주소 하나인가 — 앞뒤 빈칸은 봐주고, 줄바꿈·쉼표·다른 도메인은 거절 */
export function isWorkMail(value: string): boolean {
  // eslint-disable-next-line no-control-regex
  if (/[\u0000-\u001f\u007f]/.test(value)) return false;
  const text = value.trim().toLowerCase();
  return !text.includes("..") && WORK_MAIL.test(text);
}

/** 종에 보일 안 읽은 수 — 99 를 넘으면 "99+" */
export function badgeText(unread: number): string {
  if (!Number.isFinite(unread) || unread <= 0) return "";
  return unread > 99 ? "99+" : String(unread);
}

/** 종의 접근 이름 — "알림" 또는 "알림, 안 읽은 알림 3건" */
export function bellLabel(unread: number): string {
  return unread > 0 ? `알림, 안 읽은 알림 ${unread}건` : "알림";
}

/** 앱 안 경로만 따라간다 — 서버가 준 값이라도 바깥 주소면 홈으로 */
export function safeLink(link: string | null | undefined): string {
  if (!link || !link.startsWith("/") || link.startsWith("//") || link.includes("\\")) return "/";
  return link;
}

/** 알림 시각 — "방금", "5분 전", "3시간 전", "어제", "2026. 12. 19." */
export function whenText(iso: string, now: Date = new Date()): string {
  const at = new Date(iso);
  if (Number.isNaN(at.getTime())) return "";
  const minutes = Math.floor((now.getTime() - at.getTime()) / 60_000);
  if (minutes < 1) return "방금";
  if (minutes < 60) return `${minutes}분 전`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours}시간 전`;
  if (hours < 48) return "어제";
  return `${at.getFullYear()}. ${at.getMonth() + 1}. ${at.getDate()}.`;
}
