import * as React from "react";
import { problemLabel, severityLabel } from "@/lib/labels";
import { Link, useSearchParams } from "react-router";
import { useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, BookOpen, RefreshCw } from "lucide-react";
import { useRunContext } from "./useRunContext";
import { keys, useDraft, useDraftReview, useOutline, useSubmitCheck, useVersion } from "@/api/hooks";
import type { Citation, DraftSection, FailedSection, FallbackSection, Problem_, SectionWriter, VersionSection } from "@/api/types";
import { SectionRewrite } from "@/features/rewrite/SectionRewrite";
import { useToast } from "@/components/ui/toast";
import { EvidencePanel } from "@/features/evidence/EvidencePanel";
import { FigureList } from "@/features/figures/FigureList";
import { FigureJobBanner } from "@/features/figures/FigureJobBanner";
import { slotsFor } from "@/features/figures/figureJob";
import { Button } from "@/components/ui/button";
import { Tabs, TabPanel } from "@/components/ui/tabs";
import { Badge } from "@/components/ui/badge";
import { buttonVariants } from "@/components/ui/button";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { ProblemBanner } from "@/components/ProblemBanner";
import { OriginBadge } from "@/components/OriginBadge";
import { UntrustedText } from "@/components/UntrustedText";
import { VirtualList } from "@/components/VirtualList";
import { EvidenceChips } from "@/features/draft/EvidenceChips";
import { ReviewPanel } from "@/features/draft/ReviewPanel";
import { sectionTitle, CHOICE_SECTIONS } from "@/lib/sections";
import { WriterBadges } from "@/features/draft/WriterBadges";
import { DocRef } from "@/components/DocRef";
import { LocalReviewSummary, LocalSuggestionCard, LocalVerdictBadge } from "@/features/draft/LocalReview";
import type { LocalVerdict } from "@/api/types";
import { replaceDocIds } from "@/lib/docRefs";
import { LOCAL_EVIDENCE_MISMATCH, LOCAL_EVIDENCE_MISMATCH_LABEL } from "@/lib/writer";
import { SkipEditButton } from "@/features/versions/SkipEditButton";
import type { PhotoGroupOut } from "@/api/types-photos";
import { photoGroupsOf } from "@/features/photos/api";
import { groupsAt } from "@/features/photos/RunPhotos";
import { PhotoGroupView, viewFromServer } from "@/features/photos/PhotoGroupView";

type Row =
  | { kind: "header"; key: string; section: DraftSection | VersionSection }
  | { kind: "photos"; key: string; groups: PhotoGroupOut[] }
  | { kind: "sentence"; key: string; section: string; index: number; text: string; origin: string; evidence: string[]; source: string; bold?: string[] };

function toRows(sections: (DraftSection | VersionSection)[], photos: PhotoGroupOut[] = []): Row[] {
  const rows: Row[] = [];
  // 현황 사진 묶음 (ADR 0086) — 항목 본문의 제자리(문단 사이)에 같은 배치로
  const slot = (key: string, position: number, n: number) => {
    const here = groupsAt(photos, key, position, n);
    if (here.length) rows.push({ kind: "photos", key: `p:${key}:${position}`, groups: here });
  };
  for (const sec of sections) {
    rows.push({ kind: "header", key: `h:${sec.key}`, section: sec });
    const n = sec.sentences.length;
    sec.sentences.forEach((s, i) => {
      slot(sec.key, i, n);
      rows.push({ kind: "sentence", key: `s:${sec.key}:${i}`, section: sec.key, index: i, text: s.text, origin: s.origin, evidence: s.evidence, source: s.source, bold: s.bold });
    });
    slot(sec.key, n, n);
  }
  return rows;
}

