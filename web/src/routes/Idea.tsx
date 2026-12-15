import * as React from "react";
import { useNavigate } from "react-router";
import { BookMarked } from "lucide-react";
import { IdeaForm } from "@/features/idea/IdeaForm";
import { QuickInput } from "@/features/idea/QuickInput";
import { POLICY_LATER_NOTE, PolicyPickDialog } from "@/features/idea/PolicyPickDialog";
import { getIdea, resetIdea, updateIdea, updateRequest, useIdea, withoutCard } from "@/features/idea/store";
import { ProblemCard, ProblemCardPending } from "@/features/idea/ProblemCard";
import { applyCardEdit, usableCard, useProblemDiagnosis } from "@/features/idea/ProblemCardDiagnosis";
import { CARD_INPUT_CHANGED, CARD_INPUT_INCOMPLETE } from "@/lib/labels";
import { mergePolicyBasis } from "@/api/policySuggestions";
import { useMutation } from "@tanstack/react-query";
import { precheckFast } from "@/api/endpoints-precheck";
import type { PrecheckOut } from "@/api/types";
import type { PrecheckRequest } from "@/api/types-precheck";
import { gateSignature } from "@/features/precheck/model";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Button } from "@/components/ui/button";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { useToast } from "@/components/ui/toast";
import type { ProposalRequest } from "@/api/types";
import { cn } from "@/lib/utils";
import { StepNavBar } from "@/components/StepNavBar";
import { Eyebrow } from "@/components/ui/eyebrow";
import { PhotoSection } from "@/features/photos/PhotoSection";

const MODES = [
  { id: "quick", label: "간편 입력" },
  { id: "detail", label: "상세 입력(4칸)" },
] as const;

