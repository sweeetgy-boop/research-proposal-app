/** 초안이 있는 run 에서 ①·② 입력을 저장할 때 (항목 17):
 *  미리보기(바뀐 칸·관련 섹션) → 바뀐 것이 있으면 세 가지 선택 대화상자 → 다시 쓰기(새 버전).
 *  소요예산은 산출내역 화면도 바꾼다 — 미리보기와 저장 직전에 입력을 새로 읽어, 이 화면에서 고치지 않은 칸은 최신
 *  값을 싣는다(`freshBudget.ts`). 화면이 소요예산을 고칠 수 있으면 `save` 에 처음 보여 준 값(shownBudget)을 준다.
 *  레인 A·B 의 ①·② 화면도 이 훅과 <ChangeDialog {...dialog} /> 를 그대로 쓰면 같은 흐름이 된다. */
import * as React from "react";
import { useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "react-router";
import { getRunInputs } from "@/api/endpoints-format";
import { formatKeys, usePreviewRequestChange, useRegenerate } from "@/api/hooks-format";
import type { ProposalRequest, RegenerateMode, RequestPreviewOut } from "@/api/types";
import { useToast } from "@/components/ui/toast";
import type { ChangeDialogProps } from "./ChangeDialog";
import { mergeBudget } from "./freshBudget";

export function useRunChangeSave(runId: string, baseVersion: number | null) {
  const navigate = useNavigate();
  const { toast } = useToast();
  const preview = usePreviewRequestChange(runId);
  const regen = useRegenerate(runId);
  const qc = useQueryClient();
  const [reading, setReading] = React.useState(false);
  const [readError, setReadError] = React.useState<unknown>(null);
  const [pending, setPending] = React.useState<{ request: ProposalRequest; shownBudget: ProposalRequest["budget"]; priority: string[] | null; out: RequestPreviewOut } | null>(null);

  /** 저장된 입력을 새로 읽어, 고치지 않은 소요예산 칸을 최신 값으로 바꾼 요청. 읽지 못하면 null(저장하지 않는다) */
  const withLatestBudget = async (request: ProposalRequest, shown: ProposalRequest["budget"]): Promise<ProposalRequest | null> => {
    setReading(true);
    setReadError(null);
    try {
      const latest = await getRunInputs(runId);
      qc.setQueryData(formatKeys.inputs(runId), latest);
      return { ...request, budget: mergeBudget(shown, request.budget, latest.request.budget) };
    } catch (err) {
      setReadError(err);
      return null;
    } finally {
      setReading(false);
    }
  };

  /** shownBudget 을 주지 않으면 이 화면은 소요예산을 고치지 않는 것으로 본다 */
  const save = async (mine: ProposalRequest, priority: string[] | null = null, shownBudget: ProposalRequest["budget"] = mine.budget): Promise<void> => {
    const request = await withLatestBudget(mine, shownBudget);
    if (!request) return;
    try {
      const out = await preview.mutateAsync({ request, priority_evidence: priority });
      if (out.fields.length === 0) {
        toast("바뀐 내용이 없습니다.");
        return;
      }
      regen.reset();
      setPending({ request: mine, shownBudget, priority, out });
    } catch {
      /* preview.error 를 화면이 보여 준다 */
    }
  };

  const close = () => {
    setReadError(null);
    setPending(null);
  };

  const viewOnly = () => {
    setPending(null);
    navigate(`/runs/${runId}/draft`);
  };

  const run = async (mode: RegenerateMode) => {
    if (!pending) return;
    // 창을 띄워 둔 사이에 산출내역이 저장됐을 수 있다
    const request = await withLatestBudget(pending.request, pending.shownBudget);
    if (!request) return;
    try {
      const out = await regen.mutateAsync({
        request,
        priority_evidence: pending.priority,
        mode,
        base_version: baseVersion,
      });
      setPending(null);
      if (out.saved_only) {
        toast("입력만 저장했습니다 — 다시 쓸 섹션이 없습니다(양식 칸에만 들어가는 값).", "success");
      } else {
        const done = out.regenerated.map((s) => s.title).join(", ");
        const kept = out.failed.length ? ` · 이전 내용 유지: ${out.failed.map((s) => s.title).join(", ")}` : "";
        toast(`새 버전 v${out.version}: ${done} 다시 씀${kept}`, out.failed.length ? "info" : "success");
      }
      navigate(`/runs/${runId}/draft`);
    } catch {
      /* regen.error 를 대화상자가 보여 준다 */
    }
  };

  const dialog: ChangeDialogProps = {
    open: pending !== null,
    preview: pending?.out ?? null,
    busy: regen.isPending || (pending !== null && reading),
    error: readError ?? regen.error,
    onClose: close,
    onViewOnly: viewOnly,
    onRegenerate: (mode) => void run(mode),
  };
  return { save, previewing: preview.isPending || (pending === null && reading), previewError: preview.error ?? (pending === null ? readError : null), dialog };
}
