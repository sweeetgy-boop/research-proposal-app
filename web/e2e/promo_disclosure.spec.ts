/** 관리자 탭 "원문공개 확인" — 알리오 자료로 채우기·여러 건 켜고 끄기 (ADR 0107). 가짜 모드에는 원문공개 칸 없는 요약문 하나와
 *  그것과 제목·연도가 같은 지어낸 알리오 요약 항목 하나가 이 기능에만 겹쳐 보인다.
 *  - 관리자 토큰 → /admin → [원문공개 확인] → 건수 → 찾기(한 자씩 쳐도 서버에 묻지 않음)
 *  - [알리오 자료로 채우기] → 미리보기(저장 없음) → [1건 채우기] → 줄에 "알리오에서 공개 확인"
 *  - [보이는 것 모두 고르기] → [고른 1건 공개 확인 끄기] → 확인 창 → 꺼짐("관리자가 끔") → 다시 채워도 켜지지 않음
 *  - 좁은 화면(390·360px) 넘침 없음, 화면에 내부 번호·"run" 없음
 *  서버는 시험 사이에 상태를 쥔다 — `promo.spec.ts` 는 원문공개 칸 없는 요약문이 꺼져 있다고 보므로, 시험 앞뒤로 그 요약문을
 *  끈다. 손으로 끈 것은 '관리자가 끔'으로 기억돼 다시 채워도 켜지지 않는다(그것이 이 기능의 규칙이다) — 그래서 채우기 시험은
 *  한 번도 손대지 않은 서버에서만 돈다(이미 지나간 서버를 다시 쓰는 로컬 실행에서는 건너뛴다. CI 는 늘 새 서버 — CI 에서는
 *  건너뛰지 않고 실패한다).
 *  처음 상태로 되돌리기(ADR 0112) 시험은 이 파일 맨 아래에 있다 — 되돌린 기록은 화면·API 로 지울 수 없어(손으로 켜면 지워지지만
 *  '관리자가 켬' 기록이 남는다) 채우기 시험이 보는 '한 번도 손대지 않은 서버'를 되돌리기 뒤에는 다시 만들 수 없다. 그래서 되돌리기
 *  시험은 **채우기 시험 뒤에** 돈다(같은 파일 안의 차례 — 파일 이름·파일 사이 차례에 기대지 않는다). 되돌리기 시험은 그 요약문을
 *  손으로 켠 상태에서 시작하고 손으로 켠 상태로 끝난다(끝난 뒤 afterEach 가 끄면 '관리자가 끔'으로 남는다).
 *  가짜 모드의 알리오 항목은 '공개' 하나뿐이라 잠긴(알리오 비공개) 줄은 여기서 만들 수 없다 — 잠긴 줄의 되돌리기는 REST 시험
 *  (`tests/entrypoints/test_promo_disclosure_reset_api.py`)과 화면 단위 시험(`disclosureReset.test.tsx`)이 본다.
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

async function shot(page: Page, name: string) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
}

async function noOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow, "가로 넘침").toBeLessThanOrEqual(0);
}

/** 끈다 — 켜진 적 없는 것을 끄면 기록이 남지 않는다(처음 상태 그대로) */
async function turnOff(request: APIRequestContext) {
  const r = await request.post(URL, { headers: AUTH, data: { doc_id: UNKNOWN, on: false } });
  expect(r.status(), await r.text()).toBe(200);
}

/** 한 번도 손대지 않았나(누가 켜거나 끈 기록도, 처음 상태로 되돌린 기록도 없다) */
async function untouched(request: APIRequestContext): Promise<boolean> {
  const r = await request.get(URL, { headers: AUTH });
  expect(r.status()).toBe(200);
  const rows = (await r.json()).rows as { source: string | null; on: boolean; reset?: boolean }[];
  const [row] = rows;
  return rows.length === 1 && row !== undefined && row.source === null && !row.on && !row.reset;
}

async function openTab(page: Page) {
  await login(page);
  await page.goto("/admin");
  await page.getByRole("tab", { name: "원문공개 확인" }).click();
  await expect(page).toHaveURL(/\/admin\?tab=promo-disclosure$/);
  await expect(page.getByTestId("promo-disclosure-counts")).toHaveText("모두 1건 · 공개 확인 켬 0건 · 목록에서 빠짐 1건");
}

