import * as React from "react";
import { Navigate, useLocation, useNavigate } from "react-router";
import { ShieldAlert, ShieldCheck } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { applyRecommendation, ntisOutcomes } from "@/api/endpoints";
import { applyChoices as recordApply, checkGate, comparisonFlow, differentiateFlow, judgePrecheck, precheckFast, recommendFlow, recommendMore } from "@/api/endpoints-precheck";
import type { PlanField, PlanRecommendation, PrecheckAlert, PrecheckFlowOut, PrecheckOut, PrecheckRequest, SimilarChoiceValue } from "@/api/types";
import type { SearchTermsInput } from "@/api/types-precheck";
import { getIdea, updateIdea, useIdea, withoutCard } from "@/features/idea/store";
import { RelatedResearchList } from "@/features/idea/RelatedResearchList";
import { focusRelatedResearch } from "@/features/idea/relatedResearchFocus";
import { DifferentiationPanel } from "@/features/idea/DifferentiationPanel";
import { NtisInsights } from "@/features/idea/NtisInsights";
import { LiveSearchPanel } from "@/features/live/LiveSearchPanel";
import { SearchTermsBar } from "@/features/precheck/SearchTermsBar";
import { SimilarRowsTable } from "@/features/precheck/SimilarRowsTable";
import { JudgmentNotice } from "@/features/precheck/JudgmentNotice";
import { ComparisonView } from "@/features/precheck/ComparisonView";
import { PlanCards } from "@/features/precheck/PlanCards";
import { isNovel, type AnyRecommendations } from "@/api/types-novel";
import { PlanEditor } from "@/features/precheck/PlanEditor";
import { SummaryBar } from "@/features/precheck/SummaryBar";
import { StepNavBar } from "@/components/StepNavBar";
import { FeaturePanels } from "@/app/FeaturePanels";
import {
  ACK_LABEL,
  GATE_REASON,
  RELEASED_NOTE,
  ackCovers,
  addVersion,
  currentGate,
  gateSignature,
  cardFields,
  choiceCounts,
  choiceList,
  choicesSignature,
  chooseRow,
  effectiveBlocking,
  fullSignature,
  isModeChanged,
  modeMismatch,
  overlapRows,
  planFields,
  planKey,
  referenceSignature,
  released as isReleased,
  toggleReference,
  withDefaults,
  type ChoiceMap,
  type SourceMap,
} from "@/features/precheck/model";
import { NATIONAL_RND } from "@/lib/tiers";
import { useAiCall, useElapsed } from "@/lib/useAiCall";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Checkbox } from "@/components/ui/checkbox";
import { Label } from "@/components/ui/label";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { useToast } from "@/components/ui/toast";
import { Eyebrow } from "@/components/ui/eyebrow";
import { Button } from "@/components/ui/button";
import { PLANS_REGENERATE, PLANS_STALE_NOTE } from "@/lib/labels";

const currentPre = () => getIdea().precheck as unknown as PrecheckFlowOut | null;
/** 갈래 전환 표식 — [더 만들기]·카드 적용이 "선택이 바뀌어 갈래가 다르다" 로 끝났다 (화면 판단 또는 서버 409 code=mode_changed) */
const MODE_CHANGED = Symbol("mode_changed");
export const MODE_CHANGED_NOTE = "선택이 바뀌어 과제안을 다시 받습니다 — 새 갈래의 과제안을 만드는 중입니다.";
const setPre = (next: PrecheckFlowOut, patch: Parameters<typeof updateIdea>[0] = {}) =>
  updateIdea({ precheck: next as unknown as PrecheckOut, similarChoices: getIdea().similarChoices, ...patch });

/** ② 유사과제 확인 (v3, ADR 0039) — 표 먼저(규칙 판정) → AI 판정이 오면 행마다 채움 + 기본 선택을 미리 고름(ADR 0054:
 *  같다·일부 겹침 → [유사함], 다르다 → [관련 없음]) → 과제안은 표가 보이자마자 뒤에서 만든다(서버는 AI 판정을 기다려 근거로 씀). 선택은 [선택 적용] 을 눌러야
 *  비교표·활용 제안·과제안 근거에 반영된다. AI 호출은 모두 시간 제한 없이 "경과 n초 [취소]". */
