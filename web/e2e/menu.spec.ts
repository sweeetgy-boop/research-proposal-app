/** 왼쪽 메뉴 개편(ADR 0091) — 묶음 "연구작업실"(머리글 = 작업실 홈) 아래 새 제안서·내 과제(과제 폴더, ADR 0092), 공통 작성 가이드·자료 현황.
 *  아직 없는 기능(제안서 검토·문서 다듬기·특허 문서·연구정보실·오류·건의)의 메뉴는 보이지 않는다.
 *  사번 계정 전용 항목과 "기능이 생기면 보인다"는 가짜 기능을 넣는 단위 시험(src/app/menu.test.tsx)이 본다 —
 *  운영 묶음에는 시험용 기능을 넣지 않는다.
 *  RRA_MENU_SHOTS=<폴더> 이면 메뉴 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Locator, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { expectNoRunWord, login, loginGuest, loginStaff, mainNav } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_MENU_SHOTS ?? "";
const NOW = ["연구작업실", "새 제안서", "내 과제", "작성 가이드", "자료 현황"];
const NOT_YET = ["연구정보실", "제안서 검토", "문서 다듬기", "특허 문서", "연구동향보고서", "성과 홍보문", "오류·건의"];

/** 메뉴에 보이는 링크의 글자(건수는 뺀다) */
async function shown(nav: Locator): Promise<string[]> {
  return nav.getByRole("link").evaluateAll((els) => els.map((el) => el.querySelector("span.truncate")?.textContent ?? ""));
}

async function expectMenuNow(page: Page, nav: Locator) {
  await expect(nav.getByRole("link").first()).toBeVisible();
  expect(await shown(nav)).toEqual(NOW);
  for (const name of NOT_YET) await expect(nav.getByText(name)).toHaveCount(0);
  await expect(nav.getByRole("link", { name: "연구작업실" })).toHaveAttribute("href", "/");
  // 묶음은 하나뿐 — 접기 단추도 하나
  await expect(nav.getByRole("button")).toHaveCount(1);
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
}

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
}

