/** 제안서 입력을 저장할 때의 소요예산(예산과목·금액) — 산출내역(예상 연구비)의 [저장]이 같은 칸을 바꾼다(ADR 0115).
 *  입력 화면은 요청 전체를 보내므로, 이 화면에서 고치지 않은 칸은 저장 직전에 새로 읽은 값을 실어 보낸다. */
import type { ProposalRequest } from "@/api/types";

type RequestBudget = ProposalRequest["budget"];

const accountOf = (b: RequestBudget) => (b?.account ?? "").trim().replace(/\s+/g, " ");
const amountOf = (b: RequestBudget) => b?.amount_thousand_krw ?? null;

/** shown = 화면이 처음 보여 준 값, mine = 지금 화면의 값, latest = 새로 읽은 값.
 *  고치지 않은 칸은 latest, 고친 칸은 mine. 둘 다 고치지 않았으면 latest 그대로(비어 있으면 null 그대로). */
export function mergeBudget(shown: RequestBudget, mine: RequestBudget, latest: RequestBudget): RequestBudget {
  const accountEdited = accountOf(mine) !== accountOf(shown);
  const amountEdited = amountOf(mine) !== amountOf(shown);
  if (!accountEdited && !amountEdited) return latest;
  return {
    account: (accountEdited ? mine?.account : latest?.account) ?? "",
    amount_thousand_krw: amountEdited ? amountOf(mine) : amountOf(latest),
  };
}

export const sameBudget = (a: RequestBudget, b: RequestBudget): boolean => accountOf(a) === accountOf(b) && amountOf(a) === amountOf(b);
