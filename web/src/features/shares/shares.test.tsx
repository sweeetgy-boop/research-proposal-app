/** 공유와 의견 (ADR 0103) — 과제 폴더 패널, 공유받은 문서 목록, 공유 문서 화면(받은 사람: 읽기 전용·고치기 단추 없음·보기만은
 *  의견 칸 없음 / 의견 쓰기: 치는 동안 보내지 않음 / 문서 주인: 공유 관리·해결 표시), 위쪽 막대 진입점, 순수 규칙. 자료는 모두 지어낸 것이다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Route, Routes } from "react-router";
import type { ProjectRef } from "@/app/feature";
import { RegistryProvider } from "@/app/RegistryProvider";
import { buildRegistry, componentsOn } from "@/app/registry";
import { featureRoutes } from "@/app/routes";
import { clearSession, setSession } from "@/auth/session";
import { feature as projectsFeature } from "@/features/projects/feature";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import type { CommentList, ReceivedDoc, ShareCommentRow, SharedDocView } from "./api";
import { feature } from "./feature";
import { commentProblem, commentsByItem, hasBody, proposalDocs, proposalsOn, splitItems, summaryOf, summaryText, workDocs } from "./model";

const PID = "p-aaaaaaaaaaaa";
const DID = "d-aaaaaaaaaaaa";
const PROJECT: ProjectRef = {
  id: PID,
  title: "지어낸 배수 과제",
  stage: "proposal",
  stage_label: "제안",
  stage_steps: [],
  deadlines: [],
  next_deadline: null,
  documents: [
    { doc_id: "20261219103000-ab12cd34", kind: "proposal", kind_label: "제안서", source: "run", title: "제안서" },
    { doc_id: DID, kind: "report", kind_label: "보고서", source: "doc", title: "지어낸 보고서", updated_at: "2026-12-20T00:00:00Z" },
  ],
  shares: { [DID]: { shares: 2, open_comments: 1 } },
};
const ITEMS = [
  { key: "project_title", title: "연구과제명", text: "지어낸 배수 개선 연구", group: "Ⅰ. 과제 일반정보" },
  { key: "period", title: "연구기간", text: "2027.01 ~ 2027.12", group: "" },
  { key: "whole", title: "문서 전체", text: "", group: "" },
];
const view = (over: Partial<SharedDocView> = {}): SharedDocView => ({
  doc: { id: DID, title: "지어낸 보고서", kind: "report", kind_label: "보고서", version: 1, updated_at: "", has_hwpx: true },
  role: "viewer",
  role_label: "공유받은 문서 · 보기만",
  level: "view",
  level_label: "보기만",
  can: { comment: false, resolve: false, manage: false, edit_body: false },
  items: ITEMS,
  comment_max_chars: 50,
  memo_max_chars: 20,
  ...over,
});
const comment = (over: Partial<ShareCommentRow> = {}): ShareCommentRow => ({
  id: "c-000000000001",
  item_key: "period",
  item_title: "연구기간",
  body: "기간이 짧아 보입니다.",
  author_label: "직원 1",
  mine: false,
  created_at: "2026-12-21T00:00:00Z",
  updated_at: "2026-12-21T00:00:00Z",
  resolved: false,
  resolved_at: null,
  can_edit: false,
  can_delete: false,
  can_resolve: false,
  ...over,
});
const COMMENTS: CommentList = { doc_id: DID, comments: [comment()], open: 1 };
const RECEIVED: ReceivedDoc[] = [
  {
    doc_id: DID,
    title: "지어낸 보고서",
    kind: "report",
    kind_label: "보고서",
    level: "comment",
    level_label: "의견 쓰기",
    shared_by: "직원",
    shared_at: "2026-12-21T00:00:00Z",
    updated_at: "",
    open_comments: 1,
  },
];

const REG = buildRegistry([projectsFeature, feature]);

function App() {
  return (
    <RegistryProvider registry={REG}>
      <header>
        {componentsOn(REG.topBarItems).map(({ key, Component }) => (
          <Component key={key} />
        ))}
      </header>
      <main>
        <Routes>
          {featureRoutes(REG.routes)}
          <Route path="*" element={<p>다른 화면</p>} />
        </Routes>
      </main>
    </RegistryProvider>
  );
}

function open(route: string, routes: Parameters<typeof mockFetch>[0] = {}, features: Record<string, boolean> = { projects: true, shares: true }) {
  const fetched = mockFetch({
    "/healthz": { status: "ok", features },
    [`/v1/projects/${PID}`]: { project: PROJECT, stages: [{ key: "proposal", label: "제안" }] },
    [`/v1/shares/docs/${DID}`]: view(),
    [`/v1/shares/docs/${DID}/comments`]: COMMENTS,
    "/v1/shares/received": { docs: RECEIVED },
    ...routes,
  });
  return { ...fetched, ...renderWithProviders(<App />, { route }) };
}

beforeEach(() => setSession("c1", "staff", "직원"));
afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("순수 규칙", () => {
  it("과제의 작업 문서만(제안서 제외), 공유 건수 칸", () => {
    expect(workDocs(PROJECT).map((d) => d.doc_id)).toEqual([DID]);
    expect(summaryOf(PROJECT, DID)).toEqual({ shares: 2, open_comments: 1 });
    expect(summaryOf({ ...PROJECT, shares: null }, DID)).toEqual({ shares: 0, open_comments: 0 });
    expect(summaryOf({ ...PROJECT, shares: { [DID]: { shares: "x" } } }, DID)).toEqual({ shares: 0, open_comments: 0 });
    expect(summaryText({ shares: 0, open_comments: 0 })).toBe("공유하지 않음");
    expect(summaryText({ shares: 2, open_comments: 1 })).toBe("공유 2명 · 열린 의견 1건");
  });

  it("의견 묶기 — 지금 본문에 없는 항목의 의견은 문서 전체로", () => {
    const grouped = commentsByItem(ITEMS, [comment(), comment({ id: "c-2", item_key: "gone" })]);
    expect(grouped.get("period")).toHaveLength(1);
    expect(grouped.get("whole")!.map((c) => c.id)).toEqual(["c-2"]);
    expect(grouped.get("project_title")).toEqual([]);
  });

  it("비어 있는 항목은 접어 둔다 — 의견이 달렸거나 문서 전체면 펼쳐 둔다", () => {
    const items = [...ITEMS.slice(0, 2), { key: "lead", title: "책임자", text: "", group: "" }, { key: "fund", title: "예산", text: " ", group: "" }, ITEMS[2]!];
    const grouped = commentsByItem(items, [comment({ item_key: "fund" })]);
    const { shown, empty } = splitItems(items, grouped);
    expect(shown.map((i) => i.key)).toEqual(["project_title", "period", "fund", "whole"]);
    expect(empty.map((i) => i.key)).toEqual(["lead"]);
  });

  it("의견 글 검사", () => {
    expect(commentProblem("  ", 10)).toBe("의견을 적어 주십시오.");
    expect(commentProblem("가".repeat(11), 10)).toBe("의견은 10자 이하로 적어 주십시오.");
    expect(commentProblem("좋습니다", 10)).toBeNull();
  });
});

describe("과제 폴더 패널", () => {
  it("작업 문서마다 건수와 [공유·의견] — 제안서는 없다 (axe 0)", async () => {
    const { container } = open(`/projects/${PID}`);
    const panel = await screen.findByTestId("shares-panel");
    expect(within(panel).getByRole("heading", { name: "문서 공유와 의견" })).toBeInTheDocument();
    expect(within(panel).getByText("보고서 · 공유 2명 · 열린 의견 1건")).toBeInTheDocument();
    expect(within(panel).getByRole("link", { name: "지어낸 보고서 공유·의견" })).toHaveAttribute("href", `/shares/docs/${DID}`);
    expect(within(panel).queryByText("제안서")).toBeNull();
    await expectNoA11yViolations(container);
  });

  it("공용 계정에는 패널이 없고, 서버가 끄면 숨는다", async () => {
    setSession("c1", "guest", "공용 계정");
    open(`/projects/${PID}`);
    expect(await screen.findByRole("heading", { level: 1 })).toBeInTheDocument();
    expect(screen.queryByTestId("shares-panel")).toBeNull();
    vi.unstubAllGlobals();
    setSession("c1", "staff", "직원");
  });
});

describe("공유받은 문서", () => {
  it("목록 — 제목·종류·권한·열린 의견, 공유한 사람은 '직원' (axe 0)", async () => {
    const { container } = open("/shares/received");
    const list = await screen.findByTestId("received-list");
    expect(list).toHaveTextContent("지어낸 보고서");
    expect(list).toHaveTextContent("보고서 · 직원이 공유");
    expect(list).toHaveTextContent("의견 쓰기");
    expect(list).toHaveTextContent("열린 의견 1건");
    expect(within(list).getByRole("link")).toHaveAttribute("href", `/shares/docs/${DID}`);
    await expectNoA11yViolations(container);
  });

  it("없으면 안내", async () => {
    open("/shares/received", { "/v1/shares/received": { docs: [] } });
    expect(await screen.findByText("공유받은 문서가 없습니다.")).toBeInTheDocument();
  });

  it("위쪽 막대 진입점은 사번 계정에게만 — API 를 부르지 않는다", async () => {
    const { calls } = open("/x");
    expect(await screen.findByRole("link", { name: "공유받은 문서" })).toHaveAttribute("href", "/shares/received");
    expect(calls.some((c) => c.url.startsWith("/v1/shares"))).toBe(false);
  });

  it.each([
    ["guest", "공용 계정"],
    ["admin", "관리자"],
  ])("%s 에게는 위쪽 막대 진입점이 없다", async (role, label) => {
    setSession("c1", role, label);
    open("/x");
    expect(await screen.findByText("다른 화면")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: "공유받은 문서" })).toBeNull();
  });
});

describe("공유 문서 화면", () => {
  it("보기만 받은 사람 — 본문 읽기 전용, 고치기·의견 단추 없음, 한글 파일 (axe 0)", async () => {
    const { container } = open(`/shares/docs/${DID}`);
    expect(await screen.findByRole("heading", { level: 1, name: "지어낸 보고서" })).toBeInTheDocument();
    expect(screen.getByTestId("read-only-note")).toHaveTextContent("본문은 고칠 수 없습니다.");
    expect(screen.getByTestId("share-item-project_title")).toHaveTextContent("지어낸 배수 개선 연구");
    expect(await screen.findByText("기간이 짧아 보입니다.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "한글 파일 내려받기" })).toBeInTheDocument();
    for (const name of [/고치기/, /저장/, /의견 남기기/, /해결 표시/, /공유하기/, /거두기/]) {
      expect(screen.queryByRole("button", { name })).toBeNull();
      expect(screen.queryByRole("link", { name })).toBeNull();
    }
    expect(screen.queryByRole("textbox")).toBeNull();
    expect(screen.queryByTestId("share-manager")).toBeNull();
    await expectNoA11yViolations(container);
  });

  it("머리 안내 — 있으면 모두 보이고, 없으면 상자가 없다", async () => {
    const notices = ["변리사 검토용 초안 — 출원 서류로 바로 쓰지 마십시오", "도면은 작성자가 직접 그립니다"];
    const first = open(`/shares/docs/${DID}`, { [`/v1/shares/docs/${DID}`]: view({ notices }) });
    const box = await screen.findByTestId("share-notices");
    expect([...box.querySelectorAll("li")].map((li) => li.textContent)).toEqual(notices);
    first.unmount();
    open(`/shares/docs/${DID}`);
    expect(await screen.findByTestId("read-only-note")).toBeInTheDocument();
    expect(screen.queryByTestId("share-notices")).toBeNull();
  });

  it("의견 쓰기 — 한 자씩 쳐도 보내지 않고 [의견 보내기] 때 한 번, 자기 의견만 고치기", async () => {
    const user = userEvent.setup();
    const posts: unknown[] = [];
    open(`/shares/docs/${DID}`, {
      [`/v1/shares/docs/${DID}`]: view({ role: "commenter", level: "comment", level_label: "의견 쓰기", can: { comment: true, resolve: false, manage: false, edit_body: false } }),
      [`/v1/shares/docs/${DID}/comments`]: (init?: RequestInit) => {
        if (init?.method === "POST") {
          posts.push(JSON.parse(String(init.body)));
          return { comment: comment({ id: "c-2", item_key: "period", body: "새 의견", mine: true, author_label: "나", can_edit: true }) };
        }
        return { ...COMMENTS, comments: [comment({ mine: true, author_label: "나", can_edit: true, can_delete: true })] };
      },
    });
    const item = await screen.findByTestId("share-item-period");
    expect(await within(item).findByRole("button", { name: "의견 고치기" })).toBeInTheDocument();
    await user.click(within(item).getByRole("button", { name: "연구기간에 의견 남기기" }));
    const box = within(item).getByRole("textbox", { name: "연구기간 의견" });
    await user.type(box, "새 의견");
    expect(posts).toHaveLength(0);
    await user.click(within(item).getByRole("button", { name: "의견 보내기" }));
    await waitFor(() => expect(posts).toEqual([{ item_key: "period", body: "새 의견" }]));
    // 본문을 고치는 단추는 여전히 없다
    expect(screen.queryByRole("link", { name: /문서 화면에서 고치기/ })).toBeNull();
  });

  it("빈 의견·너무 긴 의견은 보내지 않는다", async () => {
    const user = userEvent.setup();
    const { calls } = open(`/shares/docs/${DID}`, {
      [`/v1/shares/docs/${DID}`]: view({ role: "commenter", can: { comment: true, resolve: false, manage: false, edit_body: false } }),
    });
    const whole = await screen.findByTestId("share-item-whole");
    await user.click(within(whole).getByRole("button", { name: "문서 전체에 의견 남기기" }));
    await user.click(within(whole).getByRole("button", { name: "의견 보내기" }));
    expect(within(whole).getByRole("alert")).toHaveTextContent("의견을 적어 주십시오.");
    await user.type(within(whole).getByRole("textbox"), "가".repeat(51));
    await user.click(within(whole).getByRole("button", { name: "의견 보내기" }));
    expect(within(whole).getByRole("alert")).toHaveTextContent("50자 이하");
    expect(calls.some((c) => c.init?.method === "POST")).toBe(false);
  });

  it("문서 주인 — 공유 관리(사번은 보낸 뒤 칸에서 지운다)·해결 표시·문서 화면 링크 없음(종류 화면이 없을 때)", async () => {
    const user = userEvent.setup();
    const sent: unknown[] = [];
    open(`/shares/docs/${DID}`, {
      [`/v1/shares/docs/${DID}`]: view({ role: "owner", role_label: "내 문서", level: null, level_label: "", can: { comment: true, resolve: true, manage: true, edit_body: true } }),
      [`/v1/shares/docs/${DID}/comments`]: { ...COMMENTS, comments: [comment({ can_resolve: true, author_label: "직원 1 (검토)" })] },
      "/v1/shares": (init?: RequestInit) => {
        if (init?.method === "POST") {
          sent.push(JSON.parse(String(init.body)));
          return { share: { id: "s-000000000001", label: "직원 2", memo: "", level: "comment", level_label: "의견 쓰기", created_at: "", updated_at: "" }, created: true };
        }
        return { doc_id: DID, shares: [{ id: "s-000000000000", label: "직원 1", memo: "검토", level: "view", level_label: "보기만", created_at: "", updated_at: "" }], limit: 20, can_manage: true };
      },
      "/v1/shares/s-000000000000": { share: {} },
    });
    const manager = await screen.findByTestId("share-manager");
    expect(await within(manager).findByText("직원 1 (검토)")).toBeInTheDocument();
    const no = within(manager).getByLabelText("받는 사람 사번");
    await user.type(no, "E2E-0002");
    await user.selectOptions(within(manager).getByLabelText("권한"), "comment");
    await user.click(within(manager).getByRole("button", { name: "공유하기" }));
    await waitFor(() => expect(sent).toEqual([{ doc_id: DID, staff_no: "E2E-0002", level: "comment", memo: "" }]));
    expect(await within(manager).findByRole("status")).toHaveTextContent("직원 2에게 공유했습니다.");
    expect(no).toHaveValue("");
    expect(document.body.textContent).not.toContain("E2E-0002");
    expect(screen.getByRole("button", { name: "해결 표시" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "의견 고치기" })).toBeNull(); // 남의 의견은 고치지 못한다
    expect(screen.getByRole("button", { name: "직원 1 (검토) 공유 거두기" })).toBeInTheDocument();
    expect(screen.getByTestId("owner-note")).toHaveTextContent("본문은 문서 화면에서 고칩니다");
    expect(screen.queryByTestId("read-only-note")).toBeNull();
  });

  it("문서 주인은 남의 의견을 확인 창을 거쳐 지운다 — 취소하면 지우지 않는다", async () => {
    const user = userEvent.setup();
    const deletes: string[] = [];
    open(`/shares/docs/${DID}`, {
      [`/v1/shares/docs/${DID}`]: view({ role: "owner", role_label: "내 문서", level: null, level_label: "", can: { comment: true, resolve: true, manage: true, edit_body: true } }),
      [`/v1/shares/docs/${DID}/comments`]: { ...COMMENTS, comments: [comment({ can_resolve: true, can_delete: true })] },
      "/v1/shares": { doc_id: DID, shares: [], limit: 20, can_manage: true },
      [`/v1/shares/docs/${DID}/comments/c-000000000001`]: (init?: RequestInit) => {
        deletes.push(String(init?.method));
        return new Response(null, { status: 204 });
      },
    });
    const card = await screen.findByTestId("share-comment");
    await user.click(within(card).getByRole("button", { name: "의견 지우기" }));
    const dialog = await screen.findByRole("dialog", { name: "의견을 지울까요?" });
    expect(dialog).toHaveTextContent("직원 1의 의견을 지웁니다");
    await user.click(within(dialog).getByRole("button", { name: "취소" }));
    expect(deletes).toEqual([]);
    await user.click(within(card).getByRole("button", { name: "의견 지우기" }));
    await user.click(within(await screen.findByRole("dialog", { name: "의견을 지울까요?" })).getByRole("button", { name: "지우기" }));
    await waitFor(() => expect(deletes).toEqual(["DELETE"]));
  });

  it("공유가 거둬졌거나 남의 문서면 안내", async () => {
    open(`/shares/docs/${DID}`, { [`/v1/shares/docs/${DID}`]: () => problem(404, "문서를 찾을 수 없습니다.") });
    expect(await screen.findByRole("alert")).toHaveTextContent("문서를 찾을 수 없습니다.");
  });
});

/** 제안서 공유 (ADR 0128) — 서버 스위치(`/healthz features.share_proposals`)가 켜졌을 때만 */
const RID = "20261219103000-ab12cd34";
const PROPOSAL: SharedDocView = {
  ...view(),
  doc: { id: RID, title: "지어낸 배수 제안", kind: "proposal", kind_label: "제안서", updated_at: "", has_hwpx: false },
  notices: [],
  items: [
    {
      key: "objective",
      title: "연구목적",
      group: "2. 연구배경 및 목적",
      sentences: [
        { text: "물 고임을 미리 알아낸다.", bold: ["물 고임"] },
        { text: "둘째 문장이다.", bold: [] },
      ],
      choices: ["응용연구"],
      figures: [{ caption: "그림 1. 지어낸 구성도", image: `/v1/shares/docs/${RID}/images/00000000000000000000000a` }],
      photos: [
        {
          number: 1,
          kind: "side",
          caption: "지어낸 현장",
          after: 1,
          aspect: 1.5,
          block_share: 0.6,
          columns: [["photo", 1]],
          cells: [[["photo", 0]]],
          photos: [{ image: `/v1/shares/docs/${RID}/images/00000000000000000000000b`, label: "" }],
        },
      ],
    },
    { key: "title", title: "연구과제명", group: "1. 연구개요", sentences: [], choices: [], figures: [], photos: [] },
    { key: "whole", title: "문서 전체", text: "", group: "" },
  ],
};
const features = (on?: boolean): Record<string, boolean> => ({ projects: true, shares: true, ...(on === undefined ? {} : { share_proposals: on }) });

