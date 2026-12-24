/** 관리자 화면 "원문공개 확인" 탭 (ADR 0106 덧붙임 · ADR 0107 · ADR 0112) — 원문공개 칸이 없어 연구과제 홍보문 종료 단계 목록에서 빠지는 공시 요약문.
 *  - [알리오 자료로 채우기]: 앱에 들어온 알리오 자료의 공개 여부와 과제명·연도가 확실히 맞는 것만 켠다(미리보기 → 확인 → 채움).
 *    알리오에서 비공개로 확인된 요약문은 잠긴다(손으로도 켤 수 없다).
 *  - 나머지는 줄을 골라 한꺼번에 켜고 끈다(확인 창). 줄 하나는 그 줄의 [켜기]/[끄기]로 바로.
 *  - [처음 상태로]: 잠긴 줄·관리자가 끈 줄·켜진 줄을 처음 상태(기본 제외)로 되돌린다(확인 창 — 줄 하나, 고른 여러 건, 보이는 잠긴 줄).
 *    되돌려도 켜지지 않는다(켜져 있던 줄은 꺼진다 — 확인 창이 무엇이 바뀌는지 적는다). 되돌린 줄은 "되돌린 적 있음"으로 보이고,
 *    알리오 자료로 채울 때 골라야 채워진다. 되돌린 기록을 읽지 못하는 동안에는 처음 상태인 줄을 모두 골라야 채운다(서버가 정한다).
 *  확인은 '알 수 없음'만 풀어 준다 — 비공개 표시·사내 전용·진행 중인 요약문은 이 목록에 없고 켤 수도 없다(서버가 정한다).
 *  관리자 토큰만(서버도 403). 글은 수집 자료(비신뢰) — 글자로만 그린다. 내부 번호는 그리지 않는다. */
import * as React from "react";
import { useQueryClient } from "@tanstack/react-query";
import { FileQuestion, Lock, Search } from "lucide-react";
import { EmptyState } from "@/components/EmptyState";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { SkeletonBlock } from "@/components/ui/skeleton";
import {
  fillDisclosure,
  promoKeys,
  resetDisclosure,
  setDisclosure,
  setDisclosureMany,
  useDisclosure,
  type DisclosureFill,
  type DisclosureFillLine,
  type DisclosureList,
  type DisclosureRow,
} from "./api";
import {
  BULK_MAX,
  alioCheckLine,
  alioCountsLine,
  alioLine,
  countsLine,
  filterRows,
  pickedTitles,
  resetCountsLine,
  resetDescription,
  resetEffects,
  resetTitle,
  resettable,
  rowId,
  rowMeta,
  rowStatus,
  selectable,
  withRow,
  type ResetAsk,
} from "./disclosure";

const NO_TITLE = "제목 없는 요약문";

