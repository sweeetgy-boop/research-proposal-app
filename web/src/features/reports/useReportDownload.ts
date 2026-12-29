/** 보고서 한글 파일 내려받기의 상태 — 받는 중·결과 안내·실패 (ADR 0120) */
import * as React from "react";
import { downloadBlob } from "@/features/plans/download";
import { askRating } from "@/features/ratings/ask";
import { DOWNLOADED, downloadReport, hasAnyValue, LONG_CELL_NOTE, type ReportDoc } from "./api";

export function useReportDownload(doc: ReportDoc | undefined) {
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<unknown>(null);
  const [done, setDone] = React.useState<string | null>(null);
  const running = React.useRef(false); // 화면이 다시 그려지기 전의 두 번째 누름도 막는다
  const version = doc?.version;
  React.useEffect(() => {
    setDone(null); // 내용이 바뀌면 앞서 받은 파일의 안내는 지금 내용의 것이 아니다
    setError(null);
  }, [version]);
  const start = async () => {
    if (!doc || running.current) return;
    running.current = true;
    setBusy(true);
    setError(null);
    setDone(null);
    try {
      const out = await downloadReport(doc.id);
      downloadBlob(out.blob, out.filename);
      if (hasAnyValue(doc.content)) askRating({ source: "doc", id: doc.id }); // 빈 양식에는 묻지 않는다(기회가 한 번뿐)
      setDone(DOWNLOADED[out.form ?? "unknown"] + (out.form === "original" ? ` ${LONG_CELL_NOTE}` : ""));
    } catch (e) {
      setError(e);
    } finally {
      running.current = false;
      setBusy(false);
    }
  };
  return { start, busy, error, done };
}
export type DownloadState = ReturnType<typeof useReportDownload>;
