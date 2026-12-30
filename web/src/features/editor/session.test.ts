/** 저장 줄 세우기 — 언제 보내고, 무엇을 다시 보내고, 언제 멈추는가 (계약 editor.md 4·5절) */
import { ApiError } from "@/api/client";
import type { SaveBody, Saved } from "./api";
import { EditSession, IDLE_MS, LONGEST_MS, OPEN_COMPOSITION_MS } from "./session";
import { savedAs } from "./testing";

type Reply = Saved | Error | Promise<Saved>;
const problem = (status: number, code?: string, extra: object = {}) => new ApiError({ type: "about:blank", title: "오류", status, detail: `까닭 ${status}`, code, ...extra });

function setup(replies: Reply[] = []) {
  const sent: { how: "auto" | "version"; body: SaveBody; keepalive: boolean }[] = [];
  const answer = (how: "auto" | "version") => async (body: SaveBody, opts: { keepalive?: boolean } = {}) => {
    sent.push({ how, body, keepalive: opts.keepalive === true });
    const reply = replies.shift() ?? savedAs({ version: how === "version" ? body.base_version + 1 : body.base_version, rev: body.base_rev + 1 });
    if (reply instanceof Error) throw reply;
    return reply;
  };
  const text = new Map<string, string>();
  const saved: Saved[] = [];
  const s = new EditSession({
    port: { autosave: answer("auto"), version: answer("version") },
    screen: "scr", version: 3, rev: 5, working: false,
    read: (keys) => keys.map((key) => ({ key, blocks: [{ kind: "paragraph", id: key, runs: [{ text: text.get(key) ?? "", bold: false }] }] })),
    onStatus: () => {},
    onSaved: (out) => saved.push(out),
  });
  s.start();
  const write = (key: string, value: string) => {
    text.set(key, value);
    s.touched(key);
  };
  const keys = () => sent.map((x) => x.body.cells.map((c) => c.key));
  return { s, sent, saved, write, keys, replies };
}
const held = () => {
  let release!: (v: Saved) => void;
  return { reply: new Promise<Saved>((r) => (release = r)), release: (v: Saved) => release(v) };
};

beforeEach(() => void vi.useFakeTimers());
afterEach(() => void vi.useRealTimers());
const pass = (ms: number) => vi.advanceTimersByTimeAsync(ms);

describe("자동 저장", () => {
  it("멈춘 뒤 한 번, 바뀐 칸만, 번호를 이어서 보낸다", async () => {
    const { s, sent, write, keys } = setup();
    write("a", "하");
    await pass(IDLE_MS - 1);
    write("a", "하나");
    await pass(IDLE_MS - 1);
    expect(sent).toHaveLength(0);
    await pass(1);
    write("b", "둘");
    await pass(IDLE_MS);
    expect(keys()).toEqual([["a"], ["b"]]);
    expect(sent.map((x) => [x.body.base_version, x.body.base_rev, x.body.seq])).toEqual([[3, 5, 1], [3, 6, 2]]);
    expect(s.status.kind).toBe("auto");
    expect(s.unsent).toBe(false);
    expect(s.unversioned).toBe(true);
  });
  it("쉬지 않고 쳐도 늦지 않게 보낸다", async () => {
    const { sent, write } = setup();
    for (let t = 0; t < LONGEST_MS + 1000; t += 500) {
      write("a", String(t));
      await pass(500);
    }
    expect(sent.length).toBeGreaterThanOrEqual(1);
  });
  it("조합 중에는 미루고, 끝나면 바로, 손을 떼고 오래 두면 조합 중이어도 보낸다", async () => {
    const { s, sent, write } = setup();
    s.setComposing(true);
    write("a", "하");
    await pass(IDLE_MS + 1000);
    expect(sent).toHaveLength(0);
    s.setComposing(false);
    await pass(100);
    expect(sent).toHaveLength(1);
    s.setComposing(true);
    write("a", "한");
    await pass(OPEN_COMPOSITION_MS - 100);
    expect(sent).toHaveLength(1);
    await pass(200);
    expect(sent).toHaveLength(2);
  });
  it("보내는 동안 고친 것은 응답 뒤에 — 요청이 겹치지 않는다", async () => {
    const slow = held();
    const { sent, write, s } = setup([slow.reply]);
    write("a", "처음");
    await pass(IDLE_MS);
    write("a", "나중");
    await pass(IDLE_MS * 4);
    expect(sent).toHaveLength(1);
    expect(s.unsent).toBe(true);
    slow.release(savedAs({ rev: 6 }));
    await pass(IDLE_MS);
    expect(sent).toHaveLength(2);
    expect(JSON.stringify(sent[1]!.body.cells)).toContain("나중");
    expect(sent[1]!.body.base_rev).toBe(6);
  });
});

