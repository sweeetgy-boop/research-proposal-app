/** 정기 보고서 e2e 의 도우미 — 화면을 거치지 않고 호를 준비하고, 서버에 저장된 것을 읽는다.
 *  호는 기간마다 하나이고 지울 수 없다. 시험마다 다른 기간을 쓰지만 고를 수 있는 기간이 모자라 브라우저마다 나누지는 못한다 —
 *  `editor` 와 `editor-webkit` 은 한 서버에서 함께 돌리지 말고 `--project` 로 하나씩 돌린다(서버가 새로 떠야 한다). */
import { expect, type Page } from "@playwright/test";

const V = "/v1/periodicals";
interface Sentence { text: string }
export interface Issue {
  id: string;
  version: number;
  status: string;
  picks: string[];
  items: { id: string }[];
  cover_work: { title: string; subtitle: string; topics: { id: string; title: string }[]; strip: { x: number; y: number } | null };
  content: { lead: { title: Sentence; body: Sentence[] } };
}

export async function api<T = Issue>(page: Page, method: string, path: string, data?: object): Promise<T> {
  const csrf = await page.evaluate(() => sessionStorage.getItem("rra-csrf") ?? "");
  const r = await page.request.fetch(V + path, { method, headers: { "X-RRA-CSRF": csrf }, ...(data && { data }) });
  expect(r.ok(), `${method} ${path} ${await r.text()}`).toBeTruthy();
  return (await r.json()) as T;
}
export const stored = (page: Page, id: string) => api(page, "GET", `/${id}`);
export const bodyOf = (issue: Issue) => issue.content.lead.body.map((s) => s.text).join("|");
export async function job(page: Page, id: string, what: string) {
  await api(page, "POST", `/${id}/ai/${what}`, {});
  await expect.poll(async () => (await api<{ job: { status: string } }>(page, "GET", `/${id}/progress`)).job.status, { timeout: 60_000 }).toBe("done");
}
/** 글까지 쓴 호 하나. `ready` 면 바로 확정할 수 있게 */
export async function make(page: Page, nth: number, ready = false): Promise<string> {
  const { periods } = await api<{ periods: { start: string }[] }>(page, "GET", "/periods?kind=weekly");
  const { id } = await api(page, "POST", "", { kind: "weekly", day: periods[nth]!.start });
  for (const what of ["find", "write", "topics"]) await job(page, id, what);
  if (ready) {
    let d = await stored(page, id);
    d = await api(page, "PUT", `/${id}/cover`, { base_version: d.version, topic: d.cover_work.topics[0]!.id });
    d = await api(page, "PUT", `/${id}/cover`, { base_version: d.version, image: "default" });
    await api(page, "PUT", `/${id}/proposals`, { base_version: d.version, slot: "lead.meaning", checked: true });
    await job(page, id, "compare");
  }
  await page.goto(`/trends/periodicals/${id}`);
  await expect(nav(page)).toBeVisible();
  return id;
}
export const nav = (page: Page) => page.getByRole("navigation", { name: "만드는 단계" });
export const step = (page: Page, name: RegExp) => nav(page).getByRole("button", { name }).click();
