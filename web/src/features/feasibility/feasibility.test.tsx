/** 제안서 검토(ADR 0094) — 메뉴(사번 계정만)·과제 폴더 단추, 검토서 화면(참고 제안·4개 기준 표·중복성 표·확정 칸 빈칸·
 *  [저장] 때만 저장), 자가 점검 화면(등급 없음), 순수 규칙. 자료는 모두 지어낸 것이다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ProjectRef } from "@/app/feature";
import { buildRegistry, menuView, projectActionsFor } from "@/app/registry";
import { clearSession, setSession } from "@/auth/session";
import {
  expectNoA11yViolations,
  mockFetch,
  renderWithProviders,
} from "@/test/utils";
import type { FeasibilityReview, FormOut, ReviewBody, WorkDocOut } from "./api";
import FeasibilityDoc from "./FeasibilityDoc";
import FeasibilityList from "./FeasibilityList";
import { feature } from "./feature";
import {
  basisText,
  mergeValues,
  missingRequired,
  proposalRunId,
  rowTitles,
  selfCheckPath,
  toValue,
  verdictTone,
} from "./model";
import SelfCheckStart from "./SelfCheckStart";

const RUN_ID = "20261201090000-abcd1234";
const PROJECT: ProjectRef = {
  id: "p-aaaaaaaaaaaa",
  title: "시험 배수 개선 연구",
  documents: [
    {
      doc_id: RUN_ID,
      kind: "proposal",
      source: "run",
      title: "시험 배수 개선 연구",
    },
  ],
};
const EMPTY_PROJECT: ProjectRef = {
  id: "p-bbbbbbbbbbbb",
  title: "빈 과제",
  documents: [],
};

const OVERLAP = [
  {
    doc_id: "own:secret-1",
    title: "지어낸 유사 과제",
    source: "own",
    source_label: "사내 과제",
    url: null,
    tier: "own",
    similarity: 0.9,
    rerank_score: 0.7,
    blocking: true,
    judgment: "partial",
    judgment_label: "일부 겹침",
    similar: true,
    status: null,
    keywords: ["배수"],
  },
];

const BODY: ReviewBody = {
  origin: "run",
  proposal_title: "시험 배수 개선 연구",
  proposal: {},
  proposal_not_found: [],
  criteria: [
    {
      key: "scope",
      label: "연구과제 제안범위의 적정성",
      verdict: "met",
      verdict_label: "충족",
      reason: "범위가 맞음.",
      basis: ["objective"],
      basis_titles: ["연구목적"],
      rows: [],
    },
    {
      key: "overlap",
      label: "추진하였거나 추진 중인 연구과제와의 중복 여부",
      verdict: "needs_check",
      verdict_label: "확인 필요",
      reason: "유사과제 검색 결과 1건 가운데 확인이 필요한 과제 1건, 유사함으로 본 과제 0건",
      basis: [],
      basis_titles: [],
      rows: ["own:secret-1"],
    },
    {
      key: "method",
      label: "연구수행 방법의 적정성",
      verdict: "unknown",
      verdict_label: "판단 보류",
      reason: "",
      basis: [],
      basis_titles: [],
      rows: [],
    },
    {
      key: "practical",
      label: "연구결과물을 반영한 실용화 추진 여부",
      verdict: "not_met",
      verdict_label: "미흡",
      reason: "활용계획이 비어 있음.",
      basis: ["method"],
      basis_titles: ["연구 방법 및 주요내용"],
      rows: [],
    },
  ],
  required: [
    {
      key: "method",
      label: "연구방법",
      status: "filled",
      status_label: "기재됨",
      items: ["method"],
      empty: [],
      empty_titles: [],
    },
    {
      key: "budget",
      label: "필요한 예산",
      status: "missing",
      status_label: "누락",
      items: ["budget_amount"],
      empty: ["budget_amount"],
      empty_titles: ["소요예산(추정액) 금액(천원)"],
    },
  ],
  overlap: OVERLAP,
  overlap_status: "checked",
  necessity: [{ text: "연구가 필요함.", basis: ["tech_importance"], rows: [] }],
  rd_cost: [],
  advice: [
    {
      text: "'필요한 예산' 기재가 비어 있습니다.",
      basis: ["budget_amount"],
      rows: [],
    },
  ],
  ai: { status: "ok", reason: "", dropped: 0 },
  notices: [
    "제안서에 금액이 없습니다 — 연구개발비 소요 검토 칸은 비워 둡니다.",
  ],
};
const REVIEW: FeasibilityReview = {
  ...BODY,
  suggested_grade: "B",
  grade_reason: "세부 검토가 필요함.",
  grade_basis: ["method"],
};

const FORM: FormOut = {
  id: "standard_annex02",
  number: "수행기준 별지 제2호서식",
  name: "연구과제 타당성 검토 서식",
  sections: [
    {
      key: "project_title",
      title: "과제명",
      kind: "text",
      required: true,
      group: "",
      options: [],
    },
    {
      key: "necessity",
      title: "연구필요성",
      kind: "paragraphs",
      required: true,
      group: "연구타당성 검토",
      options: [],
    },
    {
      key: "grade",
      title: "검토결과 등급",
      kind: "blank",
      required: false,
      group: "검토결과",
      options: [],
    },
    {
      key: "result_reason",
      title: "사유",
      kind: "paragraphs",
      required: false,
      group: "검토결과",
      options: [],
    },
  ],
};

function reviewDoc(over: Partial<WorkDocOut> = {}): WorkDocOut {
  return {
    id: "d-aaaaaaaaaaaa",
    kind: "feasibility_review",
    kind_label: "타당성 검토서",
    title: "타당성 검토서 — 시험 배수 개선 연구",
    status: "draft",
    version: 1,
    form_id: "standard_annex02",
    form_name: "연구과제 타당성 검토 서식",
    project: { id: PROJECT.id, title: "시험 배수 개선 연구" },
    content: {
      values: {
        project_title: "시험 배수 개선 연구",
        necessity: ["연구가 필요함."],
        grade: "",
        result_reason: [],
      },
      review: REVIEW,
    },
    files: [],
    shared: false,
    updated_at: "2026-12-19T01:00:00+00:00",
    ...over,
  };
}

afterEach(() => {
  clearSession();
  vi.unstubAllGlobals();
});

describe("등록", () => {
  const reg = buildRegistry([feature]);

  it("메뉴 '제안서 검토' 는 사번 계정·관리자에게만", () => {
    const labelsFor = (role: "staff" | "admin" | "guest" | null) =>
      menuView(reg, { role }).groups.flatMap((g) =>
        g.items.map((i) => i.label),
      );
    expect(labelsFor("staff")).toContain("제안서 검토");
    expect(labelsFor("admin")).toContain("제안서 검토");
    expect(labelsFor("guest")).not.toContain("제안서 검토");
    expect(labelsFor(null)).not.toContain("제안서 검토");
    expect(
      menuView(reg, {
        role: "staff",
        features: { feasibility: false },
      }).groups.flatMap((g) => g.items.map((i) => i.label)),
    ).not.toContain("제안서 검토");
  });

  it("과제 폴더 단추는 제안서가 있는 과제에만, 사번 계정에만", () => {
    const ids = (p: ProjectRef, role: "staff" | "guest") =>
      projectActionsFor(reg, p, { role }).map((a) => a.label);
    expect(ids(PROJECT, "staff")).toEqual([
      "제출 전 자가 점검",
      "타당성 검토서 만들기",
    ]);
    expect(ids(EMPTY_PROJECT, "staff")).toEqual([]);
    expect(ids(PROJECT, "guest")).toEqual([]);
    expect(selfCheckPath(PROJECT)).toBe(
      `/feasibility/self-check?project=${PROJECT.id}&run=${RUN_ID}`,
    );
  });
});

describe("규칙", () => {
  it("근거 행은 표의 제목으로만 보인다", () => {
    expect(rowTitles(["own:secret-1", "own:none"], OVERLAP)).toEqual([
      "지어낸 유사 과제",
    ]);
    expect(basisText(BODY.criteria[1]!, OVERLAP)).toBe(
      "근거: 「지어낸 유사 과제」",
    );
    expect(basisText(BODY.criteria[0]!, OVERLAP)).toBe("근거: 연구목적");
    expect(basisText(BODY.criteria[2]!, OVERLAP)).toBe("");
  });

  it("입력 칸 글 ↔ 서식 값, 확정 칸은 고칠 수 없다", () => {
    expect(toValue("paragraphs", " 첫 줄 \n\n둘째 줄")).toEqual([
      "첫 줄",
      "둘째 줄",
    ]);
    expect(toValue("text", "  제목 ")).toBe("제목");
    const merged = mergeValues(
      { grade: "", result_reason: [] },
      FORM.sections,
      { result_reason: "사유 한 줄", grade: "A" },
    );
    expect(merged).toEqual({ grade: "", result_reason: ["사유 한 줄"] });
    expect(missingRequired(BODY.required).map((c) => c.label)).toEqual([
      "필요한 예산",
    ]);
    expect(proposalRunId(EMPTY_PROJECT)).toBeNull();
  });
});

describe("검토서 화면", () => {
  it("참고 제안·4개 기준 표·중복성 표 — 내부 번호 없음, 확정 칸은 빈칸 안내", async () => {
    setSession("c1", "staff", "직원");
    mockFetch({
      "/v1/docs/d-aaaaaaaaaaaa": { doc: reviewDoc() },
      "/v1/forms": { forms: [FORM] },
    });
    const { container } = renderWithProviders(<FeasibilityDoc />, {
      route: "/feasibility/d-aaaaaaaaaaaa",
      path: "/feasibility/:docId",
    });
    const grade = await screen.findByTestId("suggested-grade");
    expect(within(grade).getByText("참고 제안")).toBeInTheDocument();
    expect(
      within(grade).getByLabelText("참고 제안 등급 B"),
    ).toBeInTheDocument();
    const criteria = screen.getByTestId("feas-criteria");
    expect(within(criteria).getAllByRole("row")).toHaveLength(5); // 머리줄 + 4개 기준
    expect(
      within(criteria).getByText("근거: 「지어낸 유사 과제」"),
    ).toBeInTheDocument();
    const overlap = screen.getByTestId("feas-overlap");
    expect(
      within(overlap).getByRole("button", {
        name: /지어낸 유사 과제 · 사내 과제/,
      }),
    ).toBeInTheDocument();
    expect(container.textContent).not.toContain("own:secret-1");
    expect(await screen.findByTestId("blank-grade")).toHaveTextContent(
      "검토자가 확정하는 칸",
    );
    expect(screen.getByTestId("feas-required")).toHaveTextContent("누락 1건");
    await expectNoA11yViolations(container);
  });

  it("치는 동안 저장하지 않고 [저장] 때 한 번 — 참고 사유 옮기기", async () => {
    setSession("c1", "staff", "직원");
    const puts: unknown[] = [];
    mockFetch({
      "/v1/docs/d-aaaaaaaaaaaa": (init?: RequestInit) => {
        if (init?.method === "PUT") {
          const body = JSON.parse(String(init.body)) as {
            content: WorkDocOut["content"];
          };
          puts.push(body);
          return {
            doc: reviewDoc({ version: 2, content: body.content }),
            saved: true,
          };
        }
        return { doc: reviewDoc() };
      },
      "/v1/forms": { forms: [FORM] },
    });
    renderWithProviders(<FeasibilityDoc />, {
      route: "/feasibility/d-aaaaaaaaaaaa",
      path: "/feasibility/:docId",
    });
    const field = await screen.findByLabelText("연구필요성");
    await userEvent.type(field, "\n검토자가 더한 문장");
    expect(puts).toHaveLength(0);
    await userEvent.click(
      screen.getByRole("button", { name: "참고 사유를 사유 칸에 옮기기" }),
    );
    expect(screen.getByLabelText("사유")).toHaveValue("세부 검토가 필요함.");
    await userEvent.click(screen.getByRole("button", { name: "저장" }));
    await waitFor(() => expect(puts).toHaveLength(1));
    const sent = puts[0] as {
      base_version: number;
      content: WorkDocOut["content"];
    };
    expect(sent.base_version).toBe(1);
    expect(sent.content.values).toEqual({
      project_title: "시험 배수 개선 연구",
      necessity: ["연구가 필요함.", "검토자가 더한 문장"],
      grade: "",
      result_reason: ["세부 검토가 필요함."],
    });
    expect(sent.content.review).toEqual(REVIEW); // 화면용 내용은 그대로 둔다
  });
});

describe("자가 점검 화면", () => {
  it("등급·참고 제안이 없고 필수 기재사항 누락·보완 권고가 보인다", async () => {
    setSession("c1", "staff", "직원");
    const doc = reviewDoc({
      kind: "self_check",
      kind_label: "자가 점검",
      form_id: null,
      form_name: null,
      title: "제출 전 자가 점검 — 시험",
      content: { check: BODY },
    });
    mockFetch({
      "/v1/docs/d-aaaaaaaaaaaa": { doc },
      "/v1/forms": { forms: [FORM] },
    });
    const { container } = renderWithProviders(<FeasibilityDoc />, {
      route: "/feasibility/d-aaaaaaaaaaaa",
      path: "/feasibility/:docId",
    });
    await screen.findByTestId("feas-required");
    expect(screen.queryByTestId("suggested-grade")).toBeNull();
    expect(screen.queryByText("참고 제안")).toBeNull();
    expect(container.textContent).not.toMatch(/[ABC]등급/);
    expect(screen.getByText("보완 권고")).toBeInTheDocument();
    expect(screen.getByTestId("feas-required")).toHaveTextContent(
      "필요한 예산",
    );
    expect(screen.queryByTestId("feas-form")).toBeNull(); // 서식 없는 화면 문서
  });
});

describe("AI 호출 대기", () => {
  it("자가 점검 — 경과 초와 [취소], 취소하면 화면은 그대로", async () => {
    setSession("c1", "staff", "직원");
    let seen: AbortSignal | null | undefined;
    mockFetch({
      "/v1/projects/p-aaaaaaaaaaaa": { project: PROJECT, stages: [] },
      "/v1/feasibility/ai/self-check": (init?: RequestInit) => {
        seen = init?.signal;
        return new Promise(() => undefined); // 응답이 오지 않는다
      },
    });
    renderWithProviders(<SelfCheckStart />, {
      route: `/feasibility/self-check?project=${PROJECT.id}&run=${RUN_ID}`,
      path: "/feasibility/self-check",
    });
    await userEvent.click(await screen.findByRole("button", { name: "점검 시작" }));
    expect(await screen.findByText(/응답 기다리는 중 · 경과 \d+초/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "취소" }));
    expect(seen?.aborted).toBe(true);
    expect(await screen.findByText(/취소했습니다/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "점검 시작" })).toBeEnabled();
  });

  it("중복 여부 판단 값의 색", () => {
    expect(verdictTone("needs_check")).toBe("reviewing");
    expect(verdictTone("no_overlap")).toBe("done");
    expect(verdictTone("unknown")).toBe("writing");
  });
});

describe("한글 파일 올리기 — 확인 필요 목록", () => {
  it("값을 알아보지 못해 비운 칸을 안내하고 내부 코드는 보이지 않는다", async () => {
    setSession("c1", "staff", "직원");
    mockFetch({
      "/v1/runs": { runs: [] },
      "/v1/feasibility/files": {
        doc: { doc_id: "d-cccccccccccc", kind: "feasibility_review", kind_label: "타당성 검토서", title: "타당성 검토서 — 시험", status: "draft", version: 1, updated_at: "2026-12-21T00:00:00+00:00", project: null, reviewed: false, origin: "upload" },
        found: [{ key: "title", title: "연구과제명", text: "시험 과제" }],
        not_found: [],
        unclear: [{ key: "task_type", title: "과제유형", reason: "표시가 둘 이상이라 비웠습니다" }],
        truncated: false,
      },
      "/v1/feasibility": { docs: [] },
    });
    const { container } = renderWithProviders(<FeasibilityList />, { route: "/feasibility", path: "/feasibility" });
    const file = new File([new Uint8Array([0x50, 0x4b, 3, 4])], "proposal.hwpx", { type: "application/octet-stream" });
    await userEvent.upload(await screen.findByLabelText("제안서 파일"), file);
    await userEvent.click(screen.getByRole("button", { name: "파일 읽기" }));
    const list = await screen.findByTestId("unclear");
    expect(list).toHaveTextContent("확인 필요: 과제유형 — 표시가 둘 이상이라 비웠습니다");
    expect(container.textContent).not.toMatch(/multiple_marks|bad_value|no_mark/);
  });
});
