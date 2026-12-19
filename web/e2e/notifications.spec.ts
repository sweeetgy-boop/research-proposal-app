/** 알림·관리자 화면 틀 (ADR 0093)
 *  - 사번 계정: 위쪽 막대의 종 → 알림 설정 → 주소를 한 자씩 쳐도 [저장] 을 누를 때만 저장된다. 다른 도메인은 안내.
 *  - 관리자 토큰: 위쪽 막대의 관리자 화면 → "메일 설정 필요"와 빠진 항목의 이름, 시험 알림 → 관리자 알림함.
 *  - 공용 계정: 알림 설정은 안내만, 관리자 화면은 열리지 않는다.
 *  - 좁은 화면(390·360px)에서 종의 목록·설정·관리자 화면이 넘치지 않는다.
 *  주소는 지어낸 것이다. e2e 서버(가짜 모드)에는 메일 설정이 없다 — 메일은 어디에도 가지 않는다.
 *  RRA_NOTIFY_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { expectNoRunWord, login, loginGuest, loginStaff } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const ADDRESS = "fixture-not-a-person-01@korail.com";
const NAMES = ["SMTP_HOST", "SMTP_PORT", "SMTP_USER", "SMTP_PASSWORD", "SMTP_FROM", "FEEDBACK_EMAIL_TO"];
const SHOTS = process.env.RRA_NOTIFY_SHOTS ?? "";

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

const topBar = (page: Page) => page.getByRole("banner");
const bell = (page: Page) => topBar(page).getByRole("button", { name: /^알림/ });

/** 이 시험이 넣은 주소를 지운다 — e2e 서버는 시험 사이에 상태를 쥐고 있다 */
async function clearPrefs(page: Page) {
  const csrf = await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "");
  const r = await page.request.put("/v1/notifications/prefs", { headers: { "X-RRA-CSRF": csrf }, data: { email: null, mail_off: false } });
  expect(r.ok(), await r.text()).toBeTruthy();
}

test.describe("알림", () => {
  test("로그인 전에는 종이 없고 알림 API 를 부르지 않는다", async ({ page }) => {
    const called: string[] = [];
    page.on("request", (r) => {
      if (/\/v1\/(notifications|admin)/.test(r.url())) called.push(r.url());
    });
    await page.goto("/");
    await expect(page.getByRole("link", { name: "작성 가이드" }).first()).toBeVisible();
    await expect(bell(page)).toHaveCount(0);
    await expect(topBar(page).getByRole("link", { name: /관리자 화면/ })).toHaveCount(0);
    expect(called).toEqual([]);
  });

  test("사번 계정 — 종에서 알림 설정으로, 주소는 [저장] 을 누를 때만 저장된다", async ({ page }) => {
    await loginStaff(page);
    await clearPrefs(page);
    await bell(page).click();
    const panel = page.getByRole("dialog", { name: "알림" });
    await expect(panel).toBeVisible();
    await expect(panel.getByText("새 알림이 없습니다.")).toBeVisible();
    await shot(page, "bell-empty");
    await panel.getByRole("link", { name: "알림 설정" }).click();
    await expect(page).toHaveURL(/\/notifications\/settings$/);
    await expect(page.getByRole("heading", { name: "알림 설정" })).toBeVisible();
    await expect(page.getByTestId("notify-mail-not-ready")).toContainText("메일 알림은 아직 준비되지 않았습니다.");
    await expect(page.getByRole("navigation", { name: "현재 위치" })).toContainText("알림 설정");

    const puts: string[] = [];
    page.on("request", (r) => {
      if (r.method() === "PUT" && r.url().includes("/v1/notifications/prefs")) puts.push(r.postData() ?? "");
    });
    const input = page.getByLabel("사내 업무메일 주소");
    const save = page.getByRole("button", { name: "저장", exact: true });
    await expect(save).toBeDisabled();

    // 다른 도메인 — 보내지 않고 안내
    await input.pressSequentially("fixture@example.com", { delay: 5 });
    await save.click();
    await expect(page.getByRole("alert")).toContainText("사내 업무메일(@korail.com) 주소만 넣을 수 있습니다.");
    expect(puts).toEqual([]);

    // 한 자씩 쳐도 치는 동안은 저장하지 않는다
    await input.fill("");
    await input.pressSequentially(ADDRESS.toUpperCase(), { delay: 5 });
    expect(puts).toEqual([]);
    await shot(page, "settings-typed");
    await save.click();
    await expect(page.getByTestId("notify-save-status")).toHaveText("저장했습니다.");
    expect(puts).toHaveLength(1);
    await expect(input).toHaveValue(ADDRESS); // 서버가 소문자로 맞춘 값
    await expectNoRunWord(page);
    await expectNoInternalIds(page);

    // 받지 않기 — 새로 고쳐도 남는다
    await page.getByRole("checkbox", { name: /메일 알림 받지 않기/ }).check();
    await save.click();
    await expect(page.getByTestId("notify-save-status")).toHaveText("저장했습니다.");
    await page.reload();
    await expect(page.getByLabel("사내 업무메일 주소")).toHaveValue(ADDRESS);
    await expect(page.getByRole("checkbox", { name: /메일 알림 받지 않기/ })).toBeChecked();
    await shot(page, "settings-saved");
    await clearPrefs(page);
  });

  test("공용 계정 — 메일 주소 칸 대신 안내, 관리자 화면은 열리지 않는다", async ({ page }) => {
    await loginGuest(page);
    await expect(bell(page)).toBeVisible();
    await expect(topBar(page).getByRole("link", { name: /관리자 화면/ })).toHaveCount(0);
    await page.goto("/notifications/settings");
    await expect(page.getByTestId("notify-no-mail-account")).toContainText("공용 계정은 메일 알림을 받지 않습니다.");
    await expect(page.getByLabel("사내 업무메일 주소")).toHaveCount(0);
    await page.goto("/admin");
    await expect(page.getByTestId("access-admin")).toContainText("관리자만 볼 수 있는 화면입니다.");
    const r = await page.request.get("/v1/admin/overview");
    expect(r.status()).toBe(403);
  });
});

