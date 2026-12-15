/** 현황 사진 (ADR 0086, 계약 docs/contracts/site-photos.md 9절) — ① 올리기 → 묶음 편집 → [다음] 요청 몸통에 photos.
 *  백엔드 사진 경로가 아직 붙기 전이라 사진 API(/v1/photos…)만 page.route 로 흉내 낸다(나머지는 가짜 모드 서버 그대로).
 *  시험 그림은 코드로 만든 1×1 PNG — 실제 사진이 아니다. 실제 서버로 도는 시험은 통합 뒤에 따로. */
import { expect, test, type Page, type Request } from "@playwright/test";
import { fillIdea, goPrecheck, login } from "./helpers";
import { expectNoInternalIds } from "./helpers-text";

test.afterEach(async ({ page }) => {
  await page.unrouteAll({ behavior: "ignoreErrors" });
});

// 1×1 PNG (코드로 만든 무늬 — 회색 점 하나)
const PNG = Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==", "base64");
const CONFIG = {
  enabled: true,
  formats: ["JPG", "PNG", "HEIC"],
  accept: "image/jpeg,image/png,image/heic,image/heif",
  max_upload_mb: 10,
  max_side_px: 2000,
  max_total: 8,
  max_side: 4,
  max_sequence: 6,
  max_caption: 120,
  max_label: 20,
  max_note: 15,
  staging_hours: 72,
  sections: [
    { key: "tech_importance", title: "2-가-(2) 기술적 중요도" },
    { key: "objective", title: "2-나 연구목적" },
    { key: "method", title: "2-다 연구 방법 및 주요내용" },
  ],
  default_section: "tech_importance",
  privacy_notice: "얼굴·차량번호·개인정보가 보이는 사진은 올리지 마세요.",
};

/** 사진 API 흉내 — 올린 몸통 크기를 기록한다 */
async function mockPhotos(page: Page) {
  const uploads: { contentType: string | null; size: number }[] = [];
  let n = 0x100;
  await page.route(/\/v1\/photos(\/|\?|$)/, async (route) => {
    const req = route.request();
    const url = new URL(req.url());
    if (url.pathname === "/v1/photos/config") return route.fulfill({ json: CONFIG });
    if (url.pathname.endsWith("/image")) return route.fulfill({ body: PNG, contentType: "image/png" });
    if (url.pathname === "/v1/photos" && req.method() === "POST") {
      uploads.push({ contentType: req.headers()["content-type"] ?? null, size: req.postDataBuffer()?.length ?? 0 });
      n += 1;
      const id = n.toString(16).padStart(32, "0");
      // 가로 사진·세로 사진을 번갈아 — 칸 비율 계산이 돈다
      const [w, h] = n % 2 ? [2000, 1500] : [1500, 2000];
      return route.fulfill({ status: 201, json: { photo: { id, width: w, height: h, bytes: PNG.length, format: "png", source_format: "png", url: `/v1/photos/${id}/image`, expires_at: null } } });
    }
    if (url.pathname === "/v1/photos" && req.method() === "GET") return route.fulfill({ json: { photos: [], missing: [] } });
    if (req.method() === "DELETE") return route.fulfill({ status: 204, body: "" });
    return route.fallback();
  });
  return uploads;
}

const files = (k: number) => Array.from({ length: k }, (_v, i) => ({ name: `pattern-${i + 1}.png`, mimeType: "image/png", buffer: PNG }));

async function openPhotos(page: Page) {
  const section = page.getByTestId("photo-section");
  await section.locator("summary").click();
  await expect(page.getByTestId("photo-privacy")).toContainText("얼굴·차량번호·개인정보가 보이는 사진은 올리지 마세요.");
  await page.getByRole("button", { name: "사진 묶음 추가" }).click();
  return section;
}

test("① 사진 올리기 → 묶음 편집(순서·이름표·설명·넣을 항목) → [다음] 요청에 photos 가 실린다", async ({ page }) => {
  const uploads = await mockPhotos(page);
  await login(page);
  await fillIdea(page, " (사진)");
  const section = await openPhotos(page);
  await page.getByTestId("photo-file-input").setInputFiles(files(3));
  await expect(section.getByTestId("photo-item")).toHaveCount(3);
  expect(uploads).toHaveLength(3);
  expect(uploads.every((u) => u.contentType === "application/octet-stream" && u.size === PNG.length)).toBe(true);

  await section.getByRole("radio", { name: /순서/ }).check({ force: true });
  await section.getByLabel("단계 이름").first().fill("점검");
  await section.getByLabel("덧붙임").nth(1).fill("2명");
  await section.getByRole("button", { name: "② 뒤로" }).click();
  await section.getByLabel(/묶음 설명/).fill("배수로 점검 작업 흐름");
  await section.getByLabel("넣을 항목").selectOption("method");
  // 미리보기: 순서형 3장 = 한 줄, 화살표 2개, 설명 줄
  const preview = section.getByTestId("photo-preview");
  await expect(preview.locator("[data-cell='arrow']")).toHaveCount(2);
  await expect(preview.getByText("사진 1. 배수로 점검 작업 흐름")).toBeVisible();
  await expect(preview.getByText("① 점검")).toBeVisible();
  await expectNoInternalIds(page, section);

  const precheck = page.waitForRequest((r: Request) => r.url().includes("/v1/precheck") && r.method() === "POST");
  await goPrecheck(page);
  const body = (await precheck).postDataJSON();
  expect(body.photos).toHaveLength(1);
  const g = body.photos[0];
  expect(g).toMatchObject({ kind: "sequence", caption: "배수로 점검 작업 흐름", section: "method", after: null });
  expect(g.photos.map((p: { label: string; note: string }) => [p.label, p.note])).toEqual([
    ["점검", ""],
    ["", ""],
    ["", "2명"],
  ]);
  expect(g.id).toMatch(/^pg[0-9a-z]{4,16}$/);
});

test.describe("390px", () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });

  test("스마트폰 폭 — 사진 찍기·앨범, 올리기·편집에 가로 넘침 없음, 터치 대상 40px 이상", async ({ page }) => {
    await mockPhotos(page);
    await login(page);
    await fillIdea(page);
    const section = await openPhotos(page);
    await expect(section.getByRole("button", { name: /사진 찍기/ })).toBeVisible();
    await expect(page.getByTestId("photo-camera-input")).toHaveAttribute("capture", "environment");
    await page.getByTestId("photo-file-input").setInputFiles(files(3));
    await expect(section.getByTestId("photo-item")).toHaveCount(3);
    await section.getByLabel(/묶음 설명/).fill("현황");

    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow).toBeLessThanOrEqual(0);
    // 편집기 안 단추는 모두 40px 이상
    const small = await section.locator("button:visible").evaluateAll((els) =>
      els.map((e) => e.getBoundingClientRect()).filter((r) => r.height < 40 || r.width < 40).length,
    );
    expect(small).toBe(0);
    // 3장 한 줄은 좁은 화면에서도 한 줄
    await expect(section.getByTestId("photo-preview").locator("[data-row]")).toHaveCount(1);
    const dir = process.env.RRA_PHOTO_SHOTS;
    if (dir) {
      await section.scrollIntoViewIfNeeded();
      await page.screenshot({ path: `${dir}/photos-390-editor.png`, fullPage: true });
    }
  });
});
