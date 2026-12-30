/** 연구보고서를 편집 화면에서 고치기 (ADR 0140 덧붙임) — 안내에서 그 자리로 바로 가기, 저장, 돌아온 화면·한글 파일의 글, 쓰는 중, 없어진 자리,
 *  저장하지 않고 떠난 목차가 로그아웃을 붙잡는지. 보고서는 이 파일이 스스로 만든다(지어낸 자료, 가짜 AI). */
import { expect, test, type Page } from "@playwright/test";
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { expectNoRunWord, loginStaff } from "./helpers";
import { cellOf, hwpxLines, save } from "./helpers-editor";
import { expectNoInternalIds } from "./helpers-text";

const ROOT = path.resolve(import.meta.dirname, "../..");
const SHOTS = process.env.RRA_REPORT_SHOTS ?? "";
const files = fs.mkdtempSync(path.join(os.tmpdir(), "rra-report-edit-e2e-"));
const WRITING = { timeout: 90_000 };
type Block = { id: string; kind: string; text?: string; origin?: string; refs?: unknown[] };
type View = { version: number; report: { chapters: { id: string; sections: { id: string; title: string; blocks: Block[] }[] }[] } };
let docId = "";

const viewOf = async (page: Page) => ((await (await page.request.get(`/v1/final-reports/${docId}`)).json()) as { final_report: View }).final_report;
const jobText = (page: Page) => page.getByTestId("job").getByRole("status");
const shot = async (page: Page, name: string) => {
  if (SHOTS) await page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
};
const paragraphs = (v: View) => v.report.chapters.flatMap((c) => c.sections.flatMap((s) => s.blocks)).filter((b) => b.kind === "paragraph" && /^[가-힣][^{]{20}/.test(b.text ?? ""));

async function start(page: Page) {
  await loginStaff(page, "E2E-0002");
  const headers = { "X-RRA-CSRF": await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "") };
  const { project } = (await (await page.request.post("/v1/projects", { headers, data: { title: "지어낸 편집 연결 과제" } })).json()) as { project: { id: string } };
  await page.goto(`/projects/${project.id}`);
  await page.getByTestId("final-report-panel").getByRole("button", { name: "연구보고서(최종보고서) 만들기" }).click();
  await expect(page).toHaveURL(/\/final-reports\/d-[a-z0-9]+$/);
  docId = page.url().split("/").pop()!;
  await page.getByTestId("drop-zone").locator("input[type=file]").setInputFiles(["sample-a.hwpx", "sample-b.docx"].map((n) => path.join(files, n)));
  await expect(page.getByRole("list", { name: "올린 자료" }).locator(":scope > li")).toHaveCount(2, { timeout: 60_000 });
  await page.getByRole("button", { name: "AI에게 목차 제안받기" }).click();
  await expect(page.getByRole("list", { name: "목차" })).toBeVisible({ timeout: 60_000 });
}

test.beforeAll(() => {
  const python = path.join(path.dirname(path.resolve(ROOT, process.env.RRA_BIN ?? ".venv/bin/rra")), "python");
  execFileSync(python, [path.join(import.meta.dirname, "final-report-files.py"), files], { cwd: ROOT });
});
test.afterAll(() => fs.rmSync(files, { recursive: true, force: true }));

