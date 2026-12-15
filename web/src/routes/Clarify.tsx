import * as React from "react";
import { Navigate, useNavigate } from "react-router";
import { useMutation, useQuery } from "@tanstack/react-query";
import { MessageCircleQuestion, ShieldAlert } from "lucide-react";
import { clarifyV2, ideaPolicyCards, ideaPolicyPolish } from "@/api/editai";
import { useSubmitRun } from "@/api/hooks";
import { resetIdea, updateIdea, useIdea } from "@/features/idea/store";
import { PolicyCards } from "@/features/policy/PolicyCards";
import { OVERLAP_UNCONFIRMED, ackState, isOverlapUnconfirmed } from "@/features/precheck/model";
import { setPolicyChoice, usePolicyChoice } from "@/features/policy/store";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { ProblemBanner } from "@/components/ProblemBanner";
import { StepNavBar } from "@/components/StepNavBar";
import { supplementFromAnswers } from "@/lib/validation";
import type { ClarifyOutV2, RunIn, RunInEditAI } from "@/api/types";
import { Eyebrow } from "@/components/ui/eyebrow";
import { PhotoSection, photoGateProblem, type PhotoFocus } from "@/features/photos/PhotoSection";
import { usePhotoStaging } from "@/features/photos/usePhotoStaging";
import { withoutPhotos } from "@/features/photos/model";
import { useRevealOnError } from "@/lib/useRevealOnError";

const SOURCE_LABEL: Record<ClarifyOutV2["source"], string> = {
  argon: "AI가 물음",
  local: "로컬 모델이 대신 물음",
  rule: "앱 점검 질문",
  none: "",
};

/** 질문이 없을 때 사유 — 꺼짐 / 생성 실패(다시 시도) / 입력 충분 */
function headline(data: ClarifyOutV2 | undefined, n: number): string {
  if (!data) return "질문을 준비하는 중";
  if (n) return `질문 ${n}개`;
  if (data.status === "off") return "보강 질문 없음 — 꺼져 있음";
  if (data.status === "failed") return "보강 질문 없음 — 질문 생성 실패";
  return "보강 질문 없음 — 입력 충분";
}

