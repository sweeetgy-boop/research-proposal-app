/** 새 제안서(①~③)에 쓰던 글 — 서버에는 없고 이 창에만 있다. 로그아웃하면 지워지므로 그 전에 묻고 복사해 준다 (ADR 0142).
 *  제안서로 만들면 `resetIdea` 가 비우므로 여기 남은 것은 아직 제안서가 아닌 글이다. */
import type { ProblemCard } from "@/api/types-problem-card";
import { FIELD_LABELS } from "@/lib/validation";
import { CARD_LINE_LABELS } from "@/lib/labels";
import { CARD_LINE_KEYS, lineByUser, type CardLineKey } from "./ProblemCardModel";
import { getIdea } from "./store";

/** '핵심 문제' 카드는 AI 가 쓴 글이라 제안자가 고친 줄만 — 분류는 하나라도 더했으면 */
const written = (card: ProblemCard, key: CardLineKey) => lineByUser(card, key) || (key === "codes" && [...card.ipc, ...card.science_class].some((c) => c.origin === "user"));

/** 사람이 적은 칸을 "이름 + 글" 로 잇는다. 빈 칸뿐이면 빈 글 */
export function ideaText(): string {
  const { request, quickText, quickTitle, clarifyDraft, photoGroups, problemCard, cardLines } = getIdea();
  const fields = { ...request, "budget.account": request.budget?.account, "budget.amount_thousand_krw": request.budget?.amount_thousand_krw } as Record<string, unknown>;
  const rows: [string, unknown][] = [
    ["간편 입력", quickText],
    ["간편 입력 가제", quickTitle],
    ...Object.entries(FIELD_LABELS).map(([key, label]): [string, unknown] => [label, fields[key]]),
    ...Object.entries(clarifyDraft ?? {}),
    ...CARD_LINE_KEYS.filter((key) => problemCard && written(problemCard, key)).map((key): [string, unknown] => [`핵심 문제 — ${CARD_LINE_LABELS[key]}`, cardLines?.[key]]),
    ...(photoGroups ?? []).flatMap((g): [string, unknown][] => [["현황 사진 설명", g.caption], ...g.photos.map((p): [string, unknown] => ["현황 사진 이름표", [p.label, p.note].filter(Boolean).join(" · ")])]),
  ];
  return rows
    .map(([label, value]) => [label, String(value ?? "").trim()])
    .filter(([, value]) => value)
    .map(([label, value]) => `${label}\n${value}`)
    .join("\n\n");
}