export default function Idea() {
  const idea = useIdea();
  const navigate = useNavigate();
  // ② 표 먼저 (ADR 0039) — 실시간 검색 + 규칙 판정까지. AI 판정·과제안은 ② 화면이 이어서 받는다
  const precheck = useMutation({ mutationFn: (req: ProposalRequest) => precheckFast(req) as unknown as Promise<PrecheckOut> });
  const { toast } = useToast();
  const mode = idea.inputMode;
  // 정책 근거 추천 팝업 (ADR 0052) — 네 칸이 채워질 때 자동, [다음] 때 칸이 비었으면 먼저, 칸 아래 버튼으로 언제든
  const [policyOpen, setPolicyOpen] = React.useState(false);
  const [gated, setGated] = React.useState<ProposalRequest | null>(null);
  // '핵심 문제' 카드 (ADR 0065) — 네 칸이 차면 뒤에서 진단한다. 정책 근거 팝업과 독립이고, [다음] 은 기다리지 않는다
  const diagnosis = useProblemDiagnosis(idea, mode === "detail" && !precheck.isPending);

  const runPrecheck = async (req: ProposalRequest) => {
    try {
      const budget = req.budget && (req.budget.account || req.budget.amount_thousand_krw !== null) ? req.budget : null;
      // 카드는 ② 판정에 쓰이지 않는다 — 유사과제 확인 요청에는 싣지 않고, 진단이 아직이면 끊고 카드 없이 간다
      diagnosis.cancel();
      // ② 에서 고친 검색어 (ADR 0082) 는 같은 입력으로 다시 확인할 때만 이어 쓴다 — 입력을 고쳤으면 처음 검색어로
      const prev = getIdea();
      const kept = (prev.request as PrecheckRequest).search_terms;
      const sameInput = gateSignature(prev.request, prev.quickTitle) === gateSignature(req, prev.quickTitle);
      const clean: PrecheckRequest = { ...withoutCard(req), budget, ...(kept && sameInput ? { search_terms: kept } : {}) };
      const out = await precheck.mutateAsync(clean);
      // 지금 네 칸으로 진단을 마친 카드가 있으면 이후 요청(과제안·보강 질문·초안 생성)에 실어 보낸다
      const card = usableCard({ ...getIdea(), request: clean });
      updateIdea({
        request: card ? { ...clean, problem_card: card } : clean,
        precheck: out,
        acknowledged: false, // 확인한 과제(ackIds)·서버 확인 결과(gateAlerts)는 남긴다 — 같은 입력·같은 과제면 확인이 이어진다
        recommendationId: out.recommendations?.id ?? null,
        recommendationIndex: null,
        differentiationTransfer: null,
        clarifyAnswers: [],
        comparison: null,
        brief: null,
        priorityEvidence: [],
      });
      navigate("/new/precheck");
    } catch {
      /* ProblemBanner 가 보여 준다 */
    }
  };

  const onSubmit = (req: ProposalRequest) => {
    if (!req.policy_basis?.trim() && !idea.policyDeferred) {
      setGated(req);
      setPolicyOpen(true);
      return;
    }
    void runPrecheck(req);
  };

  /** [적용] — 고른 추천·직접 입력을 칸 뒤에 덧붙인다(같은 문장은 한 번). [다음] 에서 열었으면 이어서 ② 로 */
  const applyPolicy = (additions: string[]) => {
    const merged = mergePolicyBasis(getIdea().request.policy_basis ?? "", additions);
    updateRequest({ policy_basis: merged });
    updateIdea({ policyDeferred: false });
    setPolicyOpen(false);
    toast("정책 근거 칸에 넣었습니다.", "success");
    if (gated) {
      setGated(null);
      void runPrecheck({ ...gated, policy_basis: merged });
    }
  };
  const deferPolicy = () => {
    updateIdea({ policyDeferred: true });
    setPolicyOpen(false);
    if (gated) {
      setGated(null);
      toast(POLICY_LATER_NOTE, "info");
      void runPrecheck(gated);
    }
  };
  const closePolicy = () => {
    setPolicyOpen(false);
    setGated(null);
  };
  const policyEmpty = !idea.request.policy_basis?.trim();
  const policyTools = (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" variant={policyEmpty ? "default" : "outline"} size="sm" onClick={() => setPolicyOpen(true)}>
          <BookMarked aria-hidden="true" />
          정책 근거 추천 열기
        </Button>
        <span className="text-xs text-muted-foreground">정책 자료에서 관련 문구를 골라 넣습니다 — [적용] 을 눌러야 칸에 들어갑니다.</span>
      </div>
      {policyEmpty && idea.policyDeferred && (
        <Alert variant="warning" data-testid="policy-later-note">
          <AlertDescription>{POLICY_LATER_NOTE}</AlertDescription>
        </Alert>
      )}
    </div>
  );

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <Eyebrow className="mb-1">Step 01 · Idea</Eyebrow>
          <h1 className="text-2xl font-bold tracking-tight">① 아이디어 입력</h1>
          <p className="mt-1 text-sm text-muted-foreground">
            {mode === "quick" ? "한두 문장만 적으면 네 칸으로 나누어 드립니다. 입력은 유사과제 확인과 초안 생성에만 쓰입니다." : "현재 상황·원인·한계·목표 네 가지는 필수입니다. 입력은 유사과제 확인과 초안 생성에만 쓰입니다."}
          </p>
        </div>
        <Button variant="ghost" size="sm" onClick={() => resetIdea()}>
          입력 비우기
        </Button>
      </div>

      <div role="radiogroup" aria-label="입력 방식" className="flex flex-wrap gap-1">
        {MODES.map((m) => {
          const on = mode === m.id;
          return (
            <label
              key={m.id}
              className={cn(
                "inline-flex min-h-10 cursor-pointer items-center gap-1.5 rounded-md border px-3 text-sm font-medium has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-ring",
                on ? "border-primary bg-primary text-primary-foreground" : "hover:bg-accent",
              )}
            >
              <input type="radio" name="input-mode" value={m.id} checked={on} onChange={() => updateIdea({ inputMode: m.id })} className="sr-only" />
              {m.label}
            </label>
          );
        })}
      </div>

      <ProblemBanner error={precheck.error} />
      {mode === "quick" ? (
        <QuickInput
          text={idea.quickText}
          title={idea.quickTitle}
          onTextChange={(v) => updateIdea({ quickText: v })}
          onTitleChange={(v) => updateIdea({ quickTitle: v })}
          onFilled={(fields, title) => {
            updateIdea({ request: { ...idea.request, ...fields, title_hint: title || idea.request.title_hint }, inputMode: "detail" });
            toast("네 칸을 상세 입력에 채웠습니다. 확인·수정한 뒤 유사과제 확인으로 가십시오.", "success");
            setPolicyOpen(true);
            diagnosis.run();
          }}
          onUnavailable={() => updateIdea({ inputMode: "detail" })}
        />
      ) : (
        <IdeaForm value={idea.request} onChange={updateRequest} onSubmit={onSubmit} busy={precheck.isPending} hideSubmit policyTools={policyTools} />
      )}
      {/* 꺼짐·실패·오류면 아무것도 그리지 않는다 — 스위치가 꺼진 화면은 종전과 같다 */}
      {mode === "detail" &&
        (idea.problemCard && idea.cardLines ? (
          <ProblemCard
            card={idea.problemCard}
            lines={idea.cardLines}
            changed={diagnosis.changed}
            changedNote={diagnosis.incomplete ? CARD_INPUT_INCOMPLETE : CARD_INPUT_CHANGED}
            onEdit={applyCardEdit}
            reused={idea.cardReused ?? null}
            onRefresh={diagnosis.refresh}
            refreshing={diagnosis.pending && !diagnosis.changed}
          />
        ) : diagnosis.pending ? (
          <ProblemCardPending />
        ) : null)}

      {/* 현황 사진 (선택, ADR 0086) — 접힌 칸. 사진 없이도 종전대로 진행 */}
      <PhotoSection />

      <PolicyPickDialog open={policyOpen} request={idea.request} gate={gated !== null} onApply={applyPolicy} onLater={deferPolicy} onClose={closePolicy} />
      <StepNavBar
        next={
          mode === "quick"
            ? { label: "다음: 유사과제 확인", to: idea.precheck ? "/new/precheck" : null, reason: idea.precheck ? null : "네 칸으로 나눈 뒤 넘어갈 수 있습니다" }
            : { label: "다음: 유사과제 확인", formId: "idea-form", busy: precheck.isPending, reason: precheck.isPending ? "유사과제를 찾는 중입니다" : null }
        }
      />
    </div>
  );
}
