/** 예시 과제 화면 (ADR 0130) — 표시가 늘 보이고, 서버가 준 모양을 그대로 그리며, 바꾸는 단추가 없다. */
import { fireEvent, screen, within } from "@testing-library/react";
import { clearSession, setSession } from "@/auth/session";
import { HomeHero } from "@/features/home/HomeHero";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import type { Example, ExampleSection } from "./api";
import ExampleScreen from "./ExampleScreen";

const section = (title: string, over: Partial<ExampleSection>): ExampleSection => ({
  group: "",
  title,
  kind: "text",
  text: "",
  lines: [],
  table: null,
  options: [],
  note: "",
  ...over,
});
const EXAMPLE: Example = {
  id: "sample",
  mark: "지어낸 예시",
  notice: "모두 지어낸 것입니다.",
  title: "[지어낸 예시] 시험 과제",
  summary: "시험용 소개",
  documents: [
    {
      kind: "proposal",
      label: "연구과제 제안서",
      title: "[지어낸 예시] 연구과제 제안서",
      form: "세칙 별지 제2호서식",
      sections: [
        section("과제명", { text: "시험 과제" }),
        section("연구목적", { group: "2. 내용", kind: "paragraphs", lines: ["첫 문단", "<b>둘째</b>"] }),
        section("과제유형", { group: "2. 내용", kind: "choice", options: [{ label: "기초", checked: false }, { label: "응용", checked: true }] }),
        section("금액", { kind: "table", table: { columns: ["구분", "금액"], rows: [["장비", "10"]], row_titles: true }, note: "성명: 비워 둡니다" }),
        section("서명", { kind: "blank", note: "서명 칸이라 비워 둡니다" }),
      ],
    },
    { kind: "review", label: "타당성 검토서", title: "[지어낸 예시] 타당성 검토서", form: "", sections: [section("검토 배경", { text: "배경 글" })] },
  ],
};
const ROW = { id: "sample", mark: EXAMPLE.mark, title: EXAMPLE.title, summary: "", documents: [] };
const OTHER = { ...ROW, id: "other", title: "[지어낸 예시] 둘째 과제" };

function open(route = "/examples", routes: Record<string, unknown> = {}, path = "/examples") {
  const mocked = mockFetch({ "/v1/examples": { examples: [ROW, OTHER] }, "/v1/examples/sample": EXAMPLE, ...routes });
  return { ...mocked, ...renderWithProviders(<ExampleScreen />, { route, path }) };
}

beforeEach(() => setSession("csrf", "staff", "직원"));
afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("예시 보기 화면", () => {
  it("첫 예시를 열고 표시·안내·문서를 그린다", async () => {
    const { container } = open();
    expect(await screen.findByRole("heading", { level: 1, name: "[지어낸 예시] 시험 과제" })).toBeInTheDocument();
    expect(screen.getByTestId("example-mark")).toHaveTextContent("지어낸 예시모두 지어낸 것입니다.");
    expect(screen.getByRole("heading", { level: 2, name: "[지어낸 예시] 연구과제 제안서" })).toBeInTheDocument();
    expect(screen.getByText("세칙 별지 제2호서식")).toBeInTheDocument();
    expect(screen.getAllByRole("heading", { name: "2. 내용" })).toHaveLength(1);
    expect(screen.getByText("<b>둘째</b>")).toBeInTheDocument(); // 글자로만
    expect(screen.getByText("응용").closest("li")).toHaveTextContent("응용 — 고름");
    expect(screen.getByText("기초").closest("li")).toHaveTextContent("기초 — 고르지 않음");
    const table = within(screen.getByRole("region", { name: "금액 표" }));
    expect(table.getByRole("rowheader", { name: "장비" })).toBeInTheDocument();
    expect(screen.getByText("성명: 비워 둡니다")).toBeInTheDocument(); // 표와 함께
    expect(screen.getByText("서명 칸이라 비워 둡니다")).toBeInTheDocument();
    await expectNoA11yViolations(container);
  });

  it("탭을 바꿔도 표시가 남고, 읽는 요청만 나간다", async () => {
    const { calls } = open();
    fireEvent.click(await screen.findByRole("tab", { name: "타당성 검토서" }));
    expect(screen.getByRole("heading", { level: 2, name: "[지어낸 예시] 타당성 검토서" })).toBeInTheDocument();
    expect(screen.queryByText("첫 문단")).toBeNull();
    expect(screen.getByTestId("example-mark")).toHaveTextContent("지어낸 예시");
    expect(calls.map((c) => [c.init?.method ?? "GET", c.url])).toEqual([
      ["GET", "/v1/examples"],
      ["GET", "/v1/examples/sample"],
    ]);
  });

  it("주소의 문서로 바로 열린다 — 모르는 문서면 첫 문서", async () => {
    const { unmount } = open("/examples/sample?doc=review", {}, "/examples/:id");
    expect(await screen.findByText("배경 글")).toBeInTheDocument();
    unmount();
    open("/examples/sample?doc=none", {}, "/examples/:id");
    expect(await screen.findByText("첫 문단")).toBeInTheDocument();
  });

  it("바꾸는 단추·입력 칸이 없다", async () => {
    const { container } = open();
    await screen.findByText("첫 문단");
    expect(screen.queryAllByRole("button")).toEqual([]);
    expect(container.querySelectorAll("input, textarea, select, form, [contenteditable]")).toHaveLength(0);
  });

  it("다른 예시로 가는 링크", async () => {
    open();
    const nav = await screen.findByRole("navigation", { name: "다른 예시" });
    expect(within(nav).getAllByRole("link").map((a) => a.getAttribute("href"))).toEqual(["/examples/other"]);
  });

  it("자료가 없거나 읽지 못하면 그렇게 말한다", async () => {
    const { unmount } = open("/examples", { "/v1/examples": { examples: [] } });
    expect(await screen.findByText("볼 수 있는 예시가 없습니다.")).toBeInTheDocument();
    unmount();
    open("/examples", { "/v1/examples": () => problem(503, "예시를 불러오지 못했습니다.") });
    expect(await screen.findByText("예시를 불러오지 못했습니다.")).toBeInTheDocument();
  });
});

describe("홈의 [예시 보기]", () => {
  it("켜져 있으면 보이고, 서버가 껐으면 숨는다", async () => {
    mockFetch({ "/healthz": { status: "ok", features: { examples: true } } });
    const { unmount } = renderWithProviders(<HomeHero continueTo={null} />);
    expect(screen.getByRole("link", { name: "예시 보기" })).toHaveAttribute("href", "/examples");
    unmount();
    mockFetch({ "/healthz": { status: "ok", features: { examples: false } } });
    renderWithProviders(<HomeHero continueTo={null} />);
    await vi.waitFor(() => expect(screen.queryByRole("link", { name: "예시 보기" })).toBeNull());
    expect(screen.getByRole("link", { name: /새 제안서/ })).toBeInTheDocument();
  });
});
