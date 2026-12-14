/** 겹치는 기존 과제 확인 (2026-12-14) — 운영에서 ③ [초안 생성] 이 "상태 충돌 (409) … acknowledged=true …" 로 막히던 경로.
 *  ② 에서 추천 과제안을 고르면 입력이 바뀌고, 서버는 생성 때 바뀐 입력으로 겹치는 과제를 다시 판정한다. 이제 ② [다음] 이 같은 판정을
 *  물어 어떤 과제와 겹치는지 보이고 확인을 받는다. 확인은 ③ 까지 남아 생성 요청에 실린다. */
import fs from "node:fs";
import path from "node:path";
import { expect, test, type Page } from "@playwright/test";
import { fillIdea, goPrecheck, login } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_SHOTS;

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `2026-12-14-overlap-gate-${name}.png`), fullPage: false });
}

const ACK = "겹치는 과제를 확인했고, 차별화해서 진행합니다";

test("겹치는 과제가 있으면 ② 에서 어떤 과제인지 보이고, 확인이 ③ 까지 남아 초안이 생성된다", async ({ page }) => {
  await login(page);
  await fillIdea(page, " (중복)"); // 가짜 Argon 이 첫 후보를 '같다' 로 판정 → 겹치는 과제
  await goPrecheck(page);
  const next = page.getByRole("button", { name: /다음: 선행연구 브리핑/ });
  const gate = page.getByTestId("overlap-gate");
  await expect(gate).toBeVisible();
  await expect(gate.getByRole("list", { name: "겹치는 기존 과제" }).getByRole("listitem").first()).toBeVisible(); // 어떤 과제와 겹치는지
  await expect(next).toBeDisabled();
  await shot(page, "precheck");
  await expectNoInternalIds(page, gate);

  // 확인란에 표시해야 넘어간다. 새로 고침해도 표시가 남는다
  await page.getByLabel(ACK).check();
  await expect(next).toBeEnabled();
  await page.reload();
  await expect(page.getByLabel(ACK)).toBeChecked();
  await page.getByRole("button", { name: /다음: 선행연구 브리핑/ }).click();
  await expect(page).toHaveURL(/\/new\/brief$/);

  // 이전 단계로 갔다 와도 확인이 남는다
  await page.getByRole("button", { name: /이전 단계: 유사과제 확인/ }).click();
  await expect(page).toHaveURL(/\/new\/precheck$/);
  await expect(page.getByLabel(ACK)).toBeChecked();
  await page.getByRole("button", { name: /다음: 선행연구 브리핑/ }).click();
  await expect(page).toHaveURL(/\/new\/brief$/);
  await page.getByRole("button", { name: /다음: 보강 질문/ }).click();
  await expect(page).toHaveURL(/\/new\/clarify$/);

  // ③ 새로 고침 뒤에도 확인이 실려 초안이 생성된다 (409 없음)
  await page.reload();
  const start = page.getByRole("button", { name: /초안 생성 시작|답하고 생성 시작/ });
  await expect(start).toBeVisible({ timeout: 30_000 });
  const posted = page.waitForRequest((r) => r.method() === "POST" && new URL(r.url()).pathname === "/v1/runs");
  await start.click();
  expect((await posted).postDataJSON().acknowledged).toBe(true);
  await expect(page).toHaveURL(/\/runs\/[0-9a-f-]+(\/draft)?$/, { timeout: 30_000 });
  await expect(page.getByRole("heading", { name: "초안 본문" })).toBeVisible({ timeout: 30_000 });
});

