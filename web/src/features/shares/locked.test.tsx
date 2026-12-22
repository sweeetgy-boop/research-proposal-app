/** 잠긴 문서(ADR 0108)에는 [공유·의견]이 없다 — 공유 패널의 문서 목록에서 뺀다. 자료는 지어낸 것이다. */
import { screen, within } from "@testing-library/react";
import type { ProjectRef } from "@/app/feature";
import { clearSession, setSession } from "@/auth/session";
import { mockFetch, renderWithProviders } from "@/test/utils";
import { workDocs } from "./model";
import SharesPanel from "./SharesPanel";

const OPEN = { doc_id: "d-aaaaaaaaaaaa", kind: "report", kind_label: "보고서", title: "열리는 보고서", source: "doc" as const, updated_at: "2026-12-10" };
const LOCKED = { doc_id: "d-bbbbbbbbbbbb", kind: "promo", kind_label: "연구과제 홍보문", title: "잠긴 홍보문", source: "doc" as const, updated_at: "2026-12-20", locked: true };
const PROJECT: ProjectRef = { id: "p-aaaaaaaaaaaa", title: "지어낸 과제", documents: [OPEN, LOCKED] };

beforeEach(() => setSession("c1", "staff", "직원"));
afterEach(() => {
  vi.unstubAllGlobals();
  clearSession();
});

describe("잠긴 문서와 공유 패널", () => {
  it("작업 문서 목록에 잠긴 문서가 없다", () => {
    expect(workDocs(PROJECT).map((d) => d.doc_id)).toEqual([OPEN.doc_id]);
    expect(workDocs({ documents: [LOCKED] })).toEqual([]);
  });

  it("패널에 잠긴 문서의 줄도 [공유·의견] 단추도 없다", async () => {
    mockFetch({});
    const { container } = renderWithProviders(<SharesPanel project={PROJECT} />);
    expect(await screen.findByText("열리는 보고서")).toBeInTheDocument();
    expect(screen.queryByText("잠긴 홍보문")).toBeNull();
    const links = within(container).getAllByRole("link");
    expect(links.map((a) => a.getAttribute("href"))).toEqual([`/shares/docs/${OPEN.doc_id}`]);
  });
});
