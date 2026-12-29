import * as React from "react";
import { problemLabel, severityLabel } from "@/lib/labels";
import { Link } from "react-router";
import { Download, FileCheck2, ImageIcon, RotateCcw } from "lucide-react";
import { useRunContext } from "./useRunContext";
import { useDraft, useFinalize, useRenderCheck, useReopen } from "@/api/hooks";
import type { FinalizeIn } from "@/api/types";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog } from "@/components/ui/dialog";
import { Select } from "@/components/ui/select";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { useToast } from "@/components/ui/toast";
import { sectionTitle } from "@/lib/sections";
import { canFinalize } from "@/lib/runSteps";
import { askRating } from "@/features/ratings/ask";
import { FeaturePanels } from "@/app/FeaturePanels";

/** 점검 응답에 실려 오는 별첨 결과(ADR 0116) — 별첨이 없는 제안서의 응답에는 이 칸이 없다 */
interface AppendixInfo {
  appendices?: string[];
  appendix_failed?: string[];
}
const appendixInfo = (check: unknown): { attached: string[]; failed: string[] } => {
  const c = (check ?? {}) as AppendixInfo;
  return { attached: c.appendices ?? [], failed: c.appendix_failed ?? [] };
};

/** 실용화 계획 체크 칸에서 바꾼 것 — {항목: 체크함(true)·풀었음(false)} */
type CheckEdits = Record<string, boolean>;
const withEdits = (saved: string[], edits: CheckEdits): string[] => [
  ...saved.filter((k) => edits[k] !== false),
  ...Object.keys(edits).filter((k) => edits[k] && !saved.includes(k)),
];
/** 저장된 값으로 되돌려 놓았으면 바꾼 것이 아니다 — 체크했다가 푼 항목이 다른 창에서 한 체크를 빼지 않게 */
const withEdit = (edits: CheckEdits, key: string, on: boolean, saved: string[]): CheckEdits => {
  const next = { ...edits, [key]: on };
  if (on === saved.includes(key)) delete next[key];
  return next;
};
/** 바꾼 것 가운데 저장된 값과 다른 것만 */
const stillUnsaved = (since: CheckEdits, saved: string[]): CheckEdits => Object.fromEntries(Object.entries(since).filter(([k, on]) => on !== saved.includes(k)));
/** 보낸 항목을 만드는 동안 다시 바꿨으면 그 마지막 뜻을 남긴다 — 저장됐는지 모를 때(실패·다시 읽기 실패) */
const withLatest = (edits: CheckEdits, since: CheckEdits, sent: CheckEdits): CheckEdits => ({ ...edits, ...Object.fromEntries(Object.entries(since).filter(([k]) => k in sent)) });
const sameSet = (a: string[], b: string[]) => a.length === b.length && a.every((k) => b.includes(k));
/** 화면에 보이던 것과 실제로 들어간 것이 다르면 한 줄 — 다른 창에서 바뀐 항목 */
const elsewhereNote = (shown: string[], sent: string[], names: (ids: string[]) => string): string | null => {
  const more = names(sent.filter((k) => !shown.includes(k)));
  const less = names(shown.filter((k) => !sent.includes(k)));
  if (!more && !less) return null;
  return `다른 창에서 바뀐 실용화 계획 체크를 함께 반영했습니다 — ${[more && `더해진 항목: ${more}`, less && `빠진 항목: ${less}`].filter(Boolean).join(" / ")}`;
};

