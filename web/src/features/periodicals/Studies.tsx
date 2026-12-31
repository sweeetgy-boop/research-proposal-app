/** 연구 후보와 시사점 후보 고르기(ADR 0152) — 앱이 찾은 것을 까닭과 함께 보이고, 싣는 것은 담당자가 고른다.
 *  무엇을 실을 수 있는지와 몇 건까지인지는 서버가 정한다. */
import * as React from "react";
import { ExternalLink, PenLine, Search, Sparkles } from "lucide-react";
import { UntrustedText } from "@/components/UntrustedText";
import { Badge } from "@/components/ui/badge";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Ask } from "@/features/finalReport/Ask";
import { Act, BUSY } from "./Act";
import { UNSAVED } from "./Compare";
import { useJobAction, usePickImplied, usePickStudies, useStudies, type Candidate, type ImpliedFound, type MakeIssue, type Seat } from "./api";
import { Group } from "./slots";
import { FAILED_WHY, webLink } from "./model";
import { Refused } from "./Unsaved";

const words = (text: string) => text.split(",").map((w) => w.trim()).filter(Boolean);
const SIDE: Record<Candidate["side"], string> = { world: "해외", home: "국내" };

function Study({ row, on, off, onPick }: { row: Candidate; on: boolean; off: boolean; onPick: (on: boolean) => void }) {
  const url = webLink(row.url);
  const { fit } = row;
  const id = React.useId();
  return (
    <li className="flex gap-3 py-3 text-sm">
      <Checkbox className="mt-0.5" checked={on} disabled={off || (!row.usable && !on)} aria-label={`고르기 — ${row.title}`} aria-describedby={id} onChange={(e) => onPick(e.target.checked)} />
      <div className="min-w-0 flex-1 space-y-1">
        <UntrustedText as="p" className="break-words text-base font-semibold" text={row.title} />
        <p className="break-words text-muted-foreground">
          {SIDE[row.side]}
          {row.label && ` · ${row.label}`} · <UntrustedText text={row.line} />
          {row.written && " · 글을 넣음"}
        </p>
        <div id={id} className="space-y-1">
          <p className="break-words">
            <span className="font-medium">{fit ? (fit.same ? "같은 기술인 까닭" : "다른 기술로 봄") : "관련성을 판정하지 못함"}</span>
            {fit?.why && (
              <>
                {" "}
                <UntrustedText text={fit.why} />
              </>
            )}
          </p>
          {fit?.device && (
            <p className="break-words">
              <span className="font-medium">핵심 장치</span> <UntrustedText text={fit.device.device} />
              {fit.device.quote ? (
                <>
                  {" "}
                  — “<UntrustedText text={fit.device.quote} />”
                </>
              ) : (
                " — 근거 구절 없음"
              )}
            </p>
          )}
          {fit?.pro && (
            <p className="break-words">
              <span className="font-medium">좋은 점</span> <UntrustedText text={fit.pro} />
            </p>
          )}
          {fit?.con && (
            <p className="break-words">
              <span className="font-medium">아쉬운 점</span> <UntrustedText text={fit.con} />
            </p>
          )}
          {row.notes.map((n) => (
            <UntrustedText key={n} as="p" className="font-medium text-destructive" text={n} />
          ))}
        </div>
        {row.summary && (
          <details>
            <summary className="min-h-8 cursor-pointer font-medium">초록 보기</summary>
            <UntrustedText as="p" className="break-words" text={row.summary} />
          </details>
        )}
        {url && (
          <a href={url} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-6 items-center gap-1 font-medium text-primary underline-offset-4 hover:underline">
            <ExternalLink className="size-3.5" aria-hidden="true" />
            원문 보기<span className="sr-only"> — {row.title}</span>
          </a>
        )}
      </div>
    </li>
  );
}

