/** 주간·월간 정기 보고서 화면(ADR 0147) — 글은 모두 지어낸 것이다. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, renderHook, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type * as React from "react";
import { clearSession, setSession } from "@/auth/session";
import { TrendTabs } from "@/features/trends/TrendTabs";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import { Act } from "./Act";
import { SAVE_MS, type About, type Content, type LaneResult, type Week } from "./api";
import IssueList from "./IssueList";
import CostsTab from "./CostsTab";
import IssueScreen from "./IssueScreen";
import { dropKept } from "./kept";
import { laneLine, merge, pictureOffer, placeOf, titleLimit, toConfirm, valueOf, webLink, weekLine, withText } from "./model";
import { Pages } from "./Pages";
import { useDraft } from "./useDraft";

afterEach(() => vi.unstubAllGlobals());

const about = (more: object = {}) => ({
  can_make: true,
  kinds: [{ id: "weekly", label: "주간", palette: "navy", strip: { x: 50, y: 50 } }],
  lanes: [],
  fields: [],
  sources: [],
  palettes: [],
  limits: {},
  ...more,
});
const row = {
  id: "weekly-20310310",
  kind: "weekly",
  kind_label: "주간",
  period_label: "2031년 3월 2주",
  range_label: "2031. 3. 10. ~ 3. 16.",
  number: 7,
  edition: 2,
  published: 1,
  status: "draft",
  fixed_at: "",
  title: "지어낸 제목",
  subtitle: "",
  cover: "/v1/periodicals/weekly-20310310/images/default",
  edition_url: "",
  working: true,
};
const schedule = {
  kinds: [
    { kind: "weekly", label: "주간", enabled: true, next_at: "2031-03-17T01:00:00+09:00", last: { issue: row.id, label: "2031년 3월 2주", at: "2031-03-09T16:00:00Z", result: "made", result_label: "초안을 만들었습니다", why: "", cost_usd: 0.314 }, missed: null },
    { kind: "monthly", label: "월간", enabled: false, next_at: null, last: { issue: "monthly-203102", label: "2031년 2월", at: "", result: "failed", result_label: "끝내지 못했습니다", why: "", cost_usd: 0 }, missed: null },
  ],
};
const reader = { can_make: false };
const show = (more: object | null, issues: object[] = [row], plan: object = schedule) => {
  const { calls } = mockFetch({
    "/healthz": { status: "ok", features: { periodicals: true } },
    "/v1/periodicals/about": more ? about(more) : reader,
    "/v1/periodicals/periods": { periods: [] },
    "/v1/periodicals/schedule": plan,
    "/v1/periodicals": { issues },
  });
  return { ...renderWithProviders(<IssueList />, { route: "/trends/periodicals" }), calls: () => calls.map((c) => c.url) };
};

describe("목록", () => {
  it("만들 수 있는 사람에게만 만들기와 고치는 중 표시가 있다", async () => {
    const { container } = show({});
    expect(await screen.findByRole("heading", { name: "새 호 만들기" })).toBeInTheDocument();
    const list = await screen.findByRole("list", { name: "지난 호 목록" });
    expect(within(list).getByRole("link", { name: /주간 2031년 3월 2주 제7호/ })).toHaveAttribute("href", "/trends/periodicals/weekly-20310310");
    expect(within(list).getByText("다시 고치는 중")).toBeInTheDocument();
    await expectNoA11yViolations(container);
  });
  it("그 밖의 사람은 읽기만 하고, 작업용 자료를 묻지도 않는다", async () => {
    const { calls } = show(null, [{ ...row, status: "fixed", working: undefined }]);
    await screen.findByRole("list", { name: "지난 호 목록" });
    expect(screen.queryByRole("heading", { name: "새 호 만들기" })).toBeNull();
    expect(screen.queryByText(/다시 고치는 중|확정 전 초안|자동으로 만드는 초안/)).toBeNull();
    expect(screen.queryByRole("checkbox")).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
    expect(calls().filter((c) => /periods|schedule/.test(c))).toEqual([]);
  });
  it("서버가 초안을 보이기로 하면 확정 전이라고 적는다", async () => {
    show(null, [{ ...row, published: 0, working: undefined }]);
    expect(await screen.findByText("확정 전 초안")).toBeInTheDocument();
  });
  it("예약의 다음 시각(한국 시간)과 지난 결과를 보이고, 있는 호로만 잇는다", async () => {
    const { container } = show({}, [{ ...row, published: 0, scheduled: true }]);
    const box = await screen.findByRole("region", { name: "자동으로 만드는 초안" });
    expect(box).toHaveTextContent(/다음: 2031\. 3\. 17\. \(월\) 01:00/);
    expect(box).toHaveTextContent(/초안을 만들었습니다 \(2031\. 3\. 10\. \(월\) 01:00, AI 비용 \$0\.31\)/);
    expect(box).toHaveTextContent(/꺼져 있습니다.*2031년 2월 — 끝내지 못했습니다/);
    await waitFor(() => expect(within(box).getAllByRole("link")).toHaveLength(1));
    expect(screen.queryByRole("checkbox")).toBeNull(); // 관리자에게는 켜지 않아도 간다
    const list = await screen.findByRole("list", { name: "지난 호 목록" });
    expect(within(list).getByText("자동으로 만든 초안")).toBeInTheDocument();
    await expectNoA11yViolations(container);
  });
  it("끝내지 못한 까닭과 든 비용, 끝내 만들지 못한 차례를 우리말로 보인다", async () => {
    const [weekly, monthly] = schedule.kinds as [(typeof schedule.kinds)[0], (typeof schedule.kinds)[0]];
    const failed = { ...weekly, last: { ...weekly.last, result: "failed", result_label: "끝내지 못했습니다", why: "정해 둔 시간을 넘겨 멈췄습니다.", cost_usd: 1.5 } };
    const missed = { ...monthly, missed: { label: "2031년 1월", text: "컴퓨터가 꺼져 있었거나 다른 작업이 길어 만들지 못했습니다." } };
    show({}, [row], { kinds: [failed, missed] });
    const box = await screen.findByRole("region", { name: "자동으로 만드는 초안" });
    expect(box).toHaveTextContent(/끝내지 못했습니다\. 정해 둔 시간을 넘겨 멈췄습니다\. \(.*AI 비용 \$1\.50\)/);
    expect(box).toHaveTextContent("2031년 1월 — 컴퓨터가 꺼져 있었거나 다른 작업이 길어 만들지 못했습니다.");
  });
  it("비용 상한에 닿아 멈춘 것과 실패는 눈에 띄고, 만든 것은 아니다", async () => {
    const kind = (result: string, label: string) => ({ ...schedule.kinds[0]!, last: { ...schedule.kinds[0]!.last, result, result_label: label } });
    show({}, [row], { ...schedule, kinds: [kind("cost_cap", "비용 상한에 닿아 멈췄습니다"), kind("failed", "끝내지 못했습니다"), kind("made", "초안을 만들었습니다")] });
    const bold = async (label: RegExp) => (await screen.findByText(label)).classList.contains("text-destructive");
    expect([await bold(/비용 상한에 닿아/), await bold(/끝내지 못했습니다/), await bold(/초안을 만들었습니다/)]).toEqual([true, true, false]);
  });
  it("알림을 켜고 끄는 동안에도 초점이 그 칸에 남고, 두 번 보내지 않는다", async () => {
    mockFetch({ "/healthz": { status: "ok", features: { periodicals: true } }, "/v1/periodicals/about": { ...reader, notify: false }, "/v1/periodicals": { issues: [] } });
    renderWithProviders(<IssueList />, { route: "/trends/periodicals" });
    const box = await screen.findByRole("checkbox", { name: /초안 알림 받기/ });
    let sent = 0;
    const real = globalThis.fetch;
    vi.stubGlobal("fetch", (...a: Parameters<typeof fetch>) => (a[1]?.method === "PUT" ? (sent++, new Promise<Response>(() => {})) : real(...a)));
    await userEvent.click(box);
    await waitFor(() => expect(box).toHaveAttribute("aria-disabled", "true"));
    expect(document.activeElement).toBe(box);
    await userEvent.click(box);
    expect(sent).toBe(1);
  });
  it("읽지 못한 호는 사라지지 않고 개수로 알린다", async () => {
    show({}, [{ id: "weekly-20310303", unreadable: true }]);
    expect(await screen.findByText(/읽지 못한 호가 1개/)).toBeInTheDocument();
  });
});

describe("탭", () => {
  it.each([
    [{ periodicals: true }, 1],
    [{ periodicals: false }, 0],
    [{}, 0],
  ])("서버가 %o 라고 하면 탭 묶음은 %i개", async (features, n) => {
    const { calls } = mockFetch({ "/healthz": { status: "ok", features } });
    renderWithProviders(<TrendTabs />);
    await waitFor(() => expect(calls.length).toBeGreaterThan(0));
    if (n) await screen.findByRole("link", { name: "주간·월간" });
    await act(async () => {});
    expect(screen.queryAllByRole("navigation")).toHaveLength(n);
  });
});

describe("보기만 하는 계정", () => {
  const open = (more: object) => {
    const { calls } = mockFetch({
      "/healthz": { status: "ok", features: { periodicals: true } },
      "/v1/periodicals/about": reader,
      "/v1/periodicals/weekly-20310310": { ...row, working: undefined, ...more },
    });
    renderWithProviders(<IssueScreen />, { route: "/trends/periodicals/weekly-20310310", path: "/trends/periodicals/:id" });
    return calls;
  };
  it("확정본은 쪽과 내려받기만 있다", async () => {
    open({ status: "fixed" });
    expect(await screen.findByTitle(/쪽 보기/)).toBeInTheDocument();
    expect(screen.getAllByRole("button").map((b) => b.textContent)).toEqual(expect.arrayContaining(["PDF 내려받기", "한글 파일 내려받기"]));
    expect(screen.queryByRole("button", { name: /고치기|빼기|확정|넣기/ })).toBeNull();
    expect(screen.queryByText(/확정 전 초안|직원 계정으로/)).toBeNull();
  });
  it("보여 주기로 한 초안에는 확정 전이라고 적는다", async () => {
    open({ published: 0 });
    expect(await screen.findByText(/확정 전 초안입니다/)).toBeInTheDocument();
    expect(await screen.findByTitle(/쪽 보기/)).toBeInTheDocument();
  });
});

it("쪽은 스크립트도 우리 화면도 만질 수 없는 틀 안에서만 보인다", () => {
  renderWithProviders(<Pages src="/v1/periodicals/weekly-20310310/pages" title="쪽" />);
  expect(screen.getByTitle("쪽")).toHaveAttribute("sandbox", "allow-popups allow-popups-to-escape-sandbox");
});

it("막힌 까닭은 단추 옆에 말로 있고 단추와 이어진다", () => {
  renderWithProviders(<Act why="소식을 먼저 고르십시오.">쓰기</Act>);
  const button = screen.getByRole("button", { name: "쓰기" });
  expect(button).toBeDisabled();
  expect(button).toHaveAccessibleDescription("소식을 먼저 고르십시오.");
});

describe("낱말", () => {
  const lane = (more: object) => ({ lane: "news", asked: ["a"], failed: [], found: 0, outside: 0, no_date: 0, merged: 0, over: 0, ...more }) as unknown as LaneResult;
  it("'없음'과 '확인하지 못함'을 나눈다", () => {
    const failed = [{ source: "a", reason: "timeout" }];
    expect(laneLine(lane({}))).toBe("0건");
    expect(laneLine(lane({ failed }))).toBe("확인하지 못함");
    expect(laneLine(lane({ asked: ["a", "b"], failed }))).toBe("0건 — 확인하지 못한 자료원이 있음");
  });
  it("주마다 주간호가 지금 어떤지 말한다", () => {
    const of = (more: object) => weekLine({ start: "2027-01-04", end: "2027-01-10", label: "", issue: "", number: null, edition: null, choice: "", ...more } as Week);
    expect(of({ state: "fixed", number: 3, edition: 1 })).toBe("주간 제3호를 씁니다");
    expect(of({ state: "fixed", number: 3, edition: 2 })).toBe("주간 제3호(2판)를 씁니다");
    expect(of({ state: "draft" })).toBe("주간호를 아직 확정하지 않았습니다");
    expect(of({ state: "none" })).toBe("주간호가 없습니다");
  });
  it("표지 제목의 상한은 종류에 맞는 것을 쓰고, 따로 없으면 함께 쓴다", () => {
    const of = (limits: object) => ({ limits }) as unknown as About;
    expect(titleLimit(of({ cover_title: 10, cover_title_weekly: 7 }), "weekly")).toBe(7);
    expect(titleLimit(of({ cover_title: 10, cover_title_weekly: 7 }), "monthly")).toBe(10);
    expect(titleLimit(of({ cover_title: 10 }), "weekly")).toBe(10);
  });
  it("웹 주소만 링크가 되고, 글에서 사라진 굵은 구절은 빠진다", () => {
    expect(webLink("javascript:alert(1)")).toBeNull();
    expect(webLink("https://example.com/a")).toBe("https://example.com/a");
    expect(withText({ text: "가 나", sources: [], by: "ai", bold: ["가", "나"] }, "가").bold).toEqual(["가"]);
  });
});

describe("쓰던 글과 저장된 글", () => {
  it("내가 고치지 않은 자리만 바뀌고, 함께 고친 자리는 내 글을 두고 알린다", () => {
    const base = { a: "1", b: "2", rows: ["x", "y"] };
    const out = merge(base, { a: "내 글", b: "2", rows: ["x", "내 줄"] }, base, { a: "남의 글", b: "3", rows: ["남의 줄", "y"] });
    expect(out.merged).toEqual({ a: "내 글", b: "3", rows: ["남의 줄", "내 줄"] });
    expect(out.clashes).toEqual([{ path: ["a"], theirs: "남의 글" }]);
  });
  it("줄 수가 달라졌으면 짝지어 추측하지 않는다", () => {
    const out = merge(["a", "b"], ["a", "내 줄"], ["a", "b"], ["b"]);
    expect(out.merged).toEqual(["a", "내 줄"]);
    expect(out.clashes).toHaveLength(1);
  });

  it("없어진 자리와 틀이 달라진 도해는 섞지 않는다", () => {
    expect(merge({ a: false, b: false }, { a: true, b: false }, { a: false, b: false }, { b: true }).merged).toEqual({ b: true });
    const flow = { kind: "flow", title: "가" };
    const out = merge(flow, { ...flow, title: "나" }, flow, { kind: "bars", title: "가" });
    expect(out.merged).toEqual({ kind: "flow", title: "나" });
    expect(out.clashes).toEqual([{ path: [], theirs: { kind: "bars", title: "가" } }]);
  });
  it("겹친 자리를 종이의 자리 이름과 값으로 말한다", () => {
    const c = { kind: "monthly", highlights: [{ id: "h1" }], deep: { diagrams: [{}, {}] }, news: [{ id: "r1" }, { id: "r2" }] } as unknown as Content;
    const slots = { "highlights.h1": "핵심 1", "news.r2": "소식 2", "deep.diagram2": "심층 도해 2", "lead.figure": "핵심 기사 숫자", "lead.body": "핵심 기사 글", "deep.title": "심층 제목" };
    const place = (...path: string[]) => placeOf(path, c, slots);
    expect(place("highlights", "0", "body", "1", "text")).toBe("핵심 1 · 글 2");
    expect(place("news", "1", "title", "sources")).toBe("소식 2 · 제목 출처");
    expect(place("deep", "diagrams", "1", "kind")).toBe("심층 도해 2 · 도해의 틀");
    expect(place("lead", "figure_note")).toBe("핵심 기사 숫자");
    expect(place("deep", "title", "text")).toBe("심층 제목");
    expect(place("lead", "body", "0", "text")).toBe("핵심 기사 글 · 글 1");
    expect(place("news")).toBe("분야별 소식");
    const fields = { ...c, field_pages: [{ field: "vehicle", label: "차량", others: [{ id: "r4" }] }] } as unknown as Content;
    const at = (...path: string[]) => placeOf(["field_pages", "0", ...path], fields, { "fields.vehicle.main": "차량 대표 소식", "fields.vehicle.figure": "차량 큰 숫자", "fields.vehicle.others.r4": "차량 그 밖의 소식 1번째" });
    expect(at("title", "text")).toBe("차량 대표 소식 · 제목");
    expect(at("body", "1", "text")).toBe("차량 대표 소식 · 글 2");
    expect(at("others", "0", "title", "sources")).toBe("차량 그 밖의 소식 1번째 · 제목 출처");
    expect(at("figure_note", "0", "text")).toBe("차량 큰 숫자 · 숫자의 설명 1");
    expect(at("others")).toBe("차량 그 밖의 소식");
    expect(at("meaning")).toBe("차량 우리 연구원에 주는 의미");
    const title = (id: string) => ({ n1: "지어낸 자료" })[id];
    expect(valueOf(true, ["deep", "dark", "limit"], title)).toBe("표시함");
    expect(valueOf(false, ["deep", "dark", "limit"], title)).toBe("표시하지 않음");
    expect(valueOf(["n1", "n9"], ["lead", "title", "sources"], title)).toBe("지어낸 자료, 없어진 소식");
    expect(valueOf("bars", ["lead", "diagram", "kind"], title)).toBe("막대");
    expect(valueOf("", ["lead", "title", "text"], title)).toBe("(비어 있음)");
  });
});

/** 저장하기 전의 것 — 본문·제목·고르기가 모두 이 훅을 쓴다. 단추가 아니라 **보낸 글**을 견준다 */
describe("useDraft", () => {
  interface Two { a: string; b: string }
  const both = (a: string, b = "") => ({ a, b });
  const id = "weekly-20310310";
  const wrapper = ({ children }: { children: React.ReactNode }) => <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>;
  type Send = (value: Two, base: number) => Promise<{ version: number; stored: Two | null }>;
  const hook = (first: Two, send: Send = () => Promise.reject(new Error("보내면 안 된다"))) => {
    const sent = vi.fn(send);
    const out = renderHook(({ v, stored }) => useDraft({ issue: { id, version: v }, name: "text", stored, send: sent, onDirty: () => {} }), { wrapper, initialProps: { v: 1, stored: first } });
    return { ...out, sent, now: () => out.result.current };
  };
  beforeEach(() => setSession("t", "staff", "직원", "aa"));
  afterEach(() => dropKept(id));

  it("저장하는 동안 쓴 것은 응답이 와도 그대로이고, 다음 저장이 보낸다", async () => {
    let answer: (v: { version: number; stored: Two }) => void = () => {};
    const { now, sent, rerender } = hook(both("처음"), () => new Promise((r) => (answer = r)));
    act(() => now().edit((x) => ({ ...x, a: "보낸 글" })));
    let saved: Promise<boolean> = Promise.resolve(true);
    act(() => void (saved = now().save()));
    act(() => now().edit((x) => ({ ...x, a: "보낸 글 뒤에 더 쓴 글", b: "부제" })));
    // 화면이 새 내용을 먼저 들고 와도 내가 보낸 글을 남의 고침으로 여기지 않는다
    rerender({ v: 2, stored: both("서버가 다듬은 글") });
    expect(now().clashes).toEqual([]);
    await act(async () => {
      answer({ version: 2, stored: both("서버가 다듬은 글") });
      expect(await saved).toBe(false);
    });
    expect(now().value).toEqual(both("보낸 글 뒤에 더 쓴 글", "부제"));
    expect(now().dirty).toBe(true);
    expect(now().clashes).toEqual([]);
    act(() => void now().save());
    expect(sent.mock.calls.at(-1)).toEqual([both("보낸 글 뒤에 더 쓴 글", "부제"), 2]);
  });
  it("저장하지 못하면 글을 잃지 않는다", async () => {
    const { now } = hook(both("처음"));
    act(() => now().edit(() => both("고친 글")));
    await act(async () => expect(await now().save()).toBe(false));
    expect(now().value).toEqual(both("고친 글"));
    expect(now().dirty).toBe(true);
  });
  it("정하지 않은 겹침은 새 내용이 또 와도 남고, 정한 뒤에는 남의 다른 고침과 함께 저장된다", async () => {
    const { now, sent, rerender } = hook(both("처음", "처음 부제"), (stored, v) => Promise.resolve({ version: v + 1, stored }));
    act(() => now().edit((x) => ({ ...x, a: "내 글" })));
    rerender({ v: 2, stored: both("남의 글", "처음 부제") });
    rerender({ v: 3, stored: both("남의 글", "남이 고친 부제") });
    expect(now().value).toEqual(both("내 글", "남이 고친 부제"));
    expect(now().clashes).toEqual([{ path: ["a"], theirs: "남의 글" }]);
    await act(async () => expect(await now().save()).toBe(false));
    expect(sent).not.toHaveBeenCalled();
    // 남이 그 칸을 또 고치면 안내도 새 글을 보인다
    rerender({ v: 4, stored: both("남의 새 글", "남이 고친 부제") });
    expect(now().clashes).toEqual([{ path: ["a"], theirs: "남의 새 글" }]);
    act(() => now().settle(now().clashes[0]!, false));
    await act(async () => expect(await now().save()).toBe(true));
    expect(sent.mock.calls).toEqual([[both("내 글", "남이 고친 부제"), 4]]);
    expect(now().dirty).toBe(false);
  });
  it("저장된 것으로 바꾸면 남은 것이 없다. 남이 되돌리면 겹침도 없다", () => {
    const { now, rerender } = hook(both("처음"));
    act(() => now().edit(() => both("내 글")));
    rerender({ v: 2, stored: both("남의 글") });
    act(() => now().settle(now().clashes[0]!, true));
    expect(now().value).toEqual(both("남의 글"));
    expect(now().dirty).toBe(false);
    act(() => now().edit(() => both("내 새 글")));
    rerender({ v: 3, stored: both("또 다른 글") });
    rerender({ v: 4, stored: both("남의 글") });
    expect(now().clashes).toEqual([]);
    expect(now().value).toEqual(both("내 새 글"));
  });
  it("겹친 뒤 내 줄 수가 달라졌어도 글이 깨지지 않는다", () => {
    const { result, rerender } = renderHook(({ v, stored }) => useDraft({ issue: { id, version: v }, name: "text", stored, send: () => Promise.reject(new Error()), onDirty: () => {} }), { wrapper, initialProps: { v: 1, stored: { rows: ["하나", "둘"] } } });
    act(() => result.current.edit(() => ({ rows: ["하나", "내 둘"] })));
    rerender({ v: 2, stored: { rows: ["하나", "남의 둘"] } });
    act(() => result.current.edit(() => ({ rows: ["하나"] })));
    act(() => result.current.settle(result.current.clashes[0]!, true));
    expect(result.current.value).toEqual({ rows: ["하나", "남의 둘"] });
  });
  it("접속이 만료돼 화면이 내려가면 이 창이 들고 있다가 다시 열 때 잇는다. 로그인한 채 떠나면 두지 않는다", () => {
    const holds = () => !window.dispatchEvent(new Event("beforeunload", { cancelable: true }));
    const first = hook(both("처음", "처음 부제"));
    act(() => first.now().edit((x) => ({ ...x, a: "만료되기 전 글" })));
    clearSession();
    first.unmount();
    expect(holds()).toBe(true);
    expect(JSON.stringify([{ ...sessionStorage }, { ...localStorage }])).not.toContain("만료되기 전 글");
    setSession("u", "staff", "직원", "aa");
    const again = hook(both("처음", "그사이 고친 부제"));
    expect(again.now().value).toEqual(both("만료되기 전 글", "그사이 고친 부제"));
    expect(holds()).toBe(false);
    again.unmount();
    expect(hook(both("처음")).now().value).toEqual(both("처음"));
  });
});