export default function Finalize() {
  const { run, refetch } = useRunContext();
  const id = run.run_id;
  const draft = useDraft(id);
  const check = useRenderCheck(id);
  const finalize = useFinalize(id);
  const reopen = useReopen(id);
  const { toast } = useToast();
  const gate = canFinalize(run);

  const choiceSections = (draft.data?.sections ?? []).filter((s) => s.choices);
  const [taskType, setTaskType] = React.useState<string>("");
  // 실용화 계획 — 확정한 것만 체크로 보인다. AI 제안은 "AI 제안" 글로만 (ADR 0123). 이 화면에서 바꾼 것(더함·뺌)만
  // 따로 들고, 저장된 값 위에 얹어 보이고 보낸다 — 다른 창·아래 패널에서 체크한 것을 지우지 않는다
  const [utilEdits, setUtilEdits] = React.useState<CheckEdits>({});
  const utilRow = draft.data?.sections.find((s) => s.key === "utilization")?.choices;
  const utilSaved = React.useMemo(() => (utilRow?.confirmed ?? []).map((c) => c.id), [utilRow]);
  const utilization = withEdits(utilSaved, utilEdits);
  const unsaved = stillUnsaved(utilEdits, utilSaved); // 아래 패널·다른 창에서 이미 저장한 것은 뺀다
  const [preparing, setPreparing] = React.useState(false); // 단추를 누른 때부터 저장된 값을 새로 읽을 때까지
  const sending = React.useRef(false); // 화면이 다시 그려지기 전에 두 번 눌러도 한 번만
  const since = React.useRef<CheckEdits>({}); // 단추를 누른 뒤 바꾼 체크 — 이번에 보낸 것에는 없다
  const [late, setLate] = React.useState(false);
  const [notSent, setNotSent] = React.useState(false);
  const [merged, setMerged] = React.useState<string | null>(null);
  const [strategy, setStrategy] = React.useState<string[]>([]);
  const [version, setVersion] = React.useState<number | "">("");
  // 제안자 정보 — 이 화면의 메모리에만, 마무리 요청 본문으로만 보낸다 (저장 금지)
  const [proposer, setProposer] = React.useState({ department: "", proposed_on: "", p_rank: "", p_name: "", p_phone: "", h_rank: "", h_name: "", h_phone: "" });
  const [lastCheck, setLastCheck] = React.useState<{ count: number; version: string | null; attached: string[]; failed: string[] } | null>(null);
  // [G] 확인 전 그림(넣은 것만) — 마무리 전에 한 번 더 묻는다
  const unconfirmedFigures = (draft.data?.figures ?? []).filter((f) => f.included && !f.confirmed);
  const [askFigures, setAskFigures] = React.useState(false);

  // 제안값(또는 확정값)을 초기 선택으로 — 실용화 계획은 빼고
  React.useEffect(() => {
    if (!draft.data) return;
    for (const s of draft.data.sections) {
      if (!s.choices) continue;
      const ids = (s.choices.confirmed ?? s.choices.proposed).map((c) => c.id);
      if (s.key === "task_type") setTaskType((v) => v || ids[0] || "");
      if (s.key === "strategy_alignment") setStrategy((v) => (v.length ? v : ids));
    }
  }, [draft.data]);

  // 체크 없음은 체크 칸 아래에서 한 번만 알린다 — 옆 점검 목록에서는 같은 줄을 뺀다
  const noneChecked = !!utilRow && utilRow.options.length > 0 && utilization.length === 0;
  const notes = (check.data?.notes ?? []).filter((n) => n !== check.data?.unchecked);
  const noticeCount = (check.data?.count ?? 0) - ((check.data?.notes.length ?? 0) - notes.length);

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (unconfirmedFigures.length > 0) {
      setAskFigures(true);
      return;
    }
    void runFinalize();
  };

  /** 저장된 체크를 새로 읽어 이 화면에서 바꾼 것만 얹는다. 읽지 못하면 null — 그때는 보내지 않는다 */
  const latestUtilization = async (): Promise<{ send: string[] | null; note: string | null } | null> => {
    const read = await draft.refetch();
    if (read.isError || !read.data) return null;
    const row = read.data.sections.find((s) => s.key === "utilization")?.choices;
    const fresh = (row?.confirmed ?? []).map((c) => c.id);
    const next = withEdits(fresh, utilEdits);
    const names = (ids: string[]) => ids.map((i) => row?.options.find((o) => o.id === i)?.label ?? "").filter(Boolean).join(", ");
    return { send: sameSet(next, fresh) ? null : next, note: elsewhereNote(utilization, next, names) };
  };

  const runFinalize = async () => {
    setAskFigures(false);
    if (sending.current) return;
    sending.current = true;
    since.current = {};
    setPreparing(true);
    try {
      await sendFinalize(utilEdits);
    } finally {
      sending.current = false;
      setPreparing(false);
    }
  };

  const sendFinalize = async (sent: CheckEdits) => {
    setNotSent(false);
    setMerged(null);
    setLate(false);
    const latest = await latestUtilization();
    if (!latest) {
      setNotSent(true);
      return;
    }
    setMerged(latest.note);
    const body: FinalizeIn = {
      task_type: taskType || null,
      utilization: latest.send, // 바꾼 것이 없으면 저장된 확정값 그대로, 모두 풀었으면 빈칸으로
      strategy: strategy.length ? strategy : null,
      department: proposer.department,
      proposed_on: proposer.proposed_on,
      proposer: { rank: proposer.p_rank, name: proposer.p_name, phone: proposer.p_phone },
      head: { rank: proposer.h_rank, name: proposer.h_name, phone: proposer.h_phone },
      version: version === "" ? null : version,
    };
    try {
      const out = await finalize.mutateAsync(body);
      const url = URL.createObjectURL(out.blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = out.filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
      askRating({ source: "run", id });
      setLastCheck({ count: out.check?.count ?? 0, version: out.version, ...appendixInfo(out.check) });
      toast(`${out.filename} 을 내려받았습니다.`, "success");
      refetch();
      check.refetch();
      // 저장된 값에 보낸 것이 들어갔다 — 보낸 것만 비우고, 만드는 동안 바꾼 것은 남긴다
      const read = await draft.refetch();
      if (read.isError || !read.data) {
        setUtilEdits((e) => withLatest(e, since.current, sent));
        return;
      }
      const left = stillUnsaved(since.current, (read.data.sections.find((s) => s.key === "utilization")?.choices?.confirmed ?? []).map((c) => c.id));
      setUtilEdits(left);
      setLate(Object.keys(left).length > 0);
    } catch {
      setUtilEdits((e) => withLatest(e, since.current, sent)); // banner — 고른 것은 그대로
    }
  };

  const set = (k: keyof typeof proposer) => (e: React.ChangeEvent<HTMLInputElement>) => setProposer((p) => ({ ...p, [k]: e.target.value }));

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
      <form onSubmit={submit} className="min-w-0 space-y-6">
        <div>
          <h2 className="text-lg font-semibold">⑥ 최종 마무리 및 다운로드</h2>
          <p className="text-sm text-muted-foreground">선택형 칸을 확정하고 제안자 정보를 넣어 HWPX 양식을 받습니다. 제안자 정보는 파일에만 들어가고 서버에 저장되지 않습니다.</p>
        </div>

        {!gate.ok && (
          <Alert variant="warning" role="status">
            <FileCheck2 aria-hidden="true" />
            <div>
              <AlertTitle>아직 마무리할 수 없습니다</AlertTitle>
              <AlertDescription>{gate.reason}</AlertDescription>
            </div>
          </Alert>
        )}
        {run.flow.stale && (
          <Alert variant="warning" role="status">
            <FileCheck2 aria-hidden="true" />
            <div>
              <AlertTitle>최종 검토 이후 수정 {run.flow.stale_edits}건</AlertTitle>
              <AlertDescription>검토받지 않은 수정이 들어간 채로 마무리됩니다. 원하면 최종 검토를 다시 받으십시오.</AlertDescription>
            </div>
          </Alert>
        )}
        {unconfirmedFigures.length > 0 && (
          <Alert variant="info" role="status">
            <ImageIcon aria-hidden="true" />
            <div>
              <AlertTitle>확인 전 그림 {unconfirmedFigures.length}개</AlertTitle>
              <AlertDescription>
                직접 수정 화면의 그림 카드에서 [확인함]을 누르십시오 — AI 가 그린 숫자·글자를 원문과 맞춰 보는 단계입니다.{" "}
                <Link to={`/runs/${id}/edit`} className="underline">
                  직접 수정으로
                </Link>
              </AlertDescription>
            </div>
          </Alert>
        )}
        {run.status === "finalized" && (
          <Alert variant="success" role="status">
            <FileCheck2 aria-hidden="true" />
            <div className="flex-1">
              <AlertTitle>마무리됨</AlertTitle>
              <AlertDescription>다시 내려받을 수 있고, 수정하려면 다시 열어야 합니다.</AlertDescription>
              <Button type="button" variant="outline" size="sm" className="mt-2" onClick={() => reopen.mutate(undefined, { onSuccess: () => toast("다시 열었습니다 (수정 중).") })} disabled={reopen.isPending}>
                <RotateCcw aria-hidden="true" />
                다시 열기 (수정 중으로)
              </Button>
              <ProblemBanner error={reopen.error} className="mt-2" />
            </div>
          </Alert>
        )}

        <fieldset className="space-y-4 rounded-lg border bg-card p-4" disabled={!gate.ok}>
          <legend className="px-1 font-semibold">선택형 확정 (체크 칸)</legend>
          {draft.isPending && <SkeletonBlock lines={4} />}
          {choiceSections.map((s) => {
            const c = s.choices!;
            if (s.key === "task_type") {
              return (
                <div key={s.key} role="radiogroup" aria-labelledby="tt-h" className="space-y-1">
                  <p id="tt-h" className="text-sm font-medium">{sectionTitle(s.key)} <span className="text-xs text-muted-foreground">(제안값: {c.proposed.map((x) => x.label).join(", ") || "없음"})</span></p>
                  <div className="flex flex-wrap gap-3">
                    {c.options.map((o) => (
                      <Label key={o.id} className="flex items-center gap-1.5 font-normal">
                        <input type="radio" name="task_type" value={o.id} checked={taskType === o.id} onChange={() => setTaskType(o.id)} className="size-4 accent-primary" />
                        {o.label}
                      </Label>
                    ))}
                  </div>
                </div>
              );
            }
            const value = s.key === "utilization" ? utilization : strategy;
            const byHand = s.key === "utilization";
            const pick = (key: string, on: boolean) => {
              if (!byHand) return setStrategy(on ? [...strategy, key] : strategy.filter((x) => x !== key));
              since.current = { ...since.current, [key]: on };
              setUtilEdits((e) => withEdit(e, key, on, utilSaved));
            };
            const proposed = c.proposed.map((x) => x.label).join(", ") || "없음";
            return (
              <div key={s.key} className="space-y-1">
                <p className="text-sm font-medium">{sectionTitle(s.key)} <span className="text-xs text-muted-foreground">({byHand ? "AI 제안" : "제안값"}: {proposed})</span></p>
                {byHand && <p className="text-xs text-muted-foreground">AI 제안은 체크돼 있지 않습니다. 직접 체크한 항목만 문서에 들어갑니다.</p>}
                {c.options.length === 0 ? (
                  <p className="text-sm text-muted-foreground">선택지 목록이 비어 있어 빈칸으로 나갑니다.</p>
                ) : (
                  <div className="grid gap-1 sm:grid-cols-2">
                    {c.options.map((o) => (
                      <Label key={o.id} className="flex items-start gap-1.5 font-normal leading-snug">
                        <Checkbox
                          checked={value.includes(o.id)}
                          onChange={(e) => pick(o.id, e.target.checked)}
                          className="mt-0.5"
                        />
                        {o.label}
                      </Label>
                    ))}
                  </div>
                )}
                {byHand && late && Object.keys(unsaved).length > 0 && (
                  <p role="status" className="break-words rounded-lg border border-warning/40 bg-apricot px-3 py-2 text-sm text-apricot-foreground" data-testid="utilization-late">
                    아직 저장 전: {c.options.filter((o) => o.id in unsaved).map((o) => `${o.label}(${unsaved[o.id] ? "체크함" : "풀었음"})`).join(", ")}. 방금 받은 파일에는 들어가지 않았습니다. 다시 내려받으면 들어갑니다.
                  </p>
                )}
                {byHand && noneChecked && (
                  <p role="status" className="break-words rounded-lg border border-warning/40 bg-apricot px-3 py-2 text-sm text-apricot-foreground" data-testid="utilization-none">
                    실용화 계획에 체크한 항목이 없습니다. 이대로 내려받으면 가~차가 빈칸으로 나갑니다.
                  </p>
                )}
              </div>
            );
          })}
        </fieldset>

        <fieldset className="space-y-4 rounded-lg border bg-card p-4" disabled={!gate.ok}>
          <legend className="px-1 font-semibold">제안자 정보 (저장하지 않음)</legend>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <Label htmlFor="dept">제안부서</Label>
              <Input id="dept" value={proposer.department} onChange={set("department")} maxLength={100} autoComplete="organization" />
            </div>
            <div className="space-y-1">
              <Label htmlFor="date">제안일자 (비우면 오늘)</Label>
              <Input id="date" value={proposer.proposed_on} onChange={set("proposed_on")} maxLength={20} placeholder="2026. 10. 27." autoComplete="off" />
            </div>
          </div>
          {(["p", "h"] as const).map((who) => (
            <div key={who} className="grid gap-3 sm:grid-cols-3">
              <div className="space-y-1">
                <Label htmlFor={`${who}-rank`}>{who === "p" ? "제안자" : "부서장"} 직급</Label>
                <Input id={`${who}-rank`} value={proposer[`${who}_rank`]} onChange={set(`${who}_rank`)} maxLength={100} autoComplete="off" />
              </div>
              <div className="space-y-1">
                <Label htmlFor={`${who}-name`}>{who === "p" ? "제안자" : "부서장"} 성명</Label>
                <Input id={`${who}-name`} value={proposer[`${who}_name`]} onChange={set(`${who}_name`)} maxLength={100} autoComplete="off" />
              </div>
              <div className="space-y-1">
                <Label htmlFor={`${who}-phone`}>{who === "p" ? "제안자" : "부서장"} 연락처</Label>
                <Input id={`${who}-phone`} value={proposer[`${who}_phone`]} onChange={set(`${who}_phone`)} maxLength={100} autoComplete="off" inputMode="tel" />
              </div>
            </div>
          ))}
          <div className="space-y-1 sm:w-48">
            <Label htmlFor="ver">마무리할 버전</Label>
            <Select id="ver" value={version} onChange={(e) => setVersion(e.target.value === "" ? "" : Number(e.target.value))}>
              <option value="">최신 (v{run.draft_version})</option>
              {(draft.data?.versions ?? []).map((v) => (
                <option key={v} value={v}>v{v}</option>
              ))}
            </Select>
          </div>
        </fieldset>

        {/* 기능이 건 패널 자리(ADR 0116) — 건 기능이 없거나 꺼져 있으면 아무것도 그리지 않는다 */}
        <FeaturePanels slot="finalize" props={{ runId: id, version: version === "" ? run.draft_version || null : version, status: run.status, utilization, utilizationSaved: utilSaved }} inForm />
        <ProblemBanner error={finalize.error} />
        {notSent && (
          <Alert variant="warning" role="alert" data-testid="finalize-not-sent">
            <FileCheck2 aria-hidden="true" />
            <div>
              <AlertTitle>내려받지 않았습니다</AlertTitle>
              <AlertDescription>저장된 체크를 새로 읽지 못해 보내지 않았습니다. 고른 것은 그대로 있습니다. 잠시 뒤 다시 눌러 주십시오.</AlertDescription>
            </div>
          </Alert>
        )}
        {merged && !preparing && !finalize.error && (
          <p role="status" className="break-words text-sm text-muted-foreground" data-testid="utilization-merged">
            {merged}
          </p>
        )}
        {lastCheck && lastCheck.failed.length > 0 && (
          <Alert variant="warning" role="status">
            <FileCheck2 aria-hidden="true" />
            <div>
              <AlertTitle>별첨 {lastCheck.failed.length}건을 붙이지 못했습니다</AlertTitle>
              <AlertDescription>
                내려받은 파일에는 이 별첨이 없습니다: <UntrustedText text={lastCheck.failed.join(", ")} />. 잠시 뒤 다시 내려받아도 같으면 관리자에게 알려 주십시오.
              </AlertDescription>
            </div>
          </Alert>
        )}
        <div className="flex flex-wrap items-center justify-end gap-2">
          {lastCheck && (
            <span className="text-sm text-muted-foreground" role="status">
              v{lastCheck.version} 파일 생성 · 렌더 점검 알림 {lastCheck.count}건
              {lastCheck.attached.length > 0 && ` · 별첨 ${lastCheck.attached.length}건 포함`}
            </span>
          )}
          <Button type="submit" disabled={!gate.ok || preparing}>
            <Download aria-hidden="true" />
            {preparing ? "양식 만드는 중…" : "HWPX 내려받기"}
          </Button>
        </div>
      </form>

      {askFigures && (
        <Dialog
          open
          onClose={() => setAskFigures(false)}
          title="그림을 확인하지 않았습니다. 그대로 진행할까요?"
          description={`확인 전 그림 ${unconfirmedFigures.length}개가 양식에 들어갑니다.`}
          footer={
            <>
              <Button variant="outline" onClick={() => setAskFigures(false)}>
                취소
              </Button>
              <Button onClick={() => void runFinalize()} disabled={preparing}>
                그대로 진행
              </Button>
            </>
          }
        >
          <ul className="list-disc space-y-1 pl-5 text-sm">
            {unconfirmedFigures.map((f) => (
              <li key={f.id}>
                {f.label} <span className="text-muted-foreground">({sectionTitle(f.section)})</span>
              </li>
            ))}
          </ul>
        </Dialog>
      )}

      <aside className="min-w-0">
        <section aria-labelledby="rc-h" className="rounded-lg border bg-card p-3">
          <h2 id="rc-h" className="mb-2 text-base font-semibold">렌더 전 점검</h2>
          {check.isPending ? (
            <SkeletonBlock lines={3} />
          ) : check.error ? (
            <ProblemBanner error={check.error} onRetry={() => check.refetch()} />
          ) : check.data ? (
            noticeCount === 0 ? (
              <p className="text-sm text-muted-foreground">알림이 없습니다.</p>
            ) : (
              <div className="space-y-2 text-sm">
                <p>알림 {noticeCount}건 — 렌더를 막지 않습니다.</p>
                {check.data.unsupported_numbers > 0 && (
                  <p className="font-medium text-warning">근거 없는 수치 알림 {check.data.unsupported_numbers}건 — 입력·근거에 없는 수치는 양식에서 직접 확인하거나 지우십시오.</p>
                )}
                <ul className="space-y-1">
                  {check.data.unresolved.map((p, i) => (
                    <li key={`u${i}`} className="flex flex-wrap gap-1">
                      <Badge variant={p.severity === "error" ? "destructive" : "warning"}>{severityLabel(p)}</Badge>
                      <span className="font-medium">{problemLabel(p)}</span>
                      <span className="text-muted-foreground">{sectionTitle(p.section)}{p.sentence !== null ? ` 문장 ${p.sentence + 1}` : ""}:</span>
                      <UntrustedText text={p.message} />
                    </li>
                  ))}
                  {check.data.overflow.map((o, i) => (
                    <li key={`o${i}`}>
                      <Badge variant="warning">칸 길이 초과</Badge> {o.label} {o.chars}자 &gt; {o.limit}자 ({o.kind === "line" ? "한 줄 칸" : "본문 상한"})
                    </li>
                  ))}
                  {notes.map((n, i) => (
                    <li key={`n${i}`} className="text-muted-foreground"><UntrustedText text={n} /></li>
                  ))}
                </ul>
              </div>
            )
          ) : null}
          {appendixInfo(check.data).attached.length > 0 && (
            <p className="mt-2 text-sm" data-appendix-planned>
              별첨 {appendixInfo(check.data).attached.length}건이 파일 끝에 붙습니다: <UntrustedText text={appendixInfo(check.data).attached.join(", ")} />
            </p>
          )}
        </section>
      </aside>
    </div>
  );
}
