/** 관리자 탭 "원문공개 확인" — 처음 상태로 되돌리기 (ADR 0112). 가짜 모드에는 원문공개 칸 없는 요약문 하나와 그것과 제목·연도가 같은
 *  지어낸 알리오 요약 항목(공개) 하나가 이 기능에만 겹쳐 보인다.
 *  - 관리자가 켠 줄 → 줄의 [처음 상태로] → 확인 창 → 처음 상태(기본 제외, "되돌린 적 있음") · 종료 단계 목록에는 여전히 없음
 *  - [알리오 자료로 채우기] 미리보기 — 연구 종료 연도로 맞는데도 골라야 채운다(고르지 않으면 "채울 것 없음") → 골라서 채움 → 표시 사라짐
 *  - 여러 건: [보이는 것 모두 고르기] → [고른 1건 처음 상태로] → 손으로 켜면 표시가 사라진다
 *  - 좁은 화면(390·360px) 넘침 없음, 화면에 내부 번호·"run" 없음
 *  가짜 모드의 알리오 항목은 '공개' 하나뿐이라 잠긴(알리오 비공개) 줄은 여기서 만들 수 없다 — 잠긴 줄의 되돌리기는 REST 시험
 *  (`tests/entrypoints/test_promo_disclosure_reset_api.py`)과 화면 단위 시험(`disclosureReset.test.tsx`)이 본다.
 *  서버는 시험 사이에 상태를 쥔다 — 시험마다 그 요약문을 손으로 켠 상태에서 시작하고(되돌린 표시도 지워진다), 끝나면 끈다
 *  (`promo.spec.ts` 는 그 요약문이 꺼져 있다고 본다). 손으로 끈 줄은 '관리자가 끔'으로 남는다 — `promo_disclosure.spec.ts` 의 채우기
 *  시험은 한 번도 손대지 않은 서버에서만 돈다. 그래서 이 파일은 그 뒤에 돌아야 한다: 파일 이름을 `promo_disclosure.then-reset` 으로
 *  지어, 글자 순서로 세든 사전 순서(밑줄이 마침표보다 앞)로 세든 `promo_disclosure.spec.ts` 다음에 오게 했다 — 이름을 바꾸지 말 것.
 *  RRA_DISCLOSURE_SHOTS=<폴더> 이면 화면을 캡처한다. */
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import fs from "node:fs";
import path from "node:path";
import { TOKEN, expectNoRunWord, login } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

const SHOTS = process.env.RRA_DISCLOSURE_SHOTS ?? "";
const URL = "/v1/promo/admin/disclosure";
const UNKNOWN = "alio:promo-fake-5"; // 가짜 모드의 원문공개 칸 없는 요약문(화면에는 이 번호가 나오지 않는다)
const TITLE = "선로 배수 원문공개 칸 없는 요약 (가짜)";
const AUTH = { Authorization: `Bearer ${TOKEN}` };
const ASK = "고른 1건을 처음 상태로 되돌릴까요?";
const DONE = "1건을 처음 상태(기본 제외)로 되돌렸습니다. 알리오 자료로 채울 때는 다시 골라야 채워집니다.";

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

async function switchByHand(request: APIRequestContext, on: boolean) {
  const r = await request.post(URL, { headers: AUTH, data: { doc_id: UNKNOWN, on } });
  expect(r.status(), await r.text()).toBe(200);
}

/** 종료 단계 고르기 목록에 그 요약문이 있나 */
async function selectable(request: APIRequestContext): Promise<boolean> {
  const r = await request.get("/v1/promo/sources?q=" + encodeURIComponent("선로 배수"), { headers: AUTH });
  expect(r.status(), await r.text()).toBe(200);
  const sources = (await r.json()).sources as { ref: { doc_id: string } }[];
  return sources.some((s) => s.ref.doc_id === UNKNOWN);
}

async function openTab(page: Page) {
  await login(page);
  await page.goto("/admin");
  await page.getByRole("tab", { name: "원문공개 확인" }).click();
  await expect(page).toHaveURL(/\/admin\?tab=promo-disclosure$/);
  await expect(page.getByTestId("promo-disclosure-counts")).toHaveText("모두 1건 · 공개 확인 켬 1건 · 목록에서 빠짐 0건");
}

// 손으로 켠 상태에서 시작한다(어느 상태의 서버에서도 같다 — 되돌린 표시도 지워진다)
test.beforeEach(async ({ request }) => switchByHand(request, true));
test.afterEach(async ({ request }) => switchByHand(request, false));

