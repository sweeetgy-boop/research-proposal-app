import { expect } from "vitest";

/** 소유자가 정한 왼쪽 메뉴 순서 전체(ADR 0091). 기능이 배포될 때마다 그 자리의 메뉴가 보인다 —
 *  틀 시험은 기능이 늘어도 고치지 않게 "보이는 것이 이 순서의 부분열인가"와 늘 있어야 하는 항목만 본다.
 *  새 기능의 메뉴가 보이는지는 그 기능의 시험이, "기능이 없으면 메뉴도 없다"는 가짜 기능을 넣는 `app/menu.test.tsx` 가 본다.
 *  e2e 쪽 같은 표는 `e2e/menu.spec.ts`. */
export const MENU_ORDER = [
  "연구작업실", "새 제안서", "내 과제", "내 제안서", "제안서 검토", "문서 다듬기", "특허 문서",
  "연구정보실", "연구동향보고서", "연구과제 홍보문",
  "작성 가이드", "자료 현황", "오류·건의",
];
export const MENU_ALWAYS = ["연구작업실", "새 제안서", "작성 가이드", "자료 현황"];
export const STAFF_ONLY_MENU = ["제안서 검토"];
const INFO_ITEMS = ["연구동향보고서", "연구과제 홍보문"];

/** 보이는 메뉴 글자 목록이 정해진 순서의 부분열이고, 늘 있는 항목·묶음 머리글 규칙을 지키는지 */
export function expectMenuShape(shown: string[], opts: { mine?: "내 과제" | "내 제안서"; staff?: boolean } = {}) {
  const mine = opts.mine ?? "내 과제";
  expect(shown.filter((n) => !MENU_ORDER.includes(n)), "모르는 메뉴").toEqual([]);
  expect(shown).toEqual(MENU_ORDER.filter((n) => shown.includes(n)));
  for (const name of [...MENU_ALWAYS, mine]) expect(shown).toContain(name);
  expect(shown).not.toContain(mine === "내 과제" ? "내 제안서" : "내 과제");
  if (opts.staff === false) for (const name of STAFF_ONLY_MENU) expect(shown).not.toContain(name);
  expect(shown.includes("연구정보실")).toBe(INFO_ITEMS.some((n) => shown.includes(n)));
}
