import { TriangleAlert } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { isApiError } from "@/api/client";
import { problemTitle } from "@/lib/problemTitle";
import { LockedNotice } from "@/components/LockedNotice";
import { lockedDetail } from "@/lib/lockedDoc";

/** problem+json 오류 표시 — 머리말(상태별 한국어) + detail(한국어). 네트워크 오류도 같은 모양으로.
 *  잠긴 문서(`code: doc_locked`, ADR 0108)는 일반 오류가 아니라 잠김 안내로 보인다 — 기능 화면이 잠긴
 *  문서 주소로 열려도 같은 문구다. */
export function ProblemBanner({
  error,
  onRetry,
  className,
}: {
  error: unknown;
  onRetry?: () => void;
  className?: string;
}) {
  if (!error) return null;
  const locked = lockedDetail(error);
  if (locked) return <LockedNotice detail={locked} className={className} />;
  let title = "오류";
  let detail = "요청을 처리하지 못했습니다.";
  if (isApiError(error)) {
    title = problemTitle(error.status);
    detail = error.problem.detail;
  } else if (error instanceof Error) {
    title = "연결 오류";
    detail = error.message === "Failed to fetch" ? "서버에 연결할 수 없습니다." : error.message;
  }
  return (
    <Alert variant="destructive" role="alert" className={className}>
      <TriangleAlert aria-hidden="true" />
      <div className="flex-1">
        <AlertTitle>{title}</AlertTitle>
        <AlertDescription>{detail}</AlertDescription>
        {onRetry && (
          <Button variant="outline" size="sm" className="mt-3" onClick={onRetry}>
            다시 시도
          </Button>
        )}
      </div>
    </Alert>
  );
}