test.beforeEach(async ({ request }) => turnOff(request));
test.afterEach(async ({ request }) => turnOff(request));

test.describe("넓은 화면", () => {
  test.use({ viewport: { width: 1280, height: 900 } });

  test("알리오 자료로 채우기(미리보기 → 채움) → 여러 건 끄기 → 다시 채워도 켜지지 않는다", async ({ page, request }) => {
    // CI 는 늘 새 서버다 — 거기서 손댄 흔적이 있으면 건너뛰지 않고 실패한다(다른 시험이 상태를 흘렸다)
    const fresh = await untouched(request);
    if (process.env.CI) expect(fresh, "CI 의 새 서버인데 원문공개 확인 상태에 손댄 흔적이 있다").toBe(true);
    test.skip(!fresh, "이미 이 흐름을 지난 서버 — 손으로 끈 요약문은 다시 채워지지 않는다(새 서버에서 돈다)");
    const posts: { url: string; body: unknown }[] = [];
    page.on("request", (req) => {
      if (req.method() === "POST" && req.url().includes(URL)) posts.push({ url: new globalThis.URL(req.url()).pathname, body: req.postDataJSON() });
    });
    await openTab(page);
    await expect(page.getByTestId("promo-disclosure-alio-counts")).toHaveText(
      "알리오 자료로 켬 0건 · 알리오에서 비공개 확인 0건 · 공개 여부가 적힌 알리오 자료 1건",
    );
    // 찾기 — 한 자씩 쳐도 서버에 묻지 않는다
    const search = page.getByRole("textbox", { name: "요약문 찾기" });
    await search.pressSequentially("없는제목", { delay: 20 });
    await expect(page.getByText("찾는 요약문이 없습니다.")).toBeVisible();
    await expect(page.getByTestId("promo-disclosure-picked")).toHaveText("보이는 0건 · 고른 0건");
    await search.fill("");
    await search.pressSequentially("선로 배수", { delay: 20 });
    await expect(page.getByTestId("promo-disclosure-row")).toHaveCount(1);
    expect(posts, "치는 동안 보내지 않는다").toEqual([]);

    // 채우기 — 열면 미리보기만
    await page.getByRole("button", { name: "알리오 자료로 채우기" }).click();
    const dialog = page.getByRole("dialog", { name: "알리오 자료로 채우기" });
    await expect(dialog.getByTestId("promo-disclosure-fill-notice")).toHaveText("알리오 자료와 확실히 맞는 요약문 가운데 1건을 켜고 0건을 비공개로 잠급니다.");
    await expect(dialog.getByTestId("promo-disclosure-fill-counts")).toContainText("공개로 맞은 것 1건 · 비공개로 맞은 것 0건");
    await expect(dialog.getByText(TITLE)).toBeVisible();
    await expect(dialog.getByText(/맞춘 알리오 항목: .*알리오 요약 자료 · 공시 번호 FAKE-2024-001 · 연구 종료 2024 · 공개/)).toBeVisible();
    await expect(dialog.getByRole("checkbox")).toHaveCount(0); // 연구기간 끝 연도로 맞은 줄 — 고를 필요 없음
    await expect(dialog.getByText("새로 켬")).toBeVisible();
    expect(posts).toEqual([{ url: `${URL}/fill`, body: { apply: false } }]);
    await expectNoInternalIds(page, dialog);
    await shot(page, "2026-12-22-disclosure-fill-preview");
    await dialog.getByRole("button", { name: "1건 채우기" }).click();
    await expect(dialog).toBeHidden();
    await expect(page.getByTestId("promo-disclosure-notice")).toHaveText("공개 확인 1건을 켜고 0건을 비공개로 잠갔습니다.");
    await expect(page.getByTestId("promo-disclosure-counts")).toHaveText("모두 1건 · 공개 확인 켬 1건 · 목록에서 빠짐 0건");
    await expect(page.getByTestId("promo-disclosure-alio-counts")).toContainText("알리오 자료로 켬 1건");
    const row = page.getByTestId("promo-disclosure-row");
    await expect(row).toContainText("알리오에서 공개 확인");
    await expect(row).toContainText("알리오 요약 자료 · 공시 번호 FAKE-2024-001 · 연구 종료 2024 · 공개");
    expect(posts.at(-1)).toEqual({ url: `${URL}/fill`, body: { apply: true, doc_ids: [] } });
    await shot(page, "2026-12-22-disclosure-filled");

    // 여러 건 끄기 — 보이는 것 모두 고르기 → 확인 창
    await page.getByRole("button", { name: "보이는 것 모두 고르기" }).click();
    await expect(page.getByTestId("promo-disclosure-picked")).toHaveText("보이는 1건 · 고른 1건");
    await expect(page.getByRole("checkbox", { name: TITLE })).toBeChecked();
    const before = posts.length;
    await page.getByRole("button", { name: "고른 1건 공개 확인 끄기" }).click();
    const confirm = page.getByRole("dialog", { name: "고른 1건의 공개 확인을 끌까요?" });
    await expect(confirm).toBeVisible();
    await expect(confirm.getByTestId("promo-disclosure-confirm-titles").getByRole("listitem")).toHaveText([TITLE]);
    expect(posts.length, "확인 전에는 보내지 않는다").toBe(before);
    await confirm.getByRole("button", { name: "끄기" }).click();
    await expect(page.getByTestId("promo-disclosure-notice")).toHaveText("공개 확인 1건을 껐습니다.");
    await expect(page.getByTestId("promo-disclosure-counts")).toHaveText("모두 1건 · 공개 확인 켬 0건 · 목록에서 빠짐 1건");
    await expect(row).toContainText("관리자가 끔(알리오에서는 공개)");
    expect(posts.at(-1)).toEqual({ url: URL, body: { doc_ids: [UNKNOWN], on: false } });
    await expect(page.getByTestId("promo-disclosure-picked")).toHaveText("보이는 1건 · 고른 0건");

    // 손으로 끈 것은 다시 채워도 켜지지 않는다
    await page.getByRole("button", { name: "알리오 자료로 채우기" }).click();
    await expect(dialog.getByTestId("promo-disclosure-fill-notice")).toContainText("새로 채울 요약문이 없습니다. 관리자가 꺼서 그대로 둔 것 1건.");
    await expect(dialog.getByRole("button", { name: "채울 것 없음" })).toBeDisabled();
    await dialog.getByRole("button", { name: "닫기" }).last().click();
    await expect(dialog).toBeHidden();
    await expectNoInternalIds(page);
    await expectNoRunWord(page);
    await noOverflow(page);
  });
});

