import { Lock } from "lucide-react";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { LOCKED_NOTE, LOCKED_TITLE } from "@/lib/lockedDoc";

/** 잠긴 문서 안내(ADR 0108) — 오류(빨강)가 아니라 안내로 보인다. [다시 시도]는 없다(다시 해도 같다). */
export function LockedNotice({ detail, className }: { detail?: string; className?: string }) {
  return (
    <Alert variant="warning" role="alert" className={className} data-locked="true">
      <Lock aria-hidden="true" />
      <div className="min-w-0 flex-1">
        <AlertTitle>{LOCKED_TITLE}</AlertTitle>
        <AlertDescription className="break-words">{detail?.trim() || LOCKED_NOTE}</AlertDescription>
      </div>
    </Alert>
  );
}
