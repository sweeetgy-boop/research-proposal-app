/** ④ 직접 수정 — 다른 창이 끼어드는 차례마다 고치던 글과 남의 글이 남는가 (ADR 0143). 서버는 규칙만 흉내 낸다 */
import { act, cleanup, fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router";
import { leftovers } from "@/auth/beforeLogout";
import { clearSession, setSession } from "@/auth/session";
import { takeEdit } from "@/features/draft/keptEdit";
import { expectNoA11yViolations, mockFetch, renderWithProviders } from "@/test/utils";
import RunLayout from "./RunLayout";
import Edit from "./Edit";
import draftFx from "@/test/fixtures/draft.json";
import runFx from "@/test/fixtures/run_drafted.json";
import version1 from "@/test/fixtures/version1.json";

// 자동 저장(1.5초)을 실제로 여러 번 기다린다 — 느린 CI 에서는 기본 5초가 모자란다
vi.setConfig({ testTimeout: 20_000 });

const id = runFx.run_id;
const KEY = version1.sections[0]!.key;
type Copy = { sections: { section: string; texts: string[] }[]; note: string; base_version: number };
const fail = (code?: string) => new Response(JSON.stringify({ title: "상태 충돌", status: 409, detail: "막혔습니다.", code }), { status: 409, headers: { "content-type": "application/problem+json" } });

/** 버전마다 첫 칸의 글만 다르다 */
function server(first: (string | null)[] = [null]) {
  const s = { versions: first, copy: null as Copy | null, lose: false, first: null as Copy | null, hold: null as Promise<void> | null, holdDraft: null as Promise<void> | null, posts: [] as { base_version: number }[], puts: 0 };
  const mark = () => (s.copy ? JSON.stringify([s.copy.sections, s.copy.note]).length.toString() : "");
  const later = <T,>(wait: Promise<void> | null, value: T): T => (wait ? (wait.then(() => new Response(JSON.stringify(value))) as T) : value);
  const versionOf = (n: number) => ({
    ...version1,
    version: n,
    sections: version1.sections.map((x, i) => (i === 0 && s.versions[n - 1] ? { ...x, sentences: [{ ...x.sentences[0], text: s.versions[n - 1] }] } : x)),
  });
  const real = mockFetch({
    [`/v1/runs/${id}/draft/working`]: (init?: RequestInit) => {
      const seen = new URL(String(real.calls.at(-1)!.url), "http://x").searchParams.get("seen");
      if (init?.method === "PUT") {
        s.puts += 1;
        s.first ??= JSON.parse(String(init.body)) as Copy;
        if (s.copy && seen !== null && seen !== mark()) return fail("working_conflict");
        s.copy = JSON.parse(String(init.body)) as Copy;
        if (s.lose) throw new TypeError("끊김");
        return { saved: true, mark: mark() };
      }
      if (init?.method === "DELETE") s.copy = null;
      return { working: s.copy && { ...s.copy, saved_at: "2026-12-30T05:00:00+00:00" }, mark: mark() };
    },
    [`/v1/runs/${id}/draft`]: () => {
      const asked = new URL(String(real.calls.at(-1)!.url), "http://x").searchParams.get("version");
      return asked ? versionOf(Number(asked)) : later(s.holdDraft, { ...draftFx, version: s.versions.length });
    },
    [`/v1/runs/${id}/versions`]: (init?: RequestInit) => {
      const body = JSON.parse(String(init!.body)) as { base_version: number };
      s.posts.push(body);
      if (body.base_version !== s.versions.length) return fail();
      s.versions.push("저장한 글");
      s.copy = null;
      return later(s.hold, versionOf(s.versions.length));
    },
    [`/v1/runs/${id}/changes`]: { total: 0, items: [] },
    [`/v1/runs/${id}`]: runFx,
  });
  return s;
}
const open = async () => {
  const page = renderWithProviders(
    <Routes>
      <Route path="/runs/:id" element={<RunLayout />}>
        <Route path="edit" element={<Edit />} />
      </Route>
    </Routes>,
    { route: `/runs/${id}/edit`, path: "*" },
  );
  page.qc.setDefaultOptions({ queries: { retry: false } }); // 방금 저장한 버전을 앱처럼 쥐고 있게(시험 틀은 곧바로 치운다)
  await screen.findAllByRole("radio", { name: "직접 수정" });
  return page;
};
const write = async (text: string, nth = 0) => {
  await userEvent.click(screen.getAllByRole("radio", { name: "직접 수정" })[nth]!);
  fireEvent.change(screen.getAllByRole("textbox", { name: /직접 수정/ }).at(-1)!, { target: { value: text } });
};
const press = (name: string | RegExp) => userEvent.click(screen.getByRole("button", { name }));
/** 자동 저장이 돌 때까지 */
const autosaved = (s: { puts: number }, n: number) => waitFor(() => expect(s.puts).toBeGreaterThanOrEqual(n), { timeout: 4000 });
const holds = () => !window.dispatchEvent(new Event("beforeunload", { cancelable: true }));

beforeEach(() => setSession("t", "staff", "직원", "aa"));
afterEach(() => {
  cleanup(); // 화면이 내려가며 둔 글까지 치운다
  takeEdit(id);
  vi.unstubAllGlobals();
});

it("저장이 막히면 내 글을 둔 채 알리고, 옮긴 뒤 함께 고친 칸을 골라 저장한다", async () => {
  const s = server();
  const page = await open();
  await write("내 글");
  s.versions.push("남의 글");
  await press("새 버전으로 저장");
  const dialog = await screen.findByRole("dialog", { name: "다른 곳에서 먼저 저장되었습니다" });
  expect([s.posts.map((x) => x.base_version), s.versions.length]).toEqual([[1], 2]);
  expect(screen.getByDisplayValue("내 글")).toBeInTheDocument();
  await userEvent.click(within(dialog).getByRole("button", { name: "최신 버전으로 옮기기" }));
  const left = await screen.findByTestId("left-edits");
  expect(left).toHaveTextContent("남의 글");
  expect(left).toHaveTextContent("내 글");
  await expectNoA11yViolations(page.container);
  expect(screen.getByRole("button", { name: "새 버전으로 저장" })).toBeDisabled();
  expect(holds()).toBe(true); // 고르기 전에는 창을 닫지 않게 붙잡는다
  page.unmount(); // 다른 화면에 다녀와도 고르던 글이 있다
  await open();
  await userEvent.click(within(await screen.findByTestId("left-edits")).getByRole("button", { name: /내 글로 바꾸기/ }));
  expect(screen.queryByTestId("left-edits")).toBeNull();
  await press("새 버전으로 저장");
  await waitFor(() => expect(s.posts.at(-1)).toMatchObject({ base_version: 2, sections: [{ section: KEY, text: expect.stringContaining("내 글") }] }));
});

it("[저장된 글 그대로 두기] 면 내 글이 빠지고 저장할 것이 없다", async () => {
  const s = server();
  await open();
  await write("내 글");
  s.versions.push("남의 글");
  await press("새 버전으로 저장");
  await userEvent.click(within(await screen.findByRole("dialog", { name: /먼저 저장/ })).getByRole("button", { name: "최신 버전으로 옮기기" }));
  await userEvent.click(await screen.findByRole("button", { name: /저장된 글 그대로 두기/ }));
  expect(screen.getByRole("heading", { name: /v2 기준/ })).toBeInTheDocument();
  expect([screen.queryByDisplayValue("내 글"), holds()]).toEqual([null, false]);
  await waitFor(() => expect(s.copy).toBeNull()); // 옮기기 전에 남긴 임시 저장도 지운다
});

it("그 사이 글이 같은 새 버전(그림)이 생겼으면 묻지 않고 저장한다", async () => {
  const s = server();
  await open();
  await write("내 글");
  s.versions.push(null);
  await press("새 버전으로 저장");
  expect(await screen.findByRole("dialog", { name: /저장했습니다/ })).toBeInTheDocument();
  expect(s.posts.map((x) => x.base_version)).toEqual([1, 2]);
  expect(screen.queryByTestId("newer-version")).toBeNull();
});

it("다른 창의 임시 저장을 덮지 않고 알린다. 고르면 바꾼다", async () => {
  const s = server();
  await open();
  s.copy = { sections: [{ section: KEY, texts: ["남이 쓰던 글"] }], note: "", base_version: 1 };
  await write("내 글");
  const note = await screen.findByTestId("other-working", undefined, { timeout: 4000 });
  expect(note).toHaveTextContent("남이 쓰던 글");
  expect([s.copy.sections[0]!.texts, holds()]).toEqual([["남이 쓰던 글"], true]);
  await press("이 창의 글로 임시 저장");
  await waitFor(() => expect(JSON.stringify(s.copy)).toContain("내 글"));
  expect(screen.queryByTestId("other-working")).toBeNull();
}, 10_000);

it("임시 저장의 답을 잃어도 제 글을 남의 글로 보지 않는다", async () => {
  const s = server();
  await open();
  s.lose = true;
  await write("내 글");
  await autosaved(s, 1);
  await screen.findByText("임시 저장 실패");
  s.lose = false;
  await act(async () => void fireEvent.change(screen.getByDisplayValue("내 글"), { target: { value: "내 글 더" } }));
  await waitFor(() => expect(JSON.stringify(s.copy)).toContain("내 글 더"), { timeout: 4000 });
  expect(screen.queryByTestId("other-working")).toBeNull();
}, 12_000);

it("서버의 임시 저장은 그것을 쓰기 시작한 버전 위에 되살린다 — 남의 새 글을 덮지 않는다", async () => {
  const s = server([null, "남의 글"]);
  const whole = version1.sections.map((x, i) => ({ section: x.key, texts: i === 1 ? ["쓰던 둘째 칸"] : x.sentences.map((y) => y.text) }));
  s.copy = { sections: whole, note: "", base_version: 1 };
  await open();
  await press("불러오기");
  expect(await screen.findByTestId("newer-version")).toHaveTextContent("v1 기준");
  await press("최신 버전으로 옮기기");
  await screen.findByRole("heading", { name: /v2 기준/ });
  expect(screen.queryByTestId("left-edits")).toBeNull();
  await press("새 버전으로 저장");
  await waitFor(() => expect(s.posts).toHaveLength(1));
  expect(s.posts[0]).toMatchObject({ base_version: 2, sections: [{ section: version1.sections[1]!.key, text: "쓰던 둘째 칸" }] });
});

const waiting = () => {
  let go = () => undefined as void;
  return { until: new Promise<void>((done) => (go = done)), go: () => go() };
};

it("저장의 답을 기다리는 동안 더 쓴 글은 같은 칸에 남고, 새 버전 위에 이어 저장된다", async () => {
  const s = server();
  await open();
  await write("저장할 글");
  const wait = waiting();
  s.hold = wait.until;
  await press("새 버전으로 저장");
  await waitFor(() => expect(s.posts).toHaveLength(1));
  const box = screen.getByDisplayValue("저장할 글");
  fireEvent.change(box, { target: { value: "저장할 글 더 " } });
  await act(async () => void (await new Promise((r) => setTimeout(r, 1700)))); // 임시 저장이 줄을 선다
  expect(s.puts).toBe(0);
  await act(async () => wait.go());
  await screen.findAllByText(/아직 저장 전입니다/);
  expect(screen.getByDisplayValue("저장할 글 더", { normalizer: (x) => x.trim() })).toBe(box); // 칸이 바뀌면 한글 조합이 끊긴다
  expect([screen.queryByRole("dialog"), screen.queryByTestId("newer-version"), screen.queryByTestId("left-edits")]).toEqual([null, null, null]);
  await autosaved(s, 1);
  expect(s.first).toMatchObject({ base_version: 2, sections: expect.arrayContaining([{ section: KEY, texts: expect.arrayContaining(["저장할 글 더"]) }]) });
  s.hold = null;
  await press("새 버전으로 저장");
  await waitFor(() => expect(s.posts.at(-1)).toMatchObject({ base_version: 2, sentences: [{ action: "manual", text: "저장할 글 더" }] }));
}, 12_000);

it("저장 직후 다시 읽는 답이 늦어도 제가 저장한 버전 위에서 쓰고, 다른 창의 저장으로 알리지 않는다", async () => {
  const s = server();
  await open();
  await write("첫 글");
  const wait = waiting();
  s.holdDraft = wait.until;
  await press("새 버전으로 저장");
  await userEvent.click(within(await screen.findByRole("dialog", { name: /저장했습니다/ })).getAllByRole("button")[0]!);
  await write("이어 쓴 글", 1);
  await act(async () => wait.go());
  await autosaved(s, 1);
  expect(screen.queryByTestId("newer-version")).toBeNull();
  expect(s.copy!.base_version).toBe(2);
}, 10_000);

it("새 버전 알림이 뜬 뒤 계속 쳐도 기준은 고치기 시작한 버전이다", async () => {
  const s = server();
  await open();
  await write("내 글");
  s.versions.push("남의 글");
  await autosaved(s, 1);
  await screen.findByTestId("newer-version");
  fireEvent.change(screen.getByDisplayValue("내 글"), { target: { value: "내 글 더" } });
  await press("새 버전으로 저장");
  await screen.findByRole("dialog", { name: "다른 곳에서 먼저 저장되었습니다" });
  expect([s.posts.map((x) => x.base_version), s.versions]).toEqual([[1], [null, "남의 글"]]);
}, 10_000);

it("고르지 않은 글이 있으면 로그아웃하기 전에 묻게 하고, 서버의 앞선 임시 저장을 줄이지 않는다", async () => {
  const s = server();
  await open();
  await write("내 글");
  s.versions.push("남의 글");
  await press("새 버전으로 저장");
  await userEvent.click(within(await screen.findByRole("dialog", { name: /먼저 저장/ })).getByRole("button", { name: "최신 버전으로 옮기기" }));
  await screen.findByTestId("left-edits");
  await write("다른 칸의 글", 1);
  const before = JSON.stringify(s.copy);
  expect(before).toContain("내 글");
  expect((await leftovers()).unsaved).toBeTruthy();
  expect(JSON.stringify(s.copy)).toBe(before);
});

it("불러온 임시 저장은 이 창의 것이다 — 이어 쓰면 알림 없이 바꾼다", async () => {
  const s = server();
  s.copy = { sections: version1.sections.map((x, i) => ({ section: x.key, texts: i === 0 ? ["쓰던 글"] : x.sentences.map((y) => y.text) })), note: "", base_version: 1 };
  await open();
  await userEvent.click(await screen.findByRole("button", { name: "불러오기" }));
  fireEvent.change(await screen.findByDisplayValue("쓰던 글"), { target: { value: "쓰던 글 더" } });
  await waitFor(() => expect(JSON.stringify(s.copy)).toContain("쓰던 글 더"), { timeout: 4000 });
  expect(screen.queryByTestId("other-working")).toBeNull();
}, 10_000);

it("접속이 만료됐다가 이어 쓸 때 서버의 임시 저장을 지우지 않는다", async () => {
  const s = server();
  const page = await open();
  await write("내 글");
  await autosaved(s, 1);
  await screen.findByText(/임시 저장됨/);
  clearSession();
  page.unmount();
  setSession("t2", "staff", "직원", "aa");
  await open();
  expect(screen.getByDisplayValue("내 글")).toBeInTheDocument();
  await act(async () => void (await new Promise((r) => setTimeout(r, 50))));
  expect(JSON.stringify(s.copy)).toContain("내 글");
}, 10_000);
