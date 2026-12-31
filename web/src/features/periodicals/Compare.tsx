/** 원문과 견주기 — AI 가 자료와 뜻이 다르다고 본 글과 견주지 못한 글을 사람이 하나씩 확인한다.
 *  무엇이 다른지는 서버의 말 그대로다. 여러 줄을 한 번에 확인할 수 있지만, 줄마다 표시한 것만 된다 — 모두 고르는 단추는 두지 않는다. */
import * as React from "react";
import { ExternalLink, Scale } from "lucide-react";
import { UntrustedText } from "@/components/UntrustedText";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Act, BUSY } from "./Act";
import { codeOf, useCompared, useJobAction, type CompareRow, type Item, type MakeIssue, type Problem } from "./api";
import { isEntered, usd, webLink } from "./model";
import { Refused } from "./Unsaved";

export const UNSAVED = "저장하지 않은 내용이 있습니다. 먼저 저장해 주십시오.";

function Said({ name, text, none }: { name: string; text: string; none: string }) {
  return (
    <div className="min-w-0 rounded-md bg-muted/50 p-2">
      <dt className="text-xs font-semibold text-muted-foreground">{name}</dt>
      <dd className="break-words">{text ? <UntrustedText text={text} /> : <span className="text-muted-foreground">{none}</span>}</dd>
    </div>
  );
}

export function Origins({ items }: { items: Item[] }) {
  const links = items.flatMap((i) => (webLink(i.url) ? [{ ...i, url: webLink(i.url)! }] : []));
  if (!links.length) return null;
  const list = (
    <ul className="space-y-1">
      {links.map((i) => (
        <li key={i.id}>
          <a href={i.url} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-6 items-start gap-1 break-words font-medium text-primary underline-offset-4 hover:underline">
            <ExternalLink className="mt-1 size-3.5 shrink-0" aria-hidden="true" />
            <span>
              원문 — <UntrustedText text={i.title} />
            </span>
          </a>
        </li>
      ))}
    </ul>
  );
  if (links.length <= 3) return list;
  return (
    <details>
      <summary className="min-h-6 cursor-pointer font-medium">견준 자료 {links.length}건의 원문</summary>
      <div className="pt-1">{list}</div>
    </details>
  );
}

function Finding({ id, row, items, onGo, children }: { id: string; row: CompareRow; items: Item[]; onGo: () => void; children: React.ReactNode }) {
  const summary = row.slot.startsWith("items.");
  const go = !summary ? "고치러 가기" : isEntered(row.slot, "compare_", items) ? "넣은 자료 보기" : "출처 보기";
  return (
    <li id={id} tabIndex={-1} className="space-y-2 rounded-md py-3 text-sm outline-ring focus-visible:outline-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex flex-wrap items-center gap-2 font-semibold">
          <UntrustedText text={row.label} />
          {row.by === "person" && <Badge variant="secondary">직접 고친 글</Badge>}
          {row.state === "unknown" && <Badge variant="warning">견주지 못함</Badge>}
          {row.state === "unread" && <Badge variant="warning">요약과만 견줌</Badge>}
        </p>
        <Button size="sm" variant="outline" aria-label={`${go} — ${row.label}`} onClick={onGo}>
          {go}
        </Button>
      </div>
      <UntrustedText as="p" className="break-words text-base leading-relaxed" text={row.text} />
      {row.state === "unknown" ? (
        <p>견주지 못했습니다. 원문을 직접 확인해 주십시오.</p>
      ) : row.state === "unread" ? (
        <p>이 소식은 원문을 다시 읽지 못해 요약과만 견주었습니다. 원문을 직접 확인해 주십시오.</p>
      ) : (
        <ul className="space-y-2" aria-label="다르다고 본 까닭">
          {row.found.map((f, i) => (
            <li key={i} className="space-y-1">
              <p>{f.text}</p>
              <dl className="grid gap-2 sm:grid-cols-2">
                <Said name="이 글" text={f.mine} none="짚은 구절 없음" />
                <Said name="자료" text={f.theirs} none="짚은 구절 없음. 원문을 확인해 주십시오." />
              </dl>
            </li>
          ))}
        </ul>
      )}
      <Origins items={items} />
      {children}
    </li>
  );
}

