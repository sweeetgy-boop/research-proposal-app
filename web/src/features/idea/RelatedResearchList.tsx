import * as React from "react";
import { BookOpen, ExternalLink } from "lucide-react";
import type { RelatedResearch } from "@/api/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { UntrustedText } from "@/components/UntrustedText";
import { LiveBadge } from "@/features/live/LiveBadge";
import { MAX_REFERENCES, REFERENCE_LIMIT_NOTE } from "@/features/precheck/model";
import { RELATED_RESEARCH_HEADING_ID } from "./relatedResearchFocus";

const DOC_TYPE_LABELS: Record<string, string> = {
  paper: "논문",
  report: "보고서",
  internal_report: "보고서",
  patent: "특허",
};

/** ② "관련 연구" — 논문·보고서·특허 상위 n 건. 유사과제 판정이 아니라 참고 목록이라 배지는 "참고" 하나뿐이다 (ADR 0028).
 *  `onToggle` 이 있으면 행마다 [차별화에 참고] 체크(기본 해제, 최대 5건)를 둔다 — 고른 자료는 판정·차단에 쓰지 않고
 *  비교표·활용 제안·과제안 근거에만 쓴다 (ADR 0053). `onToggle` 없이 `selected` 만 주면 고른 행에 배지만 보인다(읽기 전용).
 *  유사과제 표와 같은 접기·행별 이유 (ADR 0083): 서버가 `fold` 로 준 관련 낮은 행은 "관련 낮은 자료 n건 더 보기" 로 접어 두고
 *  (지우지 않는다 — 고른 행은 접지 않는다), 행마다 왜 나왔는지(`why`)와 겹친 문장(`match`)을 보인다. */
