/** 관리자 탭 "원문공개 확인" — 처음 상태로 되돌리기 (ADR 0112). 잠긴 줄의 [켜기] 자리에 [처음 상태로], 줄 하나·고른 여러 건·보이는 잠긴 줄,
 *  확인 창을 지나야 보낸다, 되돌린 줄의 표시, 채우기 미리보기에서 되돌린 적 있는 줄은 골라야 채운다. 자료는 모두 지어낸 것이다. */
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { setSession } from "@/auth/session";
import { expectNoA11yViolations, mockFetch, problem, renderWithProviders } from "@/test/utils";
import type { DisclosureAlio, DisclosureBulk, DisclosureFill, DisclosureList, DisclosureRow } from "./api";
import { recount, resetCount, resetCountsLine, resettable, withRow } from "./disclosure";
import DisclosureTab from "./DisclosureTab";

const RESET_NOTE = "되돌린 적 있음(2026-12-24) — 알리오 자료로 채울 때 골라야 채웁니다";
const row = (n: number, title: string, extra: Partial<DisclosureRow> = {}): DisclosureRow => ({
  ref: { doc_id: `alio:x-${n}` },
  title,
  year: 2023,
  department: "가상연구처",
  on: false,
  on_since: null,
  source: null,
  locked: false,
  note: null,
  alio: null,
  reset: false,
  reset_at: null,
  ...extra,
});
const ALIO: DisclosureAlio = {
  kind: "summary",
  kind_label: "알리오 요약 자료",
  number: "F-2024-7",
  year: 2024,
  basis: "period",
  year_label: "연구 종료 2024",
  years_line: "요약문 연구 종료 2024 · 알리오 연구 종료 2024",
  check_note: null,
  status: "closed",
  status_label: "비공개",
};
const LOCKED = { locked: true, source: "alio" as const, note: "알리오에서 비공개 확인(켤 수 없음)", alio: ALIO };
const ADMIN_OFF = { source: "admin" as const, note: "관리자가 끔" };
const ADMIN_ON = { on: true, on_since: "2026-12-22", source: "admin" as const, note: "관리자가 켬" };
const WAS_RESET = { reset: true, reset_at: "2026-12-24", note: RESET_NOTE };
const cleared = (r: DisclosureRow): DisclosureRow => ({ ...r, on: false, on_since: null, source: null, locked: false, alio: null, ...WAS_RESET });
const COUNTS = { matched_open: 0, matched_closed: 0, ambiguous: 0, unmatched: 0, turned_on: 0, locked: 0, turned_off: 0, admin_conflict: 0, kept_off: 0, awaiting_pick: 0 };
const listOf = (rows: DisclosureRow[]): DisclosureList => ({
  rows,
  ...recount(rows),
  reset_count: resetCount(rows),
  alio_items: 2,
  alio_seen: 2,
  alio_notice: null,
  broken_notice: null,
});
const bulkOf = (rows: DisclosureRow[], changed: number, notice: string): DisclosureBulk => ({
  ...listOf(rows),
  changed,
  same: 0,
  skipped: { not_unknown: 0, missing: 0 },
  skipped_count: 0,
  notice,
});
const open = (routes: Parameters<typeof mockFetch>[0]) => {
  setSession("c1", "admin", "관리자");
  const fetched = mockFetch(routes);
  return { ...fetched, ...renderWithProviders(<DisclosureTab />, { route: "/admin?tab=promo-disclosure" }) };
};
const bodyOf = (call?: { init?: RequestInit }) => JSON.parse(String(call?.init?.body)) as Record<string, unknown>;
const RESET_URL = "/v1/promo/admin/disclosure/reset";
const DONE = (n: number) => `${n}건을 처음 상태(기본 제외)로 되돌렸습니다. 알리오 자료로 채울 때는 다시 골라야 채워집니다.`;