function SeatBox({ issue, seat, why }: { issue: MakeIssue; seat: Seat; why: string | null }) {
  const save = usePickStudies(issue.id);
  const ask = useJobAction(issue.id);
  const [picks, setPicks] = React.useState(seat.picks);
  const [query, setQuery] = React.useState({ topic: seat.query?.topic ?? "", ko: (seat.query?.ko ?? []).join(", "), en: (seat.query?.en ?? []).join(", ") });
  const [again, setAgain] = React.useState(false);
  const id = React.useId();
  const off = !!why || save.isPending;
  const changed = picks.join() !== seat.picks.join() || !seat.chosen;
  const send = (next: string[]) => save.mutate({ slot: seat.slot, picks: next });
  const field = (key: "topic" | "ko" | "en", label: string) => (
    <div className="min-w-0 flex-1 basis-52 space-y-1">
      <Label htmlFor={`${id}-${key}`}>{label}</Label>
      <Input id={`${id}-${key}`} value={query[key]} disabled={off} onChange={(e) => setQuery((q) => ({ ...q, [key]: e.target.value }))} />
    </div>
  );
  return (
    <details className="rounded-lg border bg-card" data-testid={`seat-${seat.slot}`}>
      <summary className="flex min-h-11 cursor-pointer flex-wrap items-center gap-2 px-3 py-2 font-semibold">
        <UntrustedText text={seat.label} />
        <Badge variant="secondary">{!seat.searched ? "찾기 전" : seat.chosen ? (seat.picks.length ? `${seat.picks.length}건 고름` : "칸을 뺌") : `후보 ${seat.candidates.length}건`}</Badge>
        {seat.stale && <Badge variant="warning">대표 소식이 바뀜</Badge>}
      </summary>
      <div className="space-y-3 border-t p-3">
        {seat.searched && (
          <p className="text-sm text-muted-foreground">
            찾은 연구 {seat.found}건 가운데 {seat.left_out}건은 기간이 지났거나 초록이 없거나 이미 실은 것이라 뺐습니다.
          </p>
        )}
        {(seat.failed ?? []).map((f) => (
          <p key={f.source} className="text-sm font-medium text-destructive">
            <UntrustedText text={f.label || "자료원"} />: {FAILED_WHY[f.reason]}
          </p>
        ))}
        {seat.searched && !seat.candidates.length && <p className="text-sm">맞는 연구를 찾지 못했습니다. 이대로 두면 칸을 찍지 않습니다.</p>}
        {seat.candidates.length > 0 && (
          <>
            <ul className="divide-y" aria-label={`${seat.label} 연구 후보`}>
              {seat.candidates.map((c) => (
                <Study key={c.id} row={c} on={picks.includes(c.id)} off={off} onPick={(on) => setPicks((old) => (on ? [...old, c.id] : old.filter((x) => x !== c.id)))} />
              ))}
            </ul>
            <div className="flex flex-wrap gap-2">
              <Act size="sm" why={why} disabled={!changed || !picks.length} pending={save.isPending} onClick={() => send(picks)}>
                고르기 저장
              </Act>
              <Act size="sm" variant="outline" disabled={off || (seat.chosen && !seat.picks.length)} onClick={() => (setPicks([]), send([]))}>
                이 쪽에는 연구 칸을 두지 않기
              </Act>
              {seat.candidates.some((c) => c.written) &&
                (again ? (
                  <Ask label="연구 글 새로 쓰기 확인" yes="새로 쓰기" disabled={off || ask.isPending} onYes={() => ask.mutate({ do: "study-text", slot: seat.slot, replace: true }, { onSettled: () => setAgain(false) })} onNo={() => setAgain(false)}>
                    이 칸에서 직접 고친 글도 사라집니다.
                  </Ask>
                ) : (
                  <Act size="sm" variant="outline" disabled={off} onClick={() => setAgain(true)}>
                    이 칸의 글 새로 쓰기
                  </Act>
                ))}
            </div>
            <Refused error={save.error} />
          </>
        )}
        <details>
          <summary className="min-h-8 cursor-pointer text-sm font-medium">검색어를 고쳐 다시 찾기</summary>
          <div className="space-y-2 pt-1">
            <div className="flex flex-wrap gap-2">
              {field("topic", "주제어")}
              {field("ko", "국문 검색어(쉼표로 나눔)")}
              {field("en", "영문 검색어(쉼표로 나눔)")}
            </div>
            <Act
              size="sm"
              variant="outline"
              why={why ?? (![...words(query.ko), ...words(query.en)].length ? "검색어를 하나 이상 넣어 주십시오." : null)}
              disabled={ask.isPending}
              onClick={() => ask.mutate({ do: "studies", slot: seat.slot, topic: query.topic, ko: words(query.ko), en: words(query.en) })}
            >
              <Search aria-hidden="true" />
              다시 찾기
            </Act>
          </div>
        </details>
        <Refused error={ask.error} />
      </div>
    </details>
  );
}

