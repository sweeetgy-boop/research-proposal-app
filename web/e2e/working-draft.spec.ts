/** 저장하지 않은 편집과 ⑤ 최종 검토 (2026-12-14).
 *  - ④ 에서 편집 칸을 열었다 닫기만 하면(바뀐 글 없음) 임시 편집이 남지 않아 ⑤ 가 막히지 않는다.
 *  - 실제 편집이 임시로 남아 있으면 ⑤ 안내에 [저장하고 검토 요청]·[버리고 검토 요청]. */
import { expect, test, type Page } from "@playwright/test";
import { createRun, login, subnav, waitFiguresDone } from "./helpers";

async function hasWorking(page: Page, id: string): Promise<boolean> {
  const r = await page.request.get(`/v1/runs/${id}`);
  return (await r.json()).flow.has_working === true;
}

test("④ 를 열고 통문 편집 칸을 열었다 닫기만 하면 임시 편집이 남지 않고 ⑤ 를 요청할 수 있다", async ({ page }) => {
  await login(page);
  const id = await createRun(page);
  await waitFiguresDone(page, id);
  await subnav(page, "직접 수정").click();
  await expect(page).toHaveURL(new RegExp(`/runs/${id}/edit`));
  // 섹션 통문 편집을 켰다가(글은 그대로) 끈다 — 예전에는 이것만으로 서버에 임시 사본이 남았다
  const toggle = page.getByLabel("섹션 전체를 통문으로 편집").first();
  await toggle.check();
  await page.waitForTimeout(2500); // 자동 임시 저장(1.5초) 이 돌 시간
  expect(await hasWorking(page, id)).toBe(false);
  await toggle.uncheck();
  await page.waitForTimeout(500);
  expect(await hasWorking(page, id)).toBe(false);
  await subnav(page, "최종 검토").click();
  await expect(page.getByTestId("working-notice")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "최종 검토 요청" })).toBeEnabled();
});

test("실제 편집이 임시로 남아 있으면 ⑤ 에서 [버리고 검토 요청]·[저장하고 검토 요청] 으로 진행한다", async ({ page }) => {
  await login(page);
  const id = await createRun(page);
  await waitFiguresDone(page, id);
  // 임시 편집을 남긴다 (④ 에서 고치고 저장하지 않은 상태와 같다)
  const put = (text: string) =>
    page.evaluate(
      async ([rid, t]) => {
        const csrf = sessionStorage.getItem("rra-csrf") ?? (document.cookie.split("; ").find((c) => c.startsWith("rra_csrf=")) ?? "").split("=")[1] ?? "";
        const res = await fetch(`/v1/runs/${rid}/draft/working`, {
          method: "PUT",
          headers: { "content-type": "application/json", "x-rra-csrf": csrf },
          credentials: "same-origin",
          body: JSON.stringify({ sections: [{ section: "method", texts: [t] }], note: "", base_version: 1 }),
        });
        return res.status;
      },
      [id, text] as const,
    );
  expect(await put("검측 이력을 분석해 구간별 진행 속도를 추정하고 현장에서 검증함.")).toBe(200);
  expect(await hasWorking(page, id)).toBe(true);

  await subnav(page, "최종 검토").click();
  const notice = page.getByTestId("working-notice");
  await expect(notice).toBeVisible();
  await expect(notice).toContainText("저장하지 않은 편집이 있습니다");
  await expect(notice.getByRole("button", { name: "저장하고 검토 요청" })).toBeEnabled();
  await notice.getByRole("button", { name: "버리고 검토 요청" }).click();
  await expect(page.getByRole("heading", { name: /AI 최종 검토/ })).toBeVisible({ timeout: 30_000 });
  expect(await hasWorking(page, id)).toBe(false);
  await expect(page.getByTestId("working-notice")).toHaveCount(0);
});

test("④ 에서 고친 글이 ⑤ [저장하고 검토 요청] 뒤에도 모든 칸에 그대로 있다", async ({ page }) => {
  await login(page);
  const id = await createRun(page);
  await waitFiguresDone(page, id);
  const saved = async () => {
    const draft = await (await page.request.get(`/v1/runs/${id}/draft`)).json();
    const texts = Object.fromEntries(draft.sections.map((s: { key: string; sentences: { text: string }[] }) => [s.key, s.sentences.map((x) => x.text)]));
    return { version: draft.version as number, texts: texts as Record<string, string[]> };
  };
  const before = await saved();
  expect(Object.values(before.texts).filter((t) => t.length > 0).length).toBeGreaterThan(2);

  await subnav(page, "직접 수정").click();
  await page.getByLabel("섹션 전체를 통문으로 편집").first().check();
  const box = page.locator("textarea").first();
  const mine = "직접 고친 문장을 검토 앞에 저장한다.";
  await box.fill(mine);
  await expect.poll(() => hasWorking(page, id), { timeout: 15_000 }).toBe(true);

  await subnav(page, "최종 검토").click();
  await page.getByTestId("working-notice").getByRole("button", { name: "저장하고 검토 요청" }).click();
  await expect(page.getByRole("heading", { name: /AI 최종 검토/ })).toBeVisible({ timeout: 30_000 });
  const after = await saved();
  expect(after.version).toBe(before.version + 1);
  const changed = Object.keys(before.texts).filter((k) => JSON.stringify(after.texts[k]) !== JSON.stringify(before.texts[k]));
  expect(changed).toHaveLength(1);
  expect(after.texts[changed[0]!]).toEqual([mine]);
});
