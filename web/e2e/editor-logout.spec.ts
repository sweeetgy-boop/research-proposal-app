/** 로그아웃하면 앞사람의 내용이 창에 남지 않는다 (ADR 0142). 가짜 모드, 편집 화면을 켠 서버. */
import { expect, test, type Locator, type Page, type Route } from "@playwright/test";
import { fillIdea, loginGuest, mainNav } from "./helpers";
import { autosaved, linesOf, makeRun, openEditor, serverDoc, signIn, status, textsIn, write } from "./helpers-editor";

const IDEA = "앞사람표식하나";
const TEXT = "앞사람표식둘";
let id = "";
let title = "";
test.beforeAll(async ({ browser }) => {
  test.setTimeout(120_000);
  id = await makeRun(browser);
  const page = await browser.newPage({ locale: "ko-KR" }); // 제목은 여기서 — 한 시험만 돌리거나 작업자가 새로 떠도 비지 않게
  await signIn(page);
  await openEditor(page, id);
  title = (await page.getByRole("heading", { level: 1 }).innerText()).trim();
  expect(title.length).toBeGreaterThan(4);
  await page.close();
});
test.afterEach(async ({ page }) => page.unrouteAll({ behavior: "ignoreErrors" }));

/** 사람에게 보이는 글(입력 칸의 값까지)과 이 창의 저장소 */
const everything = (page: Page) =>
  page.evaluate(() =>
    [
      document.title,
      document.body.innerText,
      ...Array.from(document.querySelectorAll<HTMLInputElement>("input, textarea"), (x) => x.value),
      JSON.stringify(sessionStorage),
    ].join("\n"),
  );
const nothingLeft = async (page: Page, where: string) => {
  const all = await everything(page).catch(() => ""); // 옮겨 가는 중이면 다음 번에 본다
  for (const mark of [IDEA, TEXT, title]) expect(all, `${where}: ${mark}`).not.toContain(mark);
};
/** 새로 그려지는 동안에도 잠깐이라도 보이면 안 된다 */
const watch = async (page: Page, where: string) => {
  for (let i = 0; i < 6; i++) {
    await nothingLeft(page, where);
    await page.waitForTimeout(150);
  }
};
const dialog = (page: Page) => page.getByRole("dialog", { name: "로그인" });
const fillStaff = async (box: Locator, no: string) => {
  await box.getByRole("tab", { name: "철도연구원 직원(사번)" }).click();
  await box.getByLabel("사번", { exact: true }).fill(no);
  await box.getByRole("button", { name: "로그인", exact: true }).click();
};
/** 로그인이 풀린다(시간 만료·서버 다시 시작) — 다음 요청이 401 을 받고 그 자리에 로그인 창이 뜬다 */
const expire = async (page: Page) => {
  await page.context().clearCookies();
  await page.waitForTimeout(5_100); // 방금 읽은 목록은 5초 동안 다시 묻지 않는다
  // 알림 종이 먼저 401 을 받아 창이 떠 있을 수도 있다
  await mainNav(page).getByRole("link", { name: /내 과제/ }).click({ timeout: 2_000 }).catch(() => undefined);
  await expect(dialog(page)).toBeVisible();
};
const logout = (page: Page) => page.getByRole("button", { name: "로그아웃" }).click();
const ideaAsk = (page: Page) => page.getByRole("dialog", { name: "새 제안서에 쓰던 글이 있습니다" });
/** ① 에 쓰던 글이 있으면 한 번 묻는다 */
const logoutLosingIdea = async (page: Page) => {
  await logout(page);
  await ideaAsk(page).getByRole("button", { name: "지우고 로그아웃" }).click();
};

