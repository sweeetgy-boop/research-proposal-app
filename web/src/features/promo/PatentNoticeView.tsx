/** 특허 안내 (ADR 0106 덧붙임) — 출원 전 주의(경고 + 기술 세부 제외)는 경고 상자, 출원 완료 표시는 안내 한 줄만. */
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import type { CautionView } from "./api";

export function PatentNoticeView({ caution }: { caution: CautionView }) {
  if (caution.on && caution.title)
    return (
      <Alert variant="warning" role="status" aria-label="특허 안내" data-testid="promo-caution">
        <AlertDescription>
          <AlertTitle>{caution.title}</AlertTitle>
          <p>{caution.text}</p>
        </AlertDescription>
      </Alert>
    );
  if (caution.filed_notice)
    return (
      <p role="status" aria-label="특허 안내" className="text-sm text-muted-foreground" data-testid="promo-filed-notice">
        {caution.filed_notice}
      </p>
    );
  return null;
}