test("과제안을 바꾼 뒤 서버가 알려 준 과제(표에 없던 과제)도 [다음] 때 보이고 확인을 받는다", async ({ page }) => {
  await login(page);
  await fillIdea(page);
  await goPrecheck(page);
  const next = page.getByRole("button", { name: /다음: 선행연구 브리핑/ });
  await expect(next).toBeEnabled(); // AI 판정: 일부 겹침 — 표만 보면 확인할 과제가 없다
  await expect(page.getByTestId("overlap-gate")).toHaveCount(0);

  // 과제안을 고른 뒤의 입력으로 서버가 막을 과제가 있다고 답하는 경우 (운영: 고른 과제안이 사내 과제와 규칙 기준으로 겹침)
  await page.route("**/v1/precheck/choices", async (route) => {
    const res = await route.fetch();
    const body = await res.json();
    const row = { ...(body.alerts[0] ?? {}), doc_id: "own:e2e-new", title: "표에 없던 기존 과제 (가짜)", blocking: true, merged_ids: [] };
    await route.fulfill({ response: res, json: { ...body, blocking: true, alerts: [row, ...body.alerts] } });
  });
  await page.getByRole("button", { name: "이 안으로 진행" }).first().click();
  await expect(page.getByText(/과제안 1번을 입력에 반영했습니다/).first()).toBeVisible();
  await next.click();
  const gate = page.getByTestId("overlap-gate");
  await expect(gate).toBeVisible();
  await expect(gate).toContainText("표에 없던 기존 과제 (가짜)");
  await expect(page).toHaveURL(/\/new\/precheck$/); // 넘어가지 않는다
  await expect(next).toBeDisabled();
  await page.getByLabel(ACK).check();
  await next.click();
  await expect(page).toHaveURL(/\/new\/brief$/);
  await page.unrouteAll({ behavior: "ignoreErrors" });
});

test("확인 없이 생성 요청이 가면: 내부 문구 대신 안내와 [유사과제 확인 단계로], 적은 답은 남는다", async ({ page }) => {
  await login(page);
  await fillIdea(page, " (중복)");
  await goPrecheck(page);
  await page.getByLabel(ACK).check();
  await page.getByRole("button", { name: /다음: 선행연구 브리핑/ }).click();
  await expect(page).toHaveURL(/\/new\/brief$/);
  await page.getByRole("button", { name: /다음: 보강 질문/ }).click();
  await expect(page).toHaveURL(/\/new\/clarify$/);
  const answer = page.locator("#clarify-form textarea").first();
  await expect(answer).toBeVisible({ timeout: 30_000 });
  await answer.fill("경부선 일반철도 구간");

  // 확인이 실리지 않은 채 요청이 간 경우 — 서버는 그대로 막는다 (확인 없이 생성되지 않는다)
  await page.route("**/v1/runs", async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    await route.continue({ postData: JSON.stringify({ ...route.request().postDataJSON(), acknowledged: false }) });
  });
  await page.getByRole("button", { name: "답하고 생성 시작" }).click();
  const box = page.getByTestId("overlap-unconfirmed");
  await expect(box).toBeVisible();
  await expect(box).toContainText("겹치는 기존 과제가 있습니다. 유사과제 확인 단계에서 확인해 주세요.");
  await expect(box).not.toContainText(/409|acknowledged|상태 충돌/);
  await expect(answer).toHaveValue("경부선 일반철도 구간");
  await shot(page, "clarify-409");
  await page.unrouteAll({ behavior: "ignoreErrors" });

  // [유사과제 확인 단계로] → 어떤 과제인지 다시 보인다 → 다녀와도 답이 남고, 이번에는 생성된다
  await box.getByRole("button", { name: "유사과제 확인 단계로" }).click();
  await expect(page).toHaveURL(/\/new\/precheck$/);
  await expect(page.getByTestId("overlap-gate")).toBeVisible();
  await expect(page.getByLabel(ACK)).toBeChecked();
  await page.getByRole("button", { name: /다음: 선행연구 브리핑/ }).click();
  await page.getByRole("button", { name: /다음: 보강 질문/ }).click();
  await expect(page.locator("#clarify-form textarea").first()).toHaveValue("경부선 일반철도 구간", { timeout: 30_000 });
  await page.getByRole("button", { name: "답하고 생성 시작" }).click();
  await expect(page.getByRole("heading", { name: "초안 본문" })).toBeVisible({ timeout: 30_000 });
});
