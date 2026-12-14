/** ② 검색어 고치기 (ADR 0082) — 지금 쓰인 검색어 칩을 지우고 더한 뒤 [다시 검색]. 고친 검색어는 새로 고침·단계 이동 뒤에도 남고
 *  이후 요청(브리핑·초안 생성)에 실린다. 겹치는 과제 확인은 검색어와 무관하다 — 검색어를 바꿔도 확인은 그대로 받아야 한다. */
import { expect, test } from "@playwright/test";
import { fillIdea, goPrecheck, login } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const ACK = "겹치는 과제를 확인했고, 차별화해서 진행합니다";
const chips = (page: import("@playwright/test").Page) => page.getByTestId("search-terms").getByTestId("term-chip");

test("검색어 칩 — 삭제·추가·다시 검색·되돌리기, 새로 고침과 단계 이동 뒤에도 남는다", async ({ page }) => {
  await login(page);
  await fillIdea(page);
  await goPrecheck(page);
  const bar = page.getByTestId("search-terms");
  await expect(bar).toBeVisible();
  await expect(chips(page)).toHaveCount(3); // 가짜 모드의 자동 검색어 3개
  await expect(chips(page).first()).toContainText("자동");
  await expectNoInternalIds(page, bar);

  // 하나 지우고 하나 더한다 — 특수문자는 빠진다
  const first = (await chips(page).first().textContent())!.replace("자동", "");
  await bar.getByRole("button", { name: `검색어 ‘${first}’ 삭제` }).click();
  await bar.getByLabel("추가할 검색어").fill('"열화" | 예측!');
  await bar.getByRole("button", { name: "추가" }).click();
  await expect(chips(page)).toHaveCount(3);
  await expect(chips(page).last()).toContainText("열화 예측");
  await expect(chips(page).last()).toContainText("직접 추가");

  const posted = page.waitForRequest((r) => r.method() === "POST" && r.url().includes("/v1/precheck?stage=rule"));
  await bar.getByRole("button", { name: "다시 검색" }).click();
  const body = (await posted).postDataJSON();
  expect(body.search_terms.ko).toContain("열화 예측");
  expect(body.search_terms.ko).not.toContain(first);
  await expect(page.locator("span").filter({ hasText: "고친 검색어로 다시 검색했습니다." })).toBeVisible({ timeout: 30_000 });
  await expect(bar.getByRole("button", { name: "처음 검색어로 되돌리기" })).toBeVisible();
  await expect(bar.getByRole("button", { name: "다시 검색" })).toBeDisabled(); // 반영됐다

  // 새로 고침 뒤에도 고친 검색어가 남는다
  await page.reload();
  await expect(chips(page).last()).toContainText("열화 예측");
  await expect(chips(page).last()).toContainText("직접 추가");

  // 다음 단계 요청에도 실린다. 돌아와도 남는다
  const brief = page.waitForRequest((r) => r.method() === "POST" && new URL(r.url()).pathname.startsWith("/v1/precheck/brief"));
  await page.getByRole("button", { name: /다음: 선행연구 브리핑/ }).click();
  await expect(page).toHaveURL(/\/new\/brief$/);
  expect((await brief).postDataJSON().search_terms.ko).toContain("열화 예측");
  await page.getByRole("button", { name: /이전 단계: 유사과제 확인/ }).click();
  await expect(chips(page).last()).toContainText("열화 예측");

  // 모두 지우면 다시 검색을 막고 안내한다
  while ((await chips(page).count()) > 0) await chips(page).first().getByRole("button").click();
  await expect(page.getByTestId("search-terms-error")).toContainText("검색어가 없습니다");
  await expect(bar.getByRole("button", { name: "다시 검색" })).toBeDisabled();

  // 처음 검색어로 되돌리기
  await bar.getByRole("button", { name: "처음 검색어로 되돌리기" }).click();
  await expect(page.locator("span").filter({ hasText: "처음 검색어로 되돌렸습니다." })).toBeVisible({ timeout: 30_000 });
  await expect(chips(page)).toHaveCount(3);
  await expect(chips(page).first()).toContainText(first);
  await expect(bar.getByRole("button", { name: "처음 검색어로 되돌리기" })).toHaveCount(0);
});

test("겹치는 과제가 있는 주제에서 검색어를 바꿔도 확인은 그대로 받아야 한다", async ({ page }) => {
  await login(page);
  await fillIdea(page, " (중복)");
  await goPrecheck(page);
  const next = page.getByRole("button", { name: /다음: 선행연구 브리핑/ });
  const gate = page.getByTestId("overlap-gate");
  await expect(gate).toBeVisible();
  await expect(next).toBeDisabled();

  // 검색어를 모두 다른 것으로 바꿔 다시 검색한다
  const bar = page.getByTestId("search-terms");
  while ((await chips(page).count()) > 0) await chips(page).first().getByRole("button").click();
  await bar.getByLabel("추가할 검색어").fill("전혀 다른 검색어");
  await bar.getByRole("button", { name: "추가" }).click();
  await bar.getByRole("button", { name: "다시 검색" }).click();
  await expect(page.locator("span").filter({ hasText: "고친 검색어로 다시 검색했습니다." })).toBeVisible({ timeout: 30_000 });

  // 겹치는 과제 상자와 차단은 그대로 — 확인란에 표시해야 넘어간다
  await expect(gate).toBeVisible();
  await expect(gate.getByRole("list", { name: "겹치는 기존 과제" }).getByRole("listitem").first()).toBeVisible();
  await expect(next).toBeDisabled();
  await page.getByLabel(ACK).check();
  await expect(next).toBeEnabled();
});
