/** 문서 다듬기(ADR 0099) — 메뉴, 항목별 비교 화면(원문 | 보완 초안 | 문제 목록, 받아들이기·직접 고치기는 [저장] 때만),
 *  순수 규칙. 자료는 모두 지어낸 것이다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { buildRegistry, menuView } from "@/app/registry";
import { setSession } from "@/auth/session";
import {
  expectNoA11yViolations,
  mockFetch,
  renderWithProviders,
} from "@/test/utils";
import type { RefineItem, RefineView } from "./api";
import { feature } from "./feature";
import { decisionBody, shownLines, splitItems, toText, toValue } from "./model";
import RefineDoc from "./RefineDoc";

const DOC_ID = "d-aaaaaaaaaaaa";

function item(over: Partial<RefineItem>): RefineItem {
  return {
    key: "objective",
    title: "연구목적",
    group: "2. 연구배경 및 목적(제안사유)",
    kind: "paragraphs",
    multiple: false,
    required: true,
    options: [],
    original: ["방법을 개발한다."],
    original_shown: ["방법을 개발한다."],
    problems: [],
    guide: "",
    asked: false,
    draft: null,
    draft_dropped: 0,
    decision: null,
    final: ["방법을 개발한다."],
    final_shown: ["방법을 개발한다."],
    ...over,
  };
}

function view(items: RefineItem[], version = 2): RefineView {
  return {
    doc: {
      doc_id: DOC_ID,
      kind: "refined_proposal",
      kind_label: "다듬은 제안서",
      title: "문서 다듬기 — 시험 배수 점검 연구",
      status: "draft",
      version,
      updated_at: "2026-12-20T00:00:00+00:00",
      project: null,
      counts: { missing: 1, grounds: 1, format: 1, drafted: 1 },
    },
    items,
    required: [
      {
        label: "연구방법",
        status: "missing",
        status_label: "누락",
        empty_titles: ["연구 방법 및 주요내용"],
      },
    ],
    counts: { missing: 1, grounds: 1, format: 1, drafted: 1, dropped: 1 },
    not_found: ["연구 방법 및 주요내용"],
    truncated: false,
    draft: { status: "ok", reason: "", dropped: 1, asked: 2, made_at: "" },
    render_mode: "generate",
  };
}

const ITEMS = [
  item({
    problems: [
      {
        kind: "format",
        kind_label: "형식 문제",
        text: "서술형(~다)으로 끝납니다.",
        sentence: 0,
        excerpt: "방법을 개발한다.",
      },
    ],
    asked: true,
    draft: ["방법을 개발함."],
    draft_dropped: 1,
  }),
  item({
    key: "method",
    title: "연구 방법 및 주요내용",
    original: [],
    original_shown: [],
    final: [],
    final_shown: [],
    problems: [
      {
        kind: "missing",
        kind_label: "빠진 항목",
        text: "비어 있습니다.",
        sentence: null,
        excerpt: "",
      },
    ],
    guide:
      "이 항목에 들어갈 내용: 연구 방법. 앱은 이 칸을 채우지 않습니다 — 직접 적어 주십시오.",
  }),
  item({
    key: "expected_technology",
    title: "기술혁신 측면",
    original_shown: ["감지 기술을 얻음."],
  }),
];

describe("메뉴", () => {
  it("로그인한 사람에게 '문서 다듬기' — 서버가 끄면 숨는다", () => {
    const reg = buildRegistry([feature]);
    const labels = (
      role: "staff" | "guest" | "admin",
      features?: Record<string, boolean>,
    ) =>
      menuView(reg, { role, ...(features ? { features } : {}) }).groups.flatMap(
        (g) => g.items.map((i) => i.label),
      );
    expect(labels("staff")).toContain("문서 다듬기");
    expect(labels("guest")).toContain("문서 다듬기");
    expect(labels("staff", { refine: false })).not.toContain("문서 다듬기");
  });
});

describe("규칙", () => {
  it("글 ↔ 값, 결정 몸통", () => {
    expect(toText(["가", "나"])).toBe("가\n나");
    expect(toValue("paragraphs", " 가 \n\n나")).toEqual(["가", "나"]);
    expect(toValue("text", " 제목 ")).toBe("제목");
    expect(shownLines("")).toEqual([]);
    const it0 = ITEMS[0]!;
    expect(decisionBody(it0, "accept")).toEqual({
      objective: { choice: "accept" },
    });
    expect(decisionBody(it0, "edit", "가\n나")).toEqual({
      objective: { choice: "edit", value: ["가", "나"] },
    });
    expect(decisionBody(it0, null)).toEqual({ objective: null });
    expect(splitItems(ITEMS).flagged.map((i) => i.key)).toEqual([
      "objective",
      "method",
    ]);
  });
});

describe("항목별 비교 화면", () => {
  it("원문 | 보완 초안 | 문제 목록, 빠진 항목은 안내만, 내부 코드 없음", async () => {
    setSession("c1", "staff", "직원");
    mockFetch({ [`/v1/refine/${DOC_ID}`]: view(ITEMS) });
    const { container } = renderWithProviders(<RefineDoc />, {
      route: `/refine/${DOC_ID}`,
      path: "/refine/:docId",
    });
    const objective = await screen.findByTestId("item-objective");
    expect(within(objective).getByText("방법을 개발한다.")).toBeInTheDocument();
    expect(
      within(within(objective).getByTestId("draft")).getByText(
        "방법을 개발함.",
      ),
    ).toBeInTheDocument();
    expect(within(objective).getByText("형식 문제")).toBeInTheDocument();
    expect(
      within(objective).getByText(/AI 문장 1개를 뺐습니다/),
    ).toBeInTheDocument();
    const method = screen.getByTestId("item-method");
    expect(
      within(method).getByText(/이 항목에 들어갈 내용/),
    ).toBeInTheDocument();
    expect(
      within(method).getByRole("button", { name: "받아들이기" }),
    ).toBeDisabled();
    expect(screen.getByText("문제를 찾지 못한 항목 1개")).toBeInTheDocument();
    expect(container.textContent).not.toMatch(
      /missing|grounds|refined_proposal|d-aaaa/,
    );
    await expectNoA11yViolations(container);
  });

  it("받아들이기는 한 번 저장, 직접 고치기는 치는 동안 저장하지 않는다", async () => {
    setSession("c1", "staff", "직원");
    const puts: { base_version: number; decisions: Record<string, unknown> }[] =
      [];
    let current = view(ITEMS);
    mockFetch({
      [`/v1/refine/${DOC_ID}/decisions`]: (init?: RequestInit) => {
        const body = JSON.parse(String(init?.body)) as (typeof puts)[number];
        puts.push(body);
        const items = current.items.map((it) =>
          it.key in body.decisions
            ? {
                ...it,
                decision: (
                  body.decisions[it.key] as { choice: RefineItem["decision"] }
                ).choice,
              }
            : it,
        );
        current = view(items, current.doc.version + 1);
        return current;
      },
      [`/v1/refine/${DOC_ID}`]: () => current,
    });
    renderWithProviders(<RefineDoc />, {
      route: `/refine/${DOC_ID}`,
      path: "/refine/:docId",
    });
    const objective = await screen.findByTestId("item-objective");
    await userEvent.click(
      within(objective).getByRole("button", { name: "받아들이기" }),
    );
    await waitFor(() => expect(puts).toHaveLength(1));
    expect(puts[0]).toEqual({
      base_version: 2,
      decisions: { objective: { choice: "accept" } },
    });
    expect(
      await within(screen.getByTestId("item-objective")).findByTestId(
        "decision",
      ),
    ).toHaveTextContent("받아들임");

    const method = screen.getByTestId("item-method");
    await userEvent.click(
      within(method).getByRole("button", { name: "직접 고치기" }),
    );
    await userEvent.type(
      screen.getByLabelText("연구 방법 및 주요내용 — 직접 고친 글"),
      "현장 조사를 함.",
    );
    expect(puts).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: "이 글로 저장" }));
    await waitFor(() => expect(puts).toHaveLength(2));
    expect(puts[1]).toEqual({
      base_version: 3,
      decisions: { method: { choice: "edit", value: ["현장 조사를 함."] } },
    });
  });
});