test.describe("넓은 화면", () => {
  test.use({ viewport: { width: 1280, height: 900 } });

  test("처음 상태로 되돌리기 → 채우기는 골라야 채움 → 골라서 채움 → 여러 건 되돌리기 → 손으로 켜면 표시가 사라진다", async ({ page, request }) => {
    const posts: { url: string; body: unknown }[] = [];
    page.on("request", (req) => {
      if (req.method() === "POST" && req.url().includes(URL)) posts.push({ url: new globalThis.URL(req.url()).pathname, body: req.postDataJSON() });
    });
    await openTab(page);
    const row = page.getByTestId("promo-disclosure-row");
    await expect(row).toContainText("관리자가 켬");
    await expect(page.getByTestId("promo-disclosure-reset-counts")).toHaveCount(0);
    expect(await selectable(request), "켜져 있으면 종료 단계 목록에 나온다").toBe(true);

    // 줄의 [처음 상태로] — 확인 창을 지나야 보낸다
    await page.getByRole("button", { name: `${TITLE} 처음 상태로 되돌리기` }).click();
    const ask = page.getByRole("dialog", { name: ASK });
    await expect(ask).toBeVisible();
    await expect(ask).toContainText("고른 1건을 처음 상태(기본 제외)로 되돌립니다. 알리오 자료로 채우기에서는 다시 골라야 채워집니다.");
    await expect(ask.getByTestId("promo-disclosure-reset-titles").getByRole("listitem")).toHaveText([TITLE]);
    expect(posts, "확인 전에는 보내지 않는다").toEqual([]);
    await shot(page, "2026-12-24-disclosure-reset-confirm");
    await ask.getByRole("button", { name: "되돌리기" }).click();
    await expect(ask).toBeHidden();
    await expect(page.getByTestId("promo-disclosure-notice")).toHaveText(DONE);
    expect(posts).toEqual([{ url: `${URL}/reset`, body: { doc_ids: [UNKNOWN] } }]);
    await expect(page.getByTestId("promo-disclosure-counts")).toHaveText("모두 1건 · 공개 확인 켬 0건 · 목록에서 빠짐 1건");
    await expect(page.getByTestId("promo-disclosure-reset-counts")).toHaveText("처음 상태로 되돌린 적 있음 1건 — 알리오 자료로 채울 때 골라야 채워집니다");
    await expect(row).toContainText("공개 확인 끔 — 목록에서 빠짐 · 되돌린 적 있음(");
    await expect(row).not.toContainText("관리자가 켬");
    // 이미 처음 상태 — [처음 상태로]는 없고 [켜기]만 있다
    await expect(page.getByRole("button", { name: `${TITLE} 처음 상태로 되돌리기` })).toHaveCount(0);
    await expect(page.getByRole("button", { name: `${TITLE} 공개 확인 켜기` })).toBeVisible();
    expect(await selectable(request), "되돌리면 종료 단계 목록에서 빠진다(켜지는 것이 아니다)").toBe(false);
    await shot(page, "2026-12-24-disclosure-reset-row");

    // 채우기 미리보기 — 연구 종료 연도로 맞는 줄인데도 골라야 채운다
    await page.getByRole("button", { name: "알리오 자료로 채우기" }).click();
    const dialog = page.getByRole("dialog", { name: "알리오 자료로 채우기" });
    await expect(dialog.getByTestId("promo-disclosure-fill-notice")).toHaveText("새로 채울 요약문이 없습니다. 처음 상태로 되돌린 적이 있어 골라야 채우는 것 1건.");
    await expect(dialog.getByTestId("promo-disclosure-fill-reset-pick")).toContainText("처음 상태로 되돌린 적이 있는 요약문 1건은 자동으로 채우지 않습니다");
    await expect(dialog.getByTestId("promo-disclosure-fill-pick")).toHaveCount(0); // 공시 연도 기준 줄은 없다
    const line = dialog.getByTestId("promo-disclosure-fill-line");
    await expect(line).toContainText("고르면 켬");
    await expect(line).toContainText("알리오 요약 자료 · 공시 번호 FAKE-2024-001 · 연구 종료 2024 · 공개");
    await expect(line).toContainText("되돌린 적 있음 — 골라야 채웁니다");
    const box = dialog.getByRole("checkbox");
    await expect(box).toHaveCount(1);
    await expect(box).not.toBeChecked();
    await expect(dialog.getByRole("button", { name: "채울 것 없음" })).toBeDisabled();
    expect(posts.at(-1)).toEqual({ url: `${URL}/fill`, body: { apply: false } });
    await expectNoInternalIds(page, dialog);
    await shot(page, "2026-12-24-disclosure-reset-fill-preview");
    await box.check();
    await expect(dialog.getByTestId("promo-disclosure-fill-reset-pick")).toContainText("고른 1건");
    await dialog.getByRole("button", { name: "1건 채우기" }).click();
    await expect(dialog).toBeHidden();
    await expect(page.getByTestId("promo-disclosure-notice")).toHaveText("공개 확인 1건을 켜고 0건을 비공개로 잠갔습니다.");
    expect(posts.at(-1)).toEqual({ url: `${URL}/fill`, body: { apply: true, doc_ids: [UNKNOWN] } });
    await expect(page.getByTestId("promo-disclosure-counts")).toHaveText("모두 1건 · 공개 확인 켬 1건 · 목록에서 빠짐 0건");
    await expect(row).toContainText("알리오에서 공개 확인");
    await expect(row).not.toContainText("되돌린 적 있음");
    await expect(page.getByTestId("promo-disclosure-reset-counts")).toHaveCount(0);

    // 여러 건 — 보이는 것 모두 고르기 → [고른 1건 처음 상태로]
    await page.getByRole("button", { name: "보이는 것 모두 고르기" }).click();
    const before = posts.length;
    await page.getByRole("button", { name: "고른 1건 처음 상태로" }).click();
    await expect(ask).toBeVisible();
    expect(posts.length, "확인 전에는 보내지 않는다").toBe(before);
    await ask.getByRole("button", { name: "되돌리기" }).click();
    await expect(page.getByTestId("promo-disclosure-notice")).toHaveText(DONE);
    expect(posts.at(-1)).toEqual({ url: `${URL}/reset`, body: { doc_ids: [UNKNOWN] } });
    await expect(row).toContainText("되돌린 적 있음(");
    await expect(page.getByTestId("promo-disclosure-picked")).toHaveText("보이는 1건 · 고른 0건");
    await expect(page.getByRole("button", { name: "고른 0건 처음 상태로" })).toBeDisabled();

    // 손으로 켜면 손으로 정한 것이 이긴다 — 되돌린 표시가 사라진다
    await page.getByRole("button", { name: `${TITLE} 공개 확인 켜기` }).click();
    await expect(row).toContainText("관리자가 켬");
    await expect(row).not.toContainText("되돌린 적 있음");
    await expect(page.getByTestId("promo-disclosure-reset-counts")).toHaveCount(0);
    await expectNoInternalIds(page);
    await expectNoRunWord(page);
    await noOverflow(page);
  });
});

