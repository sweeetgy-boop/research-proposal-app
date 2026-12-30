/** 한 줄 평가 (ADR 0131) — 내려받는 자리마다 신호, 물음 상자(답·건너뛰기·차례·잘못된 시간·세션 바뀜), 관리자 탭. 자료는 지어낸 것이다. */
import { act, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { buildRegistry } from "@/app/registry";
import { clearSession, setSession } from "@/auth/session";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import AdminTab from "./AdminTab";
import { askRating, dropRatings } from "./ask";
import { feature } from "./feature";
import RatingAsker from "./RatingAsker";

const PROMPT = {
  ask: true,
  kind_label: "보고서",
  question: "도움이 됐나요?",
  choices: [
    { key: "good", label: "예" },
    { key: "fair", label: "보통" },
    { key: "poor", label: "아니오" },
  ],
  hours_label: "직접 썼다면 걸렸을 시간(선택)",
  max_hours: 1000,
};
const A = { source: "doc", id: "d-aaaaaaaaaaaa" } as const;
const B = { source: "run", id: "run-b" } as const;

beforeEach(() => {
  dropRatings();
  setSession("c1", "staff", "직원");
});
afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

const sent = (calls: { url: string; init?: RequestInit }[], url: string) => calls.filter((c) => c.url === url).map((c) => JSON.parse(String(c.init?.body)));

describe("내려받는 자리", () => {
  it("파일을 내려받는 화면은 모두 평가 신호를 보낸다 — 공유받은 문서만 빼고", () => {
    const files = import.meta.glob("/src/**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
    const downloads = Object.entries(files).filter(([path, text]) => !/\.test\./.test(path) && /\bdownloadBlob\((?!blob: Blob)|\.download = /.test(text));
    const silent = downloads.filter(([, text]) => !text.includes("askRating(")).map(([path]) => path);
    // download.ts 는 파일을 넘기는 도우미일 뿐이다(부르는 화면이 신호를 보낸다)
    // finalReport/Sources.tsx 는 사용자가 올린 원본을 도로 받는 자리다 — 앱이 만든 문서가 아니라 묻지 않는다
    // periodicals/Files.tsx 는 로그인한 모두가 읽는 간행물이다 — 주인이 없어 주인에게만 묻는 평가의 대상이 아니다
    expect(silent.filter((p) => !p.startsWith("/src/features/shares/")).sort()).toEqual([
      "/src/features/finalReport/Sources.tsx",
      "/src/features/periodicals/Files.tsx",
      "/src/features/plans/download.ts",
    ]);
    expect(downloads.length).toBeGreaterThanOrEqual(12);
  });

  it("신호는 파일을 넘긴 바로 다음 줄에서만 보낸다 — 제안서는 마무리 화면뿐, 빈 보고서에는 묻지 않는다", () => {
    const files = import.meta.glob("/src/**/*.{ts,tsx}", { query: "?raw", import: "default", eager: true }) as Record<string, string>;
    const calls = Object.entries(files)
      .filter(([path]) => !/\.test\./.test(path) && !path.startsWith("/src/features/ratings/"))
      .flatMap(([path, text]) => {
        const lines = text.split("\n").map((l) => l.trim());
        return lines.flatMap((line, i) => (/\baskRating\(/.test(line) ? [{ path, line, before: lines[i - 1]! }] : []));
      });
    expect(calls).toHaveLength(11);
    for (const c of calls) expect(c.before, c.path).toMatch(/^downloadBlob\(.*\);$|revokeObjectURL\(url\), 10_000\);$/);
    expect(calls.filter((c) => c.line.includes('source: "run"')).map((c) => c.path)).toEqual(["/src/routes/run/Finalize.tsx"]);
    expect(calls.find((c) => c.path.endsWith("useReportDownload.ts"))!.line).toMatch(/^if \(hasAnyValue\(doc\.content\)\) askRating/);
  });

  it("관리자 탭과 떠 있는 상자로 등록된다", () => {
    const reg = buildRegistry([feature]);
    expect(reg.adminTabs.map((t) => t.label)).toEqual(["한 줄 평가"]);
    expect(reg.globalButtons).toHaveLength(1);
  });
});

describe("물음 상자", () => {
  it("답과 시간을 한 번 보내고 닫힌다 (axe 0)", async () => {
    const { calls } = mockFetch({ "/v1/ratings/ask": PROMPT, "/v1/ratings/answer": { ok: true } });
    askRating(A); // 상자가 그려지기 전의 신호도 남아 있다
    const { container } = renderWithProviders(<RatingAsker />);
    await screen.findByText("도움이 됐나요?");
    await expectNoA11yViolations(container);
    expect(container.querySelector("form")).toBeNull(); // 그 화면의 form 과 섞이지 않게
    expect(screen.getByTestId("rating-space")).toBeInTheDocument(); // 맨 아래 단추를 가리지 않게
    expect(screen.getByRole("button", { name: "보내기" })).toBeDisabled();
    await userEvent.click(screen.getByRole("radio", { name: "보통" }));
    await userEvent.type(screen.getByLabelText("직접 썼다면 걸렸을 시간(선택)"), "12");
    expect(sent(calls, "/v1/ratings/answer")).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: "보내기" }));
    await waitFor(() => expect(screen.queryByTestId("rating-box")).toBeNull());
    expect(sent(calls, "/v1/ratings/answer")).toEqual([{ ...A, choice: "fair", hours: 12 }]);
  });

  it("건너뛰면 바로 닫히고 다음 문서를 묻는다 — 시간을 비우면 null", async () => {
    const { calls } = mockFetch({ "/v1/ratings/ask": PROMPT, "/v1/ratings/answer": { ok: true } });
    renderWithProviders(<RatingAsker />);
    act(() => {
      askRating(A);
      askRating(B);
    });
    await userEvent.click(await screen.findByRole("button", { name: "건너뛰기" }));
    await waitFor(() => expect(sent(calls, "/v1/ratings/ask")).toEqual([A, B]));
    await userEvent.click(await screen.findByRole("radio", { name: "예" }));
    await userEvent.click(screen.getByRole("button", { name: "보내기" }));
    await waitFor(() => expect(screen.queryByTestId("rating-box")).toBeNull());
    expect(sent(calls, "/v1/ratings/answer")).toEqual([
      { ...A, choice: null, hours: null },
      { ...B, choice: "good", hours: null },
    ]);
  });

  it("덜 적은 수는 비운 것으로 보내지 않고 알린다", async () => {
    const { calls } = mockFetch({ "/v1/ratings/ask": PROMPT, "/v1/ratings/answer": { ok: true } });
    renderWithProviders(<RatingAsker />);
    act(() => askRating(A));
    await userEvent.click(await screen.findByRole("radio", { name: "예" }));
    const hours = screen.getByLabelText("직접 썼다면 걸렸을 시간(선택)");
    Object.defineProperty(hours, "validity", { configurable: true, value: { badInput: true } }); // 브라우저가 "1e" 에 주는 상태
    await userEvent.click(screen.getByRole("button", { name: "보내기" }));
    expect(screen.getByRole("alert")).toHaveTextContent("시간을 숫자로 적어 주십시오");
    expect(sent(calls, "/v1/ratings/answer")).toEqual([]);
  });

  it("상자 안에서 닫으면 초점을 있던 자리로 돌려주고, 다른 곳에서 일하고 있으면 건드리지 않는다", async () => {
    mockFetch({ "/v1/ratings/ask": PROMPT, "/v1/ratings/answer": { ok: true } });
    renderWithProviders(
      <>
        <main id="main" tabIndex={-1}>
          <button>내려받기</button>
        </main>
        <RatingAsker />
      </>,
    );
    const from = screen.getByRole("button", { name: "내려받기" });
    from.focus();
    act(() => askRating(A));
    await screen.findByTestId("rating-box");
    expect(from).toHaveFocus(); // 뜰 때 빼앗지 않는다
    await userEvent.click(screen.getByRole("button", { name: "건너뛰기" }));
    await waitFor(() => expect(from).toHaveFocus());
    from.blur();
    act(() => askRating(B));
    await userEvent.click(await screen.findByRole("button", { name: "건너뛰기" }));
    await waitFor(() => expect(document.getElementById("main")).toHaveFocus()); // 돌아갈 곳이 없으면 본문
  });

  it("이미 물었거나 서버가 실패하면 조용하고, 다음 신호는 다시 듣는다", async () => {
    let n = 0;
    const { calls } = mockFetch({ "/v1/ratings/ask": () => [problem(500, "실패"), { ask: false }, PROMPT][n++] });
    renderWithProviders(<RatingAsker />);
    act(() => askRating(A));
    await waitFor(() => expect(calls).toHaveLength(1));
    act(() => askRating(A));
    await waitFor(() => expect(calls).toHaveLength(2));
    expect(screen.queryByTestId("rating-box")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
    act(() => askRating(B));
    expect(await screen.findByTestId("rating-box")).toBeInTheDocument();
  });

  it("받지 않는 시간이면 서버 문구를 보이고 상자를 남긴다, 그 밖의 실패는 조용히 닫는다", async () => {
    let n = 0;
    mockFetch({ "/v1/ratings/ask": PROMPT, "/v1/ratings/answer": () => (n++ === 0 ? problem(422, "시간을 고쳐 주십시오.") : problem(500, "실패")) });
    renderWithProviders(<RatingAsker />);
    act(() => askRating(A));
    await userEvent.click(await screen.findByRole("radio", { name: "예" }));
    await userEvent.click(screen.getByRole("button", { name: "보내기" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("시간을 고쳐 주십시오.");
    await userEvent.click(screen.getByRole("button", { name: "보내기" }));
    await waitFor(() => expect(screen.queryByTestId("rating-box")).toBeNull());
    expect(screen.queryByText("실패")).toBeNull();
  });

  it("사람이 바뀌면 앞사람의 물음은 사라진다", async () => {
    mockFetch({ "/v1/ratings/ask": PROMPT });
    renderWithProviders(<RatingAsker />);
    act(() => askRating(A));
    await screen.findByTestId("rating-box");
    act(() => clearSession());
    await waitFor(() => expect(screen.queryByTestId("rating-box")).toBeNull());
  });
});

describe("관리자 탭", () => {
  it("종류별 합계 — 답이 적은 종류는 수 없이 '5건 미만' (axe 0)", async () => {
    mockFetch({
      "/v1/admin/ratings": {
        question: PROMPT.question,
        hours_label: PROMPT.hours_label,
        choices: PROMPT.choices,
        few_label: "5건 미만",
        update_note: "수는 답이 5건 모일 때마다 갱신됩니다(5건 단위).",
        rows: [
          { kind: "proposal", label: "제안서", counts: { good: 6, fair: 2, poor: 1 }, total: 9, average_hours: 14.5 },
          { kind: "slides", label: "보고회 발표자료", counts: { good: 5, fair: 0, poor: 0 }, total: 5, average_hours: null },
          { kind: "report", label: "보고서", counts: null, total: null, average_hours: null },
        ],
      },
    });
    const { container } = renderWithProviders(<AdminTab />);
    expect(await screen.findByRole("row", { name: /^제안서/ })).toHaveTextContent("제안서621914.5시간");
    expect(screen.getByRole("row", { name: /발표자료/ })).toHaveTextContent("보고회 발표자료50055건 미만");
    expect(screen.getByRole("row", { name: /^보고서/ })).toHaveTextContent("보고서5건 미만");
    expect(screen.getByText(/5건 모일 때마다 갱신됩니다/)).toBeInTheDocument();
    await expectNoA11yViolations(container);
  });
});
