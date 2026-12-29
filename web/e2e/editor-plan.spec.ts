/** 편집 화면 — 연구계획서 (ADR 0133). 표 칸의 한글 조합·줄 더하기/지우기·실행 취소, 고칠 수 없는 칸, 한글 파일의 글. */
import { expect, test } from "@playwright/test";
import { expectNoRunWord } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";
import { autosaved, cellOf, clear, hotkey, hwpxLines, Ime, linesOf, makeRun, serverDoc, signIn, status } from "./helpers-editor";

test("연구계획서 — 표 칸에 쓰고 저장한 글이 한글 파일에 그대로 있다", async ({ page, browser, browserName }) => {
  test.setTimeout(180_000);
  const runId = await makeRun(browser);
  await signIn(page);
  const project = (await (await page.request.get(`/v1/runs/${runId}/project`)).json()) as { project: { id: string } };
  await page.goto(`/projects/${project.project.id}`);
  await page.getByRole("link", { name: "연구계획서로 이어 쓰기" }).click();
  await page.getByRole("button", { name: "이어 쓰기 시작" }).click();
  await expect(page).toHaveURL(/\/plans\/d-[a-z0-9]+$/, { timeout: 60_000 });
  // 이 화면에서 고치고 저장하지 않은 글은 편집 화면으로 넘어가지 않는다 — 저장한 뒤에만 들어갈 수 있다
  const link = page.getByRole("link", { name: "문서 모양으로 고치기" });
  await expect(link).toBeVisible();
  await page.getByRole("textbox", { name: /최종목표/ }).first().fill("아직 저장하지 않은 목표다.");
  await expect(link).toBeHidden();
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await link.click();
  await expect(cellOf(page, "final_goal")).toContainText("아직 저장하지 않은 목표다.");
  await expect(page.getByTestId("editor-doc")).toBeVisible();
  const ref = /\/editor\/([^/?#]+)/.exec(page.url())![1]!;
  await expectNoRunWord(page);
  await expectNoInternalIds(page);

  const type = browserName === "chromium" ? await Ime.on(page).then((ime) => (t: string) => ime.type(t)) : (t: string) => page.keyboard.insertText(t);
  const goals = cellOf(page, "yearly_goals");
  const rows = goals.locator("tbody tr");
  const had = await rows.count();
  await goals.getByRole("button", { name: /줄 더하기$/ }).click();
  await expect(rows).toHaveCount(had + 1);
  await expect(goals.getByRole("textbox").nth(had * (await goals.locator("thead th[scope=col]").count()))).toBeFocused();
  await type("이차년도");
  await page.keyboard.press("Tab");
  await type("표 칸에 빠르게 이어 친 목표");
  // 표 칸의 줄바꿈과 한 칸씩 실행 취소
  await page.waitForTimeout(900);
  await type(" 지울 말");
  await hotkey(page, "z");
  await expect(rows.last().getByRole("textbox").nth(1)).toHaveValue("표 칸에 빠르게 이어 친 목표");
  await autosaved(page);

  await clear(page, "final_goal");
  await type("화면에서 쓴 최종 목표다.");
  await page.keyboard.press("Enter");
  await type("둘째 목표다.");
  await expect(page.getByRole("button", { name: "굵게" })).toBeDisabled(); // 이 서식은 굵게가 나가지 않는다
  await page.getByRole("button", { name: "저장", exact: true }).click();
  await expect(status(page)).toHaveText("모두 저장됨");

  const doc = await serverDoc(page, ref);
  for (const c of doc.cells.filter((x) => x.state !== "editable")) await expect(cellOf(page, c.key).locator("[contenteditable=true], input, textarea")).toHaveCount(0);
  const r = await page.request.get(`/v1/docs/${ref}/hwpx`);
  expect(r.ok()).toBeTruthy();
  const whole = hwpxLines(await r.body()).join("\n");
  const shown = [
    ...(await linesOf(page, "final_goal")),
    ...(await page.locator("[data-state=editable] textarea").evaluateAll((els) => els.map((e) => (e as HTMLTextAreaElement).value))),
  ].flatMap((t) => t.split("\n")).map((t) => t.trim()).filter(Boolean);
  expect(shown).toEqual(expect.arrayContaining(["화면에서 쓴 최종 목표다.", "둘째 목표다.", "이차년도", "표 칸에 빠르게 이어 친 목표"]));
  for (const text of shown) expect(whole).toContain(text);

  // 줄 지우기 → 실행 취소로 돌아온다
  await rows.last().getByRole("button", { name: /줄 지우기$/ }).click();
  await expect(rows).toHaveCount(had);
  await page.getByRole("button", { name: "실행 취소" }).click();
  await expect(rows).toHaveCount(had + 1);
  await expect(rows.last().getByRole("textbox").first()).toHaveValue("이차년도");
  await autosaved(page);

  await page.setViewportSize({ width: 390, height: 800 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(0);
  // 기존 계획서 화면도 저장한 글을 보인다
  await page.getByRole("link", { name: "기존 화면으로" }).click();
  await expect(page).toHaveURL(new RegExp(`/plans/${ref}$`));
  await expect(page.getByTestId("editor-doc")).toHaveCount(0);
  await expect(page.getByRole("textbox", { name: /최종목표/ }).first()).toHaveValue(/화면에서 쓴 최종 목표다\.\n+둘째 목표다\./);
});