/** ① 에 글을 적고, 과제 → 제안서 → 편집 화면을 앱 안에서 차례로 연다 */
async function leaveTraces(page: Page) {
  await signIn(page);
  await fillIdea(page, IDEA);
  const mine = (await (await page.request.get(`/v1/runs/${id}/project`)).json()) as { project: { id: string } };
  await mainNav(page).getByRole("link", { name: /내 과제/ }).click();
  await page.locator(`a[href="/projects/${mine.project.id}"]`).first().click();
  await expect(page).toHaveURL(new RegExp(`/projects/${mine.project.id}`));
  await expect(page.locator(`a[href^="/runs/${id}"]`).first()).toBeVisible();
  await page.locator(`a[href^="/runs/${id}"]`).first().click();
  await expect(page).toHaveURL(new RegExp(`/runs/${id}`));
  await page.locator(`a[href="/runs/${id}/edit"]`).first().click();
  await page.getByTestId("editor-link").click();
  await expect(page.getByTestId("editor-doc")).toBeVisible();
  await write(page, "objective", `${TEXT} 글이다.`);
  await autosaved(page);
}

test("① 로그아웃 뒤 뒤로 가기 — 로그인하지 않은 채 뒤로 가도 앞사람의 글·제목이 없다", async ({ page }) => {
  await leaveTraces(page);
  await logoutLosingIdea(page);
  await expect(page.getByLabel("로그인 전")).toBeVisible();
  for (let i = 1; i <= 7; i++) {
    await page.goBack().catch(() => null);
    await watch(page, `뒤로 ${i} ${page.url()}`);
  }
});

test("② 로그아웃 뒤 다른 사번 — 뒤로·앞으로 가도 앞사람의 글·제목이 없다", async ({ page }) => {
  await leaveTraces(page);
  await logoutLosingIdea(page);
  await expect(page).toHaveURL(/\/$/);
  await expect(page.getByLabel("로그인 전")).toBeVisible();
  await watch(page, "로그아웃 뒤");
  await page.getByLabel("로그인 전").getByRole("button", { name: "로그인" }).click();
  await fillStaff(dialog(page), "E2E-0001");
  await expect(page.getByLabel("로그인 종류: 직원")).toBeVisible();
  await mainNav(page).getByRole("link", { name: "새 제안서" }).click();
  await expect(page).toHaveURL(/\/new$/);
  await watch(page, "/new");
  for (let i = 1; i <= 7; i++) {
    await page.goBack().catch(() => null);
    await watch(page, `뒤로 ${i} ${page.url()}`);
  }
  for (let i = 1; i <= 7; i++) {
    await page.goForward().catch(() => null);
    await watch(page, `앞으로 ${i} ${page.url()}`);
  }
});

test("③ 접속 만료 뒤 다른 사번 — 앞사람의 글이 비워진다", async ({ page }) => {
  await leaveTraces(page);
  await expire(page);
  await fillStaff(dialog(page), "E2E-0001");
  await expect(page.getByLabel("로그인 종류: 직원")).toBeVisible();
  await watch(page, "다른 사번");
  await mainNav(page).getByRole("link", { name: "새 제안서" }).click();
  await watch(page, "/new");
  for (let i = 1; i <= 5; i++) {
    await page.goBack().catch(() => null);
    await watch(page, `뒤로 ${i} ${page.url()}`);
  }
});

/** 로그아웃과 주소 옮기기가 겹친다 — 어느 답이 늦어도 가려던 주소에 로그인 전 화면이 열리고, 다른 탭의 일로 여기지 않는다.
 *  after = [로그아웃]을 누르고 주소를 옮기기까지, 나머지는 그 요청이 서버에 닿기까지 (밀리초). 로그아웃은 DELETE 뒤 약 0.3초
 *  (Clear-Site-Data)에 끝나 홈으로 간다 — 그 순간과 몇 ms 안에 겹치는 시각은 앱이 정할 수 없어 넣지 않는다 (ADR 0142 남는 한계) */