export default function Clarify() {
  const idea = useIdea();
  const policyChoice = usePolicyChoice();
  const navigate = useNavigate();
  const submitRun = useSubmitRun();
  // 적던 답은 질문 글을 열쇠로 화면 상태(sessionStorage)에 둔다 — ② 를 다녀오거나 새로 고쳐도 남는다
  const answers = idea.clarifyDraft ?? {};
  const setAnswer = (question: string, value: string) => updateIdea({ clarifyDraft: { ...(idea.clarifyDraft ?? {}), [question]: value } });
  const ack = ackState(idea);
  const [showPolicy, setShowPolicy] = React.useState(false);
  const started = React.useRef(false); // 생성 요청 뒤 입력을 비울 때 /new 로 되돌아가지 않도록
  // 현황 사진 (ADR 0086) — [초안 생성] 때 설명이 빈 묶음·지워진 사진이 있으면 그 묶음으로 초점을 옮긴다
  const photos = usePhotoStaging();
  const [photoFocus, setPhotoFocus] = React.useState<PhotoFocus | null>(null);

  // 받은 질문은 입력 서명과 함께 화면 상태에 둔다 — 새로 고쳐도 같은 질문이 보이고(모델을 다시 부르지 않는다) 적던 답이 남는다
  // 현황 사진은 보강 질문과 무관하다(FORM_ONLY) — 사진을 고쳐도 모델을 다시 부르지 않게 서명·키에서 뺀다
  const questionInput = React.useMemo(() => withoutPhotos(idea.request), [idea.request]);
  const sig = React.useMemo(() => JSON.stringify(questionInput), [questionInput]);
  const cached = idea.clarifyCache?.sig === sig ? (idea.clarifyCache.data as ClarifyOutV2) : undefined;
  const q = useQuery({
    queryKey: ["clarify", questionInput],
    queryFn: async () => {
      const out = await clarifyV2(idea.request);
      if (out.status !== "failed") updateIdea({ clarifyCache: { sig, data: out } });
      return out;
    },
    enabled: !!idea.precheck,
    staleTime: Infinity,
    initialData: cached,
  });
  const data = q.data;
  const questions = (data?.questions ?? []).filter((x) => x.topic !== "policy");
  const policyQuestion = (data?.questions ?? []).find((x) => x.topic === "policy");
  // 정책 근거가 비어 있으면 작성안을 처음부터 펼친다 — 2-가-(1) 을 다시 넣는 길 (ADR 0052)
  const policyEmpty = !idea.request.policy_basis?.trim();
  const policyOpen = !!policyQuestion || showPolicy || !!policyChoice || policyEmpty;

  const start = useMutation({
    mutationFn: async (withAnswers: boolean) => {
      const pairs = withAnswers ? questions.map((x) => ({ question: x.question, answer: answers[x.question] ?? "" })) : [];
      const supplement = [idea.request.supplement ?? "", supplementFromAnswers(pairs)].filter(Boolean).join("\n");
      updateIdea({ clarifyAnswers: pairs });
      const body: RunInEditAI = {
        ...idea.request,
        supplement,
        differentiation_transfer: idea.differentiationTransfer,
        recommendation_id: idea.recommendationIndex !== null ? idea.recommendationId : null,
        recommendation_index: idea.recommendationIndex,
        acknowledged: ack.send, // ② 에서 겹치는 과제를 확인했을 때만 — 서버도 같은 게이트(409)를 둔다
        priority_evidence: idea.priorityEvidence.length ? idea.priorityEvidence : null,
        policy_choice: policyChoice,
        reference_ids: idea.referenceIds, // ② 관련 연구에서 고른 참고 논문 (ADR 0053)
      };
      return submitRun.mutateAsync(body as RunIn);
    },
    onSuccess: (state) => {
      started.current = true;
      navigate(`/runs/${state.run_id}`, { replace: true, state: { created: true } });
      resetIdea();
      setPolicyChoice(null);
    },
  });

  const startErrorRef = useRevealOnError(start.error);

  /** 생성 요청 — 사진 묶음 점검을 먼저 (서버도 같은 검사를 한다: 422 photo_caption·photo_missing) */
  const go = (withAnswers: boolean) => {
    const problem = photoGateProblem(photos.groups, photos.missing);
    setPhotoFocus(problem);
    if (problem) return;
    start.mutate(withAnswers);
  };

  if (!started.current) {
    if (!idea.precheck) return <Navigate to="/new" replace />;
    if (!ack.ok) return <Navigate to="/new/precheck" replace />; // 겹치는 과제 확인 전에는 ② 로
  }

  const total = questions.length + (policyQuestion ? 1 : 0);

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <Eyebrow className="mb-1">Step 03 · Questions</Eyebrow>
        <h1 className="text-2xl font-bold tracking-tight">③ 보강 질문</h1>
        <p className="mt-1 text-sm text-muted-foreground">
          초안을 쓰기 전에 모자란 정보를 묻습니다(AI 먼저, 실패하면 로컬 모델). 답은 입력의 "보충 정보"에 "질문: 답" 줄로 들어갑니다. 건너뛸 수 있습니다.
        </p>
      </div>
      <ProblemBanner error={q.error} onRetry={() => q.refetch()} />
      {/* 생성 시작 오류 — 아래 막대에서 눌러도 보이게 이 자리로 스크롤·포커스(위쪽 막대에 가리지 않게 scroll-mt) */}
      <div ref={startErrorRef} tabIndex={-1} className="scroll-mt-20 outline-none empty:hidden">
        {isOverlapUnconfirmed(start.error) ? (
          <Alert variant="destructive" role="alert" data-testid="overlap-unconfirmed">
            <ShieldAlert aria-hidden="true" />
            <div className="flex-1">
              <AlertTitle>{OVERLAP_UNCONFIRMED}</AlertTitle>
              <AlertDescription>어떤 과제와 겹치는지 확인한 뒤 다시 오면 됩니다. 여기 적은 답은 그대로 남아 있습니다.</AlertDescription>
              <Button variant="outline" size="sm" className="mt-3" onClick={() => navigate("/new/precheck", { state: { recheck: true } })}>
                유사과제 확인 단계로
              </Button>
            </div>
          </Alert>
        ) : (
          <ProblemBanner error={start.error} />
        )}
      </div>
      <Card>
        <CardHeader>
          <CardTitle className="flex flex-wrap items-center gap-2 text-base">
            <MessageCircleQuestion className="size-5" aria-hidden="true" />
            {q.isPending ? "질문을 준비하는 중" : headline(data, total)}
            {data && total > 0 && SOURCE_LABEL[data.source] && <Badge variant="outline">{SOURCE_LABEL[data.source]}</Badge>}
          </CardTitle>
          {!q.isPending && data && total === 0 && (
            <CardDescription>
              {data.status === "off" && "보강 단계가 꺼져 있습니다. 바로 생성합니다."}
              {data.status === "enough" && "입력이 충분해 물을 것이 없습니다. 바로 생성합니다."}
              {data.status === "failed" && `질문을 만들지 못했습니다 (${data.reason_label ?? "호출 실패"}). 다시 시도하거나 바로 생성할 수 있습니다.`}
            </CardDescription>
          )}
        </CardHeader>
        <CardContent className="space-y-5">
          {q.isPending ? (
            <SkeletonBlock lines={3} />
          ) : (
            <>
              {data && (data.status === "failed" || (data.source === "rule" && data.reason)) && (
                <Alert variant="warning" role="status">
                  <div className="flex-1">
                    <AlertTitle>{data.status === "failed" ? "질문 생성 실패" : "모델이 답하지 못해 앱 점검 질문만 보입니다"}</AlertTitle>
                    <AlertDescription>사유: {data.reason_label ?? "호출 실패"}</AlertDescription>
                    <Button size="sm" variant="outline" className="mt-2" onClick={() => q.refetch()} disabled={q.isFetching}>
                      {q.isFetching ? "다시 묻는 중…" : "다시 시도"}
                    </Button>
                  </div>
                </Alert>
              )}
              <form
                id="clarify-form"
                className="space-y-5"
                onSubmit={(e) => {
                  e.preventDefault();
                  go(true);
                }}
              >
                {questions.map((x) => (
                  <div key={x.id} className="space-y-1.5">
                    <Label htmlFor={`a-${x.id}`}>
                      <span className="mr-1 text-xs text-muted-foreground">[{x.topic_label}]</span>
                      {x.question}
                    </Label>
                    {x.hint && <p className="text-xs text-muted-foreground">{x.hint}</p>}
                    <Textarea id={`a-${x.id}`} rows={2} value={answers[x.question] ?? ""} onChange={(e) => setAnswer(x.question, e.target.value)} />
                  </div>
                ))}
              </form>
              {policyQuestion && (
                <p className="text-sm font-medium">
                  <span className="mr-1 text-xs text-muted-foreground">[{policyQuestion.topic_label}]</span>
                  {policyQuestion.question}
                </p>
              )}
              {policyOpen ? (
                <PolicyCards
                  load={(exclude, signal) => ideaPolicyCards({ ...idea.request, exclude_doc_ids: exclude }, signal)}
                  polish={(choice, text, signal) => ideaPolicyPolish(idea.request, choice, text, signal)}
                  value={policyChoice}
                  onChoose={(c) => setPolicyChoice(c)}
                  busy={start.isPending}
                />
              ) : (
                <Button variant="outline" size="sm" onClick={() => setShowPolicy(true)}>
                  정책적 중요도 작성안 보기
                </Button>
              )}
              <div className="flex flex-wrap justify-end gap-2">
                {questions.length > 0 && (
                  <Button type="button" variant="secondary" onClick={() => go(false)} disabled={start.isPending}>
                    건너뛰고 생성
                  </Button>
                )}
                <Button type="submit" form="clarify-form" disabled={start.isPending}>
                  {start.isPending ? "생성 요청 중…" : questions.length ? "답하고 생성 시작" : "초안 생성 시작"}
                </Button>
              </div>
            </>
          )}
        </CardContent>
      </Card>
      <PhotoSection focus={photoFocus} />
      {photoFocus && (
        <p role="alert" className="text-sm text-destructive" data-testid="photo-gate">
          {photoFocus.message}
        </p>
      )}
      <StepNavBar
        prev={{ label: "이전 단계: 선행연구 브리핑", to: "/new/brief", reason: start.isPending ? "생성 요청 중입니다" : null }}
        next={{
          label: "다음: 초안 생성",
          formId: "clarify-form",
          busy: start.isPending || q.isPending,
          reason: start.isPending ? "생성 요청 중입니다" : q.isPending ? "질문을 준비하는 중입니다" : null,
        }}
      />
    </div>
  );
}
