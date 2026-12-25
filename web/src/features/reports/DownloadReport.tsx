/** 보고서 [한글 파일 내려받기] (ADR 0120) — 지금 저장된 버전의 한글 파일.
 *  받는 동안 두 번 누를 수 없고, 받은 뒤 양식 원본을 채운 것인지 항목 정리본인지 알린다. 실패 문구는 서버가 준다 —
 *  양식에서 칸을 못 찾은 항목이 있으면(`form_fill_incomplete`) 어느 항목인지와 할 일을 함께 보인다. */
import { Download } from "lucide-react";
import { isApiError } from "@/api/client";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Button } from "@/components/ui/button";
import { BLANK_FILE, hasAnyValue, NO_FORM_FILE, UNFILLED_HINT, type ReportDoc } from "./api";
import { BLANK_FIELD_HOW, fieldFilledInFile, type ConfirmedField } from "./planned";
import type { DownloadState } from "./useReportDownload";

export function DownloadButton({ doc, state }: { doc: ReportDoc; state: DownloadState }) {
  if (!doc.form_id) return null;
  return (
    <Button
      type="button"
      variant="ghost"
      size="sm"
      disabled={state.busy}
      onClick={() => void state.start()}
      aria-label={`${doc.title || "보고서"} 한글 파일 내려받기`}
    >
      <Download aria-hidden="true" />
      {state.busy ? "만드는 중…" : "한글 파일 내려받기"}
    </Button>
  );
}

/** 단추 아래 안내 — 빈 양식·분야 칸을 확인값으로 채움(ADR 0124)·서식 없는 보고서·받은 결과·실패 */
export function DownloadNotes({ doc, state, confirmed }: { doc: ReportDoc; state: DownloadState; confirmed: ConfirmedField | null }) {
  if (!doc.form_id) return <p className="break-words text-xs text-muted-foreground">{NO_FORM_FILE}</p>;
  const unfilled = isApiError(state.error) && state.error.problem.code === "form_fill_incomplete";
  return (
    <>
      {fieldFilledInFile(doc, confirmed) ? (
        <p className="break-words text-xs text-muted-foreground" data-testid="report-field-filled">
          {hasAnyValue(doc.content) ? "" : "적힌 내용이 없습니다. "}한글 파일의 분야 칸은 과제에서 확인한 분야({confirmed?.label})로 채워 나갑니다. {BLANK_FIELD_HOW} 공유받은 사람의 파일은 분야를 저장해야 채워집니다.
        </p>
      ) : (
        !hasAnyValue(doc.content) && <p className="text-xs text-muted-foreground">{BLANK_FILE}</p>
      )}
      <p role="status" className="break-words text-xs text-muted-foreground" data-testid="report-download-status">
        {state.busy ? "한글 파일을 만드는 중…" : state.done}
      </p>
      <ProblemBanner error={state.error} />
      {unfilled && <p className="break-words text-xs text-muted-foreground">{UNFILLED_HINT}</p>}
    </>
  );
}