test.describe("왼쪽 메뉴 (넓은 화면)", () => {
  test.use({ viewport: { width: 1280, height: 800 } });

  test("로그인 전·공용 계정·사번 계정·관리자 — 지금 있는 기능의 메뉴만 보인다", async ({ page }) => {
    await page.goto("/");
    await expectMenuNow(page, mainNav(page));
    await expect(page.getByLabel(/^\d+건$/)).toHaveCount(0); // 로그인 전에는 건수 없음

    await loginGuest(page);
    await expect(page.getByRole("group", { name: "로그인 종류: 공용 계정" })).toBeVisible();
    await expectMenuNow(page, mainNav(page));
    await page.getByRole("button", { name: "로그아웃" }).click();
    await expect(page.getByRole("group", { name: "로그인 전" })).toBeVisible();

    await loginStaff(page);
    await expect(page.getByRole("group", { name: "로그인 종류: 직원" })).toBeVisible();
    await expectMenuNow(page, mainNav(page));
    await expect(mainNav(page).getByRole("link", { name: /내 과제/ }).getByLabel(/^\d+건$/)).toBeVisible();
    await shot(page, "menu-desktop");
    await page.getByRole("button", { name: "로그아웃" }).click();
    await expect(page.getByRole("group", { name: "로그인 전" })).toBeVisible();

    await login(page);
    await expect(page.getByRole("group", { name: "로그인 종류: 관리자" })).toBeVisible();
    await expectMenuNow(page, mainNav(page));
  });

  test("묶음 머리글 — 글자는 작업실 홈으로 이동, 현재 위치 표시", async ({ page }) => {
    await loginStaff(page);
    const nav = mainNav(page);
    const head = nav.getByRole("link", { name: "연구작업실" });
    // ① 입력(묶음 안 화면): 항목은 지금 화면, 머리글은 묶음 안이라는 표시
    await expect(nav.getByRole("link", { name: "새 제안서" })).toHaveAttribute("aria-current", "page");
    await expect(head).toHaveAttribute("aria-current", "true");

    await nav.getByRole("link", { name: "자료 현황" }).click();
    await expect(page).toHaveURL(/\/sources$/);
    await expect(nav.getByRole("link", { name: "자료 현황" })).toHaveAttribute("aria-current", "page");
    await expect(head).not.toHaveAttribute("aria-current");

    await head.click();
    await expect(page).toHaveURL(/\/$/);
    await expect(page.getByRole("main").getByText("연구 한눈에 보기")).toBeVisible();
    await expect(head).toHaveAttribute("aria-current", "page");
    await expect(page.getByRole("navigation", { name: "현재 위치" }).locator('[aria-current="page"]')).toHaveText("연구작업실");

    await nav.getByRole("link", { name: "작성 가이드" }).click();
    await expect(page).toHaveURL(/\/guide$/);
    await expect(page.getByRole("heading", { level: 1, name: "작성 가이드" })).toBeVisible();
  });

  test("접기·펴기 — 키보드로 조작, 새로 고쳐도 유지", async ({ page }) => {
    await loginStaff(page);
    const nav = mainNav(page);
    const head = nav.getByRole("link", { name: "연구작업실" });
    const fold = nav.getByRole("button", { name: "연구작업실 메뉴 접기" });
    await expect(fold).toHaveAttribute("aria-expanded", "true");

    // 머리글 글자 → Tab → 접기 단추 → Enter
    await head.focus();
    await page.keyboard.press("Tab");
    await expect(fold).toBeFocused();
    const outline = await page.evaluate(() => getComputedStyle(document.activeElement as Element).outlineStyle);
    expect(outline).not.toBe("none"); // 포커스 링이 보인다
    await page.keyboard.press("Enter");
    const unfold = nav.getByRole("button", { name: "연구작업실 메뉴 펴기" });
    await expect(unfold).toHaveAttribute("aria-expanded", "false");
    await expect(unfold).toBeFocused();
    await expect(nav.getByRole("link", { name: "새 제안서" })).toBeHidden();
    await expect(nav.getByRole("link", { name: /내 과제/ })).toBeHidden();
    await expect(nav.getByRole("link", { name: "작성 가이드" })).toBeVisible(); // 공통 메뉴는 그대로
    await expect(page).toHaveURL(/\/new$/); // 접기는 이동이 아니다
    await expect(head).toHaveAttribute("aria-current", "true"); // 접어도 지금 묶음 표시는 남는다

    // 새로 고쳐도 접힌 채
    await page.reload();
    await expect(nav.getByRole("button", { name: "연구작업실 메뉴 펴기" })).toHaveAttribute("aria-expanded", "false");
    await expect(nav.getByRole("link", { name: "새 제안서" })).toBeHidden();

    // Space 로 펴고, Tab 으로 첫 항목 → Enter 로 이동
    await nav.getByRole("button", { name: "연구작업실 메뉴 펴기" }).focus();
    await page.keyboard.press("Space");
    await expect(nav.getByRole("button", { name: "연구작업실 메뉴 접기" })).toHaveAttribute("aria-expanded", "true");
    await page.keyboard.press("Tab");
    await expect(nav.getByRole("link", { name: "새 제안서" })).toBeFocused();
    await page.keyboard.press("Tab");
    await expect(nav.getByRole("link", { name: /내 과제/ })).toBeFocused();
    await page.keyboard.press("Enter");
    await expect(page).toHaveURL(/\/projects$/);
    await expect(page.getByRole("heading", { level: 1, name: "내 과제" })).toBeVisible();
    await page.reload();
    await expect(nav.getByRole("link", { name: "새 제안서" })).toBeVisible();
  });
});

test.describe("왼쪽 메뉴 (390px 접는 메뉴)", () => {
  test.use({ viewport: { width: 390, height: 844 } });

  test("같은 구조 — 머리글 이동·접기·펴기, 가로 넘침 없음", async ({ page }) => {
    await loginStaff(page);
    await expect(mainNav(page)).toBeHidden(); // 고정 사이드바는 숨김
    const open = page.getByRole("button", { name: "메뉴 열기" });
    await open.click();
    const menu = page.getByRole("dialog", { name: "메뉴" });
    await expect(menu).toBeVisible();
    const nav = menu.getByRole("navigation", { name: "주 메뉴(접는 메뉴)" });
    await expectMenuNow(page, nav);
    await shot(page, "menu-mobile");

    // 접어도 메뉴는 열린 채, 다시 편다
    await nav.getByRole("button", { name: "연구작업실 메뉴 접기" }).click();
    await expect(nav.getByRole("link", { name: "새 제안서" })).toBeHidden();
    await expect(menu).toBeVisible();
    await nav.getByRole("button", { name: "연구작업실 메뉴 펴기" }).click();
    await expect(nav.getByRole("link", { name: "새 제안서" })).toBeVisible();

    // 머리글 글자 → 작업실 홈, 메뉴는 닫힌다
    await nav.getByRole("link", { name: "연구작업실" }).click();
    await expect(page).toHaveURL(/\/$/);
    await expect(menu).toBeHidden();
    await expect(page.getByRole("main").getByText("연구 한눈에 보기")).toBeVisible();

    await open.click();
    await menu.getByRole("link", { name: "자료 현황" }).click();
    await expect(page).toHaveURL(/\/sources$/);
    await expect(menu).toBeHidden();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(0);
  });
});