export function Compare({ issue, busy, unsaved, goToProblem }: { issue: MakeIssue; busy: boolean; unsaved: boolean; goToProblem: (p: Pick<Problem, "slot" | "code">) => void }) {
  const { needed, rows } = issue.compare;
  const ask = useJobAction(issue.id);
  const confirm = useCompared(issue.id);
  const [ticked, setTicked] = React.useState<string[]>([]);
  const by = new Map(issue.items.map((i) => [i.id, i]));
  const open = rows.filter((r) => !r.confirmed);
  const done = rows.filter((r) => r.confirmed);
  // 글이나 자료가 바뀌면 줄의 열쇠도 바뀐다 — 앞의 표시가 새 글로 이어지지 않는다
  const chosen = [...new Set(open.map((r) => r.key))].filter((k) => ticked.includes(k));
  // 본문은 저장하지 않아 요약은 다시 물을 수 없다
  const again = open.some((r) => r.state === "unknown" && !r.slot.startsWith("items."));
  const off = busy || confirm.isPending;
  const uid = React.useId();
  const idOf = (r: CompareRow) => `${uid}-${r.key}-${r.slot}`;
  // 확인한 줄은 접힌 목록으로 옮겨 가 초점이 갈 곳을 잃는다 — 남은 첫 줄(취소했으면 그 줄), 없으면 제목으로
  const [moved, setMoved] = React.useState<{ from: number; key?: string } | null>(null);
  React.useEffect(() => {
    if (!moved || moved.from === issue.version) return; // 새 내용이 그려진 뒤에
    setMoved(null);
    const next = open.find((r) => r.key === moved.key) ?? open[0];
    document.getElementById(next ? idOf(next) : uid)?.focus();
  });
  const save = (keys: string[], checked: boolean) =>
    confirm.mutate(
      { base_version: issue.version, keys, checked },
      {
        onSuccess: () => {
          setTicked((old) => old.filter((k) => !keys.includes(k)));
          setMoved({ from: issue.version, key: checked ? undefined : keys[0] });
        },
        // 그사이 글이 바뀌었을 수 있다 — 앞의 표시로 다시 누르지 않게 지운다
        onError: (e) => codeOf(e) === "version_conflict" && setTicked([]),
      },
    );
  const row = (r: CompareRow, end: React.ReactNode) => (
    <Finding key={`${r.key} ${r.slot}`} id={idOf(r)} row={r} items={r.sources.flatMap((id) => by.get(id) ?? [])} onGo={() => goToProblem({ slot: r.slot, code: `compare_${r.state}` })}>
      {end}
    </Finding>
  );
  return (
    <Card role="region" aria-label="원문과 견주기" className="space-y-3 p-4">
      <h3 id={uid} tabIndex={-1} className="font-bold outline-none">
        원문과 견주기
      </h3>
      <p className="text-sm text-muted-foreground">
        AI가 글의 뜻을 저장된 자료(제목·요약·수)와 견줍니다. 글은 바꾸지 않습니다. AI도 틀릴 수 있으니 짚은 곳은 원문을 보고 정해 주십시오. 지금까지 글쓰기와 견주기에 든 비용은 {usd(issue.cost.text_usd)}
        입니다.
      </p>
      {needed > 0 && <p className="text-sm font-semibold">아직 견주지 않은 글이 {needed}곳 있습니다.</p>}
      {(needed > 0 || again) && (
        <Act why={busy ? BUSY : unsaved && UNSAVED} disabled={ask.isPending} variant={needed ? "default" : "outline"} onClick={() => ask.mutate({ do: "compare" })}>
          <Scale aria-hidden="true" />
          {needed ? "AI로 견주기" : "견주지 못한 글 다시 견주기"}
        </Act>
      )}
      <Refused error={ask.error} />
      {open.length > 0 && (
        <>
          <p className="text-sm font-semibold">확인할 글 {open.length}곳</p>
          <ul className="divide-y border-y" aria-label="확인할 글">
            {open.map((r) =>
              row(
                r,
                <label className="flex min-h-10 items-center gap-2 font-medium">
                  <Checkbox
                    checked={chosen.includes(r.key)}
                    disabled={off}
                    aria-label={`원문을 보고 맞는 것을 확인했습니다 — ${r.label}: ${r.text}`}
                    onChange={(e) => setTicked((old) => (e.target.checked ? [...old, r.key] : old.filter((k) => k !== r.key)))}
                  />
                  원문을 보고 맞는 것을 확인했습니다
                </label>,
              ),
            )}
          </ul>
          <Act why={busy ? BUSY : !chosen.length && "맞는 글에 하나씩 표시하면 누를 수 있습니다."} pending={confirm.isPending} onClick={() => save(chosen, true)}>
            {chosen.length ? `표시한 ${open.filter((r) => chosen.includes(r.key)).length}곳 확인함` : "확인함"}
          </Act>
        </>
      )}
      <Refused error={confirm.error} again="다시 표시하고 눌러 주십시오." />
      {!needed && !open.length && (
        <p role="status" className="text-sm font-semibold text-success">
          모두 견주었습니다. 더 확인할 글이 없습니다.
        </p>
      )}
      {done.length > 0 && (
        <details className="text-sm">
          <summary className="min-h-8 cursor-pointer font-semibold">확인한 글 {done.length}곳</summary>
          <ul className="divide-y" aria-label="확인한 글">
            {done.map((r) =>
              row(
                r,
                <Button size="sm" variant="ghost" disabled={busy} aria-disabled={off || undefined} aria-label={`확인 취소 — ${r.label}`} onClick={() => !off && save([r.key], false)}>
                  확인 취소
                </Button>,
              ),
            )}
          </ul>
        </details>
      )}
    </Card>
  );
}