function ImpliedBox({ issue, found, why }: { issue: MakeIssue; found: ImpliedFound | null; why: string | null }) {
  const ask = useJobAction(issue.id);
  const save = usePickImplied(issue.id);
  const stored = (found?.rows ?? []).filter((r) => r.picked).map((r) => r.id);
  const [picks, setPicks] = React.useState(stored);
  return (
    <Group title="시사점 고르기">
      <p className="text-sm text-muted-foreground">이 호에 실린 문장 두 개씩을 묶은 후보입니다. 두세 개를 고르면 시사점 쪽에 들어갑니다. 넣은 뒤 하나씩 읽고 확인해야 확정할 수 있습니다.</p>
      <Act variant={found ? "outline" : "default"} why={why} disabled={ask.isPending} onClick={() => ask.mutate({ do: "implied" })}>
        <Sparkles aria-hidden="true" />
        {found ? "시사점 후보 다시 찾기" : "시사점 후보 찾기"}
      </Act>
      <Refused error={ask.error} />
      {found && !found.rows.length && <p className="text-sm">근거가 확인되는 후보가 없습니다.</p>}
      {found && found.rows.length > 0 && (
        <>
          <ul className="space-y-2" aria-label="시사점 후보">
            {found.rows.map((r) => {
              const on = picks.includes(r.id);
              return (
                <li key={r.id} className="flex gap-3 rounded-lg border p-3 text-sm">
                  <Checkbox className="mt-0.5" checked={on} disabled={!!why || (!r.usable && !on)} aria-label={`고르기 — ${r.title}`} onChange={(e) => setPicks((old) => (e.target.checked ? [...old, r.id] : old.filter((x) => x !== r.id)))} />
                  <div className="min-w-0 space-y-1">
                    <UntrustedText as="p" className="break-words text-base font-semibold" text={r.title} />
                    {r.facts.map((f, n) => (
                      <p key={n} className="break-words">
                        <span className="font-medium">
                          <UntrustedText text={f.label || "사실"} />
                        </span>{" "}
                        <UntrustedText text={f.text} />
                      </p>
                    ))}
                    <UntrustedText as="p" className="break-words rounded-md bg-muted p-2" text={r.reading} />
                    {r.reason && (
                      <p className="break-words text-muted-foreground">
                        묶은 까닭: <UntrustedText text={r.reason} />
                      </p>
                    )}
                    {r.notes.map((n) => (
                      <UntrustedText key={n} as="p" className="font-medium" text={n} />
                    ))}
                  </div>
                </li>
              );
            })}
          </ul>
          <Act why={why} disabled={!picks.length || picks.join() === stored.join()} pending={save.isPending} onClick={() => save.mutate({ base_version: issue.version, picks })}>
            고른 시사점 넣기
          </Act>
          <Refused error={save.error} />
        </>
      )}
    </Group>
  );
}

export function Studies({ issue, busy, dirty }: { issue: MakeIssue; busy: boolean; dirty: boolean }) {
  const q = useStudies(issue);
  const ask = useJobAction(issue.id);
  if (!q.data) return <Refused error={q.error} />;
  const { seats, implied } = q.data;
  const why = busy ? BUSY : dirty ? UNSAVED : null;
  const left = seats.some((s) => !s.searched || s.stale);
  return (
    <>
      <Group title="연구 후보 고르기">
        <p className="text-sm text-muted-foreground">쪽마다 대표 소식과 같은 기술의 논문·국가 과제·특허를 찾습니다. 고른 것만 AI가 초록으로 글을 씁니다. 싣기 전에 원문을 열어 확인해 주십시오.</p>
        <div className="flex flex-wrap gap-2">
          <Act variant={left ? "default" : "outline"} why={why} disabled={!left || ask.isPending} onClick={() => ask.mutate({ do: "studies" })}>
            <Search aria-hidden="true" />
            연구 후보 찾기
          </Act>
          <Act variant="outline" why={why ?? (!seats.some((s) => s.chosen) ? "먼저 쪽마다 후보를 골라 주십시오." : null)} disabled={ask.isPending} onClick={() => ask.mutate({ do: "study-text" })}>
            <PenLine aria-hidden="true" />
            고른 연구의 글 쓰기
          </Act>
        </div>
        <Refused error={ask.error} />
        {seats.map((s) => (
          <SeatBox key={`${s.slot} ${s.picks.join()} ${s.candidates.map((c) => c.id).join()} ${s.query?.ko.join()}`} issue={issue} seat={s} why={why} />
        ))}
      </Group>
      {issue.kind === "monthly" && <ImpliedBox key={implied?.rows.map((r) => `${r.id}${r.picked}${r.title}`).join() ?? ""} issue={issue} found={implied} why={why} />}
    </>
  );
}
