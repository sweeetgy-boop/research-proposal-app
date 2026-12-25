/** 과제 폴더 보고서 [한글 파일 내려받기] (ADR 0120) — 가짜 모드.
 *  빈 보고서를 붙인다(빈 양식 안내) → [내용 넣기·고치기]에서 한 자씩 쳐서 고치고 저장 → 단추를 눌러 받는다 → 받은 파일 안에 고친 글이 있다.
 *  양식 원본이 있는 컴퓨터에서는 원본 채움, 없는 곳(CI)에서는 항목 정리본이다 — 화면 안내가 응답 머리와 맞는지 본다.
 *  좁은 화면(390·360px) 넘침 없음. RRA_REPORTS_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";
import { expectNoRunWord, loginStaff } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_REPORTS_SHOTS ?? "";
const GOAL = "지어낸 배수로 막힘을 영상으로 판독한다";
const PAPER = "지어낸 배수로 판독 논문";

/** 내려받은 HWPX(zip)의 첫 섹션 글 — 로컬 파일 머리를 따라간다 */
function sectionTexts(file: string): string[] {
  const buf = fs.readFileSync(file);
  let at = 0;
  while (at + 30 <= buf.length && buf.readUInt32LE(at) === 0x04034b50) {
    const size = buf.readUInt32LE(at + 18);
    const nameLen = buf.readUInt16LE(at + 26);
    const name = buf.subarray(at + 30, at + 30 + nameLen).toString("utf8");
    const start = at + 30 + nameLen + buf.readUInt16LE(at + 28);
    const data = buf.subarray(start, start + size);
    if (name === "Contents/section0.xml") {
      const xml = (buf.readUInt16LE(at + 8) === 8 ? zlib.inflateRawSync(data) : data).toString("utf8");
      return [...xml.matchAll(/<hp:t>([^<]*)<\/hp:t>/g)].map((m) => m[1]!);
    }
    at = start + size;
  }
  throw new Error("section0.xml 을 찾지 못했습니다");
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

test("보고서를 고쳐 저장하고 한글 파일로 내려받으면 고친 글이 들어 있다 — 좁은 화면(390·360px)도", async ({ page }) => {
  test.setTimeout(120_000);
  await loginStaff(page);
  const csrf = await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "");
  const made = await page.request.post("/v1/projects", { headers: { "X-RRA-CSRF": csrf }, data: { title: "지어낸 보고서 내려받기 시험 과제" } });
  expect(made.status()).toBe(201);
  await page.goto(`/projects/${(await made.json()).project.id}`);

  const attach = page.getByRole("form", { name: "보고서 붙이기" });
  await attach.getByRole("radio", { name: "완료 보고서" }).check();
  await attach.getByRole("button", { name: "보고서 붙이기" }).click();
  const list = page.getByRole("list", { name: "붙인 보고서" });
  const button = list.getByRole("button", { name: "완료 보고서 한글 파일 내려받기" });
  await expect(list.getByText("적힌 내용이 없어 빈 양식으로 내려받습니다.")).toBeVisible();

  // 갓 붙인 빈 보고서도 받아진다
  const [blank] = await Promise.all([page.waitForEvent("download"), button.click()]);
  expect(sectionTexts(await blank.path()).join("\n")).not.toContain(GOAL);

  await list.getByRole("button", { name: /내용 넣기·고치기/ }).click();
  const editor = list.getByRole("group", { name: /내용$/ });
  await editor.getByLabel("2. 연구목표").pressSequentially(GOAL, { delay: 10 });
  await editor.getByRole("button", { name: "3. 참여연구원 연구논문 실적 줄 더하기" }).click();
  await editor.getByRole("group", { name: "3. 참여연구원 연구논문 실적 1번째 줄" }).getByLabel("논문명").pressSequentially(PAPER, { delay: 10 });
  await editor.getByRole("button", { name: "저장" }).click();
  await expect(editor).toHaveCount(0);
  await expect(list.getByText(/빈 양식으로/)).toHaveCount(0);

  const answer = page.waitForResponse((r) => r.url().endsWith("/hwpx"));
  const [file] = await Promise.all([page.waitForEvent("download"), button.click()]);
  expect(file.suggestedFilename()).toMatch(/^연구완료 \(중간\) 보고서_\d{8}\.hwpx$/);
  const texts = sectionTexts(await file.path()).join("\n");
  expect(texts).toContain(GOAL);
  expect(texts).toContain(PAPER);
  const form = (await answer).headers()["x-rra-form"];
  await expect(list.getByTestId("report-download-status")).toHaveText(
    form === "original" ? /양식 원본의 칸을 채운 한글 파일/ : /양식 원본이 없어 항목 정리본으로/,
  );
  await expectNoRunWord(page);
  await expectNoInternalIds(page);

  const panel = page.locator("section", { has: page.getByRole("heading", { name: "보고서 (중간·완료)" }) }).last();
  for (const width of [0, 390, 360]) {
    if (width) await page.setViewportSize({ width, height: 800 });
    await noOverflow(page);
    await expect(button).toBeVisible();
    if (SHOTS && width !== 360) {
      fs.mkdirSync(SHOTS, { recursive: true });
      await panel.screenshot({ path: path.join(SHOTS, `reports-download${width ? `-${width}` : ""}.png`) });
    }
  }
  const [narrow] = await Promise.all([page.waitForEvent("download"), button.click()]);
  expect(sectionTexts(await narrow.path()).join("\n")).toContain(GOAL);
});