for (const [after, NEW, DELETE, GET] of [
  [50, 0, 0, 0], [50, 700, 0, 0], [50, 700, 250, 400], [50, 700, 600, 0], [50, 0, 700, 700], [50, 1500, 900, 300],
  [350, 0, 700, 0], [900, 700, 0, 700], [350, 700, 500, 0], [350, 1500, 300, 900],
] as const)
  test(`로그아웃하고 ${after}ms 뒤 주소를 옮긴다 — 늦춤 /new ${NEW} · DELETE ${DELETE} · GET ${GET}`, async ({ page }) => {
    await signIn(page);
    const late = (ms: number) => async (route: Route) => {
      await new Promise((done) => setTimeout(done, ms));
      await route.continue().catch(() => undefined);
    };
    await page.route("**/new", late(NEW));
    await page.route("**/v1/session", (route) => late(route.request().method() === "DELETE" ? DELETE : route.request().method() === "GET" ? GET : 0)(route));
    const shown: string[] = [];
    page.on("framenavigated", (f) => f === page.mainFrame() && shown.push(new URL(f.url()).pathname));
    await logout(page);
    await page.waitForTimeout(after);
    await page.goto("/new");
    await expect(dialog(page)).toBeVisible();
    await page.waitForTimeout(1_000); // 늦은 답이 온 뒤에도 그대로다
    await expect(dialog(page)).toBeVisible();
    await expect(page.getByText(/다른 탭에서 로그아웃했거나/)).toHaveCount(0);
    expect(shown.at(-1)).toBe("/new");
    const [server, csrf] = [await page.context().cookies(), await page.evaluate(() => sessionStorage.getItem("rra-csrf"))];
    expect([server.filter((c) => c.name === "rra_session").length, csrf]).toEqual([0, null]); // 서버의 로그인도 끊겼다
    await page.unrouteAll({ behavior: "ignoreErrors" });
    await signIn(page); // 다시 로그인하면 그대로 쓸 수 있다
    await expect(page.getByLabel("로그인 종류: 직원")).toBeVisible();
  });

test("로그아웃하는 창의 저장소가 답보다 먼저 지워져도 다른 탭의 일로 읽지 않고 가려던 주소를 연다", async ({ page }) => {
  await signIn(page);
  await page.route("**/new", async (route) => {
    await new Promise((done) => setTimeout(done, 1_500));
    await route.continue().catch(() => undefined);
  });
  await page.route("**/v1/session", (route) => (route.request().method() === "DELETE" ? undefined : route.continue())); // 답이 오지 않는다
  const asked = page.waitForRequest((r) => r.method() === "DELETE" && r.url().endsWith("/v1/session"));
  await logout(page);
  await asked;
  // 브라우저가 Clear-Site-Data 를 따른 것과 같다 — 주소를 옮기는 동안(새 주소의 답은 1.5초 뒤) 일어난다
  await page.evaluate(() => {
    setTimeout(() => {
      localStorage.clear();
      window.dispatchEvent(new StorageEvent("storage", { key: null }));
    }, 400);
  });
  await page.goto("/new");
  await page.unrouteAll({ behavior: "ignoreErrors" });
  await expect(dialog(page)).toBeVisible();
  await expect(page).toHaveURL(/\/new$/);
  await expect(page.getByText(/다른 탭에서 로그아웃했거나/)).toHaveCount(0);
});

/** 같은 로그인으로 다른 탭을 연다(탭 복제처럼 이 창의 저장소가 따라간다) */
const openTab = async (page: Page, to: string) => {
  const [tab] = await Promise.all([page.waitForEvent("popup"), page.evaluate((x) => void window.open(x), to)]);
  return tab;
};

test("④ 여러 탭 중 한 탭만 로그아웃 — 다른 탭의 글은 저장된 뒤 비워지고, 뒷사람의 이름으로 요청하지 않는다", async ({ page }) => {
  await signIn(page);
  const editor = await openTab(page, `/editor/${id}`);
  await expect(editor.getByTestId("editor-doc")).toBeVisible();
  const idea = await openTab(page, "/new");
  await fillIdea(idea, IDEA);
  await write(editor, "method", `${TEXT} 다른 탭의 글이다.`);
  await logoutLosingIdea(page); // 자동 저장을 기다리지 않고
  for (const tab of [editor, idea]) {
    await expect(tab.getByLabel("로그인 전")).toBeVisible();
    await watch(tab, "다른 탭");
    expect(new URL(tab.url()).pathname).toBe("/");
  }
  await signIn(page);
  expect(textsIn(await serverDoc(page, id), "method")).toEqual([`${TEXT} 다른 탭의 글이다.`]);
});

