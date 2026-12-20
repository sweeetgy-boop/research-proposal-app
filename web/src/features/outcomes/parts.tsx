/** 예상 성과(안) 패널 공용 부품 (ADR 0097) — 머리글·[받기] 단추·AI 기다림. */
import { Lightbulb } from "lucide-react";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { Button } from "@/components/ui/button";
import { ProblemBanner } from "@/components/ProblemBanner";
import type { SuggestBody } from "./api";
import { PANEL_TITLE, type useSuggest } from "./suggest";

export function PanelHeader({ id, description }: { id: string; description: string }) {
  return (
    <div className="space-y-1">
      <h2 id={id} className="flex items-center gap-2 text-lg font-bold tracking-tight">
        <Lightbulb className="size-5" aria-hidden="true" />
        {PANEL_TITLE}
      </h2>
      <p className="text-sm text-muted-foreground">{description}</p>
    </div>
  );
}

export function SuggestButton({
  call,
  body,
  again,
  disabled,
}: {
  call: ReturnType<typeof useSuggest>;
  body: SuggestBody | null;
  again: boolean;
  disabled?: boolean;
}) {
  return (
    <div className="space-y-2">
      <Button type="button" variant={again ? "outline" : "default"} disabled={!body || call.pending || disabled} onClick={() => body && void call.run(body)}>
        {again ? "예상 성과(안) 다시 받기" : "예상 성과(안) 받기"}
      </Button>
      <AiWaiting pending={call.pending} elapsed={call.elapsed} onCancel={call.cancel} what="기존 특허·논문 찾기와 AI 추천" />
      <AiCancelledNote show={call.cancelled && !call.pending} />
      <ProblemBanner error={call.error} />
    </div>
  );
}