test("안내에서 그 자리로 가서 고치고, 돌아온 화면과 한글 파일의 글이 같다", async ({ page }) => {
  test.setTimeout(240_000);
  await start(page);
  await page.getByRole("button", { name: "이 목차로 쓰기" }).click();
  await expect(jobText(page)).toContainText("쓰는 중");

  // 쓰는 중에는 이어 주는 단추가 없고, 주소로 열어도 고칠 수 없다
  await expect(page.getByTestId("editor-link")).toHaveCount(0);
  const refused = await page.request.get(`/v1/editor/${docId}`);
  expect(((await refused.json()) as { editable?: boolean }).editable ?? false).toBe(false);
  await expect(jobText(page)).toHaveText("끝났습니다", WRITING);

  // 숫자를 골라도 바뀌지 않는 표의 안내에서 편집 화면의 그 표로
  const numbers = page.getByTestId("check-numbers");
  await numbers.getByRole("radio").nth(1).check();
  await numbers.getByRole("button", { name: /^이 숫자로/ }).first().click();
  await numbers.getByRole("button", { name: "고른 숫자로 다시 쓰기" }).click();
  await expect(numbers).toContainText("본문에 들어갔습니다.", WRITING);
  await expect(jobText(page)).toHaveText("끝났습니다", WRITING);
  await page.getByTestId("outside-text").getByRole("button").first().click();
  const noticed = page.getByTestId("report-part").locator("figure").filter({ has: page.getByTestId("number-left") }).first();
  const link = noticed.getByTestId("editor-link");
  await expect(link).toBeVisible();
  const table = new URL((await link.getAttribute("href"))!, "http://x").searchParams.get("at")!;
  const began = Date.now();
  await link.click();
  await expect(page.getByTestId("editor-doc")).toBeVisible();
  await expect(cellOf(page, table)).toBeInViewport();
  test.info().annotations.push({ type: "연 시간(ms)", description: `${Date.now() - began}, 칸 ${await page.locator("[data-cell]").count()}` });
  await expect(page).toHaveURL(new RegExp(`/editor/${docId}$`));
  await expect(cellOf(page, table).locator(":focus")).toHaveCount(1);
  await shot(page, "11-editor-table");
  await expectNoRunWord(page);
  await expectNoInternalIds(page);

  // 문단으로 바로 — 커서가 그 문단의 끝에 있어 바로 이어 칠 수 있다
  const before = await viewOf(page);
  const target = paragraphs(before).at(-1)!;
  await page.goto(`/editor/${docId}?at=${target.id}`);
  const line = page.locator("[data-cell] [role=textbox]:focus p", { hasText: target.text!.slice(0, 20) }).first();
  await expect(line).toBeInViewport();
  await expect(page.locator("[data-cell] [role=textbox]:focus")).toHaveCount(1);
  await page.keyboard.insertText(" 직접 덧붙인 글이다.");
  await expect(line).toContainText("직접 덧붙인 글이다.");
  await save(page);
  const after = await viewOf(page);
  const mine = paragraphs(after).find((b) => b.text!.includes("직접 덧붙인 글이다."))!;
  expect(after.version).toBe(before.version + 1);
  expect({ id: mine.id, origin: mine.origin, refs: mine.refs }).toEqual({ id: target.id, origin: "user", refs: target.refs });

  // 연구보고서 화면과 한글 파일에도 같은 글
  const file = await page.request.get(`/v1/final-reports/${docId}/hwpx`);
  expect(file.ok()).toBeTruthy();
  expect(hwpxLines(await file.body()).join("\n")).toContain("직접 덧붙인 글이다.");
  await page.goto(`/final-reports/${docId}`);
  const chapter = after.report.chapters.find((c) => c.sections.some((s) => s.blocks.some((b) => b.id === mine.id)))!;
  await page.getByLabel("볼 곳").selectOption(chapter.id);
  await expect(page.locator(`[id="b-${mine.id}"]`)).toContainText("직접 덧붙인 글이다.");
  await shot(page, "12-body-link");

  // 없어진 자리
  await page.goto(`/editor/${docId}?at=gone-9`);
  await expect(page.getByText("찾는 자리가 없어졌습니다.", { exact: false })).toBeVisible();
  await expect(page).toHaveURL(new RegExp(`/editor/${docId}$`));
});

test("저장하지 않고 떠난 목차가 남아 있으면 로그아웃하기 전에 묻는다", async ({ page }) => {
  test.setTimeout(120_000);
  await start(page);
  await page.getByLabel("장 이름 2", { exact: true }).fill("고치던 장 이름");
  await page.getByRole("link", { name: "과제 폴더", exact: true }).first().click();
  const ask = page.getByRole("dialog", { name: "이 화면을 떠나시겠습니까?" });
  await expect(ask).toContainText("로그아웃하면 사라집니다");
  await ask.getByRole("button", { name: "그래도 나가기" }).click();
  await expect(page).toHaveURL(/\/projects\/p-[a-z0-9]+$/);
  await page.getByRole("button", { name: /로그아웃/ }).first().click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await shot(page, "13-logout-asks");
  await page.getByRole("dialog").getByRole("button", { name: /취소|머물기|닫기|돌아가기/ }).first().click();
  await page.evaluate(() => history.back());
  await expect(page.getByLabel("장 이름 2", { exact: true })).toHaveValue("고치던 장 이름");
});