describe("제안서 공유", () => {
  it("스위치를 모르거나 꺼져 있으면 꺼진 것 — 켜졌을 때만 제안서를 고른다", () => {
    expect([proposalsOn(undefined), proposalsOn(null), proposalsOn({}), proposalsOn({ share_proposals: false })]).toEqual([false, false, false, false]);
    expect(proposalsOn({ share_proposals: true })).toBe(true);
    expect(proposalDocs(PROJECT).map((d) => d.doc_id)).toEqual([RID]);
    expect(PROPOSAL.items.map(hasBody)).toEqual([true, false, false]);
  });

  it.each([[false], [undefined]])("꺼져 있으면(%s) 패널·목록은 종전 그대로 — 제안서도 제안서 문구도 없다", async (on) => {
    const { unmount } = open(`/projects/${PID}`, {}, features(on));
    const panel = await screen.findByTestId("shares-panel");
    expect(within(panel).getAllByRole("listitem")).toHaveLength(1);
    expect(panel).toHaveTextContent("작업 문서를 사번 계정 동료에게");
    expect(panel).not.toHaveTextContent("제안서");
    unmount();
    open("/shares/received", {}, features(on));
    expect(await screen.findByText(/동료가 나에게 공유한 작업 문서입니다/)).toBeInTheDocument();
  });

  it("켜져 있으면 제안서가 맨 위에 보인다 (axe 0)", async () => {
    const project = { ...PROJECT, shares: { [RID]: { shares: 1, open_comments: 2 } } };
    const { container } = open(`/projects/${PID}`, { [`/v1/projects/${PID}`]: { project, stages: [{ key: "proposal", label: "제안" }] } }, features(true));
    const rows = within(await screen.findByTestId("shares-panel")).getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("제안서 · 공유 1명 · 열린 의견 2건");
    expect(within(rows[0]!).getByRole("link")).toHaveAttribute("href", `/shares/docs/${RID}`);
    await expectNoA11yViolations(container);
  });

  const openProposal = (doc: SharedDocView) =>
    open(
      `/shares/docs/${RID}`,
      { [`/v1/shares/docs/${RID}`]: doc, [`/v1/shares/docs/${RID}/comments`]: { doc_id: RID, comments: [], open: 0 }, "/v1/shares": { shares: [], can_manage: true } },
      features(true),
    );

  it("받은 사람 — 문장·굵은 글씨·고른 항목·사진·그림을 읽고, 고치기·한글 파일·점수·버전은 없다 (axe 0)", async () => {
    const { container } = openProposal(PROPOSAL);
    const item = await screen.findByTestId("share-item-objective");
    expect(within(item).getByText("물 고임").tagName).toBe("STRONG");
    expect(item).toHaveTextContent("응용연구");
    expect(within(item).getByText("그림 1. 지어낸 구성도")).toBeVisible();
    const srcs = [...item.querySelectorAll("img")].map((i) => i.getAttribute("src"));
    expect(srcs).toEqual(["b", "a"].map((k) => `/v1/shares/docs/${RID}/images/${k.padStart(24, "0")}`));
    // 사진은 첫 문장 뒤에
    expect(item.textContent!.indexOf("지어낸 현장")).toBeLessThan(item.textContent!.indexOf("둘째 문장이다."));
    for (const name of [/고치기/, /한글 파일/, /의견 남기기/]) expect(screen.queryByRole("button", { name })).toBeNull();
    expect(screen.queryByRole("link", { name: /고치기/ })).toBeNull();
    expect(container).not.toHaveTextContent(/점수|버전|단계/);
    await expectNoA11yViolations(container);
  });

  it("주인 — [제안서 화면에서 고치기], 보이는 범위 안내", async () => {
    openProposal({ ...PROPOSAL, role: "owner", role_label: "내 문서", can: { comment: true, resolve: true, manage: true, edit_body: true } });
    expect(await screen.findByRole("link", { name: "제안서 화면에서 고치기" })).toHaveAttribute("href", `/runs/${RID}`);
    expect(screen.getByText(/임시 저장한 글과 \[확인함\]을 누르지 않은 그림은 보이지 않습니다/)).toBeVisible();
  });

  it("초안을 다시 만드는 중이면 안내만", async () => {
    const { container } = openProposal({ ...PROPOSAL, items: [], notices: ["초안을 만드는 중입니다."] });
    expect(await screen.findByTestId("share-notices")).toHaveTextContent("초안을 만드는 중입니다.");
    expect(screen.queryByRole("heading", { name: "본문과 의견" })).toBeNull();
    await expectNoA11yViolations(container);
  });
});