test.describe("관리자 화면", () => {
  test("관리자 토큰 — 메일 설정 필요와 빠진 항목의 이름, 시험 알림이 관리자 알림함에 들어온다", async ({ page }) => {
    await login(page);
    await topBar(page).getByRole("link", { name: /관리자 화면/ }).click();
    await expect(page).toHaveURL(/\/admin$/);
    await expect(page.getByRole("heading", { name: "관리자 화면" })).toBeVisible();
    await expect(page.getByRole("tab", { name: "알림·설정" })).toHaveAttribute("aria-selected", "true");
    const needed = page.getByTestId("mail-needed");
    await expect(needed).toContainText("메일 설정 필요");
    await expect(needed.getByRole("list", { name: "빠진 메일 설정 항목" }).getByRole("listitem")).toHaveText(NAMES);
    await shot(page, "admin-mail-needed");

    await page.getByRole("button", { name: "시험 알림 보내기" }).click();
    await expect(page.getByText("메일 설정이 없어 메일은 보내지 않았습니다.")).toBeVisible();
    const inbox = page.getByRole("region", { name: /관리자 알림함/ });
    await expect(inbox.getByRole("link", { name: /시험 알림/ }).first()).toBeVisible();
    await expect(inbox).toContainText(/안 읽음 \d+건/);
    await expect(topBar(page).getByRole("link", { name: /안 읽은 관리자 알림 \d+건/ })).toBeVisible();
    await shot(page, "admin-inbox");
    await inbox.getByRole("button", { name: "모두 읽음" }).click();
    await expect(inbox).not.toContainText("안 읽음");
    await expect(topBar(page).getByRole("link", { name: "관리자 화면", exact: true })).toBeVisible();
    await expectNoRunWord(page);
    await expectNoInternalIds(page);

    // 관리자 알림은 본인 알림함(종)에 섞이지 않는다
    await bell(page).click();
    await expect(page.getByRole("dialog", { name: "알림" }).getByText("새 알림이 없습니다.")).toBeVisible();
  });

  for (const width of [390, 360]) {
    test(`좁은 화면 ${width}px — 종의 목록·알림 설정·관리자 화면이 넘치지 않는다`, async ({ page }) => {
      await page.setViewportSize({ width, height: 780 });
      await login(page);
      await page.goto("/admin");
      await expect(page.getByTestId("mail-needed")).toBeVisible();
      await noOverflow(page);
      await shot(page, `admin-${width}`);
      // 위쪽 막대 — 종·관리자 단추가 더해져도 검색칸과 겹치지 않는다
      const search = await page.getByRole("combobox", { name: "제안서·자료 통합 검색" }).boundingBox();
      const admin = await topBar(page).getByRole("link", { name: /관리자 화면/ }).boundingBox();
      const bellBox = await bell(page).boundingBox();
      expect(search!.width).toBeGreaterThanOrEqual(100);
      expect(search!.x + search!.width).toBeLessThanOrEqual(admin!.x);
      expect(admin!.x + admin!.width).toBeLessThanOrEqual(bellBox!.x);
      expect(bellBox!.x + bellBox!.width).toBeLessThanOrEqual(width);
      await bell(page).click();
      const panel = page.getByTestId("notification-panel");
      await expect(panel).toBeVisible();
      const box = await panel.boundingBox();
      expect(box!.x).toBeGreaterThanOrEqual(0);
      expect(box!.x + box!.width).toBeLessThanOrEqual(width);
      await noOverflow(page);
      await shot(page, `bell-${width}`);
      await page.keyboard.press("Escape");
      await expect(panel).toBeHidden();
      await page.goto("/notifications/settings");
      await expect(page.getByRole("heading", { name: "알림 설정" })).toBeVisible();
      await noOverflow(page);
    });
  }
});