export default function Precheck() {
  const idea = useIdea();
  const navigate = useNavigate();
  const location = useLocation();
  const qc = useQueryClient();
  const { toast } = useToast();
  const pre = idea.precheck as PrecheckFlowOut | null;
  const choices = idea.similarChoices;
  // 행별 선택의 출처 — 미리 고른 AI 기본 선택(ai_prefill)인지 제안자가 바꾼 값(user)인지. 선택과 함께 서버로 간다 (ADR 0056)
  const sources = idea.choiceSources;
  const applied: ChoiceMap = idea.appliedChoices ?? {};
  const appliedSources: SourceMap = idea.appliedChoiceSources ?? {};
  // ② 관련 연구에서 [차별화에 참고] 로 고른 자료 (ADR 0053) — 판정·차단에는 쓰지 않는다
  const refs = idea.referenceIds;
  const appliedRefs = React.useMemo(() => idea.appliedReferenceIds ?? [], [idea.appliedReferenceIds]);
  const [editing, setEditing] = React.useState(false);
  const [defaultsAdded, setDefaultsAdded] = React.useState({ similar: 0, unrelated: 0 });

  // 문제 정의 카드 (ADR 0065) 는 ② 판정·비교표·활용 제안에 쓰이지 않는다 — 그 요청과 캐시 키에는 카드를 뗀 입력(plain)을 쓰고,
  // 과제안 요청(planReq·runCards)과 다음 단계로 넘기는 입력(next)에만 싣는다
  const problemCard = idea.request.problem_card;
  const plain = React.useMemo(() => withoutCard(idea.request), [idea.request]);
  // 서버로 보내는 입력 = 입력 + 가제(간편 입력 가제가 있으면) + 행별 선택 + 참고 논문
  const base = React.useMemo(
    () => ({ ...plain, title_hint: plain.title_hint || idea.quickTitle || "" }),
    [plain, idea.quickTitle],
  );
  const req: PrecheckRequest = React.useMemo(
    () => ({ ...base, similar_choices: choiceList(choices, sources), reference_ids: refs }),
    [base, choices, sources, refs],
  );
  // [선택 적용] 한 선택 — 비교표·활용 제안은 이 입력으로
  const appliedReq: PrecheckRequest = React.useMemo(
    () => ({ ...base, similar_choices: choiceList(applied, appliedSources), reference_ids: appliedRefs }),
    [base, applied, appliedSources, appliedRefs],
  );
  // 과제안(다시 만들기·더 만들기) = 적용한 [유사함] 선택 + 지금 고른 참고 논문 — "참고 논문을 골라 [과제안 다시 만들기]" (ADR 0053)
  const planReq: PrecheckRequest = React.useMemo(
    () => ({ ...appliedReq, reference_ids: refs, ...(problemCard ? { problem_card: problemCard } : {}) }),
    [appliedReq, refs, problemCard],
  );
  const original = idea.originalPlan ?? planFields(idea.request);

  React.useEffect(() => {
    if (pre && !idea.originalPlan) {
      updateIdea({
        originalPlan: planFields(idea.request),
        planSig: choicesSignature(choices),
        planRefSig: referenceSignature(refs),
        similarChoices: choices,
        request: { ...idea.request, idea_versions: addVersion(undefined, "original", planFields(idea.request)) },
      });
    }
  }, [pre, idea.originalPlan, idea.request, choices, refs]);

  // ── 검색어 고치기 (ADR 0082) — [다시 검색] 은 유사과제 목록과 실시간 검색을 다시 돌린다. 겹치는 과제 확인(차단)은 서버가
  //    검색어와 무관하게 제안 내용으로 판정한다. 고친 검색어는 입력(request.search_terms)에 넣어 두어 단계를 오가거나 새로 고쳐도
  //    남고, 선행연구 브리핑·보강 질문·초안 생성 요청에도 실린다 ──
  const research = useAiCall((r: PrecheckRequest, signal: AbortSignal) => precheckFast(r, signal));
  const searchWith = async (terms: SearchTermsInput | null) => {
    const before = getIdea().request as PrecheckRequest;
    const nextRequest = { ...before } as PrecheckRequest;
    if (terms) nextRequest.search_terms = terms;
    else delete nextRequest.search_terms;
    const plainNext = withoutCard(nextRequest);
    const out = await research.run({
      ...plainNext,
      title_hint: plainNext.title_hint || getIdea().quickTitle || "",
      similar_choices: choiceList(getIdea().similarChoices, getIdea().choiceSources),
      reference_ids: getIdea().referenceIds,
    });
    const cur = currentPre();
    if (!out?.alerts || !cur) return; // 실패·취소 — 화면과 검색어는 그대로
    // 표·관련 연구·실시간 검색만 바꾼다. 받아 둔 과제안·활용 제안은 그대로 (근거가 달라졌으면 [과제안 다시 만들기])
    setPre(
      { ...cur, ...out, recommendations: cur.recommendations, differentiation: cur.differentiation },
      { request: nextRequest as typeof before, comparison: null, brief: null },
    );
    toast(terms ? "고친 검색어로 다시 검색했습니다." : "처음 검색어로 되돌렸습니다.", "success");
  };

  // ── AI 같음 판정 (표 먼저 뒤) ──
  const judge = useAiCall((args: { r: PrecheckRequest; retry: boolean }, signal: AbortSignal) => judgePrecheck(args.r, args.retry, signal));
  const runJudge = async (retry: boolean) => {
    const out = await judge.run({ r: req, retry });
    const cur = currentPre();
    if (!out?.alerts || !cur) return;
    // 판정 응답에는 실시간 검색 표시가 없다 — 표 먼저 응답의 live 를 이어받는다
    const live = new Set(cur.alerts.filter((a) => a.live).map((a) => a.doc_id));
    const alerts = out.alerts.map((a) => (live.has(a.doc_id) ? { ...a, live: true } : a));
    const now = getIdea();
    const { map, sources: nextSources, addedSimilar, addedUnrelated } = withDefaults(now.similarChoices, out.default_choices, alerts, now.choiceSources);
    setDefaultsAdded({ similar: addedSimilar, unrelated: addedUnrelated });
    setPre(
      {
        ...cur,
        alerts,
        judgment: out.judgment,
        default_choices: out.default_choices,
        core_keywords: out.core_keywords ?? cur.core_keywords,
        blocking: effectiveBlocking(alerts, map),
      },
      { similarChoices: map, choiceSources: nextSources },
    );
    if (retry) toast(out.judgment?.retry_available ? "AI 판정이 다시 실패했습니다 — 규칙 기준을 유지합니다." : "AI 판정을 다시 받았습니다.", out.judgment?.retry_available ? "error" : "success");
  };

  // ── 차별화 과제안 (표가 보이자마자 뒤에서) ──
  const cards = useAiCall((r: PrecheckRequest, signal: AbortSignal) => recommendFlow(r, signal));
  const runCards = async (r: PrecheckRequest, used: ChoiceMap) => {
    // 과제안은 지금의 문제 정의 카드로 만든다(있을 때만) — 받으면 "문제 정의가 바뀌었습니다" 표시를 지운다
    const card = getIdea().request.problem_card;
    const out = await cards.run(card ? { ...r, problem_card: card } : r);
    const cur = currentPre();
    if (!out || !cur) return;
    setPre({ ...cur, recommendations: out.recommendations }, {
      plansStale: false,
      recommendationId: out.recommendations?.id ?? null,
      recommendationIndex: null,
      // 서버가 실제로 쓴 선택(기본 선택 포함)의 갈래 + 서명. AI 판정이 아직 화면에 없으면 모름(null) — [선택 적용] 이 다시 받는다
      planSig: cur.judgment?.status === "pending" ? null : planKey(used, cur.default_choices, cur.alerts),
      planRefSig: referenceSignature(r.reference_ids),
    });
  };
  // 갈래 전환(2026-11-09 레인 B): 선택이 바뀌어 서버가 고를 갈래(novel ↔ 차별화)가 지금 카드와 다르면 [더 만들기]·카드 적용 대신
  // 과제안을 새로 받는다 — 화면이 먼저 알아채고(modeMismatch), 못 알아챘으면 서버 409 code=mode_changed 를 같은 길로 보낸다
  const switchBranch = async () => {
    toast(MODE_CHANGED_NOTE, "info");
    await runCards(planReq, applied);
  };
  const more = useAiCall(async (args: { r: PrecheckRequest; id: string }, signal: AbortSignal) => {
    try {
      return await recommendMore(args.r, args.id, signal);
    } catch (e) {
      if (isModeChanged(e)) return MODE_CHANGED;
      throw e;
    }
  });
  const runMore = async () => {
    const id = pre?.recommendations?.id;
    if (!id || !pre) return;
    if (modeMismatch(pre.recommendations, applied, pre.default_choices, pre.alerts)) return void switchBranch();
    const before = pre.recommendations?.recommendations.length ?? 0;
    const out = await more.run({ r: planReq, id });
    if (out === MODE_CHANGED) return void switchBranch();
    const cur = currentPre();
    if (!out?.recommendations || !cur) return;
    setPre({ ...cur, recommendations: out.recommendations });
    const added = out.recommendations.added ?? 0;
    if (added > 0) {
      toast(`차별화 과제안 ${added}건을 더 만들었습니다.`, "success");
      window.requestAnimationFrame(() => document.getElementById(`rec-${before}`)?.scrollIntoView?.({ behavior: "smooth", block: "center" }));
    } else {
      toast(out.recommendations.added_reason ?? "새 과제안을 만들지 못했습니다 — 다시 시도하십시오.", "error");
    }
  };

  // 화면에 처음 들어오면(새 확인 결과) AI 판정과 과제안을 바로 시작한다
  const started = React.useRef(false);
  React.useEffect(() => {
    if (!pre || started.current) return;
    started.current = true;
    if (pre.judgment?.status === "pending") void runJudge(false);
    if (!pre.recommendations) void runCards({ ...planReq }, applied);
  }, [pre]);

  // ── 차별성 비교표 — [선택 적용] 한 [유사함] 행만 ──
  const cmpKey = ["comparison-flow", appliedReq] as const;
  const cmp = useQuery({
    queryKey: cmpKey,
    queryFn: ({ signal }) => comparisonFlow(appliedReq, signal),
    enabled: !!pre,
    staleTime: Infinity,
    retry: false,
  });
  const cmpFetching = cmp.fetchStatus === "fetching";
  const cmpElapsed = useElapsed(cmpFetching);
  const hasNtis = !!pre?.alerts.some((a) => a.tier === NATIONAL_RND);
  const ntis = useQuery({
    queryKey: ["ntis-outcomes", plain],
    queryFn: () => ntisOutcomes(plain),
    enabled: !!pre && hasNtis && !cmpFetching,
    staleTime: Infinity,
    retry: false,
  });

  // ── 활용·차별화 제안 — [선택 적용] 한 [유사함] 행만 ──
  const diff = useAiCall((r: PrecheckRequest, signal: AbortSignal) => differentiateFlow(r, signal));
  const runDifferentiate = async (r: PrecheckRequest) => {
    const out = await diff.run(r);
    const cur = currentPre();
    if (!out || !cur) return;
    const d = out.differentiation;
    setPre({ ...cur, differentiation: d }, {
      differentiationTransfer:
        d && d.items.length
          ? {
              provider: d.provider,
              model: d.model,
              fallback_local: d.fallback_local,
              public_doc_ids: d.transfer.public_doc_ids,
              internal_doc_ids: d.transfer.internal_doc_ids,
              excluded_doc_ids: d.transfer.excluded_doc_ids,
              calls: d.transfer.calls,
              items: d.items.length,
              discarded: d.discarded.length,
              skipped_reason: d.skipped_reason,
            }
          : null,
    });
  };

  const pickM = useMutation({
    mutationFn: async (card: PlanRecommendation): Promise<PlanRecommendation | typeof MODE_CHANGED> => {
      const rid = pre?.recommendations?.id;
      if (pre && modeMismatch(pre.recommendations, applied, pre.default_choices, pre.alerts)) return MODE_CHANGED;
      try {
        if (rid) await applyRecommendation(rid, card.index, planReq); // 서버 미리보기 확인(세션 유효성·갈래) — 칸은 카드 그대로
      } catch (e) {
        if (isModeChanged(e)) return MODE_CHANGED;
        throw e;
      }
      return card;
    },
    onSuccess: (card) => {
      if (card === MODE_CHANGED) return void switchBranch();
      const fields = cardFields(card, idea.request);
      updateIdea({
        request: { ...idea.request, ...fields, idea_versions: addVersion(idea.request.idea_versions, "card", fields, card.index) },
        recommendationIndex: card.index,
        planSource: "card",
        similarChoices: choices,
      });
      setEditing(false);
      toast(`과제안 ${card.index + 1}번을 입력에 반영했습니다. 비교표의 제안 과제 칸도 바뀝니다.`, "success");
    },
  });

  // 서버에 "이 입력으로 생성하면 막히는 과제가 있는가" 를 묻는다 — 생성 요청(POST /v1/runs)과 같은 판정, LLM 없음.
  // 과제안을 골라 입력이 바뀌었거나 판정을 받은 지 오래됐으면 표와 다를 수 있다
  const gate = useMutation({ mutationFn: (r: PrecheckRequest) => checkGate(r) });
  const gateBox = React.useRef<HTMLDivElement>(null);
  function showGateBox() {
    window.requestAnimationFrame(() => {
      gateBox.current?.scrollIntoView?.({ behavior: "smooth", block: "center" });
      document.getElementById("ack")?.focus?.();
    });
  }
  // ③ 에서 "겹치는 기존 과제가 있습니다" 로 돌아왔을 때 — 들어오자마자 다시 확인해 어떤 과제인지 보인다
  const rechecked = React.useRef(false);
  React.useEffect(() => {
    if (!pre || rechecked.current || !(location.state as { recheck?: boolean } | null)?.recheck) return;
    rechecked.current = true;
    void askGate().then((rows) => {
      if (rows.length > 0) showGateBox();
    });
  }, []);

  if (!pre) return <Navigate to="/new" replace />;

  // 과제안 갈래 (ADR 0057) — mode 가 없으면 differentiate. novel 은 더 만들기·카드 적용이 없고 과제명만 가제 칸에 넣는다
  const planRec: AnyRecommendations | undefined = pre.recommendations;
  const novelMode = isNovel(planRec);
  const applyNovelTitle = (title: string) => {
    const now = getIdea();
    updateIdea({
      request: {
        ...now.request,
        title_hint: title,
        idea_versions: addVersion(now.request.idea_versions, "edited", { title_hint: title }),
      },
      planSource: "edited",
      recommendationIndex: null,
      similarChoices: now.similarChoices,
    });
    toast("과제명을 가제 칸에 넣었습니다 — 고칠 수 있습니다.", "success");
  };
  const editNovelTitle = (title: string) => {
    const now = getIdea();
    updateIdea({ request: { ...now.request, title_hint: title }, similarChoices: now.similarChoices });
  };

  // 확인이 필요한 과제 = 표의 차단 행 + [다음] 때 서버가 알려 준 과제(과제안을 골라 입력이 바뀐 뒤 걸리는 과제 포함).
  // 서버 확인 결과는 그 입력의 것일 때만 쓴다 — 입력을 바꾸면 숨고, 같은 입력으로 돌아오면 다시 보인다
  const gateRows = overlapRows(pre.alerts, choices, currentGate(idea));
  const blocking = gateRows.length > 0;
  const released = isReleased(pre.alerts, choices) && !blocking;
  const acked = ackCovers(idea.ackIds, gateRows);
  const gateOk = !blocking || acked;
  const counts = choiceCounts(pre.alerts, choices);
  // [선택 적용] 전에는 서버가 선택 없는 행에 AI 기본 선택을 쓴다 (ADR 0054) — 활용 제안 버튼도 같은 건수로
  const appliedCounts = choiceCounts(pre.alerts, idea.appliedChoices ?? withDefaults({}, pre.default_choices, pre.alerts).map);
  // '선택이 바뀌었습니다' — [유사함]/[관련 없음] 이나 참고 논문이 마지막 [선택 적용] 과 다르면
  const choicesStale = fullSignature(choices) !== fullSignature(applied) || referenceSignature(refs) !== referenceSignature(appliedRefs);
  const planStale = idea.planSig !== null && idea.planSig !== planKey(applied, pre.default_choices, pre.alerts) && !cards.pending;
  const planRefsStale = idea.planSig !== null && (idea.planRefSig ?? "") !== referenceSignature(refs) && !cards.pending;

  const choose = (docId: string, value: SimilarChoiceValue | null) => {
    // 묶음 행의 구성원 선택 정리·지우면 AI 기본 선택으로·출처(user / ai_prefill)는 chooseRow 한 곳 (ADR 0054·0056)
    const row = pre.alerts.find((a) => a.doc_id === docId);
    const next = chooseRow(choices, sources, row, docId, value, pre.default_choices);
    updateIdea({
      similarChoices: next.map,
      choiceSources: next.sources,
      precheck: { ...pre, blocking: effectiveBlocking(pre.alerts, next.map) } as unknown as PrecheckOut,
    });
  };

  const toggleRef = (docId: string, on: boolean) => {
    updateIdea({ referenceIds: toggleReference(getIdea().referenceIds, docId, on), similarChoices: getIdea().similarChoices });
  };

  // [선택 적용] — 비교표·활용 제안·과제안 근거를 지금 선택(+ 참고 논문)으로 다시 만든다
  const applyChoices = () => {
    const now = { ...choices };
    const nowSources = { ...sources };
    const nowRefs = [...refs];
    const r: PrecheckRequest = { ...base, similar_choices: choiceList(now, nowSources), reference_ids: nowRefs };
    updateIdea({ appliedChoices: now, appliedChoiceSources: nowSources, appliedReferenceIds: nowRefs, similarChoices: now, differentiationTransfer: null });
    // 선택 기록 — [선택 적용] 한 번에 한 요청(event=apply, 출처 포함). 기록 실패는 화면을 막지 않는다 (ADR 0056 후속)
    void recordApply(r).catch(() => undefined);
    const sim = choiceCounts(pre.alerts, now).similar;
    // 유사함 0건이어도 참고 논문이 있으면 활용 제안을 받는다 (ADR 0053)
    if (sim > 0 || nowRefs.length > 0) void runDifferentiate(r);
    else {
      diff.cancel();
      const cur = currentPre();
      if (cur) setPre({ ...cur, differentiation: undefined });
    }
    // 갈래(novel ↔ 차별화)나 [유사함] 집합이 바뀌었으면 과제안을 새 갈래로 다시 받는다 (버튼 한 번 — 2026-11-09 레인 B)
    const plansChanged =
      planKey(now, pre.default_choices, pre.alerts) !== idea.planSig || referenceSignature(nowRefs) !== (idea.planRefSig ?? "");
    if (plansChanged || !pre.recommendations) void runCards(r, now);
    toast("선택을 적용했습니다 — 비교표를 다시 만듭니다.", "success");
  };

  const keepOriginal = () => {
    updateIdea({
      request: { ...idea.request, ...original, idea_versions: addVersion(idea.request.idea_versions, "original", original) },
      recommendationIndex: null,
      planSource: "original",
      similarChoices: choices,
    });
    setEditing(false);
    toast("원래 아이디어로 진행합니다.", "success");
    void goNext();
  };

  const confirmEdit = (fields: Record<PlanField, string>) => {
    updateIdea({
      request: { ...idea.request, ...fields, idea_versions: addVersion(idea.request.idea_versions, "edited", fields) },
      recommendationIndex: null,
      planSource: "edited",
      similarChoices: choices,
    });
    setEditing(false);
    toast("고친 과제안을 입력에 반영했습니다.", "success");
  };

  // 다음 단계로 가져갈 입력 — 지금 저장된 상태에서 만든다(과제안을 방금 바꿨어도 그 값으로)
  function liveReq(): PrecheckRequest {
    const now = getIdea();
    const plainNow = withoutCard(now.request);
    return {
      ...plainNow,
      title_hint: plainNow.title_hint || now.quickTitle || "",
      similar_choices: choiceList(now.similarChoices, now.choiceSources),
      reference_ids: now.referenceIds,
    };
  }

  async function askGate(): Promise<PrecheckAlert[]> {
    let rows: PrecheckAlert[] | null = currentGate(getIdea());
    try {
      const r = liveReq();
      const out = await gate.mutateAsync(r);
      rows = (out.alerts ?? []).filter((a) => a.blocking);
      updateIdea({ gateAlerts: rows, gateSig: gateSignature(r), similarChoices: getIdea().similarChoices });
    } catch {
      /* 확인하지 못했다 — 생성 요청 때 서버가 다시 보고, 막히면 ③ 이 이 단계로 돌려보낸다 */
    }
    const now = getIdea();
    return overlapRows(pre!.alerts, now.similarChoices, rows);
  }

  async function goNext() {
    const rows = await askGate();
    if (rows.length > 0 && !ackCovers(getIdea().ackIds, rows)) {
      toast("겹치는 기존 과제가 있습니다 — 어떤 과제인지 확인하고 확인란에 표시해 주세요.", "info");
      showGateBox();
      return;
    }
    // 차단 해제(모든 차단 행 [관련 없음])면 ③ 화면 게이트도 풀리게 precheck.blocking 을 맞춘다
    // liveReq 는 카드를 뗀 입력이라 여기서 다시 싣는다 — 보강 질문·초안 생성이 카드를 받는다
    const r = liveReq();
    const card = getIdea().request.problem_card;
    updateIdea({
      precheck: { ...pre!, blocking: rows.length > 0 } as unknown as PrecheckOut,
      similarChoices: getIdea().similarChoices,
      acknowledged: rows.length > 0,
      request: card ? { ...r, problem_card: card } : r,
    });
    navigate("/new/brief");
  }

  const toggleAck = (on: boolean) => {
    const ids = gateRows.flatMap((a) => [a.doc_id, ...(a.merged_ids ?? [])]);
    const kept = (idea.ackIds ?? []).filter((id) => !ids.includes(id));
    updateIdea({ ackIds: on ? [...kept, ...ids] : kept, acknowledged: on, similarChoices: choices });
  };

  return (
    <div className="space-y-8">
      <div>
        <Eyebrow className="mb-1">Step 02 · Similar projects</Eyebrow>
        <h1 className="text-2xl font-bold tracking-tight">② 유사과제 확인</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          관련도와 아이디어 핵심 키워드로 찾은 기존 과제(사내 기록·알리오·NTIS 과제·발주 용역)입니다. 표를 먼저 보이고 AI 판정이 오면 행마다 채웁니다. AI 가
          '같다'·'일부 겹침' 으로 본 행은 [유사함], '다르다' 로 본 행은 [관련 없음] 으로 미리 고릅니다. 행마다 [유사함]·[관련 없음] 을 확인·변경한 뒤
          [선택 적용] 을 누르면 비교표·활용 제안·차별화 과제안에 [유사함] 과제만 쓰입니다. 제목은 수집 자료의 텍스트입니다.
        </p>
      </div>

      {blocking && (
        <div ref={gateBox} data-testid="overlap-gate">
          {/* 확인 전: 경고(넘어갈 수 없음) / 확인 뒤: 확인 완료 상태로 계속 보인다 — 어떤 과제를 확인했는지 남는다 */}
          <Alert variant={acked ? "info" : "destructive"} role={acked ? "status" : "alert"} data-state={acked ? "confirmed" : "pending"}>
            {acked ? <ShieldCheck aria-hidden="true" /> : <ShieldAlert aria-hidden="true" />}
            <div className="flex-1 space-y-3">
              <div>
                <AlertTitle>{acked ? `겹치는 기존 과제 ${gateRows.length}건 — 확인했습니다` : "겹치는 기존 과제가 있습니다 — 확인이 필요합니다"}</AlertTitle>
                <AlertDescription>
                  {acked
                    ? "아래 과제와 겹치는 점을 확인했고, 차별화해서 진행합니다. 표시를 풀면 다시 확인해야 다음 단계로 넘어갑니다."
                    : "아래 과제와 대상·문제·방법이 겹칩니다. 그대로 제출하면 심사에서 중복으로 걸릴 수 있습니다. 실제로 관련 없는 과제면 표의 그 행에서 [관련 없음] 을 고르십시오. 겹치는 점을 알고 차별화해서 진행하려면 확인란에 표시하십시오 — 표시해야 다음 단계로 넘어갑니다."}
                </AlertDescription>
              </div>
              <ul className="list-disc space-y-1 pl-5 text-sm" aria-label="겹치는 기존 과제">
                {gateRows.map((a) => (
                  <li key={a.doc_id}>
                    <UntrustedText text={a.title} />
                    {(a.tier_label || a.source_label) && <span className="ml-1 text-muted-foreground">· {a.tier_label ?? a.source_label}</span>}
                  </li>
                ))}
              </ul>
              <div className="flex items-center gap-2">
                <Checkbox id="ack" checked={acked} onChange={(e) => toggleAck(e.target.checked)} />
                <Label htmlFor="ack">{ACK_LABEL}</Label>
              </div>
            </div>
          </Alert>
        </div>
      )}
      {released && (
        <Alert role="status">
          <ShieldCheck aria-hidden="true" />
          <AlertDescription>{RELEASED_NOTE}</AlertDescription>
        </Alert>
      )}

      {pre.search_terms && (pre.search_terms.edited || pre.search_terms.ko.length + pre.search_terms.en.length > 0) ? (
        <div className="space-y-2">
          <SearchTermsBar
            view={pre.search_terms}
            pending={research.pending}
            elapsed={research.elapsed}
            onCancel={research.cancel}
            onSearch={(terms) => void searchWith(terms)}
            onReset={() => void searchWith(null)}
          />
          <ProblemBanner error={research.error} />
        </div>
      ) : null}

      <section className="space-y-3">
        <h2 className="text-lg font-semibold">
          유사과제 {pre.alerts.length}건 <span className="text-sm font-normal text-muted-foreground">· 유사함 {counts.similar}건</span>
        </h2>
        <JudgmentNotice
          judgment={pre.judgment}
          coreKeywords={pre.core_keywords}
          onRetry={() => void runJudge(pre.judgment?.status !== "pending")}
          retrying={judge.pending}
          elapsed={judge.elapsed}
          onCancel={judge.cancel}
          cancelled={judge.cancelled}
          defaultsAdded={defaultsAdded}
        />
        <ProblemBanner error={judge.error} />
        <SimilarRowsTable alerts={pre.alerts} choices={choices} onChoose={choose} judging={judge.pending} />
      </section>

      {pre.related_research ? <RelatedResearchList items={pre.related_research} selected={refs} onToggle={toggleRef} /> : null}
      {pre.live_search ? <LiveSearchPanel live={pre.live_search} /> : null}
      {hasNtis ? <NtisInsights data={ntis.data} loading={ntis.isPending} unavailable={!!ntis.error} /> : null}

      <div className="space-y-2">
        <AiWaiting pending={cmpFetching} elapsed={cmpElapsed} onCancel={() => void qc.cancelQueries({ queryKey: cmpKey })} what="비교표 만들기" />
        <ComparisonView data={cmp.data?.comparison} loading={cmp.isPending && cmpFetching} error={cmp.error} onRetry={() => cmp.refetch()} />
      </div>

      <div className="space-y-2">
        <AiWaiting pending={diff.pending} elapsed={diff.elapsed} onCancel={diff.cancel} what="활용·차별화 제안" />
        <AiCancelledNote show={diff.cancelled && !diff.pending} />
        <ProblemBanner error={diff.error} />
        <DifferentiationPanel
          diff={pre.differentiation}
          loading={diff.pending}
          onRequest={() => void runDifferentiate(appliedReq)}
          picked={idea.request.differentiation ?? ""}
          similarCount={appliedCounts.similar}
          referenceCount={appliedRefs.length}
          onPick={(text) => {
            updateIdea({ request: { ...idea.request, differentiation: text }, similarChoices: choices });
            toast("차별화 방향을 입력에 반영했습니다.", "success");
          }}
        />
      </div>

      <ProblemBanner error={cards.error ?? more.error ?? pickM.error} />
      {/* 문제 정의 카드를 고친 뒤 (ADR 0065) — 알리기만 하고 자동으로 다시 만들지 않는다 */}
      {idea.plansStale && pre.recommendations && !cards.pending && (
        <div role="status" className="flex flex-wrap items-center gap-2 rounded-md border border-warning/30 bg-apricot p-2 text-sm text-apricot-foreground" data-testid="plans-stale-note">
          <span>{PLANS_STALE_NOTE}</span>
          <Button size="sm" variant="outline" onClick={() => void runCards(planReq, applied)}>
            {PLANS_REGENERATE}
          </Button>
        </div>
      )}
      <PlanCards
        rec={pre.recommendations}
        waiting={{ pending: cards.pending, elapsed: cards.elapsed, cancelled: cards.cancelled, onCancel: cards.cancel }}
        chosenIndex={idea.recommendationIndex}
        stale={planStale}
        refsStale={planRefsStale}
        referenceCount={refs.length}
        onFindReferences={pre.related_research?.length ? focusRelatedResearch : undefined}
        onPick={(card) => pickM.mutate(card)}
        onKeepOriginal={keepOriginal}
        onWrite={() => setEditing(true)}
        onRegenerate={() => void runCards(planReq, applied)}
        novelTitle={{ titleHint: idea.request.title_hint ?? "", onUseTitle: applyNovelTitle, onTitleHintChange: editNovelTitle }}
      />
      {editing && (
        <PlanEditor request={req} initial={planFields(idea.request)} original={original} onConfirm={confirmEdit} onCancel={() => setEditing(false)} />
      )}

      <SummaryBar
        similar={counts.similar}
        unrelated={counts.unrelated}
        stale={choicesStale}
        references={refs.length}
        applied={idea.appliedChoices !== null}
        applying={false}
        onApply={applyChoices}
        onMore={() => void runMore()}
        moreDisabled={!pre.recommendations?.id || cards.pending}
        morePending={more.pending}
        moreElapsed={more.elapsed}
        onCancelMore={more.cancel}
        showMore={!novelMode}
      />
      <FeaturePanels slot="precheck" props={{ idea: base }} />
      {/* 레인 D 항목 22: 아래 이동 막대 — ② 게이트(차단 행을 고르기 전에는 다음으로 못 간다)를 막대에 넣는다 */}
      <StepNavBar
        prev={{ label: "이전 단계: 아이디어 입력", to: "/new" }}
        next={{ label: "다음: 선행연구 브리핑", onClick: () => void goNext(), busy: gate.isPending, reason: gateOk ? null : GATE_REASON }}
      />
    </div>
  );
}
