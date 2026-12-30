/** PDF 와 고쳐 쓰는 한글 파일 내려받기 */
import * as React from "react";
import { Download } from "lucide-react";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Button } from "@/components/ui/button";
import { downloadBlob } from "@/features/plans/download";
import { download, type FileKind } from "./api";

const NAMES: Record<FileKind, string> = { pdf: "PDF 내려받기", hwpx: "한글 파일 내려받기" };

export function Files({ id, edition }: { id: string; edition: number | null }) {
  const [busy, setBusy] = React.useState<FileKind | null>(null);
  const [error, setError] = React.useState<unknown>(null);
  const get = async (kind: FileKind) => {
    setBusy(kind);
    setError(null);
    try {
      const out = await download(id, kind, edition);
      downloadBlob(out.blob, out.filename);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(null);
    }
  };
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        {(["pdf", "hwpx"] as const).map((kind) => (
          <Button key={kind} variant={kind === "pdf" ? "default" : "outline"} disabled={busy !== null} onClick={() => void get(kind)}>
            <Download aria-hidden="true" />
            {busy === kind ? "만드는 중…" : NAMES[kind]}
          </Button>
        ))}
      </div>
      <ProblemBanner error={error} />
    </div>
  );
}
