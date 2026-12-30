/** 로그아웃하기 전에 쓰던 글을 저장한다 (ADR 0142) — 로그아웃하면 창을 비우므로 말없이 잃지 않게.
 *  글을 쥔 화면은 `useBeforeLogout` 에 저장하는 일을 맡기고, 창을 닫을 때 붙잡는 규칙(beforeunload)이 있으면 그것도 그대로 따른다.
 *  쿠키는 탭이 함께 쓰므로 한 탭의 로그아웃은 모든 탭의 로그아웃이다 — 다른 탭에도 저장하게 하고 답을 기다린다. */
import * as React from "react";
import { ideaText } from "@/features/idea/draftText";
import { hasLeft } from "./leave";
import { followLogin, loginNews, type LoginNews } from "./session";

/** 저장하고, 남김없이 닿았으면 true */
type Save = () => Promise<boolean>;
const saves = new Set<Save>();
const WAIT_MS = 4_000;
/** 열려 있는 다른 탭이 "여기 있다"고 답하는 시간. 잠든 탭은 답하지 않는다 — 깨어날 때 비운다 */
const PRESENT_MS = 250;
const CHANNEL = "rra-before-logout";
type Message = { ask: string; by: string } | { to: string; from: string; ok?: boolean; idea?: boolean } | { news: LoginNews };

export function useBeforeLogout(save: Save): void {
  const now = React.useRef(save);
  React.useLayoutEffect(() => {
    now.current = save;
  });
  React.useEffect(() => {
    const call: Save = () => now.current();
    saves.add(call);
    return () => void saves.delete(call);
  }, []);
}

const tooLong = (ms: number) => new Promise<boolean>((done) => setTimeout(() => done(false), ms));
const newId = () => Math.random().toString(36).slice(2);
/** 이 탭 — 말길은 같은 탭의 다른 채널에도 닿으므로 제 물음에 스스로 답하지 않게 */
const TAB = newId();

/** 이 탭 — 모두 저장했고 붙잡는 화면도 없으면 true. 오래 걸리면 저장하지 못한 것으로 본다 */
async function here(): Promise<boolean> {
  const all = Promise.all([...saves].map((save) => save().catch(() => false))).then((done) => done.every(Boolean));
  return (await Promise.race([all, tooLong(WAIT_MS)])) && window.dispatchEvent(new Event("beforeunload", { cancelable: true }));
}

/** 다른 탭 — 열린 탭이 모두 저장했다고 답하면 true */
export const othersSettled = async (): Promise<boolean> => (await askOthers()).ok;

/** ok = 모두 저장했다. idea = 새 제안서에 쓰던 글이 있는 탭이 있다 */
async function askOthers(): Promise<{ ok: boolean; idea: boolean }> {
  if (typeof BroadcastChannel === "undefined") return { ok: true, idea: false };
  let idea = false;
  const channel = new BroadcastChannel(CHANNEL);
  const ask = newId();
  const waiting = new Map<string, boolean | null>();
  try {
    const all = new Promise<boolean>((done) => {
      let counted = false;
      const look = () => counted && [...waiting.values()].every((x) => x !== null) && done([...waiting.values()].every(Boolean));
      channel.onmessage = ({ data }: MessageEvent<Message>) => {
        if (!("to" in data) || data.to !== ask) return;
        waiting.set(data.from, data.ok ?? null);
        idea ||= data.idea === true;
        look();
      };
      setTimeout(() => {
        counted = true;
        look();
      }, PRESENT_MS);
    });
    channel.postMessage({ ask, by: TAB } satisfies Message);
    const ok = await Promise.race([all, tooLong(PRESENT_MS + WAIT_MS + 500)]);
    return { ok, idea };
  } finally {
    channel.close();
  }
}

type Where = "here" | "elsewhere" | null;
/** 로그아웃하면 잃을 글이 어디에 있는가 — `unsaved` 는 저장하지 못한 글, `idea` 는 새 제안서에 쓰던 글(서버에 없다) */
export interface Leftovers { unsaved: Where; idea: Where }
export async function leftovers(): Promise<Leftovers> {
  const [mine, others] = await Promise.all([here(), askOthers()]);
  return { unsaved: !mine ? "here" : others.ok ? null : "elsewhere", idea: ideaText() ? "here" : others.idea ? "elsewhere" : null };
}

/** 이 탭에서 로그인했다고 다른 탭에 알린다 */
export function tellLogin(): void {
  const news = loginNews();
  if (typeof BroadcastChannel === "undefined" || !news) return;
  const channel = new BroadcastChannel(CHANNEL);
  channel.postMessage({ news } satisfies Message);
  channel.close();
}

/** 다른 탭이 물으면 저장하고 답한다 — 앱이 시작할 때 한 번 */
export function answerOtherTabs(): void {
  if (typeof BroadcastChannel === "undefined") return;
  const channel = new BroadcastChannel(CHANNEL);
  channel.onmessage = ({ data }: MessageEvent<Message>) => {
    if ("news" in data) return followLogin(data.news);
    if (!("ask" in data) || data.by === TAB || hasLeft()) return;
    channel.postMessage({ to: data.ask, from: TAB } satisfies Message);
    void here().then((ok) => channel.postMessage({ to: data.ask, from: TAB, ok, idea: ideaText() !== "" } satisfies Message));
  };
}