function SectionHeader({
  section,
  failed,
  onRegenerate,
  fallback,
  local,
  writer,
}: {
  section: DraftSection | VersionSection;
  /** 빈 초안 금지(ADR 0027): 로컬 작성 실패 → 빈칸 + "이 섹션 다시 생성" (현재 버전에서만) */
  failed?: FailedSection;
  onRegenerate?: (key: string) => void;
  /** 대체 작성(ADR 0027): 로컬 2회 실패 뒤 외부 LLM 이 쓴 섹션 — 배지만 */
  fallback?: FallbackSection;
  /** [3] Argon 실패 뒤 로컬 모델이 쓴 섹션 — "로컬 작성" 배지 */
  local?: boolean;
  writer?: SectionWriter;
}) {
  const choices = "choices" in section && section.choices && !Array.isArray(section.choices) ? section.choices : null;
  return (
    <div id={`sec-${section.key}`} className="mt-6 scroll-mt-24 border-b pb-1 first:mt-0">
      <h3 className="flex flex-wrap items-center gap-2 text-base font-semibold">
        {sectionTitle(section.key)}
        <WriterBadges local={local} writer={writer} fallback={fallback} />
      </h3>
      {choices && (
        <p className="mt-1 text-sm">
          <span className="text-muted-foreground">제안값: </span>
          {choices.proposed.length ? choices.proposed.map((c) => <Badge key={c.id} variant="secondary" className="mr-1 whitespace-normal text-left">{c.label}</Badge>) : "—"}
          {choices.confirmed && (
            <>
              <span className="ml-2 text-muted-foreground">확정: </span>
              {choices.confirmed.map((c) => <Badge key={c.id} variant="success" className="mr-1 whitespace-normal text-left">{c.label}</Badge>)}
            </>
          )}
        </p>
      )}
      {failed ? (
        <div className="mt-1 flex flex-wrap items-center gap-2 text-sm" role="status">
          <Badge variant="destructive">
            <AlertTriangle className="mr-1 size-3" aria-hidden="true" />
            생성 실패
          </Badge>
          <span className="text-muted-foreground">{failed.label} — 빈칸으로 두었습니다.</span>
          {onRegenerate && (
            <Button type="button" variant="outline" size="sm" onClick={() => onRegenerate(section.key)} aria-label={`${sectionTitle(section.key)} 이 섹션 다시 생성`}>
              <RefreshCw aria-hidden="true" />
              이 섹션 다시 생성
            </Button>
          )}
        </div>
      ) : (
        section.sentences.length === 0 &&
        (section.key === "policy_importance" ? (
          // 빈 2-가-(1) — 어디서 채우는지 바로 보이게 ④ 대화상자로 (ADR 0052)
          <p className="mt-1 flex flex-wrap items-center gap-2 text-sm" data-testid="policy-empty-draft">
            <span className="text-muted-foreground">정책 근거가 없어 빈칸으로 두었습니다.</span>
            <Link to="../edit?policy=1" relative="path" className={buttonVariants({ size: "sm" })}>
              정책 근거 넣기 (④ 직접 수정)
            </Link>
          </p>
        ) : (
          <p className="mt-1 text-sm text-muted-foreground">
            {CHOICE_SECTIONS.has(section.key) ? "(본문 없이 체크 칸으로만 들어갑니다)" : "문장이 없습니다 — 근거·입력이 부족해 빈칸으로 둡니다. 직접 수정에서 채울 수 있습니다."}
          </p>
        ))
      )}
    </div>
  );
}

function SentenceLine({
  row,
  citations,
  problem,
  onOpen,
  verdict,
  suggestion,
}: {
  row: Extract<Row, { kind: "sentence" }>;
  citations: Citation[];
  problem?: string;
  /** 현재 버전일 때만 — 문장을 누르면 근거 패널 */
  onOpen?: (sid: string) => void;
  /** L2 로컬 검토 판정 (ADR 0040) */
  verdict?: LocalVerdict;
  /** L2 불일치 문장의 Argon 제안 — 카드는 suggestion 노드로 받는다 */
  suggestion?: React.ReactNode;
}) {
  return (
    <div id={`sent-${row.key}`} className="flex scroll-mt-24 gap-2 py-1.5">
      <span className="w-6 shrink-0 pt-0.5 text-right text-xs tabular-nums text-muted-foreground" aria-hidden="true">
        {row.index + 1}
      </span>
      <div className="min-w-0 flex-1">
        {onOpen ? (
          <UntrustedText as="p" text={row.text} bold={row.bold} className="cursor-pointer rounded hover:bg-accent/60" onClick={() => onOpen(row.key)} />
        ) : (
          <UntrustedText as="p" text={row.text} bold={row.bold} />
        )}
        <div className="mt-1 flex flex-wrap items-center gap-1">
          <OriginBadge origin={row.origin} />
          <LocalVerdictBadge verdict={verdict} />
          {onOpen && (
            <Button type="button" variant="ghost" size="sm" className="h-6 px-1.5 text-xs" onClick={() => onOpen(row.key)} aria-label={`${sectionTitle(row.section)} 문장 ${row.index + 1} 근거 ${row.evidence.length}건 보기`}>
              근거 {row.evidence.length}건 보기
            </Button>
          )}
          {row.source === "proposer_input" && row.evidence.length === 0 && row.section !== "title" && <Badge variant="outline">근거 없음</Badge>}
          {problem && (
            // 알림 글이 길다(수치 목록·문장 앞부분) — 줄을 바꿔 좁은 화면에서 페이지가 가로로 넘치지 않게
            <Badge variant="warning" className="max-w-full items-start whitespace-normal break-words">
              <AlertTriangle className="mr-1 mt-0.5 size-3 shrink-0" aria-hidden="true" />
              {problem}
            </Badge>
          )}
        </div>
        <EvidenceChips evidence={row.evidence} citations={citations} onOpen={onOpen ? () => onOpen(row.key) : undefined} />
        {suggestion}
      </div>
    </div>
  );
}

