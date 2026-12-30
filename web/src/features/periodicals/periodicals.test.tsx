/** 주간·월간 정기 보고서 화면(ADR 0147) — 글은 모두 지어낸 것이다. */
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, renderHook, screen, waitFor, within } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type * as React from "react";
import { TrendTabs } from "@/features/trends/TrendTabs";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import { Act } from "./Act";
import type { About, Content, LaneResult, MakeIssue } from "./api";
import IssueList from "./IssueList";
import IssueScreen from "./IssueScreen";
import { laneLine, merge, titleLimit, webLink, withText } from "./model";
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
  conditions: [],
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
const show = (more: object, issues: object[] = [row]) => {
  mockFetch({
    "/healthz": { status: "ok", features: { periodicals: true } },
    "/v1/periodicals/about": about(more),
    "/v1/periodicals/periods": { periods: [] },
    "/v1/periodicals": { issues },
  });
  return renderWithProviders(<IssueList />, { route: "/trends/periodicals" });
};

describe("목록", () => {
  it("만들 수 있는 사람에게만 만들기와 고치는 중 표시가 있다", async () => {
    const { container } = show({});
    expect(await screen.findByRole("heading", { name: "새 호 만들기" })).toBeInTheDocument();
    const list = await screen.findByRole("list", { name: "지난 호 목록" });
    expect(within(list).getByRole("link", { name: /주간 2031년 3월 2주 제7호/ })).toHaveAttribute("href", "/trends/periodicals/weekly-20310310");
    expect(within(list).getByText("다시 고치는 중")).toBeInTheDocument();
    // 알림을 받는 길이 없는 서버에서는 단추도 없다
    expect(screen.queryByText(/초안 알림 받기/)).toBeNull();
    await expectNoA11yViolations(container);
  });
  it("그 밖의 사람은 읽기만 한다", async () => {
    show({ can_make: false, notify: true }, [{ ...row, working: undefined }]);
    await screen.findByRole("list", { name: "지난 호 목록" });
    expect(screen.queryByRole("heading", { name: "새 호 만들기" })).toBeNull();
    expect(screen.queryByText("다시 고치는 중")).toBeNull();
    expect(screen.queryByText(/초안 알림 받기/)).toBeNull();
  });
  it("알림을 받는 길이 생기면 단추가 보인다", async () => {
    show({ notify: false });
    expect(await screen.findByRole("checkbox", { name: /초안 알림 받기/ })).not.toBeChecked();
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
      "/v1/periodicals/about": about({ can_make: false }),
      "/v1/periodicals/weekly-20310310": { ...row, editable: false, version: 3, content: null, ...more },
    });
    renderWithProviders(<IssueScreen />, { route: "/trends/periodicals/weekly-20310310", path: "/trends/periodicals/:id" });
    return calls;
  };
  it("글이 없는 초안은 까닭만 보이고 고칠 단추가 없다", async () => {
    open({});
    expect(await screen.findByText(/이 계정은 보기만 할 수 있습니다.*아직 쓴 글이 없습니다/)).toBeInTheDocument();
    expect(screen.queryByTitle(/쪽 보기/)).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
  });
  it("글이 있으면 쪽을 보고, 확정본에도 [다시 고치기]가 없다", async () => {
    open({ status: "fixed", content: { kind: "weekly" } });
    expect(await screen.findByTitle(/쪽 보기/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "다시 고치기" })).toBeNull();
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

  const content = (title: string) => ({ kind: "weekly", cover: { title } }) as unknown as Content;
  const titleOf = (c: Content | null) => (c as unknown as { cover: { title: string } }).cover.title;
  const issue = (version: number, title: string) => ({ id: "weekly-20310310", version, content: content(title) }) as unknown as MakeIssue;
  const hook = (first: MakeIssue) => {
    const client = new QueryClient();
    const wrapper = ({ children }: { children: React.ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider>;
    return renderHook(({ at }) => useDraft(at), { wrapper, initialProps: { at: first } });
  };
  const type = (title: string) => () => content(title);

  it("저장을 기다리는 동안 쓴 글은 응답이 와도 그대로이고, 아직 저장 전으로 남는다", async () => {
    let answer: (v: unknown) => void = () => {};
    const { calls } = mockFetch({ "/v1/periodicals/*": () => new Promise((r) => (answer = r)) });
    const { result, rerender } = hook(issue(1, "처음"));
    act(() => result.current.edit(type("보낸 글")));
    let saved: Promise<boolean> = Promise.resolve(true);
    act(() => void (saved = result.current.save()));
    await waitFor(() => expect(calls).toHaveLength(1));
    act(() => result.current.edit(type("보낸 글 뒤에 더 쓴 글")));
    const stored = issue(2, "서버가 다듬은 글");
    await act(async () => {
      answer(stored);
      expect(await saved).toBe(false);
    });
    rerender({ at: stored });
    expect(titleOf(result.current.content)).toBe("보낸 글 뒤에 더 쓴 글");
    expect(result.current.dirty).toBe(true);
    expect(result.current.clashes).toEqual([]);
  });
  it("저장하지 못하면 글을 잃지 않는다", async () => {
    mockFetch({ "/v1/periodicals/*": () => problem(422, "출처에 없는 수입니다.") });
    const { result } = hook(issue(1, "처음"));
    act(() => result.current.edit(type("고친 글")));
    await act(async () => expect(await result.current.save()).toBe(false));
    expect(titleOf(result.current.content)).toBe("고친 글");
    await waitFor(() => expect(result.current.error).toBeTruthy());
  });
  it("남이 같은 자리를 고쳤으면 정하기 전에는 저장하지 않는다", async () => {
    const { calls } = mockFetch({});
    const { result, rerender } = hook(issue(1, "처음"));
    act(() => result.current.edit(type("내 글")));
    rerender({ at: issue(2, "남의 글") });
    expect(titleOf(result.current.content)).toBe("내 글");
    await act(async () => expect(await result.current.save()).toBe(false));
    expect(calls).toHaveLength(0);
    act(() => result.current.settle(result.current.clashes[0]!, true));
    expect(titleOf(result.current.content)).toBe("남의 글");
    expect(result.current.clashes).toEqual([]);
  });
});
