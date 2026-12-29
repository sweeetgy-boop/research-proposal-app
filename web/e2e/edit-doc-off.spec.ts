/** 편집 화면 스위치가 꺼져 있을 때(저장소 기본) — 들어가는 단추가 없고, 주소로 열어도 편집기가 뜨지 않는다 (ADR 0133) */
import { expect, test } from "@playwright/test";
import { makeRun, signIn } from "./helpers-editor";

test("스위치가 꺼져 있으면 단추도 화면도 없고, 편집기 파일을 받지 않는다", async ({ browser, page }) => {
  test.setTimeout(120_000);
  const chunks: string[] = [];
  page.on("request", (r) => /EditorScreen/.test(r.url()) && chunks.push(r.url()));
  const runId = await makeRun(browser);
  await signIn(page);
  const health = page.waitForResponse((r) => r.url().endsWith("/healthz"));
  await page.goto(`/runs/${runId}/edit`);
  expect(((await (await health).json()) as { features: Record<string, boolean> }).features.editor).toBe(false);
  await expect(page.getByRole("heading", { name: /연구목적/ }).first()).toBeVisible();
  await expect(page.getByTestId("editor-link")).toHaveCount(0);
  expect(chunks).toEqual([]);
  await page.goto(`/editor/${runId}`);
  await expect(page.getByRole("main")).toBeVisible();
  await expect(page.getByTestId("editor-doc")).toHaveCount(0);
  expect((await page.request.get(`/v1/editor/${runId}`)).status()).toBe(404);
});
