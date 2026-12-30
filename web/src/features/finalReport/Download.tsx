/** 한글 파일 — 저장된 지금 내용으로 만든다. 만들 때의 알림(어림한 쪽 번호·글꼴·빈칸 …)은 서버의 글 그대로. */
import * as React from "react";
import { Download as Icon } from "lucide-react";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { Button } from "@/components/ui/button";
import { downloadBlob } from "@/features/plans/download";
import { askRating } from "@/features/ratings/ask";
import { downloadHwpx, getNotices, type ReportView } from "./api";

type Notices = Awaited<ReturnType<typeof getNotices>>["notices"];

export function Download({ view }: { view: ReportView }) {
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<unknown>(null);
  const [notices, setNotices] = React.useState<{ version: number; items: Notices } | null>(null);
  const work = async (job: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    try {
      await job();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const look = async () => setNotices({ version: view.version, items: (await getNotices(view.doc_id)).notices });
  const save = async () => {
    const out = await downloadHwpx(view.doc_id);
    downloadBlob(out.blob, out.filename);
    askRating({ source: "doc", id: view.doc_id });
    if (view.editable && out.notices > 0) await look();
  };
  const shown = notices?.version === view.version ? notices.items : null;
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap gap-2">
        <Button disabled={busy} onClick={() => void work(save)}>
          <Icon aria-hidden="true" />
          {busy ? "만드는 중…" : "한글 파일 내려받기"}
        </Button>
        {view.editable && (
          <Button variant="outline" disabled={busy} onClick={() => void work(look)}>
            알림 먼저 보기
          </Button>
        )}
      </div>
      <ProblemBanner error={error} />
      {shown && (
        <div role="status" data-testid="hwpx-notices" className="text-sm">
          {shown.length === 0 ? (
            <p className="text-muted-foreground">알릴 것이 없습니다.</p>
          ) : (
            <ul className="list-disc space-y-1 rounded-md bg-apricot/40 py-2 pl-7 pr-3">
              {shown.map((n, i) => (
                <UntrustedText key={i} as="li" className="break-words" text={n.message} />
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
