/** 고치던 글을 새 버전 위로 옮긴다 (ADR 0143) */
import type { VersionSection } from "@/api/types";
import { emptyEditState, previewTexts, type EditState, type SentenceState } from "./editModel";
import { editsSince, moveEdits, sameTexts, settle } from "./moveEdits";

const doc = (texts: Record<string, string[]>) =>
  Object.entries(texts).map(([key, list]) => ({ key, sentences: list.map((text, i) => ({ sentence_id: `s:${key}:${i}`, text })) })) as unknown as VersionSection[];
const edits = (more: Partial<EditState>): EditState => ({ ...emptyEditState(), ...more });
const manual = (text: string) => ({ action: "manual" as const, text });
const from = doc({ objective: ["목적 하나.", "목적 둘."], method: ["방법."], title: ["제목"] });
const move = (state: EditState, to: VersionSection[]) => moveEdits(state, from, to, new Map());

it("다른 창이 고치지 않은 칸은 문장 단위 그대로 잇는다", () => {
  const state = edits({ sentences: { "s:method:0": manual("내 방법.") }, sectionText: { title: "내 제목" }, note: "메모" });
  expect(move(state, doc({ objective: ["남의 목적."], method: ["방법."], title: ["제목"] }))).toEqual({ state, left: [] });
});

it("함께 고친 칸은 두 글을 나란히 남기고, 고치던 것에서 뺀다", () => {
  const state = edits({ sentences: { "s:objective:1": manual("내 둘."), "s:method:0": manual("내 방법.") }, sectionText: { title: "내 제목" } });
  const out = move(state, doc({ objective: ["남의 목적."], method: ["방법."], title: ["남의 제목"] }));
  expect(out.left).toEqual([
    { key: "objective", theirs: "남의 목적.", mine: "목적 하나.\n내 둘." },
    { key: "title", theirs: "남의 제목", mine: "내 제목" },
  ]);
  expect(out.state).toEqual(edits({ sentences: { "s:method:0": manual("내 방법.") } }));
});

it("두 창이 같은 글로 고쳤거나 여기서 손대지 않은 칸은 묻지 않는다", () => {
  const out = move(edits({ sentences: { "s:method:0": manual("같은 방법.") } }), doc({ objective: ["남의 목적."], method: ["같은 방법."], title: ["제목"] }));
  expect(out).toEqual({ state: emptyEditState(), left: [] });
  expect(settle({ ...out, base: 3 }).base).toBeNull(); // 고친 것이 남지 않았다
  expect(settle({ ...out, base: 3, left: [{ key: "a", theirs: "", mine: "글" }] }).base).toBe(3);
});

it("글이 같은 버전인지 가린다", () => {
  expect(sameTexts(from, doc({ title: ["제목"], objective: ["목적 하나.", "목적 둘."], method: ["방법."] }))).toBe(true);
  expect(sameTexts(from, doc({ title: ["제목"], objective: ["목적 하나."], method: ["방법."] }))).toBe(false);
  expect(sameTexts(from, from.slice(1))).toBe(false);
});

describe("저장의 답을 기다리는 동안 더 고친 것", () => {
  const since = (sent: EditState, now: EditState) => {
    const to = doc(previewTexts(from, sent, new Map()));
    return { to, rest: editsSince(sent, now, from, to, new Map()) };
  };

  it("쓰던 칸은 같은 자리에 남는다. 저장된 것은 빠진다", () => {
    const sent = edits({ sentences: { "s:objective:0": { ...manual("하나 저장."), inserted: "뒤에 붙임" }, "s:method:0": manual("방법 저장.") }, sectionText: { title: "제목 저장" }, note: "메모", doneAnnotations: ["a"] });
    const now = edits({ ...sent, sentences: { ...sent.sentences, "s:objective:0": { ...manual("하나 저장."), inserted: "뒤에 붙임 더" } }, sectionText: { title: "제목 저장 더 " }, doneAnnotations: ["a", "b"] });
    expect(since(sent, now).rest).toEqual(
      edits({
        sentences: { "s:objective:0": { ...manual("하나 저장."), inserted: "뒤에 붙임 더" }, "s:objective:1": { action: "delete" } },
        sectionText: { title: "제목 저장 더 " },
        doneAnnotations: ["b"],
      }),
    );
    expect(since(sent, sent).rest).toEqual(emptyEditState());
  });

  it("어떻게 고치던 중이어도 저장된 글 위에 얹으면 화면의 글과 같다", () => {
    const one: (SentenceState | undefined)[] = [undefined, manual("가."), manual("나."), { action: "delete" }, { action: "keep", inserted: "다." }, { ...manual("가."), inserted: "라." }, { action: "delete", inserted: "마." }];
    const all = one.flatMap((a) => one.map((b) => ({ ...(a && { "s:objective:0": a }), ...(b && { "s:objective:1": b }) }) as Record<string, SentenceState>));
    const states = [...all.map((sentences) => edits({ sentences })), edits({ sectionText: { objective: "통문 하나.\n통문 둘." } }), edits({ sectionText: { objective: "" } })];
    for (const sent of states)
      for (const now of states) {
        const { to, rest } = since(sent, now);
        expect(previewTexts(to, rest, new Map()), JSON.stringify([sent, now])).toEqual(previewTexts(from, now, new Map()));
      }
  });
});
