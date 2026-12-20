/** 오류·건의 (ADR 0098)
 *  - 모든 화면 오른쪽 아래에 [오류·건의] 단추 — 홈·① 입력·③ 초안(아래 막대가 있는 화면)·과제 폴더·관리자 화면에서 보이고,
 *    아래에 붙은 막대(단계 이동·저장·요약 막대)와 겹치지 않는다. 좁은 화면(390·360px)도.
 *  - 로그인 전에 누르면 로그인 창 → 로그인하면 대화상자가 이어서 열린다. 내용은 한 자씩 쳐도 [보내기] 때만 간다.
 *  - 접수한 것이 관리자 토큰으로 `/admin?tab=feedback` 에 보인다(계정은 "직원"으로만, 경로의 번호는 가려진다).
 *  e2e 서버(가짜 모드)에는 메일 설정이 없다 — 메일은 어디에도 가지 않는다. 글은 지어낸 것이다.
 *  RRA_FEEDBACK_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Locator, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { createRun, expectNoRunWord, login, loginGuest, loginStaff, mainNav, STAFF_NO, waitFiguresDone } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_FEEDBACK_SHOTS ?? "";
/** 실행마다 다른 글 — 서버는 시험 사이에 상태를 쥐고 있다(같은 서버를 다시 쓸 때 앞의 접수와 섞이지 않게) */
const STAMP = Date.now().toString(36);

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: false });
}

const fab = (page: Page) => page.getByTestId("feedback-button");
const dialog = (page: Page) => page.getByRole("dialog", { name: "오류·건의 보내기" });

type Box = { x: number; y: number; width: number; height: number };
const overlaps = (a: Box, b: Box) => a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;

/** 단추가 보이고, 화면 안에 있고, 아래에 붙은 막대·주어진 조작과 겹치지 않는다 */
async function expectClear(page: Page, others: Locator[] = []) {
  await expect(fab(page)).toBeVisible();
  // 단추 자리는 한 프레임 뒤에 잡힌다(움직일 때 0.15초 걸린다) — 두 번 잰 자리가 같아질 때까지 기다린다
  let last = "";
  await expect
    .poll(async () => {
      await page.waitForTimeout(250);
      const now = JSON.stringify(await fab(page).boundingBox());
      const same = now === last;
      last = now;
      return same;
    })
    .toBe(true);
  const me = (await fab(page).boundingBox())!;
  const view = page.viewportSize()!;
  expect(me.x + me.width, "오른쪽 넘침").toBeLessThanOrEqual(view.width);
  expect(me.y + me.height, "아래 넘침").toBeLessThanOrEqual(view.height);
  for (const id of ["stepnav", "save-bar", "precheck-summary-bar"]) {
    const bar = page.getByTestId(id);
    if ((await bar.count()) === 0 || !(await bar.first().isVisible())) continue;
    const box = await bar.first().boundingBox();
    if (box) expect(overlaps(me, box), `${id} 와 겹침`).toBe(false);
  }
  for (const other of others) {
    await other.scrollIntoViewIfNeeded();
    const box = await other.boundingBox();
    if (box) expect(overlaps((await fab(page).boundingBox())!, box), `${await other.textContent()} 를 가림`).toBe(false);
  }
}

async function csrf(page: Page): Promise<string> {
  return page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "");
}

async function send(page: Page, text: string, kind: "오류" | "건의" = "오류") {
  const box = dialog(page);
  await expect(box).toBeVisible();
  await box.getByRole("radio", { name: new RegExp(kind) }).check();
  const posts: string[] = [];
  const watch = (r: { method(): string; url(): string }) => {
    if (r.method() === "POST" && r.url().endsWith("/v1/feedback")) posts.push(r.url());
  };
  page.on("request", watch);
  await box.getByLabel("내용").pressSequentially(text, { delay: 5 });
  expect(posts, "치는 동안 보내지 않는다").toEqual([]);
  await box.getByRole("button", { name: "보내기" }).click();
  await expect(box.getByTestId("feedback-done")).toContainText("접수했습니다.");
  expect(posts).toHaveLength(1);
  page.off("request", watch);
  await box.getByRole("button", { name: "확인" }).click();
  await expect(box).toBeHidden();
}

