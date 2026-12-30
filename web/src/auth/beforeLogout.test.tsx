/** 로그아웃하기 전에 이 탭과 다른 탭의 글을 저장한다 (ADR 0142). 다른 탭은 모듈을 따로 읽어 흉내 낸다 */
import { renderHook } from "@testing-library/react";

/** jsdom 에 없는 탭 사이의 말길 */
class Channel {
  static all = new Set<Channel>();
  onmessage: ((e: { data: unknown }) => void) | null = null;
  constructor(readonly name: string) {
    Channel.all.add(this);
  }
  postMessage(data: unknown) {
    for (const c of Channel.all) if (c !== this && c.name === this.name) setTimeout(() => c.onmessage?.({ data }), 0);
  }
  close() {
    Channel.all.delete(this);
  }
}
async function tab(save?: () => Promise<boolean>, loggedIn = true) {
  vi.resetModules();
  const before = await import("./beforeLogout");
  const session = await import("./session");
  if (loggedIn) session.setSession("t", "staff", "직원", "aa");
  before.answerOtherTabs();
  if (save) {
    const testing = await import("@testing-library/react");
    testing.renderHook(() => before.useBeforeLogout(save));
  }
  return before;
}
beforeEach(() => {
  Channel.all.clear();
  sessionStorage.clear();
  localStorage.clear();
  vi.stubGlobal("BroadcastChannel", Channel);
});
afterEach(() => vi.unstubAllGlobals());

it("다른 탭이 없으면 바로 나간다", async () => {
  expect((await (await tab()).leftovers()).unsaved).toBe(null);
});

it("다른 탭의 글을 저장하게 하고 답을 기다린다. 저장하지 못한 탭이 있으면 멈춘다", async () => {
  const saved = vi.fn(() => new Promise<boolean>((done) => setTimeout(() => done(true), 400)));
  await tab(saved);
  const me = await tab();
  expect((await me.leftovers()).unsaved).toBe(null);
  expect(saved).toHaveBeenCalledTimes(1);
  await tab(() => Promise.reject(new Error("offline")));
  expect((await me.leftovers()).unsaved).toBe("elsewhere");
});

it("제 물음에 스스로 답하지 않는다 — 탭이 하나뿐이면 다른 탭에 남았다고 하지 않는다", async () => {
  let fine = false; // 첫 번은 저장하지 못하고 그 뒤에는 된다
  const save = vi.fn(() => Promise.resolve(fine));
  const only = await tab(save);
  expect((await only.askOthers()).ok).toBe(true);
  expect(save).not.toHaveBeenCalled();
  expect((await only.leftovers()).unsaved).toBe("here");
  fine = true;
  expect((await only.leftovers()).unsaved).toBe(null);
});

it("로그인이 풀린 탭도 저장하지 못한 글이 있으면 답한다", async () => {
  await tab(() => Promise.resolve(false), false);
  expect((await (await tab(undefined, false)).askOthers()).ok).toBe(false);
});

it("이 탭의 글이 저장되지 않으면 이 탭이라고 답한다. 창 닫기를 붙잡는 화면도 그렇다", async () => {
  const me = await tab(() => Promise.resolve(false));
  expect((await me.leftovers()).unsaved).toBe("here");
  const other = await tab();
  const hold = (e: Event) => e.preventDefault();
  window.addEventListener("beforeunload", hold);
  expect((await other.leftovers()).unsaved).toBe("here");
  window.removeEventListener("beforeunload", hold);
});

it("화면이 내려가면 맡긴 일도 빠진다", async () => {
  vi.resetModules();
  const before = await import("./beforeLogout");
  const { unmount } = renderHook(() => before.useBeforeLogout(() => Promise.resolve(false)));
  unmount();
  expect((await before.leftovers()).unsaved).toBe(null);
});

it("같은 사번이 다른 탭에서 다시 로그인하면 이 탭도 새 세션으로 잇는다. 다른 계정이면 잇지 않는다", async () => {
  await tab();
  const old = await import("./session");
  const login = async (token: string, account: string) => {
    vi.resetModules();
    const [before, session] = [await import("./beforeLogout"), await import("./session")];
    session.setSession(token, "staff", "직원", account);
    before.tellLogin();
    await new Promise((r) => setTimeout(r, 5));
  };
  await login("새 세션", "aa");
  expect([old.getCsrf(), old.takenElsewhere()]).toEqual(["새 세션", false]);
  await login("공용", "");
  expect([old.getCsrf(), old.takenElsewhere()]).toEqual(["새 세션", true]);
  await login("남의 세션", "bb");
  expect([old.getCsrf(), old.takenElsewhere()]).toEqual(["새 세션", true]);
});

it("공용 계정은 다른 탭의 공용 로그인을 이어받지 않는다", async () => {
  vi.resetModules();
  const [before, old] = [await import("./beforeLogout"), await import("./session")];
  old.setSession("앞", "guest", "공용 계정", null);
  before.answerOtherTabs();
  vi.resetModules();
  const [later, session] = [await import("./beforeLogout"), await import("./session")];
  session.setSession("뒤", "guest", "공용 계정", null);
  later.tellLogin();
  await new Promise((r) => setTimeout(r, 5));
  expect([old.getCsrf(), old.takenElsewhere()]).toEqual(["앞", true]);
});

it("새 제안서에 쓰던 글이 이 탭에 있는지, 다른 탭에 있는지 말한다. 빈 칸뿐이면 없다", async () => {
  const write = async (goal: string) => (await import("@/features/idea/store")).updateRequest({ goal });
  const other = await tab();
  await write("쓰던 목표");
  sessionStorage.clear(); // 저장소는 탭마다 따로다
  const me = await tab();
  expect(await me.leftovers()).toEqual({ unsaved: null, idea: "elsewhere" });
  expect(await me.askOthers()).toEqual({ ok: true, idea: true }); // 로그인할 때도 알린다
  await write("  ");
  expect((await me.leftovers()).idea).toBe("elsewhere");
  await write("내 목표");
  expect((await me.leftovers()).idea).toBe("here");
  expect((await other.leftovers()).idea).toBe("here");
});