describe("late — 이 요청으로는 아무것도 저장되지 않았다", () => {
  it("자동 저장이면 받은 번호로 같은 칸을 새 차례로 다시 보낸다", async () => {
    const { sent, write, s } = setup([savedAs({ saved: false, late: true, version: 4, rev: 9 })]);
    write("a", "글");
    await pass(IDLE_MS + 10);
    expect(sent.map((x) => [x.body.base_version, x.body.base_rev, x.body.seq, x.body.cells[0]!.key])).toEqual([[3, 5, 1, "a"], [4, 9, 2, "a"]]);
    expect(s.unsent).toBe(false);
  });
  it("[저장]이면 [저장]으로 다시 — 저장된 것으로 치지 않는다", async () => {
    const { sent, write, s } = setup([savedAs({ saved: false, late: true, version: 3, rev: 9 }), savedAs({ version: 4, rev: 10 })]);
    write("a", "글");
    const out = await s.save();
    expect(sent.map((x) => x.how)).toEqual(["version", "version"]);
    expect(sent[1]!.body.cells[0]!.key).toBe("a");
    expect(out).toEqual({ ok: true, version: 4, created: true });
  });
  it("계속 늦다고 하면 저장됐다고 하지 않는다", async () => {
    const late = () => savedAs({ saved: false, late: true });
    const { write, s } = setup([late(), late(), late()]);
    write("a", "글");
    expect(await s.save()).toEqual({ ok: false });
    expect(s.unsent).toBe(true);
  });
  it("같은 글이라 새 버전이 없는 것은 실패가 아니다", async () => {
    const { write, s } = setup([savedAs({ saved: false, version: 3 })]);
    write("a", "글");
    expect(await s.save()).toEqual({ ok: true, version: 3, created: false });
    expect(s.unversioned).toBe(false);
  });
});

describe("실패", () => {
  it("끊기면 글을 쥔 채 점점 늦춰 다시 보내고, 그 사이 고친 글도 함께 간다", async () => {
    const { sent, write, s } = setup([new TypeError("Failed to fetch"), problem(503, "edit_unavailable")]);
    write("a", "하나");
    await pass(IDLE_MS);
    expect(s.status.kind).toBe("offline");
    write("b", "둘");
    await pass(2_000);
    expect(s.status).toEqual({ kind: "offline", detail: "까닭 503" });
    await pass(4_000);
    expect(sent.map((x) => x.body.cells.map((c) => c.key))).toEqual([["a"], ["a", "b"], ["a", "b"]]);
    expect(s.unsent).toBe(false);
  });
  it.each([
    [problem(409, "edit_conflict", { conflict: { kind: "version", version: 4, rev: 9, by: "ai", cells: [] } }), "conflict"],
    [problem(409, "edit_locked"), "locked"],
    [problem(401), "login"],
    [problem(404), "gone"],
  ])("사람이 골라야 하는 것은 스스로 다시 보내지 않는다 (%s)", async (error, kind) => {
    const { sent, write, s } = setup([error]);
    write("a", "글");
    await pass(IDLE_MS);
    expect(s.status.kind).toBe(kind);
    write("a", "더 쓴 글");
    await pass(120_000);
    expect(sent).toHaveLength(1);
    expect(s.unsent).toBe(true);
    expect([...s.mine]).toEqual(["a"]);
    expect((await s.save()).ok).toBe(false);
    expect(sent).toHaveLength(1);
  });
  it("권한이 없다는 답(403)도 로그인이 풀린 것으로 보고 멈춘다", async () => {
    const { sent, write, s } = setup([problem(403)]);
    write("a", "글");
    await pass(120_000);
    expect([s.status.kind, sent.length]).toEqual(["login", 1]);
  });
  it.each([408, 429, 503])("잠깐의 거절(%i)은 받지 않은 칸이 아니다 — 쉬었다가 스스로 다시 보낸다", async (status) => {
    const { sent, write, s } = setup([problem(status)]);
    write("a", "글");
    await pass(IDLE_MS);
    expect(s.status.kind).toBe("offline");
    await pass(2_000);
    expect(sent).toHaveLength(2);
    expect(s.unsent).toBe(false);
  });
  it("떠나는 중에도 보내 달라는 표시(keepalive)는 브라우저 상한보다 작을 때만 — 넘으면 요청이 통째로 거절된다", async () => {
    const { sent, write } = setup();
    write("a", "가".repeat(19_000)); // 한글 한 글자 3바이트
    await pass(IDLE_MS);
    write("a", "가".repeat(21_000));
    await pass(IDLE_MS);
    expect(sent.map((x) => x.keepalive)).toEqual([true, false]);
  });
  it("다시 로그인하면 이어서 보낸다", async () => {
    const { sent, write, s } = setup([problem(401)]);
    write("a", "글");
    await pass(IDLE_MS);
    expect(await s.resume()).toBe(true);
    expect(sent).toHaveLength(2);
  });
  it("받지 않은 칸 하나가 다른 칸의 저장을 막지 않는다", async () => {
    const { s, sent, write, keys } = setup([problem(422, "edit_rejected"), problem(422, "edit_rejected"), savedAs({ rev: 6 })]);
    write("bad", "너무 긴 글");
    write("good", "글");
    await pass(IDLE_MS + 50);
    expect(keys()).toEqual([["bad", "good"], ["bad"], ["good"]]);
    expect(s.status).toEqual({ kind: "rejected", detail: "까닭 422" });
    await pass(60_000);
    expect(sent).toHaveLength(3); // 고치기 전에는 다시 보내지 않는다
    write("bad", "줄인 글");
    await pass(IDLE_MS);
    expect(keys()[3]).toEqual(["bad"]);
    expect(s.unsent).toBe(false);
  });
  it("한 번에 보내기에 너무 크면(413) 칸마다 자동 저장한 뒤 빈 몸통으로 버전을 만든다", async () => {
    const { s, sent, write, keys } = setup([problem(413, "edit_too_large")]);
    write("a", "긴 글");
    write("b", "긴 글");
    expect(await s.save()).toMatchObject({ ok: true, created: true });
    expect(sent.map((x) => x.how)).toEqual(["version", "auto", "auto", "version"]);
    expect(keys()).toEqual([["a", "b"], ["a"], ["b"], []]);
  });
});