test.describe("오류·건의 단추", () => {
  test("로그인 전 홈 — 단추가 보이고, 누르면 로그인 → 이어서 대화상자, 한 자씩 쳐서 보낸다", async ({ page }) => {
    await page.goto("/");
    await expectClear(page);
    await fab(page).click();
    const login = page.getByRole("dialog", { name: "로그인" });
    await expect(login).toBeVisible();
    await login.getByRole("tab", { name: "철도연구원 직원(사번)" }).click();
    await login.getByLabel("사번", { exact: true }).fill(STAFF_NO);
    await login.getByRole("button", { name: "로그인", exact: true }).click();
    await expect(login).toBeHidden();
    const box = dialog(page);
    await expect(box).toBeVisible();
    await expect(box.getByTestId("feedback-screen")).toHaveText("연구작업실");
    await expect(box.getByText("사번·비밀번호·제안서 본문은 적지 마십시오.")).toBeVisible();
    await shot(page, "feedback-dialog");
    await send(page, `홈 화면 시험 건의 ${STAMP}`, "건의");
  });

  test("Esc 로 닫고, 대화상자 안에서만 포커스가 돈다", async ({ page }) => {
    await loginStaff(page);
    await fab(page).click();
    const box = dialog(page);
    await expect(box.getByLabel("내용")).toBeFocused();
    for (const key of ["Tab", "Tab", "Tab", "Tab", "Tab", "Tab", "Tab", "Shift+Tab", "Shift+Tab", "Shift+Tab", "Shift+Tab"]) {
      await page.keyboard.press(key);
      expect(await box.evaluate((el) => el.contains(document.activeElement)), key).toBe(true);
    }
    await page.keyboard.press("Escape");
    await expect(box).toBeHidden();
    await expect(fab(page)).toBeFocused(); // 닫으면 단추로 돌아온다
  });

  test("① 입력·과제 폴더 — 단추가 보이고 아래 막대·조작을 가리지 않는다, 메뉴의 '오류·건의'", async ({ page }) => {
    await loginStaff(page);
    await expect(page).toHaveURL(/\/new$/);
    await expectClear(page, [page.getByRole("button", { name: /유사과제 확인/ }).first()]);

    const r = await page.request.post("/v1/projects", { headers: { "X-RRA-CSRF": await csrf(page) }, data: { title: "지어낸 시험 과제" } });
    expect(r.ok(), await r.text()).toBeTruthy();
    const id = ((await r.json()) as { project: { id: string } }).project.id;
    await page.goto(`/projects/${id}`);
    await expect(page.getByRole("heading", { name: "지어낸 시험 과제" }).first()).toBeVisible();
    await expectClear(page);
    await fab(page).click();
    await expect(dialog(page).getByTestId("feedback-screen")).toHaveText("내 과제 › 과제 폴더"); // 과제 제목은 넣지 않는다
    await page.keyboard.press("Escape");

    // 메뉴의 "오류·건의" 도 같은 대화상자를 연다
    await mainNav(page).getByRole("button", { name: "오류·건의" }).click();
    await expect(dialog(page)).toBeVisible();
    await page.keyboard.press("Escape");
  });

  test("③ 초안(아래 막대가 있는 화면) — 막대 위에 있고, 접수한 것이 관리자 화면에 보인다(제안서 번호·제목 없이)", async ({ page, browser }) => {
    test.setTimeout(150_000);
    await loginStaff(page, "E2E-0002");
    // 재순위 모델이 있는 기계에서는 서버의 첫 유사과제 판정이 모델을 읽느라 helpers 의 10초를 넘길 수 있다 — 미리 한 번 부른다
    const warm = { current_state: "지어낸 시험 문장", root_cause: "지어낸 원인", limitation: "지어낸 한계", goal: "지어낸 목표" };
    await page.request.post("/v1/precheck?stage=rule", { headers: { "X-RRA-CSRF": await csrf(page) }, data: warm, timeout: 90_000 });
    const runId = await createRun(page);
    await expect(page.getByTestId("stepnav")).toBeVisible();
    await expectClear(page, [page.getByTestId("stepnav-next")]);
    await shot(page, "feedback-draft");
    await fab(page).click();
    await expect(dialog(page).getByTestId("feedback-screen")).toHaveText("내 과제 › ③ 초안 보기");
    const text = `초안 화면 시험 오류 ${STAMP}`;
    await send(page, text);

    // ④ 직접 수정 — 저장 막대(sticky)와 단계 이동 막대 위에, [새 버전으로 저장] 을 가리지 않는다(1280·390px)
    await waitFiguresDone(page, runId);
    await page.goto(`/runs/${runId}/edit`);
    const saveButton = page.getByRole("button", { name: /새 버전으로 저장/ });
    await expect(page.getByTestId("save-bar")).toBeVisible();
    await expectClear(page, [saveButton]);
    await page.setViewportSize({ width: 390, height: 844 });
    await expect(page.getByTestId("save-bar")).toBeVisible();
    await expectClear(page, [saveButton]);

    const admin = await browser.newPage();
    await login(admin);
    await admin.goto("/admin?tab=feedback");
    const row = admin.getByTestId("feedback-row").filter({ hasText: text });
    await expect(row).toHaveCount(1);
    await expect(row).toContainText("오류");
    await expect(row).toContainText("내 과제 › ③ 초안 보기");
    await expect(row).toContainText("/runs/:id/draft");
    await expect(row).toContainText("직원");
    await expect(row).not.toContainText(runId);
    await expect(row).not.toContainText("E2E-0002");
    await expectClear(admin);
    await expectNoRunWord(admin);
    await expectNoInternalIds(admin, admin.getByRole("list", { name: "접수 목록" }));
    await shot(admin, "feedback-admin");
    await row.getByRole("button", { name: /처리함으로/ }).click();
    await expect(row).toContainText("처리함");
    await admin.close();
  });
});

for (const width of [390, 360]) {
  test(`좁은 화면 ${width}px — 단추는 아이콘만, 막대를 가리지 않고 대화상자가 넘치지 않는다`, async ({ page }) => {
    await page.setViewportSize({ width, height: 780 });
    await loginGuest(page);
    await expectClear(page);
    const me = (await fab(page).boundingBox())!;
    expect(me.width).toBeLessThanOrEqual(44);
    await fab(page).click();
    const box = dialog(page);
    await expect(box).toBeVisible();
    const db = (await box.boundingBox())!;
    expect(db.x).toBeGreaterThanOrEqual(0);
    expect(db.x + db.width).toBeLessThanOrEqual(width);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
    if (width === 390) {
      await shot(page, "feedback-dialog-390");
      await send(page, `좁은 화면 시험 건의 ${STAMP}`, "건의");
    } else {
      await page.keyboard.press("Escape");
    }
  });
}