export default function Draft() {
  const { run } = useRunContext();
  const id = run.run_id;
  const draft = useDraft(id);
  const review = useDraftReview(id);
  const outline = useOutline(id);
  const versions = draft.data?.versions ?? [];
  const [tab, setTab] = React.useState<string>("current");
  const selected = tab === "current" ? null : Number(tab);
  const version = useVersion(id, selected);
  const [params, setParams] = useSearchParams();
  const [evidenceSid, setEvidenceSid] = React.useState<string | null>(() => params.get("evidence"));
  const submitCheck = useSubmitCheck(id);
  const qc = useQueryClient();
  const { toast } = useToast();
  const [regenerateKey, setRegenerateKey] = React.useState<string | null>(null);
  const strategyDraft = (submitCheck.data?.items ?? []).some((i) => i.key === "strategy_source" && i.source === "draft");
  const openEvidence = (sid: string) => {
    setEvidenceSid(sid);
    setTab("current");
  };
  const closeEvidence = () => {
    setEvidenceSid(null);
    if (params.has("evidence")) {
      params.delete("evidence");
      setParams(params, { replace: true });
    }
  };
  // 제출 전 점검 → section:<key> 앵커로 들어오면 스크롤 (가상화 전이면 DOM 에 있다)
  React.useEffect(() => {
    if (!window.location.hash || draft.isPending) return;
    const el = document.getElementById(window.location.hash.slice(1));
    el?.scrollIntoView({ block: "start" });
    (el as HTMLElement | null)?.focus?.();
  }, [draft.isPending]);

  if (draft.isPending) {
    return (
      <div className="space-y-4" aria-busy="true">
        <SkeletonBlock lines={2} />
        <SkeletonBlock lines={8} />
      </div>
    );
  }
  if (draft.error || !draft.data) return <ProblemBanner error={draft.error} onRetry={() => draft.refetch()} />;
  const d = draft.data;
  const failedByKey = new Map<string, FailedSection>((d.failed_sections ?? []).map((f) => [f.key, f]));
  const fallbackByKey = new Map<string, FallbackSection>((d.fallback_sections ?? []).map((f) => [f.key, f]));
  const localKeys = new Set(d.local_sections ?? []);
  const writers = d.writers ?? {};
  const localMismatchProblems = d.problems.filter((p) => p.code === LOCAL_EVIDENCE_MISMATCH).length;
  const localMismatches = Math.max(d.local_check?.mismatches ?? 0, localMismatchProblems);
  const sections: (DraftSection | VersionSection)[] = selected === null ? d.sections : (version.data?.sections ?? []);
  const figures = selected === null ? (d.figures ?? []) : (version.data?.figures ?? []);
  const rows = toRows(sections, photoGroupsOf(selected === null ? d.photos : version.data?.photos));
  const problemBySentence = new Map<string, string>();
  const problemsBySentence = new Map<string, Problem_[]>();
  const sectionProblems = d.problems.filter((p) => p.sentence === null);
  for (const p of d.problems)
    if (p.sentence !== null) {
      const sid = `s:${p.section}:${p.sentence}`;
      if (!problemBySentence.has(sid)) problemBySentence.set(sid, p.message);
      problemsBySentence.set(sid, [...(problemsBySentence.get(sid) ?? []), p]);
    }
  const evidenceRow = evidenceSid ? rows.find((r) => r.kind === "sentence" && r.key === evidenceSid) : undefined;

  const tabs = [{ id: "current", label: `현재 v${d.version}` }, ...versions.filter((v) => v !== d.version).map((v) => ({ id: String(v), label: `v${v}` }))];

  const onFigureApplied = (v: number) => {
    toast(v === d.version ? "확인 표시를 저장했습니다 (새 버전 없음)" : `v${v} 으로 저장했습니다 (그림)`, "success");
    qc.invalidateQueries({ queryKey: keys.run(id) });
  };

  const renderRow = (row: Row) =>
    row.kind === "photos" ? (
      <div className="py-1" data-testid="draft-photo-slot">
        {row.groups.map((g) => (
          <PhotoGroupView key={g.id} view={viewFromServer(g)} />
        ))}
      </div>
    ) : row.kind === "header" ? (
      <>
        <SectionHeader section={row.section} failed={selected === null ? failedByKey.get(row.section.key) : undefined} onRegenerate={selected === null ? setRegenerateKey : undefined} fallback={fallbackByKey.get(row.section.key)} local={localKeys.has(row.section.key)} writer={writers[row.section.key]} />
        {row.section.key !== "title" && (
          <div className="mt-3">
            <FigureList
              runId={id}
              figures={figures}
              section={row.section.key}
              baseVersion={d.version}
              readOnly
              disabled={selected !== null || d.flow.has_working || d.legacy}
              version={selected}
              onApplied={onFigureApplied}
              slots={selected === null ? slotsFor(run, row.section.key) : undefined}
            />
          </div>
        )}
      </>
    ) : (
      <SentenceLine
        row={row}
        citations={d.citations}
        problem={problemBySentence.get(row.key)}
        onOpen={selected === null ? openEvidence : undefined}
        verdict={selected === null ? d.local_check?.verdicts?.[row.key] : undefined}
        suggestion={
          selected === null && d.local_check?.suggestions?.[row.key] ? (
            <LocalSuggestionCard
              runId={id}
              suggestion={d.local_check.suggestions[row.key]!}
              baseVersion={d.version}
              disabled={d.flow.has_working || d.legacy}
              disabledReason={d.flow.has_working ? "저장하지 않은 편집이 있어 먼저 저장하십시오." : undefined}
            />
          ) : undefined
        }
      />
    );

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
      <div className="min-w-0 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-semibold">초안 본문</h2>
          <div className="flex flex-wrap gap-2">
            <SkipEditButton runId={id} disabled={d.legacy || !["drafted", "editing", "final_reviewed"].includes(run.status)} />
            <Link to={`/runs/${id}/edit`} className={buttonVariants({ variant: "outline", size: "sm" })}>
              직접 수정 →
            </Link>
          </div>
        </div>
        <p className="text-xs text-muted-foreground">문장을 누르면 근거 원문·적합성을 보고 승인·교체·제외를 정할 수 있습니다 (현재 버전만).</p>
        {failedByKey.size > 0 && (
          <div className="rounded-lg border border-destructive/40 bg-destructive/5 p-3 text-sm" role="alert">
            <p className="font-medium">생성 실패 섹션 {failedByKey.size}개 — 빈칸으로 두었습니다.</p>
            <p className="mt-1 text-muted-foreground">
              {[...failedByKey.values()].map((f) => `${sectionTitle(f.key)}(${f.label})`).join(", ")}. 섹션 머리의 [이 섹션 다시 생성]으로 로컬 모델에 다시 요청하거나 직접 수정에서 채우십시오.
            </p>
          </div>
        )}
        <FigureJobBanner run={run} ready={(d.figures ?? []).length} baseVersion={d.version} disabled={d.flow.has_working || d.legacy} onApplied={onFigureApplied} />
        <Tabs items={tabs} value={tab} onChange={setTab} label="초안 버전" />
        {tabs.map((t) => (
          <TabPanel key={t.id} id={t.id} active={t.id === tab}>
            {selected !== null && version.isPending ? (
              <SkeletonBlock lines={8} />
            ) : rows.length > 60 ? (
              <VirtualList items={rows} getKey={(r) => r.key} estimate={64} renderRow={renderRow} as="div" ariaLabel="초안 문장" />
            ) : (
              <div>
                {rows.map((r) => (
                  <React.Fragment key={r.key}>{renderRow(r)}</React.Fragment>
                ))}
              </div>
            )}
          </TabPanel>
        ))}
      </div>

      <aside className="min-w-0 space-y-6">
        <section aria-labelledby="problems-h" className="rounded-lg border bg-card p-3">
          <h2 id="problems-h" className="mb-2 flex items-center gap-2 text-base font-semibold">
            <AlertTriangle className="size-4" aria-hidden="true" />
            알림 {d.problems.length}건
          </h2>
          <LocalReviewSummary view={d.local_check} />
          {d.local_check?.enabled && (
            <p className="mb-2 text-sm" data-testid="local-check">
              <Badge variant={localMismatches > 0 ? "warning" : "success"}>{LOCAL_EVIDENCE_MISMATCH_LABEL} {localMismatches}건</Badge>
              {d.local_check.skipped_sections.length > 0 && (
                <span className="ml-2 text-muted-foreground">대조 건너뜀: {d.local_check.skipped_sections.map(sectionTitle).join(", ")}</span>
              )}
            </p>
          )}
          {d.problems.length === 0 ? (
            <p className="text-sm text-muted-foreground">규칙 검사 알림이 없습니다.</p>
          ) : (
            <ul className="space-y-1 text-sm">
              {d.problems.map((p, i) => (
                <li key={i} className="flex flex-wrap gap-1">
                  <Badge variant={p.severity === "error" ? "destructive" : "warning"}>{severityLabel(p)}</Badge>
                  <span className="font-medium">{problemLabel(p)}</span>
                  {p.code === LOCAL_EVIDENCE_MISMATCH && <Badge variant="outline">{LOCAL_EVIDENCE_MISMATCH_LABEL}</Badge>}
                  <span className="text-muted-foreground">
                    {sectionTitle(p.section)}
                    {p.sentence !== null ? ` 문장 ${p.sentence + 1}` : ""}:
                  </span>
                  <UntrustedText text={replaceDocIds(p.message, d.citations, sectionTitle)} />
                </li>
              ))}
            </ul>
          )}
          {sectionProblems.length === 0 && d.problems.length > 0 && <p className="sr-only">문장 단위 알림은 본문 옆 배지로도 표시됩니다.</p>}
        </section>

        <section aria-labelledby="cite-h" className="rounded-lg border bg-card p-3">
          <h2 id="cite-h" className="mb-2 flex items-center gap-2 text-base font-semibold">
            <BookOpen className="size-4" aria-hidden="true" />
            인용 문서 {d.citations.length}건
          </h2>
          {d.citations.length === 0 ? (
            <p className="text-sm text-muted-foreground">인용된 근거가 없습니다.</p>
          ) : (
            <ol className="space-y-1 text-sm">
              {d.citations.map((c) => (
                <li key={c.id}>
                  <DocRef docRef={c} />
                </li>
              ))}
            </ol>
          )}
        </section>

        <div className="rounded-lg border bg-card p-3">
          {review.isPending ? (
            <SkeletonBlock lines={4} />
          ) : review.data ? (
            <ReviewPanel review={review.data} title="AI 1차 검토" citations={d.citations} />
          ) : (
            <section>
              <h2 className="text-base font-semibold">AI 1차 검토</h2>
              <p className="mt-1 text-sm text-muted-foreground">
                {d.review.skipped ? "검토 모델 키가 없어 1차 검토를 건너뛰었습니다. v1 로 바로 수정 단계로 갑니다." : "1차 검토 결과가 아직 없습니다."}
              </p>
            </section>
          )}
        </div>

        <details className="rounded-lg border bg-card p-3">
          <summary className="cursor-pointer text-base font-semibold">설계도 (섹션 구상)</summary>
          <div className="mt-2 text-sm">
            {outline.isPending ? (
              <SkeletonBlock lines={3} />
            ) : outline.data ? (
              <pre className="max-h-80 overflow-auto whitespace-pre-wrap rounded bg-muted/60 p-2 text-xs">{replaceDocIds(JSON.stringify(outline.data.outline, null, 2), d.citations, sectionTitle)}</pre>
            ) : (
              <p className="text-muted-foreground">설계도가 없습니다 (pipeline.outline 이 꺼져 있습니다).</p>
            )}
          </div>
        </details>
      </aside>

      <SectionRewrite
        runId={id}
        sectionKey={regenerateKey}
        baseVersion={d.version}
        dirty={d.flow.has_working}
        onClose={() => setRegenerateKey(null)}
        onApplied={(v) => {
          setRegenerateKey(null);
          toast(v === d.version ? "바뀐 내용이 없어 새 버전을 만들지 않았습니다." : `다시 생성한 섹션을 v${v} 으로 반영했습니다.`, "success");
          qc.invalidateQueries({ queryKey: keys.run(id) });
        }}
      />

      <EvidencePanel
        runId={id}
        sentenceId={evidenceSid}
        sentenceText={evidenceRow && evidenceRow.kind === "sentence" ? evidenceRow.text : undefined}
        citations={d.citations}
        problems={evidenceSid ? problemsBySentence.get(evidenceSid) ?? [] : []}
        baseVersion={d.version}
        strategyDraft={strategyDraft}
        onClose={closeEvidence}
      />
    </div>
  );
}