test("④ 여러 탭 — 다른 탭에 저장하지 못한 글이 있으면 로그아웃하는 탭에서 묻는다", async ({ page }) => {
  await signIn(page);
  const editor = await openTab(page, `/editor/${id}`);
  await expect(editor.getByTestId("editor-doc")).toBeVisible();
  await editor.route("**/v1/editor/*/working", (r) => r.abort("internetdisconnected"));
  await write(editor, "objective", "다른 탭에서 닿지 않은 글이다.");
  await page.bringToFront();
  await logout(page);
  const ask = page.getByRole("dialog", { name: "저장하지 못한 글이 있습니다" });
  await expect(ask).toContainText("다른 탭에 남은 글입니다", { timeout: 15_000 });
  await ask.getByRole("button", { name: "머물기" }).click();
  expect(await linesOf(editor, "objective")).toEqual(["다른 탭에서 닿지 않은 글이다."]);
  await editor.unrouteAll({ behavior: "ignoreErrors" });
});

test("④ 여러 탭 — 한 탭에서 로그인이 풀려 다른 사번이 로그인하면 다른 탭도 비워진다. 같은 사번이면 그대로 이어 쓴다", async ({ page }) => {
  await signIn(page);
  const editor = await openTab(page, `/editor/${id}`);
  await expect(editor.getByTestId("editor-doc")).toBeVisible();
  // 같은 사번이 새 탭에서 다시 로그인한다 — 앞 탭의 저장이 끊기지 않는다
  const again = await page.context().newPage();
  await signIn(again);
  await write(editor, "method", "다른 탭에서 로그인한 뒤에도 쓴다.");
  await autosaved(editor);
  await write(editor, "method", `${TEXT} 남의 눈에 띄면 안 되는 글이다.`);
  await autosaved(editor);
  await expire(again);
  await fillStaff(dialog(again), "E2E-0001");
  await expect(again.getByLabel("로그인 종류: 직원")).toBeVisible();
  await expect(editor.getByTestId("editor-doc")).toBeHidden();
  await watch(editor, "다른 탭");
});

test("로그아웃은 브라우저의 저장소와 캐시도 지우게 하고, 테마와 메뉴 접힘은 남긴다. 바로 다시 로그인할 수 있다", async ({ page }) => {
  await signIn(page);
  await page.getByRole("button", { name: "어두운 테마로 바꾸기" }).click();
  const answer = page.waitForResponse((r) => r.url().endsWith("/v1/session") && r.request().method() === "DELETE");
  const from = Date.now();
  await logout(page);
  const response = await answer;
  expect(response.status()).toBe(204);
  expect(await response.headerValue("clear-site-data")).toBe('"cache", "storage"');
  await expect(page.getByLabel("로그인 전")).toBeVisible();
  console.log(`logout ms: ${Date.now() - from}`);
  expect(await page.evaluate(() => ({ ...localStorage }))).toEqual({ "rra-seen": "1", "rra-theme": "dark" });
  await expect(page.getByRole("button", { name: "밝은 테마로 바꾸기" })).toBeVisible();
  await signIn(page);
  await page.reload();
  await expect(page.getByLabel("로그인 종류: 직원")).toBeVisible();
  expect(await page.evaluate(() => document.fonts.ready.then((f) => f.status))).toBe("loaded");
});

test("편집 화면에서 로그인이 풀려 다른 사번이 로그인하면 쓰던 글이 비워지고 그 사번으로 저장되지 않는다", async ({ page }) => {
  await signIn(page);
  await openEditor(page, id);
  await page.context().clearCookies();
  await write(page, "objective", `${TEXT} 저장 전이다.`);
  await expect(status(page)).toHaveAttribute("data-state", "login", { timeout: 15_000 });
  await page.getByRole("button", { name: "다시 로그인" }).click();
  await expect(dialog(page)).toContainText("다른 계정으로 로그인하면 이 창에 남은 글은 지워집니다");
  await fillStaff(dialog(page), "E2E-0001");
  await expect(page.getByTestId("editor-doc")).toBeHidden();
  await expect(page.getByLabel("로그인 종류: 직원")).toBeVisible();
  await watch(page, "다른 사번");
});