/** 만드는 화면 — 확정·확인·직접 넣기의 막음과 말 */
describe("AI 비용", () => {
  const data = {
    month: "2031년 3월", month_usd: 1.25, month_unpriced: 1, before_usd: 3, before_note: "언제 썼는지 알 수 없어 넣지 않았습니다.", unread: 2, cap_usd: 10, notice_usd: 5,
    issues: [
      { issue: "weekly-20310310", exists: true, kind_label: "주간", label: "2031년 3월 2주", usd: 6.5, before_usd: 3, unpriced: 0, high: true, by_kind: [{ label: "글과 도해", usd: 3.5 }] },
      { issue: "weekly-20310303", exists: false, kind_label: "주간", label: "2031년 3월 1주", usd: 0.01, before_usd: 0, unpriced: 0, high: false, by_kind: [] },
    ],
  };
  it("이번 달 합계와 기록 전 비용을 나눠 보이고, 호마다 어디에 썼는지 적는다", async () => {
    mockFetch({ "/v1/periodicals/costs": data } as Parameters<typeof mockFetch>[0]);
    renderWithProviders(<CostsTab />, { route: "/admin", path: "/admin" });
    expect(await screen.findByText("이번 달(2031년 3월) 합계")).toBeInTheDocument();
    expect(screen.getByText(data.before_note)).toBeInTheDocument();
    expect(screen.getByText(/2줄을 읽지 못해/)).toBeInTheDocument();
    const [, first, second] = screen.getAllByRole("row");
    expect(first).toHaveTextContent("$6.50");
    expect(first).toHaveTextContent("글과 도해 $3.50 · 기록 전 $3.00");
    expect(within(second!).queryByRole("link")).toBeNull();
  });
});