describe("차례와 떠나기", () => {
  it("[저장]은 가는 중인 자동 저장을 기다린다", async () => {
    const slow = held();
    const { s, sent, write } = setup([slow.reply]);
    write("a", "글");
    await pass(IDLE_MS);
    const saving = s.save();
    await pass(10);
    expect(sent).toHaveLength(1);
    slow.release(savedAs({ rev: 6 }));
    expect(await saving).toMatchObject({ ok: true });
    expect(sent.map((x) => x.how)).toEqual(["auto", "version"]);
    expect(sent[1]!.body.base_rev).toBe(6);
  });
  it("[저장]의 답을 기다리는 동안 쓴 글은 남아 새 버전 위에 이어 저장된다", async () => {
    const slow = held();
    const { s, sent, write } = setup([slow.reply]);
    write("a", "글");
    const saving = s.save();
    await pass(10);
    write("a", "글 더");
    slow.release(savedAs({ version: 4, rev: 6 }));
    expect(await saving).toMatchObject({ ok: true });
    expect(s.unsent).toBe(true);
    await pass(IDLE_MS);
    expect(sent.map((x) => x.how)).toEqual(["version", "auto"]);
    expect(sent[1]!.body).toMatchObject({ base_version: 4, base_rev: 6 });
    expect(JSON.stringify(sent[1]!.body.cells)).toContain("글 더");
  });
  it("버리기·되돌리기도 같은 줄에 서고 받은 번호로 이어 간다", async () => {
    const slow = held();
    const { s, write, sent } = setup([slow.reply]);
    write("a", "글");
    await pass(IDLE_MS);
    const seen: object[] = [];
    const work = s.exclusive(async (at) => {
      seen.push(at);
      return { version: 7, rev: 70 };
    });
    await pass(10);
    expect(seen).toEqual([]);
    slow.release(savedAs({ rev: 6 }));
    await work;
    expect(seen).toEqual([{ version: 3, rev: 6 }]);
    write("a", "또");
    await pass(IDLE_MS);
    expect(sent[1]!.body).toMatchObject({ base_version: 7, base_rev: 70 });
  });
  it("읽은 글보다 이 화면의 저장이 앞섰는가(ahead) — 보내는 중이거나, 버전이나 번호가 더 크면", async () => {
    const slow = held();
    const { s, write } = setup([slow.reply]);
    expect([[3, 5], [3, 4], [2, 9], [3, 6], [4, 6]].map(([version, rev]) => s.ahead({ version: version!, rev: rev! }))).toEqual([false, true, true, false, false]);
    write("a", "글");
    await pass(IDLE_MS);
    expect(s.ahead({ version: 9, rev: 9 })).toBe(true); // 가는 중 — 답이 오면 서버가 또 바뀌어 있다
    slow.release(savedAs({ rev: 6 }));
    await pass(0);
    expect([s.ahead({ version: 3, rev: 6 }), s.ahead({ version: 3, rev: 5 })]).toEqual([false, true]);
  });
  it("앞 화면의 저장이 닿은 번호를 이어받는다(catchUp) — 다음 저장이 제 글과 부딪히지 않게", async () => {
    const { s, write, sent } = setup();
    write("a", "글");
    expect(s.catchUp({ version: 3, rev: 9 })).toBe(true);
    expect(s.unversioned).toBe(true);
    await pass(IDLE_MS);
    expect(sent[0]!.body).toMatchObject({ base_version: 3, base_rev: 9 });
    await s.save();
    expect(s.catchUp({ version: 4, rev: 20 })).toBe(true);
    expect(s.unversioned).toBe(true); // 버전으로 저장할 것이 서버에 있다
  });
  it("보내는 중이거나 이미 멈췄으면 이어받지 않는다", async () => {
    const slow = held();
    const { s, write } = setup([slow.reply, problem(409, "edit_conflict")]);
    write("a", "글");
    await pass(IDLE_MS);
    expect(s.catchUp({ version: 3, rev: 9 })).toBe(false);
    slow.release(savedAs({ rev: 6 }));
    await pass(0);
    write("a", "또");
    await pass(IDLE_MS);
    expect(s.status.kind).toBe("conflict");
    expect(s.catchUp({ version: 3, rev: 9 })).toBe(false);
    expect(s.rev).toBe(6);
  });
  it("latest — 이 화면의 저장 뒤로 아무도 쓰지 않았을 때만 참이다", async () => {
    const { s, write } = setup();
    write("a", "글");
    await pass(IDLE_MS); // rev 6
    expect(s.latest({ version: 3, rev: 6 })).toBe(true);
    expect(s.latest({ version: 3, rev: 5 })).toBe(false);
    expect(s.latest({ version: 3, rev: 7 })).toBe(false);
    expect(s.latest({ version: 4, rev: 6 })).toBe(false);
  });
  it("clash — 잡아 둔 자동 저장까지 멈추고 고를 때까지 보내지 않는다. 이미 부딪힌 까닭은 지우지 않는다", async () => {
    const { s, sent, write } = setup([problem(409, "edit_conflict", { conflict: { version: 4, rev: 0, cells: [] } })]);
    write("a", "글");
    s.clash();
    await pass(LONGEST_MS);
    expect(sent).toHaveLength(0);
    expect(s.status).toEqual({ kind: "conflict", conflict: null, detail: "" });
    expect(s.unsent).toBe(true);
    const other = setup([problem(409, "edit_conflict", { conflict: { version: 4, rev: 0, cells: [] } })]);
    other.write("a", "글");
    await pass(IDLE_MS);
    const was = other.s.status;
    expect(was).toMatchObject({ kind: "conflict", conflict: { version: 4 } });
    other.s.clash();
    expect(other.s.status).toBe(was);
  });
  it("화면을 떠나면 앞의 요청이 끝난 뒤 남은 글을 보낸다 — 떠나는 때의 글로", async () => {
    const slow = held();
    const { s, write, sent } = setup([slow.reply]);
    write("a", "처음");
    await pass(IDLE_MS);
    write("a", "마지막");
    const left = s.leave();
    s.stop();
    await pass(10);
    expect(sent).toHaveLength(1);
    slow.release(savedAs({ rev: 6 }));
    expect(await left).toBe(true);
    expect(JSON.stringify(sent[1]!.body.cells)).toContain("마지막");
    expect(sent[1]!.keepalive).toBe(true);
  });
  it("창이 닫히는 중이면 기다리지 않고, 가는 중이던 칸까지 담아 보낸다", async () => {
    const slow = held();
    const { s, write, keys } = setup([slow.reply]);
    write("a", "처음");
    await pass(IDLE_MS);
    write("b", "둘째");
    void s.leave(true);
    await pass(0);
    expect(keys()[1]).toEqual(["a", "b"]);
  });
  it("떠나며 보낸 것이 실패하면 알려 준다", async () => {
    const { s, write } = setup([new TypeError("Failed to fetch")]);
    write("a", "글");
    expect(await s.leave()).toBe(false);
    expect(s.unsent).toBe(true);
  });
});