function Row({
  row,
  picked,
  onPick,
  onReset,
  onError,
}: {
  row: DisclosureRow;
  picked: boolean;
  onPick: (on: boolean) => void;
  /** [처음 상태로] — 확인 창을 연다(바로 보내지 않는다) */
  onReset: () => void;
  onError: (e: unknown) => void;
}) {
  const qc = useQueryClient();
  const [busy, setBusy] = React.useState(false);
  const id = React.useId();
  const meta = rowMeta(row);
  const alio = alioLine(row.alio);
  const check = alioCheckLine(row.alio);
  const toggle = async (on: boolean) => {
    setBusy(true);
    onError(null);
    try {
      const out = await setDisclosure(rowId(row), on);
      qc.setQueryData<DisclosureList>(promoKeys.disclosure, (old) => (old ? withRow(old, out.row) : old));
    } catch (e) {
      onError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <li className="flex flex-wrap items-start gap-3 rounded-lg border p-3" data-testid="promo-disclosure-row">
      <Checkbox
        id={id}
        checked={picked}
        disabled={!selectable(row)}
        onChange={(e) => onPick(e.target.checked)}
        className="mt-0.5"
        aria-describedby={`${id}-state`}
      />
      <div className="min-w-0 flex-1 basis-48">
        <label htmlFor={id} className="block cursor-pointer break-words font-medium">
          {row.title || NO_TITLE}
        </label>
        <p id={`${id}-state`} className="break-words text-sm text-muted-foreground">
          {meta}
          {meta ? " · " : ""}
          {rowStatus(row)}
        </p>
        {alio && <p className="break-words text-xs text-muted-foreground">{alio}</p>}
        {check && <p className="break-words text-xs font-medium text-apricot-foreground">{check}</p>}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {row.locked ? (
          <Badge variant="warning" className="gap-1">
            <Lock className="size-3" aria-hidden="true" />
            켤 수 없음
          </Badge>
        ) : (
          <Button
            variant={row.on ? "outline" : "secondary"}
            size="sm"
            disabled={busy}
            aria-label={`${row.title || NO_TITLE} 공개 확인 ${row.on ? "끄기" : "켜기"}`}
            onClick={() => void toggle(!row.on)}
          >
            {row.on ? "끄기" : "켜기"}
          </Button>
        )}
        {/* 잠긴 줄에는 [켜기]가 없다 — 그 자리에서 처음 상태로 되돌릴 수 있다. 이미 처음 상태인 줄에는 없다 */}
        {resettable(row) && (
          <Button variant="outline" size="sm" disabled={busy} aria-label={`${row.title || NO_TITLE} 처음 상태로 되돌리기`} onClick={onReset}>
            처음 상태로
          </Button>
        )}
      </div>
    </li>
  );
}

function FillLines({
  title,
  lines,
  picked,
  onPick,
}: {
  title: string;
  lines: DisclosureFillLine[];
  picked: ReadonlySet<string>;
  onPick: (id: string, on: boolean) => void;
}) {
  const base = React.useId();
  if (lines.length === 0) return null;
  return (
    <div className="space-y-1">
      <h3 className="text-sm font-semibold">
        {title} {lines.length}건
      </h3>
      <ul className="space-y-1 text-sm">
        {lines.map((line, i) => {
          const id = `${base}-${i}`;
          const check = alioCheckLine(line.alio);
          const body = (
            <>
              <span className="block font-medium">{line.title}</span>
              <span className="block text-xs text-muted-foreground">{[rowMeta(line), line.action].filter(Boolean).join(" · ")}</span>
              <span className="block text-xs text-muted-foreground">
                맞춘 알리오 항목: {[line.alio.title ? `「${line.alio.title}」` : "", alioLine(line.alio)].filter(Boolean).join(" ")}
              </span>
              {check && <span className="block text-xs font-medium text-apricot-foreground">{check}</span>}
              {line.pick_note && <span className="block text-xs font-medium text-apricot-foreground">{line.pick_note}</span>}
            </>
          );
          return (
            <li key={i} className="flex items-start gap-2 break-words rounded-md border px-2 py-1.5" data-testid="promo-disclosure-fill-line">
              {line.needs_pick ? (
                <>
                  {/* 공시 연도 기준·처음 상태로 되돌린 적 있음 — 기본은 고르지 않은 상태. 관리자가 고른 것만 채운다 */}
                  <Checkbox id={id} className="mt-0.5" checked={picked.has(line.ref.doc_id)} onChange={(e) => onPick(line.ref.doc_id, e.target.checked)} />
                  <label htmlFor={id} className="min-w-0 flex-1 cursor-pointer">
                    {body}
                  </label>
                </>
              ) : (
                <div className="min-w-0 flex-1">{body}</div>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** [알리오 자료로 채우기] — 열리면 미리보기(저장 없음), [채우기]를 눌러야 반영한다 */
function FillDialog({ open, onClose, onDone }: { open: boolean; onClose: () => void; onDone: (out: DisclosureFill) => void }) {
  const [preview, setPreview] = React.useState<DisclosureFill | null>(null);
  const [error, setError] = React.useState<unknown>(null);
  const [busy, setBusy] = React.useState(false);
  // 골라야 채우는 줄(공시 연도 기준·처음 상태로 되돌린 적 있음) 가운데 관리자가 고른 것 — 처음에는 아무것도 고르지 않은 상태
  const [picked, setPicked] = React.useState<ReadonlySet<string>>(new Set());
  const pick = (id: string, on: boolean) =>
    setPicked((old) => {
      const next = new Set(old);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });

  React.useEffect(() => {
    if (!open) return;
    let alive = true;
    setPreview(null);
    setError(null);
    setPicked(new Set());
    fillDisclosure(false)
      .then((out) => {
        if (alive) setPreview(out);
      })
      .catch((e: unknown) => {
        if (alive) setError(e);
      });
    return () => {
      alive = false;
    };
  }, [open]);

  const apply = async () => {
    setBusy(true);
    setError(null);
    try {
      onDone(await fillDisclosure(true, [...picked]));
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  const fill = preview?.fill;
  const todo = fill ? fill.turned_on + fill.locked + fill.turned_off + picked.size : 0;
  // 골라야 채우는 줄을 까닭별로 — 처음 상태로 되돌린 적 있는 것과 공시 연도 기준인 것
  const resetPick = preview?.awaiting_reset_pick ?? 0;
  const yearPick = fill ? Math.max(0, fill.awaiting_pick - resetPick) : 0;
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="알리오 자료로 채우기"
      description="앱에 들어온 알리오 자료의 공개 여부와 과제명·연도가 확실히 맞는 요약문만 채웁니다. 손으로 켠 요약문은 바꾸지 않습니다. 손으로 끈 요약문은 켜지 않지만, 알리오에서 비공개로 확인되면 잠급니다."
      footer={
        <>
          <Button variant="outline" onClick={onClose}>
            닫기
          </Button>
          <Button disabled={busy || !preview || todo === 0} onClick={() => void apply()}>
            {todo > 0 ? `${todo}건 채우기` : "채울 것 없음"}
          </Button>
        </>
      }
    >
      <div className="space-y-3" data-testid="promo-disclosure-fill">
        {!preview && !error && <SkeletonBlock lines={3} />}
        <ProblemBanner error={error} />
        {preview && fill && (
          <>
            {preview.alio_notice && (
              <Alert variant="warning" role="status">
                <AlertDescription>{preview.alio_notice}</AlertDescription>
              </Alert>
            )}
            <p className="text-sm font-medium" data-testid="promo-disclosure-fill-notice">
              {preview.notice}
            </p>
            <p className="break-words text-sm text-muted-foreground" data-testid="promo-disclosure-fill-counts">
              공개로 맞은 것 {fill.matched_open}건 · 비공개로 맞은 것 {fill.matched_closed}건 · 후보가 여럿이라 맞추지 않은 것 {fill.ambiguous}건 · 맞는
              알리오 자료가 없는 것 {fill.unmatched}건
            </p>
            {yearPick > 0 && (
              <Alert variant="warning" role="status" data-testid="promo-disclosure-fill-pick">
                <AlertDescription>
                  공시 연도 기준으로 맞춘 요약문 {yearPick}건은 같은 제목의 다른 해 과제일 수 있어 자동으로 채우지 않습니다. 아래에서 맞는
                  것을 확인해 고른 것만 채웁니다(고른 {picked.size}건).
                </AlertDescription>
              </Alert>
            )}
            {preview.reset_lost && preview.reset_lost_notice && (
              <Alert variant="warning" role="status" data-testid="promo-disclosure-fill-reset-lost">
                <AlertDescription>
                  {preview.reset_lost_notice} (고른 {picked.size}건)
                </AlertDescription>
              </Alert>
            )}
            {!preview.reset_lost && resetPick > 0 && (
              <Alert variant="warning" role="status" data-testid="promo-disclosure-fill-reset-pick">
                <AlertDescription>
                  처음 상태로 되돌린 적이 있는 요약문 {resetPick}건은 자동으로 채우지 않습니다. 아래에서 다시 채울 것을 확인해 고른 것만
                  채웁니다(고른 {picked.size}건).
                </AlertDescription>
              </Alert>
            )}
            <FillLines title="공개로 맞은 요약문" lines={preview.preview.open} picked={picked} onPick={pick} />
            <FillLines title="비공개로 맞은 요약문(잠금)" lines={preview.preview.closed} picked={picked} onPick={pick} />
            {preview.preview.ambiguous.length > 0 && (
              <div className="space-y-1">
                <h3 className="text-sm font-semibold">맞추지 않은 요약문 {preview.preview.ambiguous.length}건</h3>
                <ul className="space-y-1 text-sm">
                  {preview.preview.ambiguous.map((line, i) => (
                    <li key={i} className="break-words rounded-md border px-2 py-1.5">
                      <span className="block font-medium">{line.title}</span>
                      <span className="block text-xs text-muted-foreground">{[rowMeta(line), line.reason].filter(Boolean).join(" · ")}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {preview.preview.truncated && <p className="text-xs text-muted-foreground">목록이 길어 앞부분만 보입니다(건수는 전부 센 값입니다).</p>}
          </>
        )}
      </div>
    </Dialog>
  );
}

export default function DisclosureTab() {
  const q = useDisclosure();
  const qc = useQueryClient();
  const [error, setError] = React.useState<unknown>(null);
  const [notice, setNotice] = React.useState<string | null>(null);
  const [query, setQuery] = React.useState("");
  const [picked, setPicked] = React.useState<ReadonlySet<string>>(new Set());
  const [asking, setAsking] = React.useState<boolean | null>(null); // 켤까(true)·끌까(false)
  const [filling, setFilling] = React.useState(false);
  const [resetting, setResetting] = React.useState<ResetAsk | null>(null); // 처음 상태로 되돌릴 줄(확인 창)
  const [busy, setBusy] = React.useState(false);
  const data = q.data;
  const shown = React.useMemo(() => filterRows(data?.rows ?? [], query), [data, query]);
  // 고른 것 가운데 지금 목록에 있고 고를 수 있는 것만 보낸다
  const chosen = React.useMemo(() => (data?.rows ?? []).filter((r) => picked.has(rowId(r)) && selectable(r)).map(rowId), [data, picked]);
  const shownIds = shown.filter(selectable).map(rowId);
  const allShown = shownIds.length > 0 && shownIds.every((id) => picked.has(id));
  const tooMany = chosen.length > BULK_MAX;
  const confirmList = React.useMemo(() => pickedTitles(data?.rows ?? [], chosen), [data, chosen]);
  // 처음 상태로 — 고른 것 가운데 되돌릴 것이 있는 줄, 그리고 (고를 수 없는) 잠긴 줄은 보이는 것을 한꺼번에
  const chosenReset = React.useMemo(() => (data?.rows ?? []).filter((r) => picked.has(rowId(r)) && selectable(r) && resettable(r)).map(rowId), [data, picked]);
  const shownLocked = React.useMemo(() => shown.filter((r) => r.locked).map(rowId), [shown]);
  const resetList = React.useMemo(() => pickedTitles(data?.rows ?? [], resetting?.ids ?? []), [data, resetting]);
  const resetNotes = React.useMemo(() => (resetting ? resetEffects(data?.rows ?? [], resetting.ids) : []), [data, resetting]);
  const resetLine = data ? resetCountsLine(data) : "";

  const pick = (id: string, on: boolean) =>
    setPicked((old) => {
      const next = new Set(old);
      if (on) next.add(id);
      else next.delete(id);
      return next;
    });
  const pickShown = () =>
    setPicked((old) => {
      const next = new Set(old);
      for (const id of shownIds) {
        if (allShown) next.delete(id);
        else next.add(id);
      }
      return next;
    });

  const switchMany = async (on: boolean) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const out = await setDisclosureMany(chosen, on);
      qc.setQueryData<DisclosureList>(promoKeys.disclosure, out);
      setNotice(out.notice);
      setPicked(new Set());
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
      setAsking(null);
    }
  };

  const resetMany = async (ids: string[]) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const out = await resetDisclosure(ids);
      qc.setQueryData<DisclosureList>(promoKeys.disclosure, out);
      setNotice(out.notice);
      setPicked(new Set());
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
      setResetting(null);
    }
  };

  const filled = (out: DisclosureFill) => {
    setFilling(false);
    setNotice(out.notice);
    setPicked(new Set());
    void qc.invalidateQueries({ queryKey: promoKeys.disclosure });
  };

  return (
    <section className="space-y-4" aria-labelledby="promo-disclosure-title">
      <div>
        <h2 id="promo-disclosure-title" className="text-lg font-semibold">
          원문공개 여부를 알 수 없는 공시 요약문
        </h2>
        <p className="mt-1 text-sm text-muted-foreground">
          원문공개 칸이 없는 공시 요약문은 연구과제 홍보문 종료 단계 목록에서 빠집니다. 원문이 공개된 과제임을 확인한 요약문만 [공개 확인]을
          켜십시오. 끄면 다시 빠집니다. 비공개로 표시된 요약문·사내 전용·진행 중인 과제는 여기에 나오지 않습니다.
        </p>
      </div>
      {q.isPending && <SkeletonBlock lines={3} />}
      <ProblemBanner error={q.error ?? error} onRetry={() => q.refetch()} />
      {data?.broken_notice && (
        <Alert variant="warning" role="alert">
          <AlertDescription>{data.broken_notice}</AlertDescription>
        </Alert>
      )}
      {notice && (
        <Alert role="status" data-testid="promo-disclosure-notice">
          <AlertDescription>{notice}</AlertDescription>
        </Alert>
      )}
      {data && (
        <div className="space-y-1">
          <p className="text-sm" data-testid="promo-disclosure-counts">
            {countsLine(data)}
          </p>
          <p className="break-words text-sm text-muted-foreground" data-testid="promo-disclosure-alio-counts">
            {alioCountsLine(data)}
          </p>
          {resetLine && (
            <p className="break-words text-sm text-muted-foreground" data-testid="promo-disclosure-reset-counts">
              {resetLine}
            </p>
          )}
        </div>
      )}
      {data && data.rows.length === 0 && (
        <EmptyState icon={FileQuestion} title="원문공개 여부를 알 수 없는 요약문이 없습니다" description="모든 공시 요약문에 원문공개 칸이 있습니다." />
      )}
      {data && data.rows.length > 0 && (
        <>
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="secondary" onClick={() => setFilling(true)}>
              알리오 자료로 채우기
            </Button>
            {data.alio_notice && <p className="min-w-0 flex-1 basis-56 break-words text-sm text-muted-foreground">{data.alio_notice}</p>}
          </div>
          <div className="space-y-2 rounded-lg border p-3">
            <div className="relative">
              <Search className="pointer-events-none absolute left-3 top-3 size-4 text-muted-foreground" aria-hidden="true" />
              <Input
                className="pl-9"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                aria-label="요약문 찾기"
                placeholder="제목·연도·부서로 찾기"
                maxLength={100}
              />
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button variant="outline" size="sm" disabled={shownIds.length === 0} onClick={pickShown}>
                {allShown ? "보이는 것 고르기 풀기" : "보이는 것 모두 고르기"}
              </Button>
              <span className="text-sm text-muted-foreground" data-testid="promo-disclosure-picked" aria-live="polite">
                보이는 {shown.length}건 · 고른 {chosen.length}건
              </span>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" disabled={busy || chosen.length === 0 || tooMany} onClick={() => setAsking(true)}>
                고른 {chosen.length}건 공개 확인 켜기
              </Button>
              <Button variant="outline" size="sm" disabled={busy || chosen.length === 0 || tooMany} onClick={() => setAsking(false)}>
                고른 {chosen.length}건 공개 확인 끄기
              </Button>
              <Button variant="outline" size="sm" disabled={busy || chosenReset.length === 0 || tooMany} onClick={() => setResetting({ ids: chosenReset, from: "picked" })}>
                고른 {chosenReset.length}건 처음 상태로
              </Button>
              {/* 잠긴 줄은 고를 수 없다(켜고 끌 것이 없다) — 찾기로 보이는 잠긴 줄을 한꺼번에 되돌린다 */}
              {shownLocked.length > 0 && (
                <Button variant="outline" size="sm" disabled={busy || shownLocked.length > BULK_MAX} onClick={() => setResetting({ ids: shownLocked, from: "locked" })}>
                  보이는 잠긴 {shownLocked.length}건 처음 상태로
                </Button>
              )}
            </div>
            {tooMany && <p className="text-sm text-muted-foreground">한 번에 {BULK_MAX}건까지 켜고 끌 수 있습니다. 찾기로 나누어 고르십시오.</p>}
          </div>
          {shown.length === 0 ? (
            <p className="text-sm text-muted-foreground">찾는 요약문이 없습니다.</p>
          ) : (
            <ul className="space-y-2" aria-label="원문공개 여부를 알 수 없는 공시 요약문">
              {shown.map((r) => (
                <Row
                  key={rowId(r)}
                  row={r}
                  picked={picked.has(rowId(r))}
                  onPick={(on) => pick(rowId(r), on)}
                  onReset={() => setResetting({ ids: [rowId(r)], from: "row" })}
                  onError={setError}
                />
              ))}
            </ul>
          )}
        </>
      )}
      <Dialog
        open={asking !== null}
        onClose={() => setAsking(null)}
        title={asking ? `고른 ${chosen.length}건의 공개 확인을 켤까요?` : `고른 ${chosen.length}건의 공개 확인을 끌까요?`}
        description={
          asking
            ? "켜면 이 요약문들이 연구과제 홍보문 종료 단계 목록에 나옵니다. 원문이 공개된 과제인지 확인한 것만 켜십시오."
            : "끄면 이 요약문들이 연구과제 홍보문 종료 단계 목록에서 빠집니다."
        }
        footer={
          <>
            <Button variant="outline" onClick={() => setAsking(null)}>
              취소
            </Button>
            <Button disabled={busy} onClick={() => void switchMany(asking === true)}>
              {asking ? "켜기" : "끄기"}
            </Button>
          </>
        }
      >
        <div className="space-y-2 text-sm">
          <ul className="list-disc space-y-1 pl-5" aria-label="고른 요약문" data-testid="promo-disclosure-confirm-titles">
            {confirmList.titles.map((title, i) => (
              <li key={i} className="break-words">
                {title}
              </li>
            ))}
          </ul>
          {confirmList.more > 0 && <p className="text-muted-foreground">외 {confirmList.more}건</p>}
          <p>알리오에서 비공개로 확인된 요약문은 켜지지 않고 건너뜁니다.</p>
        </div>
      </Dialog>
      <Dialog
        open={resetting !== null}
        onClose={() => setResetting(null)}
        title={resetting ? resetTitle(resetting) : "처음 상태로 되돌릴까요?"}
        description={resetting ? resetDescription(resetting) : undefined}
        footer={
          <>
            <Button variant="outline" onClick={() => setResetting(null)}>
              취소
            </Button>
            <Button disabled={busy || !resetting?.ids.length} onClick={() => void resetMany(resetting?.ids ?? [])}>
              되돌리기
            </Button>
          </>
        }
      >
        <div className="space-y-2 text-sm">
          <ul className="list-disc space-y-1 pl-5" aria-label="되돌릴 요약문" data-testid="promo-disclosure-reset-titles">
            {resetList.titles.map((title, i) => (
              <li key={i} className="break-words">
                {title}
              </li>
            ))}
          </ul>
          {resetList.more > 0 && <p className="text-muted-foreground">외 {resetList.more}건</p>}
          {/* 무엇이 바뀌는지 — 켜진 줄은 꺼지고 목록에서 빠진다, 잠긴 줄은 잠금이 풀린다, 꺼져 있던 줄은 계속 빠진다 */}
          <ul className="space-y-1" aria-label="되돌리면 바뀌는 것" data-testid="promo-disclosure-reset-effects">
            {resetNotes.map((note, i) => (
              <li key={i} className="break-words">
                {note}
              </li>
            ))}
          </ul>
        </div>
      </Dialog>
      <FillDialog open={filling} onClose={() => setFilling(false)} onDone={filled} />
    </section>
  );
}