test("같은 사번이 다시 로그인하면 ① 에 쓰던 글이 그대로다", async ({ page }) => {
  await signIn(page);
  await fillIdea(page, IDEA);
  await expire(page);
  await fillStaff(dialog(page), "E2E-0002");
  await expect(page.getByLabel("로그인 종류: 직원")).toBeVisible();
  await mainNav(page).getByRole("link", { name: "새 제안서" }).click();
  await expect(page.getByLabel(/현재 상황·문제/)).toHaveValue(new RegExp(IDEA));
});

test("공용 계정은 풀린 뒤 다시 로그인하면 같은 아이디라도 비워진다", async ({ page }) => {
  await loginGuest(page);
  await fillIdea(page, IDEA);
  await expire(page);
  await expect(dialog(page)).toContainText("다시 로그인하면 이 창에 남은 글은 지워집니다");
  await dialog(page).getByRole("tab", { name: "그 외 사용자(아이디·비밀번호)" }).click();
  await dialog(page).getByLabel("아이디", { exact: true }).fill("e2e");
  await dialog(page).getByLabel("비밀번호", { exact: true }).fill("e2e-password-1");
  await dialog(page).getByRole("button", { name: "로그인", exact: true }).click();
  await expect(page.getByLabel("로그인 종류: 공용 계정")).toBeVisible();
  await mainNav(page).getByRole("link", { name: "새 제안서" }).click();
  await expect(page).toHaveURL(/\/new$/);
  await watch(page, "/new");
});

test("쓰자마자 로그아웃을 눌러도 글이 서버에 닿는다", async ({ page }) => {
  await signIn(page);
  await openEditor(page, id);
  await write(page, "method", "누르기 직전에 쓴 글이다.");
  await logout(page);
  await expect(page.getByLabel("로그인 전")).toBeVisible();
  await signIn(page);
  expect(textsIn(await serverDoc(page, id), "method")).toEqual(["누르기 직전에 쓴 글이다."]);
});

test("서버에 닿지 않은 글이 있으면 로그아웃하기 전에 묻는다", async ({ page }) => {
  await signIn(page);
  await openEditor(page, id);
  await page.route("**/v1/editor/*/working", (r) => r.abort("internetdisconnected"));
  await write(page, "objective", "닿지 않은 글이다.");
  await logout(page);
  const ask = page.getByRole("dialog", { name: "저장하지 못한 글이 있습니다" });
  await expect(ask).toBeVisible({ timeout: 15_000 });
  await expect(ask).not.toContainText("다른 탭"); // 탭은 하나뿐이다
  await expect(page.getByText("로그아웃하는 중입니다")).toHaveCount(0); // 가림이 남지 않는다
  await ask.getByRole("button", { name: "머물기" }).click();
  await expect(ask).toBeHidden();
  expect(await linesOf(page, "objective")).toEqual(["닿지 않은 글이다."]);
  await expect(page.getByLabel("로그인 종류: 직원")).toBeVisible(); // 아직 로그인된 채다
  await logout(page);
  let native = 0;
  page.on("dialog", (d) => {
    native += 1;
    void d.accept();
  });
  await ask.getByRole("button", { name: "글을 버리고 로그아웃" }).click();
  await expect(page.getByLabel("로그인 전")).toBeVisible();
  expect(native).toBe(0); // 두 번 묻지 않는다
});

