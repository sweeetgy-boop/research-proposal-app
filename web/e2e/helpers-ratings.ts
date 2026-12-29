/** 한 줄 평가 상자(ADR 0131)가 화면의 단추를 막지 않는지 — 파일을 내려받은 바로 뒤에 부른다. */
import { expect, type Page } from "@playwright/test";

/** 상자가 떠 있는 채로 본문의 단추·링크·입력 칸을 하나씩 상자 위 빈 곳으로 올려 본다 — 끝까지 내려도 가운데가 상자에
 *  가린 것이 있으면 실패한다. 보고 나서 화면 크기를 되돌린다(상자는 그대로 둔다). */
export async function expectBoxNeverCovers(page: Page, widths = [1280, 390, 360]) {
  const before = page.viewportSize();
  await expect(page.getByTestId("rating-box")).toBeVisible();
  for (const width of widths) {
    await page.setViewportSize({ width, height: width > 600 ? 720 : 740 });
    await expect(page.getByTestId("rating-box")).toBeInViewport({ ratio: 1 });
    const seen = await page.evaluate(() => {
      const box = document.querySelector('[data-testid="rating-box"]')!;
      const covered: string[] = [];
      let count = 0;
      for (const el of document.querySelectorAll<HTMLElement>("main button, main a[href], main input, main textarea, main select, main summary")) {
        if (!el.checkVisibility({ visibilityProperty: true }) || el.closest("[inert]")) continue;
        const at = () => {
          const r = el.getBoundingClientRect();
          return { x: r.left + r.width / 2, y: r.top + r.height / 2, area: r.width * r.height };
        };
        if (at().area < 16) continue; // 화면 읽기 전용(sr-only)
        count += 1;
        const top = box.getBoundingClientRect().top;
        window.scrollBy({ top: at().y - (56 + top) / 2, behavior: "instant" });
        const { x, y } = at();
        const b = box.getBoundingClientRect();
        if (y < 0 || y > window.innerHeight || (x >= b.left && x <= b.right && y >= b.top && y <= b.bottom)) covered.push(`${el.tagName} ${(el.getAttribute("aria-label") ?? el.textContent ?? "").trim().slice(0, 40)}`);
      }
      return { covered, count, overflow: document.documentElement.scrollWidth - window.innerWidth };
    });
    expect(seen.covered, `${width}px 에서 상자에 가린 것`).toEqual([]);
    expect(seen.count).toBeGreaterThan(0);
    expect(seen.overflow, `${width}px 가로 넘침`).toBeLessThanOrEqual(0);
  }
  await page.evaluate(() => window.scrollTo(0, 0));
  if (before) await page.setViewportSize(before);
}