export function RelatedResearchList({
  items,
  selected,
  onToggle,
}: {
  items: RelatedResearch[];
  /** [차별화에 참고] 로 고른 doc_id */
  selected?: readonly string[];
  onToggle?: (docId: string, on: boolean) => void;
}) {
  const picked = new Set(selected ?? []);
  const selectable = !!onToggle;
  const full = picked.size >= MAX_REFERENCES;
  const [showLow, setShowLow] = React.useState(false);
  const isLow = (r: RelatedResearch) => r.fold === true && !picked.has(r.doc_id);
  const low = items.filter(isLow);
  const main = items.filter((r) => !isLow(r));
  const shown = showLow ? [...main, ...low] : main;
  const lowIds = new Set(low.map((r) => r.doc_id));
  const toggle = low.length > 0 && (
    <Button type="button" variant="ghost" size="sm" aria-expanded={showLow} aria-controls="related-research-rows" onClick={() => setShowLow((v) => !v)} data-testid="research-low-toggle">
      {showLow ? `관련 낮은 자료 ${low.length}건 접기` : `관련 낮은 자료 ${low.length}건 더 보기`}
    </Button>
  );
  return (
    <section id="related-research" className="space-y-3" aria-labelledby={RELATED_RESEARCH_HEADING_ID}>
      <div>
        <h2 id={RELATED_RESEARCH_HEADING_ID} tabIndex={-1} className="flex items-center gap-2 text-lg font-semibold focus-visible:outline-none">
          <BookOpen aria-hidden="true" className="size-5" />
          관련 연구 {main.length}건
        </h2>
        <p className="text-sm text-muted-foreground">
          논문·연구보고서·특허는 기수행 과제가 아니므로 유사과제 판정에 넣지 않습니다. 선행연구 참고용입니다.
          {selectable && items.length > 0
            ? ` [차별화에 참고] 로 고른 자료(최대 ${MAX_REFERENCES}건)는 비교표·활용 제안·차별화 과제안의 근거로만 씁니다. 고른 뒤 [선택 적용] 을 누르십시오.`
            : ""}
        </p>
      </div>
      {items.length === 0 ? (
        <p className="rounded-lg border bg-card px-3 py-4 text-sm text-muted-foreground">관련 연구가 없습니다.</p>
      ) : (
        <>
          {shown.length === 0 && (
            // 자료가 부족하면 억지로 채우지 않는다 — 관련이 낮은 자료는 지우지 않고 접어 둔다
            <p className="rounded-lg border bg-card px-3 py-4 text-sm text-muted-foreground" data-testid="no-research">
              관련 연구 없음 — 관련도·핵심어 기준을 넘는 자료가 없습니다. 관련이 낮은 자료 {low.length}건은 접어 두었습니다.
            </p>
          )}
          <ul id="related-research-rows" className={shown.length > 0 ? "divide-y rounded-lg border" : undefined}>
            {shown.map((r) => {
              const on = picked.has(r.doc_id);
              const boxId = `related-ref-${items.indexOf(r)}`;
              return (
                <li
                  key={r.doc_id}
                  className={`flex flex-wrap items-start gap-x-3 gap-y-1 px-3 py-2 text-sm${lowIds.has(r.doc_id) ? " bg-muted/30" : ""}`}
                  data-testid="related-research-row"
                  data-low={lowIds.has(r.doc_id) ? "true" : undefined}
                >
                  <Badge variant="outline">참고</Badge>
                  {r.live && <LiveBadge />}
                  {r.widened && <Badge variant="outline">넓힌 검색어로 찾음</Badge>}
                  {!selectable && on && <Badge variant="secondary">차별화에 참고</Badge>}
                  <div className="min-w-0 flex-1">
                    <UntrustedText text={r.title} className="font-medium" />
                    <p className="text-xs text-muted-foreground">
                      {r.source_label}
                      {DOC_TYPE_LABELS[r.doc_type] ? ` · ${DOC_TYPE_LABELS[r.doc_type]}` : ""}
                      {r.year ? ` · ${r.year}` : ""}
                      {r.relevance_label ? ` · 관련도 ${r.relevance_label}` : ""}
                    </p>
                    {/* 왜 나왔는지 한 줄 (ADR 0083) — 겹친 핵심어, 없으면 유사도 계산만으로 나왔다는 사실 */}
                    {r.why && (
                      <p className="mt-1 text-xs text-muted-foreground" data-testid="research-why">
                        <UntrustedText text={r.why} />
                      </p>
                    )}
                    {r.match && (
                      <p className="mt-0.5 text-xs text-muted-foreground" data-testid="research-match">
                        겹친 문장: &ldquo;<UntrustedText text={r.match} />&rdquo;
                      </p>
                    )}
                  </div>
                  {r.url ? (
                    <a href={r.url} target="_blank" rel="noopener noreferrer" className="inline-flex items-center gap-1 text-xs underline underline-offset-2">
                      원문 <ExternalLink aria-hidden="true" className="size-3" />
                      <span className="sr-only">(새 창)</span>
                    </a>
                  ) : null}
                  {selectable && (
                    <div className="flex w-full items-center gap-2 sm:w-auto">
                      <Checkbox
                        id={boxId}
                        data-testid="reference-checkbox"
                        checked={on}
                        disabled={!on && full}
                        aria-describedby={!on && full ? "reference-limit-note" : undefined}
                        onChange={(e) => onToggle(r.doc_id, e.target.checked)}
                      />
                      <label htmlFor={boxId} className="cursor-pointer text-sm">
                        {"차별화에 참고 "}
                        <span className="sr-only">
                          {"— "}
                          <UntrustedText text={r.title} />
                        </span>
                      </label>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
          {toggle}
          {selectable && (
            <p id="reference-limit-note" aria-live="polite" className="text-sm text-muted-foreground" data-testid="reference-limit-note">
              {full ? REFERENCE_LIMIT_NOTE : picked.size > 0 ? `참고로 고른 자료 ${picked.size}건 (최대 ${MAX_REFERENCES}건)` : ""}
            </p>
          )}
        </>
      )}
    </section>
  );
}