test("로그아웃을 누르고 기다리지 않고 주소를 옮겨도 로그아웃되고, 그 주소에서 바로 로그인할 수 있다", async ({ page }) => {
  for (const wait of [0, 100, 200, 300, 400]) {
    await signIn(page);
    await logout(page);
    await page.waitForTimeout(wait);
    // 앱도 첫 화면으로 옮기는 중이면 브라우저가 둘 중 하나를 버린다
    await page.goto("/new").catch(() => page.goto("/new"));
    await expect(dialog(page), `${wait}ms`).toBeVisible();
    expect((await page.request.get("/v1/session")).status(), `${wait}ms`).toBe(401);
    await fillStaff(dialog(page), "E2E-0001");
    await expect(page.getByLabel("로그인 종류: 직원")).toBeVisible();
    await page.waitForTimeout(600); // 늦게 온 답이 새 로그인을 지우지 않는다
    await page.reload();
    await expect(page.getByLabel("로그인 종류: 직원")).toBeVisible();
    await logout(page);
    await expect(page.getByLabel("로그인 전")).toBeVisible();
  }
});

test("로그아웃하자마자 [로그인]을 눌러도 창이 사라지지 않고, 틀린 사번의 안내도 그대로 있다", async ({ page }) => {
  await signIn(page);
  await logout(page);
  await page.getByRole("group", { name: "로그인 전" }).getByRole("button", { name: "로그인" }).click();
  await expect(dialog(page)).toBeVisible();
  await fillStaff(dialog(page), "NOPE-0000");
  const refused = dialog(page).getByRole("alert").filter({ hasText: "확인하세요" });
  await expect(refused).toBeVisible();
  await page.waitForTimeout(1_500);
  await expect(refused).toBeVisible();
  await fillStaff(dialog(page), "E2E-0001");
  await expect(page.getByLabel("로그인 종류: 직원")).toBeVisible();
  await expect(dialog(page)).toBeHidden();
});

for (const [how, answer] of [
  ["끊김", (r) => r.abort("internetdisconnected")],
  ["무응답", () => undefined],
  ["403", (r) => r.fulfill({ status: 403, contentType: "application/problem+json", body: "{}" })],
  ["500", (r) => r.fulfill({ status: 500, contentType: "application/problem+json", body: "{}" })],
] as [string, (r: Route) => Promise<void> | undefined][])
  test(`서버의 로그인을 끊지 못하면(${how}) 로그아웃된 것처럼 보이지 않는다 — 비우고, 새로 고쳐도 알리며, 다시 시도하면 끝난다`, async ({ page }) => {
    await signIn(page);
    await fillIdea(page, IDEA);
    await page.route("**/v1/session", (r) => (r.request().method() === "DELETE" ? answer(r) : r.continue()));
    await logoutLosingIdea(page);
    const failed = page.getByRole("heading", { name: "로그아웃을 끝내지 못했습니다" });
    await expect(failed).toBeVisible({ timeout: 15_000 });
    await watch(page, "끊지 못한 창");
    await page.goto("/projects");
    await expect(failed).toBeVisible({ timeout: 15_000 });
    await expect(page.getByLabel("로그인 전")).toHaveCount(0);
    expect((await page.request.get("/v1/session")).status()).toBe(200); // 정말 끊기지 않았다
    await page.unrouteAll({ behavior: "ignoreErrors" });
    await page.getByRole("button", { name: "다시 시도" }).click();
    await expect(page.getByLabel("로그인 전")).toBeVisible();
    expect((await page.request.get("/v1/session")).status()).toBe(401);
  });

test("새 제안서에 쓰던 글이 있으면 로그아웃하기 전에 한 번 묻는다 — 취소하면 그대로, 복사가 거절되면 지우지 않고, 복사하면 나간다", async ({ page }) => {
  await signIn(page);
  await fillIdea(page, IDEA);
  await page.evaluate(() => {
    const seen = window as unknown as { refuse: boolean };
    seen.refuse = true;
    navigator.clipboard.writeText = async (text) => {
      if (seen.refuse) throw new Error("거절");
      window.name = text; // 창을 비운 뒤에도 시험이 읽을 수 있는 자리
    };
  });
  await logout(page);
  await expect(ideaAsk(page)).toContainText("로그아웃하면 이 글은 지워집니다");
  await ideaAsk(page).getByRole("button", { name: "취소" }).click();
  await expect(page.getByLabel(/현재 상황·문제/)).toHaveValue(new RegExp(IDEA));
  await logout(page);
  await ideaAsk(page).getByRole("button", { name: "글 복사하고 로그아웃" }).click();
  await expect(ideaAsk(page).getByRole("alert")).toContainText("복사하지 못해 로그아웃하지 않았습니다");
  await expect(page.getByLabel("로그인 종류: 직원")).toBeAttached();
  await page.evaluate(() => void ((window as unknown as { refuse: boolean }).refuse = false));
  await ideaAsk(page).getByRole("button", { name: "글 복사하고 로그아웃" }).click();
  await expect(page.getByLabel("로그인 전")).toBeVisible();
  expect(await page.evaluate(() => window.name)).toContain(IDEA);
  await watch(page, "복사하고 나간 뒤");
});

