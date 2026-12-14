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

test("과제안을 바꾼 뒤 겹치는 과제가 걸리면 ② 에서 확인을 받고, ③ 에서 초안이 생성된다", async ({ page }) => {
  await login(page);
  await fillIdea(page);
  await goPrecheck(page);
  const next = page.getByRole("button", { name: /다음: 선행연구 브리핑/ });
  await expect(next).toBeEnabled(); // AI 판정: 일부 겹침 — 표만 보면 확인할 과제가 없다
  await expect(page.getByTestId("overlap-gate")).toHaveCount(0);

  // 과제안을 직접 고친다 → 입력(연구목표)이 바뀐다 — ② 가 판정한 입력과 달라진다 (추천 과제안을 골라도 같다)
  await page.getByRole("button", { name: "직접 작성" }).first().click();
  await page.getByLabel("연구목표", { exact: true }).fill("검측 이력 기반 보수 우선순위 산정 방법 개발");
  await page.getByRole("button", { name: "이 내용으로 확정" }).click();
  await expect(page.getByText(/고친 과제안을 입력에 반영했습니다/).first()).toBeVisible();

  // [다음] — 바뀐 입력으로 겹치는 과제가 있으면 넘어가지 않고 어떤 과제인지 보인다
  await next.click();
  const gate = page.getByTestId("overlap-gate");
  await expect(gate).toBeVisible();
  await expect(gate.getByRole("list", { name: "겹치는 기존 과제" }).getByRole("listitem").first()).toBeVisible();
  await expect(page).toHaveURL(/\/new\/precheck$/);
  await expect(next).toBeDisabled();
  await shot(page, "precheck");
  await expectNoInternalIds(page, gate);

  // 새로 고침해도 겹치는 과제 안내가 남는다. 확인란에 표시해야 넘어간다
  await page.reload();
  await expect(page.getByTestId("overlap-gate")).toBeVisible();
  await page.getByLabel("겹치는 과제를 확인했고, 차별화해서 진행합니다").check();
  await expect(next).toBeEnabled();
  await next.click();
  await expect(page).toHaveURL(/\/new\/brief$/);

  // 이전 단계로 갔다 와도 확인이 남는다
  await page.getByRole("button", { name: /이전 단계: 유사과제 확인/ }).click();
  await expect(page).toHaveURL(/\/new\/precheck$/);
  await expect(page.getByLabel("겹치는 과제를 확인했고, 차별화해서 진행합니다")).toBeChecked();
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

test("확인 없이 생성 요청이 가면: 내부 문구 대신 안내와 [유사과제 확인 단계로], 적은 답은 남는다", async ({ page }) => {
  await login(page);
  await fillIdea(page);
  await goPrecheck(page);
  await page.getByRole("button", { name: /다음: 선행연구 브리핑/ }).click();
  await expect(page).toHaveURL(/\/new\/brief$/);
  await page.getByRole("button", { name: /다음: 보강 질문/ }).click();
  await expect(page).toHaveURL(/\/new\/clarify$/);
  const answer = page.locator("#clarify-form textarea").first();
  await expect(answer).toBeVisible({ timeout: 30_000 });
  await answer.fill("경부선 일반철도 구간");

  // ② 를 지난 뒤 입력이 바뀐 것처럼 — 생성 요청의 과제명만 바꿔 보낸다 (판정을 받은 지 오래됐거나 서버가 다시 뜬 경우와 같은 결과)
  await page.route("**/v1/runs", async (route) => {
    if (route.request().method() !== "POST") return route.fallback();
    const body = route.request().postDataJSON();
    await route.continue({ postData: JSON.stringify({ ...body, goal: `${body.goal} 방법 개발` }) });
  });
  await page.getByRole("button", { name: "답하고 생성 시작" }).click();
  const box = page.getByTestId("overlap-unconfirmed");
  await expect(box).toBeVisible();
  await expect(box).toContainText("겹치는 기존 과제가 있습니다. 유사과제 확인 단계에서 확인해 주세요.");
  await expect(box).not.toContainText(/409|acknowledged|상태 충돌/);
  await expect(answer).toHaveValue("경부선 일반철도 구간");
  await shot(page, "clarify-409");
  await page.unrouteAll({ behavior: "ignoreErrors" });

  await box.getByRole("button", { name: "유사과제 확인 단계로" }).click();
  await expect(page).toHaveURL(/\/new\/precheck$/);
  // 다녀와도 답이 남는다
  await page.getByRole("button", { name: /다음: 선행연구 브리핑/ }).click();
  await page.getByRole("button", { name: /다음: 보강 질문/ }).click();
  await expect(page.locator("#clarify-form textarea").first()).toHaveValue("경부선 일반철도 구간", { timeout: 30_000 });
});
