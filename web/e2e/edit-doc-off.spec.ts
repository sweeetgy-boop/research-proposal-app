/** 편집 화면 스위치를 껐을 때 — 들어가는 단추가 없고, 주소로 열어도 편집기가 뜨지 않는다 (ADR 0133). 끈 설정으로 이 시험만의 서버를 띄운다. */
import { spawn, type ChildProcess } from "node:child_process";
import path from "node:path";
import { expect, test } from "@playwright/test";
import { makeRun, signIn } from "./helpers-editor";

const PORT = Number(process.env.RRA_E2E_OFF_PORT ?? Number(process.env.RRA_E2E_PORT ?? 8010) + 2);
const BASE = `http://127.0.0.1:${PORT}`;
let server: ChildProcess;

test.beforeAll(async () => {
  test.setTimeout(90_000);
  const env = { ...process.env, RRA_FAKE_LLM: "1", RRA_FAKE_FIGURE_DELAY: "0", RRA_API_TOKEN: process.env.RRA_E2E_TOKEN ?? "e2e-token-1234", RRA_STATIC_DIR: "web/dist" };
  server = spawn(process.execPath, [path.join(import.meta.dirname, "editor-server.mjs"), String(PORT), "off"], { env, stdio: "inherit" });
  await expect
    .poll(async () => {
      // 이미 떠 있던 남의 서버를 이 시험의 것으로 알지 않게
      if (server.exitCode !== null) throw new Error(`편집 화면을 끈 서버가 끝났습니다 (${server.exitCode})`);
      return fetch(`${BASE}/healthz`).then((r) => r.ok, () => false);
    }, { timeout: 60_000 })
    .toBe(true);
});
test.afterAll(async () => {
  if (server.exitCode !== null) return;
  const ended = new Promise((done) => server.once("exit", done));
  server.kill("SIGTERM");
  await ended;
});

test("스위치가 꺼져 있으면 단추도 화면도 없고, 편집기 파일을 받지 않는다", async ({ browser }) => {
  test.setTimeout(120_000);
  const context = await browser.newContext({ baseURL: BASE, locale: "ko-KR" });
  const page = await context.newPage();
  const chunks: string[] = [];
  page.on("request", (r) => /EditorScreen/.test(r.url()) && chunks.push(r.url()));
  const runId = await makeRun(browser, BASE);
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
  await context.close();
});