for (const width of [390, 360]) {
  test.describe(`좁은 화면 ${width}px`, () => {
    test.use({ viewport: { width, height: 800 } });

    test("목록·채우기 창이 넘치지 않고, 줄의 [켜기]로 한 건을 켠다", async ({ page }) => {
      await openTab(page);
      await noOverflow(page);
      await page.getByRole("button", { name: "알리오 자료로 채우기" }).click();
      const dialog = page.getByRole("dialog", { name: "알리오 자료로 채우기" });
      await expect(dialog.getByTestId("promo-disclosure-fill-notice")).toBeVisible();
      await noOverflow(page);
      if (width === 390) await shot(page, "2026-12-22-disclosure-fill-390");
      await dialog.getByRole("button", { name: "닫기" }).last().click();
      await expect(dialog).toBeHidden();
      await page.getByRole("button", { name: `${TITLE} 공개 확인 켜기` }).click();
      await expect(page.getByTestId("promo-disclosure-counts")).toHaveText("모두 1건 · 공개 확인 켬 1건 · 목록에서 빠짐 0건");
      await expect(page.getByTestId("promo-disclosure-row")).toContainText("관리자가 켬");
      await noOverflow(page);
      await expectNoInternalIds(page);
      await expectNoRunWord(page);
    });
  });
}