describe("관리자 탭 — 원문공개 확인: 처음 상태로 되돌리기", () => {
  it("잠긴 줄에는 [켜기] 대신 [처음 상태로] — 확인 창을 지나야 보내고, 되돌린 줄은 '되돌린 적 있음'", async () => {
    const rows = [row(1, "지어낸 잠긴 요약문", LOCKED), row(2, "지어낸 손대지 않은 요약문")];
    const after = [cleared(rows[0]!), rows[1]!];
    const { calls, container } = open({
      [RESET_URL]: bulkOf(after, 1, DONE(1)),
      "/v1/promo/admin/disclosure": listOf(rows),
    });
    expect(await screen.findByTestId("promo-disclosure-alio-counts")).toHaveTextContent("알리오에서 비공개 확인 1건");
    expect(screen.queryByTestId("promo-disclosure-reset-counts")).toBeNull(); // 되돌린 것이 없으면 그 줄도 없다
    // 잠긴 줄: 켜기 단추는 없고(막혀 있다) 그 자리에 [처음 상태로]
    expect(screen.queryByRole("button", { name: "지어낸 잠긴 요약문 공개 확인 켜기" })).toBeNull();
    expect(screen.getByText("켤 수 없음")).toBeInTheDocument();
    // 이미 처음 상태인 줄에는 [처음 상태로]가 없다
    expect(screen.queryByRole("button", { name: "지어낸 손대지 않은 요약문 처음 상태로 되돌리기" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "지어낸 잠긴 요약문 처음 상태로 되돌리기" }));
    const dialog = await screen.findByRole("dialog", { name: "고른 1건을 처음 상태로 되돌릴까요?" });
    expect(within(dialog).getByText("고른 1건을 처음 상태(기본 제외)로 되돌립니다. 알리오 자료로 채우기에서는 다시 골라야 채워집니다.")).toBeInTheDocument();
    expect(within(dialog).getByText(/되돌려도 공개 확인이 켜지지는 않습니다/)).toBeInTheDocument();
    expect(within(within(dialog).getByTestId("promo-disclosure-reset-titles")).getAllByRole("listitem").map((li) => li.textContent)).toEqual(["지어낸 잠긴 요약문"]);
    expect(calls.filter((c) => c.init?.method === "POST")).toHaveLength(0); // 확인 전에는 보내지 않는다
    await userEvent.click(within(dialog).getByRole("button", { name: "되돌리기" }));
    expect(await screen.findByTestId("promo-disclosure-notice")).toHaveTextContent(DONE(1));
    const posts = calls.filter((c) => c.init?.method === "POST");
    expect(posts.map((c) => c.url)).toEqual([RESET_URL]);
    expect(bodyOf(posts[0])).toEqual({ doc_ids: ["alio:x-1"] });
    // 되돌린 뒤: 잠금 표시가 사라지고 켜기 단추가 생긴다. 켜지지는 않았다
    expect(screen.getByTestId("promo-disclosure-counts")).toHaveTextContent("모두 2건 · 공개 확인 켬 0건 · 목록에서 빠짐 2건");
    expect(screen.getByTestId("promo-disclosure-alio-counts")).toHaveTextContent("알리오에서 비공개 확인 0건");
    expect(screen.getByTestId("promo-disclosure-reset-counts")).toHaveTextContent("처음 상태로 되돌린 적 있음 1건 — 알리오 자료로 채울 때 골라야 채워집니다");
    expect(screen.getByText(`2023 · 가상연구처 · 공개 확인 끔 — 목록에서 빠짐 · ${RESET_NOTE}`)).toBeInTheDocument();
    expect(screen.queryByText("켤 수 없음")).toBeNull();
    expect(screen.getByRole("button", { name: "지어낸 잠긴 요약문 공개 확인 켜기" })).toBeEnabled();
    expect(screen.queryByRole("button", { name: "지어낸 잠긴 요약문 처음 상태로 되돌리기" })).toBeNull();
    expect(container.textContent).not.toMatch(/alio:/);
    await expectNoA11yViolations(container);
  });

  it("고른 여러 건(관리자가 끈 것·켜진 것)을 한꺼번에 되돌린다 — 이미 처음 상태인 줄은 세지 않는다", async () => {
    const rows = [row(1, "지어낸 끈 요약문", ADMIN_OFF), row(2, "지어낸 켠 요약문", ADMIN_ON), row(3, "지어낸 손대지 않은 요약문"), row(4, "지어낸 잠긴 요약문", LOCKED)];
    const after = [cleared(rows[0]!), cleared(rows[1]!), rows[2]!, rows[3]!];
    const { calls } = open({
      [RESET_URL]: bulkOf(after, 2, DONE(2)),
      "/v1/promo/admin/disclosure": listOf(rows),
    });
    expect(await screen.findByRole("button", { name: "고른 0건 처음 상태로" })).toBeDisabled();
    // 줄마다: 끈 것·켠 것에는 [처음 상태로]가 켜기·끄기 옆에 있다
    expect(screen.getByRole("button", { name: "지어낸 끈 요약문 공개 확인 켜기" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "지어낸 끈 요약문 처음 상태로 되돌리기" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "지어낸 켠 요약문 공개 확인 끄기" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "지어낸 켠 요약문 처음 상태로 되돌리기" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "보이는 것 모두 고르기" }));
    expect(screen.getByTestId("promo-disclosure-picked")).toHaveTextContent("보이는 4건 · 고른 3건"); // 잠긴 줄은 고를 수 없다(종전 그대로)
    // 고른 셋 가운데 되돌릴 것이 있는 줄은 둘
    await userEvent.click(screen.getByRole("button", { name: "고른 2건 처음 상태로" }));
    const dialog = await screen.findByRole("dialog", { name: "고른 2건을 처음 상태로 되돌릴까요?" });
    expect(within(within(dialog).getByTestId("promo-disclosure-reset-titles")).getAllByRole("listitem").map((li) => li.textContent)).toEqual([
      "지어낸 끈 요약문",
      "지어낸 켠 요약문",
    ]);
    await userEvent.click(within(dialog).getByRole("button", { name: "되돌리기" }));
    expect(await screen.findByTestId("promo-disclosure-notice")).toHaveTextContent(DONE(2));
    expect(bodyOf(calls.find((c) => c.url === RESET_URL))).toEqual({ doc_ids: ["alio:x-1", "alio:x-2"] });
    expect(screen.getByTestId("promo-disclosure-counts")).toHaveTextContent("모두 4건 · 공개 확인 켬 0건 · 목록에서 빠짐 4건");
    expect(screen.getByTestId("promo-disclosure-reset-counts")).toHaveTextContent("처음 상태로 되돌린 적 있음 2건");
    expect(screen.getByTestId("promo-disclosure-picked")).toHaveTextContent("고른 0건");
  });

  it("보이는 잠긴 줄을 한꺼번에 되돌린다(찾기로 좁힌 것만) · 취소하면 보내지 않는다", async () => {
    const rows = [row(1, "지어낸 배수 잠긴 요약문", LOCKED), row(2, "지어낸 신호 잠긴 요약문", LOCKED), row(3, "지어낸 배수 켠 요약문", ADMIN_ON)];
    const after = [cleared(rows[0]!), rows[1]!, rows[2]!];
    const { calls } = open({
      [RESET_URL]: bulkOf(after, 1, DONE(1)),
      "/v1/promo/admin/disclosure": listOf(rows),
    });
    expect(await screen.findByRole("button", { name: "보이는 잠긴 2건 처음 상태로" })).toBeEnabled();
    await userEvent.type(screen.getByRole("textbox", { name: "요약문 찾기" }), "배수");
    await userEvent.click(screen.getByRole("button", { name: "보이는 잠긴 1건 처음 상태로" }));
    const dialog = await screen.findByRole("dialog", { name: "고른 1건을 처음 상태로 되돌릴까요?" });
    await userEvent.click(within(dialog).getByRole("button", { name: "취소" }));
    expect(calls.filter((c) => c.init?.method === "POST")).toHaveLength(0);
    await userEvent.click(screen.getByRole("button", { name: "보이는 잠긴 1건 처음 상태로" }));
    await userEvent.click(within(await screen.findByRole("dialog", { name: "고른 1건을 처음 상태로 되돌릴까요?" })).getByRole("button", { name: "되돌리기" }));
    await waitFor(() => expect(calls.filter((c) => c.url === RESET_URL)).toHaveLength(1));
    expect(bodyOf(calls.find((c) => c.url === RESET_URL))).toEqual({ doc_ids: ["alio:x-1"] });
    // 잠긴 줄이 하나 남았다(찾기를 지우면 보인다)
    await userEvent.clear(screen.getByRole("textbox", { name: "요약문 찾기" }));
    expect(await screen.findByRole("button", { name: "보이는 잠긴 1건 처음 상태로" })).toBeInTheDocument();
  });

  it("잠긴 줄이 없으면 '보이는 잠긴 n건' 단추가 없고, 서버가 거절하면 안내만 보인다(목록은 그대로)", async () => {
    const rows = [row(1, "지어낸 켠 요약문", ADMIN_ON)];
    open({
      [RESET_URL]: () => problem(409, "처음 상태로 되돌린 기록 파일이 깨져 옆으로 옮겼습니다. 이번 변경은 하지 않았습니다 — 다시 눌러 주십시오."),
      "/v1/promo/admin/disclosure": listOf(rows),
    });
    await screen.findByTestId("promo-disclosure-counts");
    expect(screen.queryByRole("button", { name: /보이는 잠긴/ })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "지어낸 켠 요약문 처음 상태로 되돌리기" }));
    await userEvent.click(within(await screen.findByRole("dialog", { name: "고른 1건을 처음 상태로 되돌릴까요?" })).getByRole("button", { name: "되돌리기" }));
    expect(await screen.findByText(/이번 변경은 하지 않았습니다/)).toBeInTheDocument();
    expect(screen.getByTestId("promo-disclosure-counts")).toHaveTextContent("모두 1건 · 공개 확인 켬 1건 · 목록에서 빠짐 0건");
    expect(screen.queryByTestId("promo-disclosure-notice")).toBeNull();
  });

  it("채우기 미리보기 — 되돌린 적 있는 줄은 연구 종료 연도로 맞아도 골라야 채운다(기본은 고르지 않음)", async () => {
    const rows = [row(1, "지어낸 되돌린 요약문", WAS_RESET), row(2, "지어낸 새 요약문")];
    const line = (n: number, title: string, action: string, extra: object = {}) => ({
      ref: { doc_id: `alio:x-${n}` },
      needs_pick: false,
      title,
      year: 2024,
      department: "가상연구처",
      action,
      alio: { ...ALIO, title },
      ...extra,
    });
    const fill = (applied: boolean): DisclosureFill => ({
      ...listOf(rows),
      applied,
      fill: { ...COUNTS, matched_open: 1, matched_closed: 1, turned_on: 1, awaiting_pick: 1 },
      awaiting_reset_pick: 1,
      preview: {
        open: [line(2, "지어낸 새 요약문", "새로 켬", { alio: { ...ALIO, status: "open", status_label: "공개", title: "지어낸 새 요약문" } })],
        closed: [line(1, "지어낸 되돌린 요약문", "고르면 잠금(비공개)", { needs_pick: true, was_reset: true, pick_note: "되돌린 적 있음 — 골라야 채웁니다" })],
        ambiguous: [],
        truncated: false,
      },
      notice: applied ? "공개 확인 1건을 켜고 1건을 비공개로 잠갔습니다." : "알리오 자료와 확실히 맞는 요약문 가운데 1건을 켜고 0건을 비공개로 잠급니다. 처음 상태로 되돌린 적이 있어 골라야 채우는 것 1건.",
    });
    const { calls, container } = open({
      "/v1/promo/admin/disclosure/fill": (init?: RequestInit) => fill(bodyOf({ init }).apply === true),
      "/v1/promo/admin/disclosure": listOf(rows),
    });
    expect(await screen.findByTestId("promo-disclosure-reset-counts")).toHaveTextContent("처음 상태로 되돌린 적 있음 1건");
    await userEvent.click(screen.getByRole("button", { name: "알리오 자료로 채우기" }));
    const dialog = await screen.findByRole("dialog", { name: "알리오 자료로 채우기" });
    expect(await within(dialog).findByTestId("promo-disclosure-fill-reset-pick")).toHaveTextContent(
      "처음 상태로 되돌린 적이 있는 요약문 1건은 자동으로 채우지 않습니다. 아래에서 다시 채울 것을 확인해 고른 것만 채웁니다(고른 0건).",
    );
    expect(within(dialog).queryByTestId("promo-disclosure-fill-pick")).toBeNull(); // 공시 연도 기준 줄은 없다
    expect(within(dialog).queryByText(/공시 연도 기준으로 맞춘/)).toBeNull();
    expect(within(dialog).getByText("되돌린 적 있음 — 골라야 채웁니다")).toBeInTheDocument();
    // 고르는 칸은 되돌린 적 있는 줄에만, 기본은 고르지 않은 상태
    const boxes = within(dialog).getAllByRole("checkbox");
    expect(boxes).toHaveLength(1);
    expect(boxes[0]).not.toBeChecked();
    expect(within(dialog).getByRole("button", { name: "1건 채우기" })).toBeEnabled(); // 되돌린 적 없는 1건만
    await userEvent.click(within(dialog).getByRole("checkbox", { name: /지어낸 되돌린 요약문/ }));
    expect(within(dialog).getByTestId("promo-disclosure-fill-reset-pick")).toHaveTextContent("고른 1건");
    await userEvent.click(within(dialog).getByRole("button", { name: "2건 채우기" }));
    expect(await screen.findByTestId("promo-disclosure-notice")).toHaveTextContent("공개 확인 1건을 켜고 1건을 비공개로 잠갔습니다.");
    const fills = calls.filter((c) => c.url.endsWith("/fill")).map((c) => bodyOf(c));
    expect(fills).toEqual([{ apply: false }, { apply: true, doc_ids: ["alio:x-1"] }]); // 고른 것만 보낸다
    expect(container.textContent).not.toMatch(/alio:/);
  });

  it("되돌린 적 있는 줄만 있고 고르지 않으면 채울 것이 없다", async () => {
    const rows = [row(1, "지어낸 되돌린 요약문", WAS_RESET)];
    const preview: DisclosureFill = {
      ...listOf(rows),
      applied: false,
      fill: { ...COUNTS, matched_open: 1, awaiting_pick: 1 },
      awaiting_reset_pick: 1,
      preview: {
        open: [
          {
            ref: { doc_id: "alio:x-1" },
            needs_pick: true,
            was_reset: true,
            pick_note: "되돌린 적 있음 — 골라야 채웁니다",
            title: "지어낸 되돌린 요약문",
            year: 2024,
            department: "가상연구처",
            action: "고르면 켬",
            alio: { ...ALIO, status: "open", status_label: "공개" },
          },
        ],
        closed: [],
        ambiguous: [],
        truncated: false,
      },
      notice: "새로 채울 요약문이 없습니다. 처음 상태로 되돌린 적이 있어 골라야 채우는 것 1건.",
    };
    open({ "/v1/promo/admin/disclosure/fill": preview, "/v1/promo/admin/disclosure": listOf(rows) });
    await userEvent.click(await screen.findByRole("button", { name: "알리오 자료로 채우기" }));
    const dialog = await screen.findByRole("dialog", { name: "알리오 자료로 채우기" });
    expect(await within(dialog).findByRole("button", { name: "채울 것 없음" })).toBeDisabled();
    await userEvent.click(within(dialog).getByRole("checkbox"));
    expect(within(dialog).getByRole("button", { name: "1건 채우기" })).toBeEnabled();
  });

  it("화면 규칙 — 되돌릴 것이 있는 줄·되돌린 적 있는 수", () => {
    const rows = [row(1, "가", LOCKED), row(2, "나", ADMIN_OFF), row(3, "다", ADMIN_ON), row(4, "라"), row(5, "마", WAS_RESET)];
    expect(rows.map(resettable)).toEqual([true, true, true, false, false]); // 처음 상태(되돌린 적 있음 포함)는 되돌릴 것이 없다
    expect(resetCount(rows)).toBe(1);
    expect(resetCountsLine({ reset_count: 0 })).toBe("");
    expect(resetCountsLine({})).toBe(""); // 옛 응답(칸 없음)
    expect(resetCountsLine({ reset_count: 3 })).toBe("처음 상태로 되돌린 적 있음 3건 — 알리오 자료로 채울 때 골라야 채워집니다");
    // 되돌린 줄을 손으로 켜면(한 건 응답) 되돌린 적 있는 수도 다시 센다
    const next = withRow(listOf(rows), { ...rows[4]!, ...ADMIN_ON, reset: false, reset_at: null });
    expect([next.on_count, next.reset_count]).toEqual([2, 0]);
  });
});