describe("만드는 화면", () => {
  const sentence = (text: string) => ({ text, sources: ["n1"], by: "ai", bold: [] });
  const weekly = {
    kind: "weekly",
    accent: "",
    highlights: [],
    news: [],
    lead: { title: sentence("지어낸 제목"), body: [sentence("지어낸 글이다.")], diagram: null, figure: { measure: { value: "", unit: "" }, word: "", item: "" }, figure_note: [], meaning: { heading: "", sentences: [sentence("지어낸 제안이다.")], ai_proposal: true, checked: false } },
  };
  const steps = ["period", "find", "pick", "cover", "edit", "fix"].map((key) => ({ key, label: { find: "자료 찾기", pick: "소식 고르기", cover: "표지 고르기", edit: "고치기", fix: "확정하고 발행" }[key] ?? key, state: "done" }));
  const making = {
    ...row,
    editable: true,
    version: 3,
    steps,
    lanes: [],
    items: [],
    studies: [] as object[],
    has_studies: false,
    picks: [],
    lead: "",
    weeks: [],
    made_from: [],
    plan: null,
    cover_work: { topics: [{ id: "t1", title: "주제", subtitle: "", reason: "", palette: "" }], topic: "t1", title: "옛 제목", subtitle: "", image: "", palette: "", strip: null, images: [], drawn: 0 },
    cover_suggested: false,
    pictures_left: 6,
    cost: { pictures_usd: 0, pictures: 0, unpriced_pictures: 0, text_usd: 0, unpriced_calls: 0, total_usd: 0, notice: "" },
    content: weekly,
    slots: { "lead.title": "핵심 기사 제목", "lead.body": "핵심 기사 글", "lead.meaning": "우리 연구원에 주는 의미" },
    to_write: [] as string[],
    lowered: [] as object[],
    problems: [] as object[],
    compare: { enabled: false, needed: 0, rows: [] as object[] },
    not_names: [],
    advice: [],
    job: null,
  };
  const url = `/v1/periodicals/${row.id}`;
  const open = async (routes: Record<string, unknown> = {}, limits: object = {}) => {
    const { calls } = mockFetch({
      "/healthz": { status: "ok", features: { periodicals: true } },
      "/v1/periodicals/about": about({ lanes: [{ id: "news", label: "언론" }, { id: "paper", label: "국내 연구" }], limits: { cover_title: 10, cover_subtitle: 30, entry_text: 1000, pictures: 6, ...limits } }),
      [`${url}/progress`]: { version: 3, job: null },
      [url]: making,
      ...routes,
    } as Parameters<typeof mockFetch>[0]);
    renderWithProviders(<IssueScreen />, { route: `/trends/periodicals/${row.id}`, path: "/trends/periodicals/:id" });
    await screen.findByRole("navigation", { name: "만드는 단계" });
    return calls;
  };
  const go = (name: RegExp) => userEvent.click(within(screen.getByRole("navigation", { name: "만드는 단계" })).getByRole("button", { name }));
  const fixButton = () => within(screen.getByTestId("step-fix")).getByRole("button", { name: "확정하고 발행", hidden: true });

  beforeEach(() => setSession("t", "admin", "관리자", "aa"));
  afterEach(() => dropKept(row.id));

  it("월간 — 아직 확정되지 않은 주를 보이고, 고르기 전에는 다시 찾지 않는다", async () => {
    const week = { end: "2027-01-10", issue: "", number: null, edition: null, choice: "" };
    const weeks = [
      { ...week, start: "2027-01-04", label: "2027년 1월 1주", issue: "weekly-20270104", number: 3, edition: 1, state: "fixed" },
      { ...week, start: "2027-01-11", label: "2027년 1월 2주", state: "draft" },
      { ...week, start: "2027-01-18", label: "2027년 1월 3주", state: "none", choice: "skip" },
    ];
    const monthly = { ...making, kind: "monthly", content: null, weeks, made_from: [{ issue: "weekly-20270104", number: 3, edition: 1, kept: false, changed: "다시 고치는 중입니다" }], steps: steps.map((s) => (s.key === "find" ? { ...s, state: "now" } : s)) };
    await open({ [url]: monthly });
    await go(/자료 찾기/);
    const rows = within(screen.getByRole("list", { name: "이 달의 주" })).getAllByRole("listitem");
    expect(rows[0]!).toHaveTextContent("주간 제3호를 씁니다");
    expect(rows[1]!).toHaveTextContent("주간호를 아직 확정하지 않았습니다");
    expect(rows[1]!).toHaveTextContent("아직 확정되지 않은 주");
    expect(rows[2]!).toHaveTextContent("주간호가 없습니다");
    expect(rows[2]!).not.toHaveTextContent("아직 확정되지 않은 주");
    expect(within(rows[2]!).getByRole("radio", { name: "빼고 진행" })).toBeChecked();
    expect(screen.getByRole("button", { name: "다시 찾기" })).toBeDisabled();
    expect(screen.getByText("빠진 주를 먼저 정해 주십시오.")).toBeInTheDocument();
    // 모은 뒤에 바뀐 주간호 — 어느 판을 썼는지와 함께, 그대로 둘지 묻는다
    const changed = within(screen.getByRole("list", { name: "바뀐 주간호" })).getByRole("listitem");
    expect(changed).toHaveTextContent("2027년 1월 1주 — 1판으로 모음. 다시 고치는 중입니다.");
  });

  const monthly = {
    ...making,
    kind: "monthly",
    content: {
      kind: "monthly",
      accent: "",
      highlights: [],
      flow: { lead: [], weeks: [] },
      deep: { field: "", about: "", title: sentence("지어낸 주제"), body: [sentence("지어낸 글이다.")], stages: [], diagrams: [], dark: { id: "dark", title: sentence(""), body: [], limit: false }, notes: [] },
      news: [],
      insights: [sentence("지어낸 시사점이다.")],
      insights_checked: false,
      proposals: [1, 2, 3].map((n) => ({ id: `p${n}`, title: `과제 ${n}`, basis: [], work: "", use: "", ai_proposal: true, checked: true })),
    },
    slots: { "deep.title": "심층 주제 제목", insights: "시사점" },
  };
  it("월간 — 모자란 묶음만 이어 쓰는 단추가 먼저이고, 모두 다시 쓰기는 따로다", async () => {
    const calls = await open({ [url]: { ...monthly, plan: { highlights: [{ id: "h1", title: "지어낸 핵심", reason: "", items: ["n1"] }], topics: [{ id: "d1", title: "지어낸 주제", reason: "", items: ["n1"] }], picks: ["h1"], topic: "d1" }, to_write: ["분야별 소식", "시사점과 과제 제안"] }, [`POST ${url}/ai/write`]: { status: "running" } });
    await go(/소식 고르기/);
    expect(screen.getAllByText(/새로 쓸 묶음:/)[0]!).toHaveTextContent("분야별 소식, 시사점과 과제 제안");
    expect(screen.getAllByRole("button", { name: "모두 다시 쓰기" })[0]!).toBeEnabled();
    await userEvent.click(screen.getAllByRole("button", { name: "모자란 묶음만 이어 쓰기" })[0]!);
    await waitFor(() => expect(JSON.parse(String(calls.find((c) => c.url.endsWith("/ai/write"))?.init?.body ?? "{}"))).toMatchObject({ fill: true, replace: false }));
  });
  it("월간 — 시사점도 확인하고, 내린 글을 되찾고, 과제 제안은 상한까지만 더한다", async () => {
    const lowered = [{ id: "l1", label: "시사점", text: "내려간 지어낸 글이다." }];
    const calls = await open({ [url]: { ...monthly, lowered }, [`PUT ${url}/lowered`]: { ...monthly, version: 4 } }, { month_proposals: 3 });
    await go(/고치기/);
    expect(screen.getByRole("button", { name: "과제 제안 더하기", hidden: true })).toBeDisabled();
    expect(screen.getByText("과제 제안은 3건까지 싣습니다.")).toBeInTheDocument();
    expect(screen.getAllByRole("checkbox", { name: "읽고 확인했습니다", hidden: true })[0]!).not.toBeChecked();
    await userEvent.click(screen.getByRole("button", { name: /^다시 넣기 — 시사점/ }));
    await waitFor(() => expect(JSON.parse(String(calls.find((c) => c.url.endsWith("/lowered"))?.init?.body ?? "{}"))).toEqual({ base_version: 3, piece: "l1" }));
  });
  // ── 분야마다 한 쪽 ──
  const page = (field: string, label: string, more: object = {}) => ({
    field, label, summary: sentence(""), figure: { item: "", measure: { value: "", unit: "" }, word: "" }, figure_note: [], title: sentence(""), body: [], diagram: null, others: [], elsewhere: [], past: [], ahead: [], meaning: null, ...more,
  });
  const idea = (text: string, checked = false) => ({ id: "meaning", heading: "", sentences: [sentence(text)], ai_proposal: true, checked });
  const paged = {
    ...making,
    layout: "fields6",
    can_convert: false,
    field_specs: [["vehicle", "차량"], ["safety", "안전"], ["track", "궤도·토목"]].map(([id, label]) => ({ id, label, about: "" })),
    items: [
      { id: "n1", title: "지어낸 차량 소식", field: "vehicle", tags: ["ai_data"], related: ["track"], lane: "news", summary: "지어낸 요약이다.", url: "https://example.com/a", origin: "found", published: {}, also: [] },
      { id: "n2", title: "지어낸 안전 소식", field: "safety", tags: [], related: [], lane: "news", summary: "지어낸 안전 요약이다.", url: "", origin: "found", published: {}, also: [] },
    ],
    picks: ["n1", "n2"],
    content: {
      ...weekly,
      field_pages: [
        page("vehicle", "차량", { summary: sentence("지어낸 차량 요약이다."), title: sentence("지어낸 차량 제목"), others: [{ id: "r1", lane: "news", field: "vehicle", title: sentence("지어낸 줄"), body: [] }], meaning: idea("지어낸 차량 의미다.") }),
        page("safety", "안전"),
        page("track", "궤도·토목"),
      ],
    },
    slots: { ...making.slots, "fields.vehicle.meaning": "차량 우리 연구원에 주는 의미", "fields.vehicle.others.r1": "차량 그 밖의 소식 1번째", "fields.vehicle.main": "차량 대표 소식" },
  };
  const sentBody = (calls: { url: string; init?: RequestInit }[], end: string) => JSON.parse(String(calls.find((c) => c.url.endsWith(end) && c.init?.method === "PUT")?.init?.body ?? "{}"));

  it("분야 쪽 — 쪽의 차례대로 보이고, 고친 분야만 바뀌어 저장된다", async () => {
    const calls = await open({ [url]: { ...paged, problems: [{ code: "over", text: "지어낸 까닭", slot: "fields.vehicle.main", label: "4쪽 차량 대표 소식", quote: "", key: "", names: [] }] }, [`${url}/content`]: { ...paged, version: 4 } });
    await go(/고치기/);
    const all = screen.getByRole("region", { name: "분야별 쪽" });
    expect([...all.querySelectorAll(":scope > details[data-testid] > summary")].map((x) => x.textContent)).toEqual(["차량고칠 것 1의미 확인 전", "안전실린 소식 없음", "궤도·토목실린 소식 없음"]);
    expect(screen.queryByRole("region", { name: "분야별 소식" })).toBeNull();
    expect(screen.getByTestId("field-safety")).toHaveTextContent("고른 소식이 있지만 아직 글이 없습니다.");
    expect(screen.getByTestId("field-track")).toHaveTextContent("자료가 없는 까닭과 찾아본 자료원이 찍힙니다.");
    const safety = within(screen.getByTestId("field-safety"));
    fireEvent.change(safety.getByLabelText("요약"), { target: { value: "고친 안전 요약이다." } });
    fireEvent.change(safety.getByLabelText("소식 더하기"), { target: { value: "n2" } });
    fireEvent.click(safety.getByRole("button", { name: "의미 적기", hidden: true }));
    // 저장하기 전에는 확인할 것이 아직 없다
    expect(safety.queryByRole("checkbox", { name: "읽고 확인했습니다", hidden: true })).toBeNull();
    await userEvent.click(within(screen.getByTestId("step-edit")).getByRole("button", { name: "저장" }));
    await waitFor(() => expect(sentBody(calls, "/content").content).toBeTruthy());
    const [vehicle, saved, track] = sentBody(calls, "/content").content.field_pages;
    expect([vehicle, track]).toEqual([paged.content.field_pages[0], paged.content.field_pages[2]]);
    expect(saved.summary.text).toBe("고친 안전 요약이다.");
    // 다른 분야의 줄과 번호가 겹치지 않는다
    expect(saved.others).toMatchObject([{ id: "r2", field: "safety", title: { text: "지어낸 안전 소식", sources: ["n2"] } }]);
    expect(saved.meaning).toMatchObject({ checked: false, ai_proposal: true });
  });
  it("분야 쪽 — [고치러 가기]는 접힌 분야와 그 안의 칸을 함께 연다", async () => {
    await open({ [url]: { ...paged, problems: [{ code: "over", text: "지어낸 까닭", slot: "fields.vehicle.main", label: "4쪽 차량 대표 소식", quote: "", key: "", names: [] }] } });
    await go(/확정하고 발행/);
    await userEvent.click(screen.getByRole("button", { name: "고치러 가기 — 4쪽 차량 대표 소식" }));
    const box = screen.getByTestId("field-vehicle");
    await waitFor(() => expect(box).toHaveAttribute("open"));
    expect(within(box).getByText("대표 소식").closest("details")).toHaveAttribute("open");
  });
  it("의미는 종이의 차례대로 하나씩 읽고 하나씩 확인한다. 한꺼번에 확인하는 단추는 없다", async () => {
    const done = { ...paged, version: 4, content: { ...paged.content, field_pages: [{ ...paged.content.field_pages[0]!, meaning: idea("지어낸 차량 의미다.", true) }, ...paged.content.field_pages.slice(1)] } };
    const calls = await open({ [url]: paged, [`${url}/proposals`]: done });
    await go(/확정하고 발행/);
    const box = screen.getByRole("region", { name: "의미와 제안 확인" });
    expect(box).toHaveTextContent("2개 가운데 0개를 확인했습니다.");
    expect(within(box).getAllByRole("checkbox")).toHaveLength(1);
    expect(within(box).queryByRole("button", { name: /모두|한꺼번에/ })).toBeNull();
    expect(box).toHaveTextContent("지어낸 제안이다.");
    await userEvent.click(within(box).getByRole("button", { name: "다음" }));
    expect(box).toHaveTextContent("지어낸 차량 의미다.");
    expect(within(box).getByRole("link", { name: /지어낸 차량 소식/ })).toHaveAttribute("href", "https://example.com/a");
    await userEvent.click(within(box).getByRole("checkbox", { name: "읽고 확인했습니다" }));
    await waitFor(() => expect(box).toHaveTextContent("2개 가운데 1개를 확인했습니다."));
    // 저절로 다음으로 넘어가지 않는다
    expect(box).toHaveTextContent("지어낸 차량 의미다.");
    expect(sentBody(calls, "/proposals")).toEqual({ base_version: 3, slot: "fields.vehicle.meaning", checked: true });
    await expectNoA11yViolations(box);
  });
  it("월간 — 시사점과 과제 제안도 같은 차례에 있다", () => {
    const c = { ...monthly.content, field_pages: paged.content.field_pages } as unknown as Content;
    expect(toConfirm(c).map((x) => x.slot)).toEqual(["fields.vehicle.meaning", "insights", "proposals.p1", "proposals.p2", "proposals.p3"]);
  });
  it("옛 모양 초안은 물은 뒤에만 분야별 쪽으로 바뀌고, 옮기지 못한 것을 알린다", async () => {
    const calls = await open({ [url]: { ...making, layout: "", can_convert: true, published: 1 }, [`${url}/layout`]: { ...paged, version: 4, notices: ["분야 쪽에 옮기지 못한 소식이 1건 있습니다."] } });
    const card = screen.getByRole("region", { name: "쪽의 모양" });
    await userEvent.click(within(card).getByRole("button", { name: "분야별 쪽으로 바꾸기" }));
    expect(calls.some((c) => c.url.endsWith("/layout"))).toBe(false);
    const ask = within(card).getByRole("alertdialog");
    expect(ask).toHaveTextContent("이미 발행한 판은 그대로입니다.");
    await userEvent.click(within(ask).getByRole("button", { name: "분야별 쪽으로 바꾸기" }));
    expect(await within(card).findByText("분야 쪽에 옮기지 못한 소식이 1건 있습니다.")).toBeInTheDocument();
    expect(sentBody(calls, "/layout")).toEqual({ base_version: 3, layout: "fields6" });
    expect(within(card).getByRole("button", { name: "예전 모양으로 되돌리기" })).toBeEnabled();
  });
  it("소식의 분야를 옮길 때 꼬리표와 관련 분야를 함께 보낸다", async () => {
    const calls = await open({ [url]: paged, [`${url}/items/n1/field`]: { ...paged, version: 4 } });
    await go(/고치기/);
    fireEvent.change(screen.getByLabelText("지어낸 차량 소식"), { target: { value: "track" } });
    await waitFor(() => expect(sentBody(calls, "/field")).toEqual({ base_version: 3, field: "track", tags: ["ai_data"], related: ["track"] }));
  });
  it("분야마다 한 쪽인 호에는 AI 로 글을 쓰는 단추가 막혀 있고 까닭이 보인다", async () => {
    await open({ [url]: paged });
    await go(/소식 고르기/);
    expect(screen.getByRole("button", { name: "글과 도해 다시 쓰기" })).toHaveAccessibleDescription(/아직 AI가 쓰지 않습니다/);
  });

  // ── 연구 칸과 시사점 (ADR 0152) ──
  const studyBox = { topic: "지어낸 주제어", entries: [{ id: "s1", item: "n90", title: sentence("지어낸 연구"), body: [{ text: "지어낸 연구의 글이다.", sources: ["n90"], by: "ai", bold: [] }] }] };
  const fact = (label: string, text: string) => ({ label, text: sentence(text) });
  const implication = (id: string, title: string, checked = false) => ({ id, title, reading: "지어낸 해석이다.", facts: [fact("국내", "지어낸 사실이다."), fact("해외", "또 다른 사실이다.")], checked });
  const candidate = (id: string, title: string, more: object = {}) => ({
    id, side: "world", title, label: "", line: "지어낸 대학 · 2027. 1. 5.", source_line: "", url: "https://example.com/p", summary: "지어낸 초록이다.",
    fit: { same: true, why: "둘 다 가상 장치를 다룬다", pro: "", con: "계산만 했다", clear: true, device: { device: "가상 장치", quote: "가상 장치가 핵심이다", item: "n1", title: "", url: "" } }, usable: true, notes: [], written: false, ...more,
  });
  const seat = { slot: "fields.vehicle.research", label: "차량", searched: true, stale: false, candidates: [candidate("c1", "첫째 후보"), candidate("c2", "둘째 후보"), candidate("c3", "못 싣는 후보", { usable: false, notes: ["나온 지 6달이 넘지 않은 자료만 실을 수 있습니다."] })], picks: [], chosen: false, query: { topic: "가상 장치", ko: ["가상 장치"], en: ["imaginary device"] }, found: 9, left_out: 6, failed: [{ source: "x", label: "가상 자료원", reason: "no_key" }] };
  const studied = {
    ...paged,
    kind: "monthly",
    layout: "research6",
    has_studies: true,
    studies: [{ id: "n90", title: "지어낸 연구의 원래 제목", url: "https://example.com/p", outlet: "", lane: "overseas" }],
    content: {
      ...monthly.content,
      insights: [],
      proposals: [],
      field_pages: [{ ...paged.content.field_pages[0]!, meaning: null, research: studyBox, infographic: null }],
      implications: { lead: "지어낸 앞말이다.", point: "", rows: [implication("r1", "첫째 시사점"), implication("r2", "둘째 시사점")] },
    },
    slots: { "fields.vehicle.research": "차량 연구 칸", "implications.r1": "시사점 1", "implications.r2": "시사점 2" },
  };
  const work = { seats: [seat], implied: { lead: "", point: "", rows: ["i1", "i2"].map((id) => ({ id, title: `지어낸 후보 ${id}`, reading: "지어낸 해석이다.", reason: "", facts: [{ label: "국내", text: "지어낸 사실이다.", sources: ["n1"] }], usable: true, notes: [], picked: false })) } };
  const studying = (more: Record<string, unknown> = {}) => open({ [url]: studied, [`${url}/studies`]: work, ...more });

  it("연구 후보 — 까닭과 함께 보이고, 고른 것과 고친 검색어를 보낸다", async () => {
    const calls = await studying({ [`POST ${url}/ai/studies`]: { status: "running" } });
    await go(/고치기/);
    const box = await screen.findByTestId("seat-fields.vehicle.research");
    await userEvent.click(within(box).getByText("차량"));
    expect(box).toHaveTextContent("가상 자료원: 이용 신청이 아직 안 됨");
    expect(box).toHaveTextContent("“가상 장치가 핵심이다”");
    expect(within(box).getByRole("checkbox", { name: "고르기 — 못 싣는 후보" })).toBeDisabled();
    await userEvent.click(within(box).getByRole("checkbox", { name: "고르기 — 첫째 후보" }));
    await userEvent.click(within(box).getByRole("checkbox", { name: "고르기 — 둘째 후보" }));
    await userEvent.click(within(box).getByRole("button", { name: "고르기 저장" }));
    await waitFor(() => expect(sentBody(calls, "/studies")).toEqual({ slot: seat.slot, picks: ["c1", "c2"] }));
    await userEvent.click(within(box).getByText("검색어를 고쳐 다시 찾기"));
    await userEvent.type(within(box).getByLabelText(/국문 검색어/), ", 지어낸 말");
    await userEvent.click(within(box).getByRole("button", { name: "다시 찾기" }));
    await waitFor(() => expect(JSON.parse(String(calls.find((c) => c.url.endsWith("/ai/studies"))?.init?.body ?? "{}"))).toEqual({ slot: seat.slot, topic: "가상 장치", ko: ["가상 장치", "지어낸 말"], en: ["imaginary device"] }));
    await expectNoA11yViolations(box);
  });
  it("시사점 — 고른 차례대로 넣고, 넣은 것은 하나씩 확인한다", async () => {
    const calls = await studying({ [`${url}/implied`]: { ...studied, version: 4 } });
    await go(/고치기/);
    await userEvent.click(await screen.findByRole("checkbox", { name: "고르기 — 지어낸 후보 i2" }));
    await userEvent.click(screen.getByRole("checkbox", { name: "고르기 — 지어낸 후보 i1" }));
    await userEvent.click(screen.getByRole("button", { name: "고른 시사점 넣기" }));
    await waitFor(() => expect(sentBody(calls, "/implied")).toEqual({ base_version: 3, picks: ["i2", "i1"] }));
    expect(toConfirm(studied.content as unknown as Content).map((x) => x.slot)).toEqual(["implications.r1", "implications.r2"]);
    expect(screen.queryByText("시사점과 과제 제안")).toBeNull();
  });
  it("연구 칸 — 글을 고치면 저장하지 않은 동안 후보를 바꿀 수 없다", async () => {
    const calls = await studying({ [`${url}/content`]: { ...studied, version: 4 } });
    await go(/고치기/);
    await screen.findByTestId("seat-fields.vehicle.research");
    fireEvent.change(screen.getByDisplayValue("지어낸 연구의 글이다."), { target: { value: "고친 연구의 글이다." } });
    expect(screen.getByRole("button", { name: "고른 연구의 글 쓰기" })).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "저장", hidden: true }));
    await waitFor(() => expect(sentBody(calls, "/content").content?.field_pages[0].research.entries[0].body[0].text).toBe("고친 연구의 글이다."));
  });
  it("글이 없는 초안은 모양을 바꾸기 전에 글을 쓰게 한다", async () => {
    await open({ [url]: { ...making, content: null, layout: "", can_convert: true } });
    expect(screen.getByRole("button", { name: "분야별 쪽으로 바꾸기" })).toHaveAccessibleDescription("글과 도해 초안을 쓴 뒤에 누를 수 있습니다.");
  });
  it("저장하지 않은 글이 있으면 모양을 바꾸지 못한다", async () => {
    await open({ [url]: { ...making, layout: "", can_convert: true } });
    await go(/고치기/);
    fireEvent.change(within(screen.getByRole("region", { name: "핵심 기사" })).getAllByLabelText("제목")[0]!, { target: { value: "쓰던 제목" } });
    expect(screen.getByRole("button", { name: "분야별 쪽으로 바꾸기" })).toBeDisabled();
  });
  it("옛 모양의 호에는 분야별 쪽·모양 바꾸기·차례로 확인하기가 없다", async () => {
    await open({ [url]: { ...making, layout: "", can_convert: false } });
    await go(/고치기/);
    expect(screen.getByRole("region", { name: "분야별 소식" })).toBeInTheDocument();
    for (const name of ["분야별 쪽", "쪽의 모양"]) expect(screen.queryByRole("region", { name })).toBeNull();
    await go(/확정하고 발행/);
    expect(screen.queryByRole("region", { name: "의미와 제안 확인" })).toBeNull();
  });
  const compared = (state: string, more: object = {}) => ({
    key: "a".repeat(16),
    slot: "lead.title",
    label: "핵심 기사 제목",
    text: "지어낸 제목이다",
    by: "ai",
    state,
    confirmed: false,
    found: state === "different" ? [{ kind: "part", text: "일부의 일일 수 있습니다.", mine: "모두", theirs: "" }] : [],
    sources: ["n1", "n2"],
    ...more,
  });
  const comparing = (rows: object[], needed = 0) => ({
    ...making,
    problems: [{ code: "compare_different", text: "여기에는 보이지 않는 까닭", slot: "lead.title", label: "핵심 기사 제목", quote: "", key: "a".repeat(16) }],
    items: [
      { id: "n1", title: "지어낸 자료", url: "https://example.com/a", origin: "found", published: {}, also: [] },
      { id: "n2", title: "주소가 이상한 자료", url: "javascript:alert(1)", origin: "entered", published: {}, also: [] },
    ],
    compare: { enabled: true, needed, rows },
  });
  it("이름으로 보이는 말이 어느 칸의 어떤 말인지 보이고, 확인할 때까지 확정하지 못한다", async () => {
    const seen = { key: "d".repeat(16), word: "가상말", near: "지역 가상말 대표가 모였다" };
    const problem = { code: "name", text: "사람 이름으로 보이는 말이 있습니다: 가상말", slot: "lead.body", label: "3쪽 핵심 기사 글", quote: "긴 글", key: "", names: [seen] };
    const calls = await open({
      [url]: { ...making, problems: [problem] },
      [`${url}/names`]: (init?: RequestInit) => {
        const { checked } = JSON.parse(String(init?.body));
        return { ...making, problems: checked ? [] : [problem], not_names: checked ? [{ ...seen, label: problem.label }] : [], version: checked ? 4 : 5 };
      },
    });
    await go(/확정하고 발행/);
    const list = screen.getByRole("list", { name: "확정을 막는 것" });
    expect(list).toHaveTextContent("3쪽 핵심 기사 글 —");
    expect(list).toHaveTextContent("지역 가상말 대표가 모였다");
    expect(fixButton()).toHaveAccessibleDescription("위의 것을 모두 고치면 누를 수 있습니다.");
    await userEvent.click(within(list).getByRole("button", { name: "‘가상말’ 사람 이름이 아님 — 3쪽 핵심 기사 글" }));
    await userEvent.click(await screen.findByRole("button", { name: "3쪽 핵심 기사 글 ‘가상말’ 되돌리기" }));
    await screen.findByRole("button", { name: /사람 이름이 아님/ });
    const sent = calls.filter((c) => c.url.endsWith("/names")).map((c) => JSON.parse(String(c.init?.body)));
    expect(sent.map((b) => [b.key, b.checked])).toEqual([[seen.key, true], [seen.key, false]]);
  });
  it("견주기가 꺼져 있으면 아무것도 보이지 않는다", async () => {
    await open();
    await go(/확정하고 발행/);
    expect(screen.queryByText(/견주기/)).toBeNull();
  });
  it("다른 글과 견주지 못한 글을 까닭·자료와 함께 보이고, 표시한 줄만 확인한다", async () => {
    const rows = [compared("different"), compared("unknown", { key: "b".repeat(16), slot: "items.n2", label: "넣은 기사의 요약", text: "지어낸 요약이다", sources: ["n2"] }), compared("different", { key: "c".repeat(16), confirmed: true, text: "이미 본 글이다" })];
    const calls = await open({ [url]: comparing(rows), [`${url}/compared`]: () => ({ ...comparing([]), problems: [], version: 4 }) });
    await go(/확정하고 발행/);
    const box = screen.getByRole("region", { name: "원문과 견주기" });
    const list = within(box).getByRole("list", { name: "확인할 글" });
    expect(list).toHaveTextContent("일부의 일일 수 있습니다.");
    expect(list).toHaveTextContent("짚은 구절 없음. 원문을 확인해 주십시오.");
    expect(list).toHaveTextContent("견주지 못했습니다. 원문을 직접 확인해 주십시오.");
    expect(within(list).getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(["https://example.com/a"]);
    // 같은 까닭을 두 번 적지 않지만, 확정은 막힌다
    expect(within(screen.getByTestId("step-fix")).queryByText("여기에는 보이지 않는 까닭")).toBeNull();
    expect(fixButton()).toHaveAccessibleDescription("원문과 견주기를 마치면 누를 수 있습니다.");
    // 넣은 기사의 본문은 저장하지 않아 다시 물을 수 없다. 한꺼번에 고르는 단추도 없다
    expect(within(box).queryByRole("button", { name: /다시 견주기|AI로 견주기|모두/ })).toBeNull();
    await expectNoA11yViolations(box);
    await userEvent.click(within(list).getByRole("checkbox", { name: /넣은 기사의 요약/ }));
    await userEvent.click(within(box).getByRole("button", { name: "표시한 1곳 확인함" }));
    await within(box).findByText("모두 견주었습니다. 더 확인할 글이 없습니다.");
    const sent = calls.filter((c) => c.url.endsWith("/compared")).map((c) => JSON.parse(String(c.init?.body)));
    expect(sent).toEqual([{ base_version: 3, keys: ["b".repeat(16)], checked: true }]);
    expect(fixButton()).toBeEnabled();
  });
  it("재료는 닫힌 칸 하나에 제목·매체·날짜·원문·요약과 [빼기]만 있다. 앱이 찾은 것은 싣지 않게 하고 넣은 것은 지운다", async () => {
    const calls = await open({ [url]: { ...comparing([]), picks: ["n1"], lead: "n1" }, [`${url}/picks`]: { ...comparing([]), version: 4 }, [`${url}/items/*`]: { ...making, version: 5 } });
    await go(/자료 찾기/);
    const box = screen.getByText("만드는 데 쓴 자료 2건").closest("details")!;
    expect(box).not.toHaveAttribute("open");
    await userEvent.click(screen.getByText("만드는 데 쓴 자료 2건"));
    expect(within(box).getAllByRole("button").map((b) => b.textContent)).toEqual(["빼기", "빼기"]);
    expect(screen.queryByText(/쓸 수 있는 수/)).toBeNull();
    await userEvent.click(within(box).getByRole("button", { name: "빼기 — 지어낸 자료" }));
    await userEvent.click(await within(box).findByRole("button", { name: "빼기 — 주소가 이상한 자료" }));
    await waitFor(() => expect(calls.filter((c) => c.init?.method === "DELETE")).toHaveLength(1));
    const sent = calls.find((c) => c.url.endsWith("/picks"))!;
    expect(JSON.parse(String(sent.init?.body))).toMatchObject({ picks: [], lead: "" });
  });
  it("넣은 기사는 자료 단계의 그 자리로, 답을 받지 못한 글은 다시 견준다", async () => {
    const rows = [compared("unknown"), compared("unknown", { key: "b".repeat(16), slot: "items.n2", label: "넣은 기사의 요약" })];
    let job: object | null = null;
    const calls = await open({
      [url]: comparing(rows),
      [`${url}/progress`]: () => ({ version: 3, job }),
      [`${url}/ai/compare`]: () => ({ job: (job = { id: "j", kind: "compare", status: "running", done: 0, total: 2, message: "", notices: [], cost_usd: 0.04 }) }),
    });
    await go(/확정하고 발행/);
    await userEvent.click(screen.getByRole("button", { name: "넣은 자료 보기 — 넣은 기사의 요약" }));
    await waitFor(() => expect(document.activeElement).toHaveTextContent("주소가 이상한 자료"));
    expect(screen.getByTestId("step-find")).toBeVisible();
    await go(/확정하고 발행/);
    await userEvent.click(screen.getByRole("button", { name: "견주지 못한 글 다시 견주기" }));
    expect(await screen.findByText("이 일에 든 AI 비용 $0.04")).toBeInTheDocument();
    expect(calls.filter((c) => c.url.endsWith("/ai/compare"))).toHaveLength(1);
    expect(screen.getByRole("button", { name: "멈추기" })).toBeEnabled();
    screen.getAllByRole("checkbox", { name: /원문을 보고 맞는 것을/ }).forEach((c) => expect(c).toBeDisabled());
  });

  it("확인하면 남은 첫 줄로, 확인을 취소하면 그 줄로, 다 없어지면 제목으로 초점이 간다", async () => {
    let rows = [compared("different"), compared("different", { key: "b".repeat(16), label: "핵심 기사 글", text: "둘째 글이다" })];
    let version = 3;
    const calls = await open({
      [url]: comparing(rows),
      [`${url}/compared`]: (init?: RequestInit) => {
        const { keys, checked } = JSON.parse(String(init?.body)) as { keys: string[]; checked: boolean };
        rows = rows.map((r) => (keys.includes(r.key) ? { ...r, confirmed: checked } : r));
        return { ...comparing(rows), problems: [], version: ++version };
      },
    });
    await go(/확정하고 발행/);
    const box = screen.getByRole("region", { name: "원문과 견주기" });
    const confirm = async (name: RegExp) => {
      await userEvent.click(within(box).getByRole("checkbox", { name }));
      await userEvent.click(within(box).getByRole("button", { name: "표시한 1곳 확인함" }));
    };
    await confirm(/핵심 기사 제목/);
    await waitFor(() => expect(document.activeElement).toHaveTextContent("둘째 글이다"));
    await confirm(/핵심 기사 글/);
    await waitFor(() => expect(document.activeElement).toHaveTextContent(/^원문과 견주기$/));
    await userEvent.click(within(box).getByText("확인한 글 2곳"));
    await userEvent.click(within(box).getByRole("button", { name: "확인 취소 — 핵심 기사 글" }));
    await waitFor(() => expect(document.activeElement).toHaveTextContent("둘째 글이다"));
    expect(document.activeElement?.tagName).toBe("LI");
    expect(within(box).getByRole("list", { name: "확인할 글" })).not.toHaveTextContent("지어낸 제목이다");
    const sent = calls.filter((c) => c.url.endsWith("/compared")).map((c) => JSON.parse(String(c.init?.body)));
    expect(sent.at(-1)).toEqual({ base_version: 5, keys: ["b".repeat(16)], checked: false });
  });
  it("저장하지 않은 글이 있으면 견주지 않는다", async () => {
    await open({ [url]: comparing([], 1) });
    await go(/고치기/);
    fireEvent.change(screen.getAllByDisplayValue("지어낸 글이다.")[0]!, { target: { value: "고친 글이다." } });
    await go(/확정하고 발행/);
    const ask = screen.getByRole("button", { name: "AI로 견주기" });
    expect(ask).toBeDisabled();
    expect(ask).toHaveAccessibleDescription("저장하지 않은 내용이 있습니다. 먼저 저장해 주십시오.");
  });
  it("저장이 늦으면 까닭을 적고, 그동안 다시 눌리지 않으며 초점이 남는다", async () => {
    vi.useFakeTimers();
    try {
      const press = vi.fn();
      renderWithProviders(<Act pending onClick={press}>저장</Act>);
      const button = screen.getByRole("button", { name: "저장" });
      button.focus();
      fireEvent.click(button);
      expect(press).not.toHaveBeenCalled();
      const slow = "저장하고 있습니다. 서버의 답이 늦어 기다리는 중입니다.";
      expect(screen.queryByText(slow)).toBeNull();
      act(() => vi.advanceTimersByTime(3_000));
      expect(screen.getByText(slow)).toBeVisible();
      expect(document.activeElement).toBe(button);
    } finally {
      vi.useRealTimers();
    }
  });
  it("그사이 다른 곳에서 고쳤으면 표시를 지우고 다시 표시하라고 한다", async () => {
    await open({ [url]: comparing([compared("different")]), [`${url}/compared`]: new Response(JSON.stringify({ status: 409, detail: "", code: "version_conflict" }), { status: 409, headers: { "content-type": "application/problem+json" } }) });
    await go(/확정하고 발행/);
    const box = screen.getByRole("region", { name: "원문과 견주기" });
    await userEvent.click(within(box).getByRole("checkbox"));
    await userEvent.click(within(box).getByRole("button", { name: "표시한 1곳 확인함" }));
    expect(await within(box).findByRole("alert")).toHaveTextContent("다시 표시하고 눌러 주십시오.");
    expect(within(box).getByRole("checkbox")).not.toBeChecked();
  });

  it("찾은 소식의 요약은 출처 목록의 그 자리로 간다 — 다시 물을 수는 없다", async () => {
    await open({ [url]: { ...comparing([compared("unread", { slot: "items.n1", label: "소식의 요약", text: "지어낸 요약이다", sources: ["n1"] })]), picks: ["n1"] } });
    await go(/확정하고 발행/);
    const box = screen.getByRole("region", { name: "원문과 견주기" });
    expect(box).toHaveTextContent("이 소식은 원문을 다시 읽지 못해 요약과만 견주었습니다. 원문을 직접 확인해 주십시오.");
    expect(within(box).queryByRole("list", { name: "다르다고 본 까닭" })).toBeNull();
    expect(within(box).queryByRole("button", { name: /다시 견주기/ })).toBeNull();
    await userEvent.click(within(box).getByRole("button", { name: "출처 보기 — 소식의 요약" }));
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("textbox", { name: /자료의 제목/ })));
    expect(screen.getByTestId("step-edit")).toBeVisible();
    expect(screen.getByRole("textbox", { name: /자료의 제목/ })).toHaveValue("지어낸 자료");
  });
  it("AI 가 미리 채운 표지 제목은 고르기 전이라고 알린다", async () => {
    const said = /AI가 첫 후보로 채워 둔 제목입니다/;
    await open({ [url]: { ...making, cover_suggested: true, cover_work: { ...making.cover_work, topic: "" } } });
    await go(/표지 고르기/);
    expect(screen.getByText(said)).toBeVisible();
    await userEvent.type(within(screen.getByTestId("step-cover")).getByLabelText("제목"), "새");
    expect(screen.queryByText(said)).toBeNull();
  });

  it("저장하지 않은 글이 있으면 확정도 AI 제안 확인도 할 수 없다", async () => {
    await open();
    await go(/고치기/);
    expect(screen.getByText(/^AI가 제안한 글입니다\./)).toBeInTheDocument();
    const checked = screen.getByRole("checkbox", { name: "읽고 확인했습니다", hidden: true });
    expect(checked).toBeEnabled();
    await go(/확정하고 발행/);
    expect(fixButton()).toBeEnabled();
    fireEvent.change(screen.getAllByDisplayValue("지어낸 글이다.")[0]!, { target: { value: "고친 글이다." } });
    expect(fixButton()).toBeDisabled();
    expect(fixButton()).toHaveAccessibleDescription(/저장하지 않은 내용이 있습니다/);
    expect(checked).toBeDisabled();
  });
  it("직접 넣기 — 갈래만 고른 것은 저장할 글이 아니다. 본문을 저장하지 않는다고 말한다", async () => {
    await open();
    await go(/자료 찾기/);
    const form = screen.getByRole("form", { name: "자료 직접 넣기" });
    expect(form).toHaveTextContent("요약하고 수를 확인하는 데만 쓰고 저장하지 않습니다");
    fireEvent.change(within(form).getByLabelText("갈래"), { target: { value: "paper" } });
    expect(fixButton()).toBeEnabled();
    fireEvent.change(within(form).getByLabelText("참고할 본문"), { target: { value: "붙여 넣은 본문" } });
    expect(fixButton()).toBeDisabled();
    expect(JSON.stringify([{ ...sessionStorage }, { ...localStorage }])).not.toContain("붙여 넣은 본문");
  });
  it("비용이 많이 든 호는 만드는 화면에 한 줄로 알린다", async () => {
    await open({ [url]: { ...making, cost: { ...making.cost, total_usd: 6.2, notice: "이 호에 든 AI 비용이 5달러를 넘었습니다." } } });
    expect(screen.getByTestId("cost-notice")).toHaveTextContent("5달러를 넘었습니다");
    expect(screen.getByText(/지금까지 든 AI 비용 \$6\.20/)).toBeInTheDocument();
  });
  it("그림은 스스로 다시 그리지 않는다. 장수와 비용은 서버가 알려 줄 때만 적는다", async () => {
    const calls = await open({ [`${url}/ai/cover`]: problem(503, "잠시 안 됩니다.") }, { pictures_per_round: 2, picture_usd: 0.06 });
    await go(/표지 고르기/);
    expect(screen.getByTestId("picture-offer")).toHaveTextContent("한 번에 2장, 약 $0.12");
    await userEvent.click(screen.getByRole("button", { name: "AI로 그림 그리기" }));
    expect(await screen.findByText("잠시 안 됩니다.")).toBeInTheDocument();
    await new Promise((r) => setTimeout(r, 1_500));
    expect(calls.filter((c) => c.url.endsWith("/ai/cover"))).toHaveLength(1);
    const of = (limits: object) => ({ limits }) as unknown as About;
    expect(pictureOffer(of({}), 6)).toBe("");
    expect(pictureOffer(of({ pictures_per_round: 2 }), 1)).toBe("한 번에 1장");
  });
  it("그사이 바뀌어 거절되면, 이미 합쳐 놓았다고 말한다", async () => {
    await open({ [`${url}/cover`]: new Response(JSON.stringify({ status: 409, detail: "화면을 새로 고쳐 주십시오.", code: "version_conflict" }), { status: 409, headers: { "content-type": "application/problem+json" } }) });
    await go(/표지 고르기/);
    fireEvent.change(screen.getByLabelText("제목", { selector: "[data-testid=step-cover] input" }), { target: { value: "쓰던 제목" } });
    await userEvent.click(screen.getByRole("button", { name: "제목 저장" }));
    expect(await screen.findByText(/그 내용을 이 화면에 합쳐 놓았습니다/)).toBeInTheDocument();
    expect(screen.queryByText(/새로 고쳐/)).toBeNull();
    expect(screen.getByDisplayValue("쓰던 제목")).toBeInTheDocument();
  });
  it("저장의 답이 끝내 없으면 알리고 글을 남긴다. 스스로 다시 보내지 않고, 뒤에 선 저장은 이어서 간다", async () => {
    const calls = await open({ [`${url}/cover`]: () => new Promise(() => {}), [`${url}/content`]: () => ({ ...making, version: 4 }) });
    await go(/표지 고르기/);
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    try {
      fireEvent.change(screen.getByLabelText("제목", { selector: "[data-testid=step-cover] input" }), { target: { value: "쓰던 제목" } });
      fireEvent.click(screen.getByRole("button", { name: "제목 저장" }));
      fireEvent.change(screen.getAllByDisplayValue("지어낸 글이다.")[0]!, { target: { value: "뒤에 선 글이다." } });
      fireEvent.click(screen.getByRole("button", { name: "저장", hidden: true }));
      const sent = (what: string) => calls.filter((c) => c.url.endsWith(what));
      await act(() => vi.advanceTimersByTimeAsync(SAVE_MS - 1_000));
      expect([sent("/cover").length, sent("/content").length]).toEqual([1, 0]);
      await act(() => vi.advanceTimersByTimeAsync(60_000));
      expect([sent("/cover").length, sent("/content").length]).toEqual([1, 1]);
      expect(String(sent("/content")[0]!.init?.body)).toContain("뒤에 선 글이다.");
      expect(screen.getByText(/서버가 답하지 않아 저장하지 못했습니다\. 쓰던 것은 그대로 있습니다/)).toBeInTheDocument();
      expect(screen.getByDisplayValue("쓰던 제목")).toBeInTheDocument();
    } finally {
      vi.useRealTimers();
    }
  });
  it("확정하는 동안에는 고치는 칸을 잠근다", async () => {
    await open({ [`${url}/fix`]: () => new Promise(() => {}) });
    await go(/확정하고 발행/);
    await userEvent.click(fixButton());
    await userEvent.click(within(screen.getByRole("alertdialog")).getByRole("button", { name: "확정하고 발행" }));
    await waitFor(() => expect(screen.getAllByDisplayValue("지어낸 글이다.")[0]).toBeDisabled());
    expect(screen.getByRole("button", { name: "확정하는 중…" })).toBeDisabled();
  });
});

describe("쪽을 보는 방법", () => {
  const at = (screenWidth: number, box: number, beside = false) => {
    vi.stubGlobal("innerWidth", screenWidth);
    vi.stubGlobal("ResizeObserver", class {
      constructor(private readonly f: () => void) {}
      observe() { this.f(); }
      disconnect() {}
    });
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(box);
    const { unmount } = renderWithProviders(<Pages src="/x" title="쪽" beside={beside} />);
    const seen = [screen.getByTitle("쪽").style.transform !== "", screen.queryByRole("group", { name: "보는 방법" }) !== null];
    unmount();
    vi.restoreAllMocks();
    return seen;
  };
  it("휴대전화는 늘 이어 읽고, 그 위는 글자가 9pt 보다 작아지지 않을 때만 종이 모양으로 시작한다", () => {
    for (const w of [360, 390, 414, 430, 767]) expect(at(w, w - 32), String(w)).toEqual([false, false]);
    expect(at(768, 720)).toEqual([false, true]);
    expect(at(1280, 896)).toEqual([true, true]);
    expect(at(1280, 416)).toEqual([false, true]);
    expect(at(1280, 416, true)).toEqual([true, true]);
  });
});