// ── 처음 상태로 되돌리기 (ADR 0112) — 위의 채우기 시험 뒤에 둔다(파일 머리 참고) ─────────────────────────
const ASK_ROW = "이 요약문을 처음 상태로 되돌릴까요?";
const ASK_PICKED = "고른 1건을 처음 상태로 되돌릴까요?";
const RESET_DONE = "1건을 처음 상태(기본 제외)로 되돌렸습니다. 알리오 자료로 채울 때는 다시 골라야 채워집니다.";
const TURNS_OFF = "공개 확인이 켜진 1건은 꺼지고 연구과제 홍보문 종료 단계 목록에서 빠집니다.";

/** 손으로 켠다 — 어느 상태의 서버에서도 같은 출발점(되돌린 기록도 지워진다) */
async function turnOn(request: APIRequestContext) {
  const r = await request.post(URL, { headers: AUTH, data: { doc_id: UNKNOWN, on: true } });
  expect(r.status(), await r.text()).toBe(200);
}

/** 종료 단계 고르기 목록에 그 요약문이 있나 */
async function selectable(request: APIRequestContext): Promise<boolean> {
  const r = await request.get("/v1/promo/sources?q=" + encodeURIComponent("선로 배수"), { headers: AUTH });
  expect(r.status(), await r.text()).toBe(200);
  const sources = (await r.json()).sources as { ref: { doc_id: string } }[];
  return sources.some((s) => s.ref.doc_id === UNKNOWN);
}

async function openTabOn(page: Page) {
  await login(page);
  await page.goto("/admin");
  await page.getByRole("tab", { name: "원문공개 확인" }).click();
  await expect(page).toHaveURL(/\/admin\?tab=promo-disclosure$/);
  await expect(page.getByTestId("promo-disclosure-counts")).toHaveText("모두 1건 · 공개 확인 켬 1건 · 목록에서 빠짐 0건");
}