test("접속이 만료된 뒤 로그인할 때 다른 탭에 저장하지 못한 글이 있으면 먼저 알린다 — 글 내용은 보이지 않는다", async ({ page }) => {
  await signIn(page);
  const editor = await openTab(page, `/editor/${id}`);
  await expect(editor.getByTestId("editor-doc")).toBeVisible();
  await page.bringToFront();
  await expire(page);
  await write(editor, "objective", `${TEXT} 만료된 뒤에 쓴 글이다.`);
  await page.bringToFront();
  await fillStaff(dialog(page), "E2E-0001");
  const warned = dialog(page).getByRole("alert").filter({ hasText: "다른 탭에 저장하지 못한 글이 있습니다" });
  await expect(warned).toBeVisible({ timeout: 15_000 });
  await expect(dialog(page)).not.toContainText(TEXT);
  expect(await linesOf(editor, "objective")).toEqual([`${TEXT} 만료된 뒤에 쓴 글이다.`]); // 아직 지우지 않았다
  await dialog(page).getByRole("button", { name: "로그인", exact: true }).click();
  await expect(page.getByLabel("로그인 종류: 직원")).toBeVisible();
  await expect(editor.getByRole("status").filter({ hasText: "이 창을 비웠습니다" })).toBeVisible();
  await watch(editor, "다른 탭");
});

const rewritten = (page: Page) => page.getByRole("textbox", { name: /문장 1 직접 수정/ }).first();
/** ④ 직접 수정에서 첫 문장을 고친다 */
const rewriteFirst = async (page: Page, text: string) => {
  await page.goto(`/runs/${id}/edit`);
  await page.getByRole("radiogroup", { name: "2-나 연구목적 문장 1 처리" }).getByText("직접 수정", { exact: true }).click();
  await rewritten(page).fill(text);
};
test("④ 직접 수정 — 고치자마자 로그아웃해도 임시 저장이 남고, 접속이 만료돼도 같은 사번이면 이어 쓴다", async ({ page }) => {
  await signIn(page);
  // 앞 시험이 편집 화면에 남긴 임시 저장을 치운다 — 있으면 덮지 않고 묻는다 (ADR 0143)
  await page.evaluate((rid) => fetch(`/v1/runs/${rid}/draft/working`, { method: "DELETE", headers: { "x-rra-csrf": sessionStorage.getItem("rra-csrf") ?? "" } }), id);
  await rewriteFirst(page, "만료되기 전에 고친 글이다.");
  await page.context().clearCookies();
  await expect(dialog(page)).toBeVisible({ timeout: 15_000 }); // 임시 저장이 401 을 받는다
  await fillStaff(dialog(page), "E2E-0002");
  await expect(rewritten(page)).toHaveValue("만료되기 전에 고친 글이다.");
  await rewritten(page).fill("나가기 직전에 고친 글이다.");
  await logout(page);
  await expect(page.getByLabel("로그인 전")).toBeVisible();
  await signIn(page);
  const left = await (await page.request.get(`/v1/runs/${id}/draft/working`)).text();
  expect(left).toContain("나가기 직전에 고친 글이다.");
  await page.goto(`/runs/${id}/edit`);
  await page.getByRole("button", { name: "버리기" }).click();
});
