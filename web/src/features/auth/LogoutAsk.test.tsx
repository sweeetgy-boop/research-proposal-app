/** 로그아웃하면 지워질 글을 먼저 묻는다 (ADR 0142) */
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expectNoA11yViolations } from "@/test/utils";
import { resetIdea, updateIdea, updateRequest } from "@/features/idea/store";
import type { ProblemCard } from "@/api/types-problem-card";
import { ideaText } from "@/features/idea/draftText";
import type { Leftovers } from "@/auth/beforeLogout";
import { LogoutAsk } from "./LogoutAsk";

beforeEach(() => resetIdea());

function open(left: Leftovers) {
  const user = userEvent.setup();
  const [leave, stay] = [vi.fn(), vi.fn()];
  const { container } = render(<LogoutAsk left={left} onLeave={leave} onStay={stay} />);
  return { user, leave, stay, container, press: (name: string) => user.click(screen.getByRole("button", { name })) };
}

it("쓰던 글을 칸 이름과 함께 모은다. 빈 칸뿐이거나 제안서로 만든 뒤면 없다", () => {
  expect(ideaText()).toBe("");
  updateRequest({ goal: "  " });
  expect(ideaText()).toBe("");
  updateRequest({ goal: "목표 글", budget: { account: "과목", amount_thousand_krw: 50 } });
  updateIdea({
    quickText: "간편 글",
    clarifyDraft: { "무엇이 급합니까?": "답 글", "빈 답": "" },
    photoGroups: [{ id: "pg0001", kind: "side", caption: "사진 글", section: null, after: null, photos: [{ id: "a", label: "이름", note: "", focus_x: 0, focus_y: 0, width: 1, height: 1 }] }],
  });
  expect(ideaText()).toBe("간편 입력\n간편 글\n\n해결 목표\n목표 글\n\n예산과목\n과목\n\n금액(천원)\n50\n\n무엇이 급합니까?\n답 글\n\n현황 사진 설명\n사진 글\n\n현황 사진 이름표\n이름");
  resetIdea(); // 제안서를 만들면 화면이 부른다
  expect(ideaText()).toBe("");
});

it("'핵심 문제' 카드는 제안자가 고친 줄만 모은다", () => {
  const ai = { value: "x", origin: "ai" };
  const code = (origin: string) => ({ code: "B61", origin });
  const card = { function_ko: { ...ai, origin: "user" }, causes: [ai], contradiction: ai, ipc: [code("ai"), code("user")], science_class: [] };
  updateIdea({ problemCard: card as unknown as ProblemCard, cardLines: { function: "고친 기능", cause: "AI 원인", contradiction: "AI 모순", codes: "고친 분류" } });
  expect(ideaText()).toBe("핵심 문제 — 기능 문장\n고친 기능\n\n핵심 문제 — 분류\n고친 분류");
});

it("복사하고 나간다. 복사가 거절되면 나가지 않고 알린다", async () => {
  updateRequest({ goal: "목표 글" });
  const { user, leave, press, container } = open({ unsaved: null, idea: "here" });
  expect(screen.getByRole("dialog", { name: "새 제안서에 쓰던 글이 있습니다" })).toHaveTextContent("로그아웃하면 이 글은 지워집니다.");
  await expectNoA11yViolations(container);
  const write = vi.spyOn(navigator.clipboard, "writeText").mockRejectedValueOnce(new Error("거절"));
  await press("글 복사하고 로그아웃");
  expect(await screen.findByRole("alert")).toHaveTextContent("복사하지 못해 로그아웃하지 않았습니다");
  expect(leave).not.toHaveBeenCalled();
  await press("글 복사하고 로그아웃");
  expect(write).toHaveBeenLastCalledWith("해결 목표\n목표 글");
  expect(leave).toHaveBeenCalledTimes(1);
  void user;
});

it("지우고 나가거나 취소한다", async () => {
  const { leave, stay, press } = open({ unsaved: null, idea: "here" });
  await press("취소");
  expect([leave.mock.calls.length, stay.mock.calls.length]).toEqual([0, 1]);
  await press("지우고 로그아웃");
  expect(leave).toHaveBeenCalledTimes(1);
});

it.each<[Leftovers, string, RegExp, string[]]>([
  [{ unsaved: "here", idea: "here" }, "저장하지 못한 글이 있습니다", /새 제안서에 쓰던 글도 함께 지워집니다/, ["글 복사하고 로그아웃", "지우고 로그아웃", "취소"]],
  [{ unsaved: "elsewhere", idea: null }, "저장하지 못한 글이 있습니다", /다른 탭에 남은 글입니다/, ["글을 버리고 로그아웃", "머물기"]],
  [{ unsaved: null, idea: "elsewhere" }, "새 제안서에 쓰던 글이 있습니다", /그 탭에서 복사해/, ["지우고 로그아웃", "취소"]],
])("까닭이 둘이어도 창은 하나다 %o", (left, title, body, buttons) => {
  open(left);
  expect(screen.getByRole("dialog", { name: title })).toHaveTextContent(body);
  expect(screen.getAllByRole("dialog")).toHaveLength(1);
  expect(screen.getAllByRole("button").map((b) => b.textContent).filter(Boolean)).toEqual(buttons);
});
