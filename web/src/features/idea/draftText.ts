/** 새 제안서(①~③)에 쓰던 글 — 서버에는 없고 이 창에만 있다. 로그아웃하면 지워지므로 그 전에 묻고 복사해 준다 (ADR 0142).
 *  제안서로 만들면 `resetIdea` 가 비우므로 여기 남은 것은 아직 제안서가 아닌 글이다. */
import { FIELD_LABELS } from "@/lib/validation";
import { getIdea } from "./store";

/** 사람이 적은 칸을 "이름 + 글" 로 잇는다. 빈 칸뿐이면 빈 글 */
export function ideaText(): string {
  const { request, quickText, quickTitle, clarifyDraft, photoGroups } = getIdea();
  const fields = { ...request, "budget.account": request.budget?.account, "budget.amount_thousand_krw": request.budget?.amount_thousand_krw } as Record<string, unknown>;
  const rows: [string, unknown][] = [
    ["간편 입력", quickText],
    ["간편 입력 가제", quickTitle],
    ...Object.entries(FIELD_LABELS).map(([key, label]): [string, unknown] => [label, fields[key]]),
    ...Object.entries(clarifyDraft ?? {}),
    ...(photoGroups ?? []).flatMap((g): [string, unknown][] => [["현황 사진 설명", g.caption], ...g.photos.map((p): [string, unknown] => ["현황 사진 이름표", [p.label, p.note].filter(Boolean).join(" · ")])]),
  ];
  return rows
    .map(([label, value]) => [label, String(value ?? "").trim()])
    .filter(([, value]) => value)
    .map(([label, value]) => `${label}\n${value}`)
    .join("\n\n");
}