for (const width of [390, 360]) {
  test.describe(`좁은 화면 ${width}px`, () => {
    test.use({ viewport: { width, height: 800 } });

    test("줄의 단추 둘·확인 창·채우기 창이 넘치지 않는다", async ({ page }) => {
      await openTab(page);
      // 켜진 줄: [끄기] 와 [처음 상태로] 가 나란히
      await expect(page.getByRole("button", { name: `${TITLE} 공개 확인 끄기` })).toBeVisible();
      await noOverflow(page);
      await page.getByRole("button", { name: `${TITLE} 처음 상태로 되돌리기` }).click();
      const ask = page.getByRole("dialog", { name: ASK });
      await expect(ask).toBeVisible();
      await noOverflow(page);
      await ask.getByRole("button", { name: "되돌리기" }).click();
      await expect(page.getByTestId("promo-disclosure-notice")).toHaveText(DONE);
      await expect(page.getByTestId("promo-disclosure-row")).toContainText("되돌린 적 있음(");
      await noOverflow(page);
      await page.getByRole("button", { name: "알리오 자료로 채우기" }).click();
      const dialog = page.getByRole("dialog", { name: "알리오 자료로 채우기" });
      await expect(dialog.getByTestId("promo-disclosure-fill-reset-pick")).toBeVisible();
      await expect(dialog.getByRole("checkbox")).not.toBeChecked();
      await noOverflow(page);
      if (width === 390) await shot(page, "2026-12-24-disclosure-reset-fill-390");
      await dialog.getByRole("button", { name: "닫기" }).last().click();
      await expect(dialog).toBeHidden();
      await expectNoInternalIds(page);
      await expectNoRunWord(page);
    });
  });
}
