/** 예상 성과(안)의 종류·과제 분야 (ADR 0122) — 가짜 모드.
 *  - 과제 폴더에서 받기 → 추천이 있는 종류만 펼쳐지고 없는 종류는 한 줄, 키보드로 펴고 접기
 *  - 짐작한 분야는 제안으로만(순서는 기본) → [경영] 확인 → 순서가 바뀌고 새로 고쳐도 남음 → 지우면 기본 순서
 *  - 다른 종류를 고르면 저장만 된다는 안내, 저장한 것은 문서 화면에도 남음
 *  - 390·360px 에서 넘치지 않고 접근성 위반이 없다
 *  RRA_OUTCOMES_SHOTS=<폴더> 이면 화면을 캡처한다(docs/history/screens). */
import { expect, test, type Locator, type Page } from "@playwright/test";
import { createRequire } from "node:module";
import path from "node:path";
import { createRun, expectNoRunWord, loginStaff } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_OUTCOMES_SHOTS ?? "";

async function checkNarrow(page: Page) {
  for (const width of [390, 360]) {
    await page.setViewportSize({ width, height: 800 });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow, `가로 넘침 ${width}px`).toBeLessThanOrEqual(0);
  }
}

// axe-core 를 페이지에 넣으려면 CSP(script-src 'self') 를 이 시험에서만 비켜 간다 — 앱 코드는 그대로
test.use({ bypassCSP: true });
const AXE = createRequire(import.meta.url).resolve("axe-core/axe.min.js");
async function axe(page: Page, selector: string) {
  await page.addScriptTag({ path: AXE });
  const found = await page.locator(selector).evaluate(async (el) => {
    const w = window as unknown as { axe: { run: (c: Element) => Promise<{ violations: { id: string; nodes: { html: string }[] }[] }> } };
    return (await w.axe.run(el)).violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join(" | ")}`);
  });
  expect(found).toEqual([]);
}

/** 화면에 보이는 종류 순서(머리글의 이름) */
const order = async (card: Locator) => (await card.getByRole("heading", { level: 3 }).allInnerTexts()).map((t) => t.split(" — ")[0]!.trim());

test("종류마다 접고 펴기, 분야를 확인하면 순서가 바뀐다", async ({ page }) => {
  test.setTimeout(180_000);
  await loginStaff(page);
  const runId = await createRun(page);
  const r = await page.request.get(`/v1/runs/${runId}/project`);
  const projectId = ((await r.json()) as { project: { id: string } }).project.id;
  await page.goto(`/projects/${projectId}`);
  const panel = page.locator('[data-panel="outcomes"]');
  await panel.getByRole("button", { name: "예상 성과(안) 받기" }).click();
  const card = panel.getByTestId("outcomes-card");
  await expect(card).toBeVisible({ timeout: 60_000 });

  const fold = (key: string) => card.getByTestId(`outcomes-${key}`).getByRole("button");
  await expect(fold("patent")).toHaveAttribute("aria-expanded", "true");
  await expect(fold("manual")).toHaveAttribute("aria-expanded", "true");
  await expect(fold("prototype")).toHaveAttribute("aria-expanded", "false");
  await expect(fold("prototype")).toContainText("시제품·장치 — 추천 없음");
  await fold("prototype").focus();
  await page.keyboard.press("Enter");
  await expect(card.getByTestId("outcomes-prototype").getByText("추천할 예상 성과가 없습니다(근거 부족)")).toBeVisible();
  await page.keyboard.press("Enter");
  await expect(fold("prototype")).toHaveAttribute("aria-expanded", "false");
  const manual = card.getByTestId("outcomes-manual").getByTestId("outcome-row").first();
  await expect(manual).toContainText("과제의 내용");
  // 쓸 부서가 입력에 없으면 칸은 보이고 비어 있다(특허·논문은 줄이 없다)
  await expect(manual.getByText("쓸 부서")).toBeVisible();
  await expect(manual).toContainText("비어 있음");
  await expect(card.getByTestId("outcomes-patent")).not.toContainText("쓸 부서");
  await expect(card).not.toContainText("확인 필요");

  // 분야 — 제안으로만, 확인 전에는 기본 순서
  const field = card.getByTestId("outcomes-field");
  await expect(field.getByRole("button", { name: "경영" })).toHaveAttribute("aria-pressed", "false");
  const base = await order(card);
  expect(base.slice(0, 3)).toEqual(["특허", "논문", "매뉴얼·지침"]);
  await field.getByRole("button", { name: "경영" }).click();
  await expect(field).toContainText("과제의 분야: 경영");
  await expect.poll(async () => (await order(card))[0]).toBe("규정·업무기준 제·개정");
  await page.reload();
  await expect(field).toContainText("과제의 분야: 경영");
  await expect.poll(async () => (await order(card))[0]).toBe("규정·업무기준 제·개정");
  if (SHOTS) {
    await page.setViewportSize({ width: 1280, height: 3600 }); // 붙어 있는 위쪽 막대가 조각을 가리지 않게
    await panel.screenshot({ path: path.join(SHOTS, "outcomes-kinds-panel.png") });
    await page.setViewportSize({ width: 1280, height: 720 });
  }
  await axe(page, '[data-panel="outcomes"]');
  await field.getByRole("button", { name: "확인 지우기" }).click();
  await expect.poll(async () => order(card)).toEqual(base);

  // 다른 종류를 고르면 저장만 된다고 알린다
  await manual.getByRole("checkbox").check();
  await expect(card.getByTestId("outcomes-saved-only")).toContainText("매뉴얼·지침 1건");
  await card.getByRole("button", { name: "고른 것 저장" }).click();
  await expect(card.getByRole("button", { name: "고른 것 저장" })).toBeDisabled();
  await page.reload();
  await expect(manual.getByRole("checkbox")).toBeChecked();
  await expectNoRunWord(page);
  await expectNoInternalIds(page);
  await checkNarrow(page);
  if (SHOTS) {
    await page.setViewportSize({ width: 390, height: 4600 });
    await panel.screenshot({ path: path.join(SHOTS, "outcomes-kinds-390.png") });
  }
  await axe(page, '[data-panel="outcomes"]');
});

test("AI 의 답을 받지 못한 종류는 '추천 없음'이 아니라 '확인하지 못함'", async ({ page }) => {
  test.setTimeout(120_000);
  await loginStaff(page);
  const csrf = await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "");
  const res = await page.request.post("/v1/outcomes/ai/suggest", {
    headers: { "X-RRA-CSRF": csrf },
    data: {
      idea: {
        title_hint: "선로 배수 막힘 영상 감지",
        current_state: "선로 배수로가 낙엽으로 자주 막힌다",
        root_cause: "배수로 점검 주기가 길다",
        limitation: "종류 실패 시험",
        goal: "배수로 막힘을 영상으로 조기에 감지한다",
      },
    },
  });
  expect(res.status(), await res.text()).toBe(201);
  const id = ((await res.json()) as { outcomes: { doc_id: string } }).outcomes.doc_id;
  await page.goto(`/outcomes/${id}`);
  await expect(page.getByTestId("outcomes-manual").getByRole("button")).toContainText("확인하지 못함");
  await expect(page.getByTestId("outcomes-ai-failed")).toContainText("매뉴얼·지침");
  await expect(page.getByTestId("outcomes-patent").getByTestId("outcome-row").first()).toBeVisible();
  await expect(page.getByTestId("outcomes-field")).toHaveCount(0); // 과제가 없는 문서
  // 같은 서버를 쓰는 다른 시험의 "받은 예상 성과(안)" 목록에 끼지 않게 지운다
  expect((await page.request.delete(`/v1/docs/${id}`, { headers: { "X-RRA-CSRF": csrf } })).ok()).toBeTruthy();
});
