/** 오류·건의에 자동으로 붙는 "지금 화면" 이름 — 위쪽 경로 표시(crumbs)의 칸 이름에서 만든다. 순수 함수.
 *  **제안서·과제·문서의 제목은 넣지 않는다**: 화면이 정한 제목(`useCrumbTitle`)을 넘기지 않고, 제안서 화면의 제목 칸
 *  (`/runs/<번호>` 로 가는 칸)은 뺀다. 서버도 번호 꼴 글자를 한 번 더 지운다(웹을 믿지 않는다). */
import { HOME_LABEL, type Registry, type ServerFeatures } from "@/app/registry";
import { APP_NAME, crumbsFor } from "@/components/frame/crumbs";

export const MAX_SCREEN = 60;
const RUN_TITLE = /^\/runs\/[^/]+$/;

export function screenNameFor(pathname: string, registry: Registry, features?: ServerFeatures): string {
  const crumbs = crumbsFor(pathname, null, { registry, features, title: null })
    .filter((c) => c.label !== APP_NAME)
    .filter((c) => !(c.to && RUN_TITLE.test(c.to)));
  const labels = crumbs.map((c) => c.label.trim()).filter(Boolean);
  const trimmed = labels.length > 1 && labels[0] === HOME_LABEL ? labels.slice(1) : labels;
  return (trimmed.join(" › ") || HOME_LABEL).slice(0, MAX_SCREEN);
}

/** 보내는 경로 — 주소의 물음표·# 뒤(검색어 등)는 보내지 않는다. 번호 조각은 서버가 `:id` 로 바꾼다 */
export function pathForReport(pathname: string): string {
  return pathname.split(/[?#]/, 1)[0] || "/";
}