test.describe("처음 상태로 되돌리기 — 넓은 화면", () => {
  test.use({ viewport: { width: 1280, height: 900 } });
  test.beforeEach(async ({ request }) => turnOn(request));

  test("되돌리기 → 손으로 꺼도 그대로 → 채우기는 골라야 채움 → 골라서 채움 → 여러 건 되돌리기 → 손으로 켜면 표시가 사라진다", async ({ page, request }) => {
    const posts: { url: string; body: unknown }[] = [];
    page.on("request", (req) => {
      if (req.method() === "POST" && req.url().includes(URL)) posts.push({ url: new globalThis.URL(req.url()).pathname, body: req.postDataJSON() });
    });
    await openTabOn(page);
    const row = page.getByTestId("promo-disclosure-row");
    await expect(row).toContainText("관리자가 켬");
    await expect(page.getByTestId("promo-disclosure-reset-counts")).toHaveCount(0);
    expect(await selectable(request), "켜져 있으면 종료 단계 목록에 나온다").toBe(true);

    // 줄의 [처음 상태로] — 확인 창을 지나야 보낸다. 켜진 줄이므로 "꺼지고 목록에서 빠진다"고 알린다
    await page.getByRole("button", { name: `${TITLE} 처음 상태로 되돌리기` }).click();
    const ask = page.getByRole("dialog", { name: ASK_ROW });
    await expect(ask).toBeVisible();
    await expect(ask).toContainText("이 요약문을 처음 상태(기본 제외)로 되돌립니다. 알리오 자료로 채우기에서는 다시 골라야 채워집니다.");
    await expect(ask.getByTestId("promo-disclosure-reset-titles").getByRole("listitem")).toHaveText([TITLE]);
    await expect(ask.getByTestId("promo-disclosure-reset-effects").getByRole("listitem")).toHaveText([TURNS_OFF, "되돌린다고 공개 확인이 켜지지는 않습니다."]);
    await expect(ask).not.toContainText("계속 빠집니다");
    expect(posts, "확인 전에는 보내지 않는다").toEqual([]);
    await shot(page, "2026-12-24-disclosure-reset-confirm");
    await ask.getByRole("button", { name: "되돌리기" }).click();
    await expect(ask).toBeHidden();
    await expect(page.getByTestId("promo-disclosure-notice")).toHaveText(RESET_DONE);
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

    // 되돌린 줄을 손으로 끈다([보이는 것 모두 고르기] → [끄기]) — 이미 꺼져 있다: 아무것도 바뀌지 않고 여전히 '되돌린 적 있음'
    await page.getByRole("button", { name: "보이는 것 모두 고르기" }).click();
    await page.getByRole("button", { name: "고른 1건 공개 확인 끄기" }).click();
    await page.getByRole("dialog", { name: "고른 1건의 공개 확인을 끌까요?" }).getByRole("button", { name: "끄기" }).click();
    await expect(page.getByTestId("promo-disclosure-notice")).toHaveText("공개 확인 0건을 껐습니다. 이미 그 상태인 것 1건.");
    await expect(row).toContainText("되돌린 적 있음(");
    await expect(row).not.toContainText("관리자가 끔");
    await expect(page.getByTestId("promo-disclosure-reset-counts")).toHaveText("처음 상태로 되돌린 적 있음 1건 — 알리오 자료로 채울 때 골라야 채워집니다");

    // 채우기 미리보기 — 연구 종료 연도로 맞는 줄인데도 골라야 채운다(손으로 끈 뒤에도)
    await page.getByRole("button", { name: "알리오 자료로 채우기" }).click();
    const dialog = page.getByRole("dialog", { name: "알리오 자료로 채우기" });
    await expect(dialog).toContainText("손으로 켠 요약문은 바꾸지 않습니다. 손으로 끈 요약문은 켜지 않지만, 알리오에서 비공개로 확인되면 잠급니다.");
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
    const askPicked = page.getByRole("dialog", { name: ASK_PICKED });
    await expect(askPicked).toBeVisible();
    await expect(askPicked.getByTestId("promo-disclosure-reset-effects")).toContainText(TURNS_OFF);
    expect(posts.length, "확인 전에는 보내지 않는다").toBe(before);
    await askPicked.getByRole("button", { name: "되돌리기" }).click();
    await expect(page.getByTestId("promo-disclosure-notice")).toHaveText(RESET_DONE);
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
  test.describe(`처음 상태로 되돌리기 — 좁은 화면 ${width}px`, () => {
    test.use({ viewport: { width, height: 800 } });
    test.beforeEach(async ({ request }) => turnOn(request));

    test("줄의 단추 둘·확인 창·채우기 창이 넘치지 않는다", async ({ page }) => {
      await openTabOn(page);
      // 켜진 줄: [끄기] 와 [처음 상태로] 가 나란히
      await expect(page.getByRole("button", { name: `${TITLE} 공개 확인 끄기` })).toBeVisible();
      await noOverflow(page);
      await page.getByRole("button", { name: `${TITLE} 처음 상태로 되돌리기` }).click();
      const ask = page.getByRole("dialog", { name: ASK_ROW });
      await expect(ask.getByTestId("promo-disclosure-reset-effects")).toContainText(TURNS_OFF);
      await noOverflow(page);
      await ask.getByRole("button", { name: "되돌리기" }).click();
      await expect(page.getByTestId("promo-disclosure-notice")).toHaveText(RESET_DONE);
      const row = page.getByTestId("promo-disclosure-row");
      await expect(row).toContainText("되돌린 적 있음(");
      await noOverflow(page);
      await page.getByRole("button", { name: "알리오 자료로 채우기" }).click();
      const dialog = page.getByRole("dialog", { name: "알리오 자료로 채우기" });
      await expect(dialog.getByTestId("promo-disclosure-fill-reset-pick")).toBeVisible();
      await expect(dialog.getByRole("checkbox")).not.toBeChecked();
      await noOverflow(page);
      if (width === 390) await shot(page, "2026-12-24-disclosure-reset-fill-390");
      await dialog.getByRole("button", { name: "닫기" }).last().click();
      await expect(dialog).toBeHidden();
      // 손으로 켠 상태로 끝낸다(되돌린 기록이 지워진다 — 파일 머리 참고)
      await page.getByRole("button", { name: `${TITLE} 공개 확인 켜기` }).click();
      await expect(row).toContainText("관리자가 켬");
      await expect(row).not.toContainText("되돌린 적 있음");
      await expectNoInternalIds(page);
      await expectNoRunWord(page);
    });
  });
}
