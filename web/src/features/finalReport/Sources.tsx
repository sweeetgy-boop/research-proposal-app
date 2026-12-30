/** 자료 올리기 — 여러 파일을 끌어 놓거나 골라 하나씩 읽힌다. 파일마다 상태와 까닭(서버의 글)을 그대로 보인다. */
import * as React from "react";
import { FileUp, Trash2, X } from "lucide-react";
import { isApiError } from "@/api/client";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { Button } from "@/components/ui/button";
import { downloadBlob } from "@/features/plans/download";
import { cn } from "@/lib/utils";
import { Ask } from "./Ask";
import { downloadOriginal, type OwnView, type SourceEntry, useAbout, useAddSource, useDropSource } from "./api";
import { focusSoon, useNextFocus } from "./focus";
import { megabytes, sourceNames } from "./model";

interface Upload {
  key: number;
  file: File;
  state: "waiting" | "reading" | "refused";
  why?: string;
  /** 다시 올려 볼 만한지 — 크기를 넘긴 파일은 다시 보내지 않는다 */
  again?: boolean;
}

const whyOf = (e: unknown) => (isApiError(e) ? e.problem.detail : "서버에 닿지 못했습니다. 잠시 뒤 다시 올려 주십시오.");

function useUploads(view: OwnView) {
  const add = useAddSource(view.doc_id);
  const [items, setItems] = React.useState<Upload[]>([]);
  const queue = React.useRef<Upload[]>([]);
  const running = React.useRef<{ key: number; stop: AbortController } | null>(null);
  const count = React.useRef(0);
  const gone = React.useRef(false);
  React.useEffect(() => {
    gone.current = false;
    return () => {
      gone.current = true;
      queue.current = [];
      running.current?.stop.abort();
    };
  }, []);

  const pump = async () => {
    if (running.current) return;
    for (let next = queue.current.shift(); next; next = queue.current.shift()) {
      const { key, file } = next;
      const stop = new AbortController();
      running.current = { key, stop };
      setItems((all) => all.map((u) => (u.key === key ? { ...u, state: "reading" } : u)));
      try {
        await add(file, stop.signal);
        setItems((all) => all.filter((u) => u.key !== key));
      } catch (e) {
        if (gone.current) return;
        if (stop.signal.aborted) setItems((all) => all.filter((u) => u.key !== key));
        else setItems((all) => all.map((u) => (u.key === key ? { ...u, state: "refused", why: whyOf(e), again: true } : u)));
      }
    }
    running.current = null;
  };

  const start = (files: File[]) => {
    const made = files.map((file): Upload => {
      const key = (count.current += 1);
      // 서버가 받지 않을 크기의 파일을 끝까지 보내지 않는다
      return file.size > view.limits.max_file_bytes
        ? { key, file, state: "refused", why: `파일 하나는 ${megabytes(view.limits.max_file_bytes)}까지 올릴 수 있습니다.` }
        : { key, file, state: "waiting" };
    });
    setItems((all) => [...all, ...made]);
    queue.current.push(...made.filter((u) => u.state === "waiting"));
    void pump();
  };
  const cancel = (key: number) => {
    queue.current = queue.current.filter((u) => u.key !== key);
    if (running.current?.key === key) running.current.stop.abort();
    else setItems((all) => all.filter((u) => u.key !== key));
  };
  const retry = (key: number) => {
    const again = items.find((u) => u.key === key && u.state === "refused");
    if (!again) return;
    const next: Upload = { key, file: again.file, state: "waiting" };
    setItems((all) => all.map((u) => (u.key === key ? next : u)));
    queue.current.push(next);
    void pump();
  };
  return { items, start, cancel, retry };
}

function SourceRow({ view, source, name, locked }: { view: OwnView; source: SourceEntry; name: string; locked: boolean }) {
  const drop = useDropSource(view.doc_id);
  const [error, setError] = React.useState<unknown>(null);
  const [asking, setAsking] = React.useState(false);
  const { used } = source;
  const open = async () => {
    setError(null);
    try {
      const out = await downloadOriginal(view.doc_id, source.id);
      downloadBlob(out.blob, out.filename);
    } catch (e) {
      setError(e);
    }
  };
  const facts = [source.pages ? `${source.pages}쪽` : "쪽을 알 수 없는 파일", `표 ${source.tables}개`, `그림 ${source.figures}개`];
  return (
    <li id={`source-${source.id}`} tabIndex={-1} className="space-y-1.5 px-3 py-2.5" data-testid={`source-${source.id}`}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="min-w-0 flex-1 basis-48">
          <p className="break-words text-sm font-medium">{name}</p>
          <UntrustedText as="p" className="break-words text-xs text-muted-foreground" text={source.title} />
          <p className="text-xs text-muted-foreground">
            <span className="font-semibold text-foreground">읽음</span> · {facts.join(" · ")}
          </p>
        </div>
        <div className="flex gap-1">
          <Button variant="outline" size="sm" onClick={() => void open()} aria-label={`원본 내려받기 — ${name}`}>
            원본
          </Button>
          <Button variant="ghost" size="icon" id={`drop-${source.id}`} className="size-9" disabled={locked || drop.isPending} onClick={() => setAsking(true)} aria-label={`빼기 — ${name}`}>
            <Trash2 aria-hidden="true" />
          </Button>
        </div>
      </div>
      {source.issues.length > 0 && (
        <div className="rounded-md bg-apricot/40 px-2.5 py-2 text-xs">
          <p className="font-semibold">확인할 것</p>
          <ul className="list-disc space-y-0.5 pl-4">
            {source.issues.map((text, i) => (
              <UntrustedText key={i} as="li" className="break-words" text={text} />
            ))}
          </ul>
        </div>
      )}
      {asking && !locked && (
        <Ask
          label={`자료 빼기 확인 — ${name}`}
          yes="빼기"
          disabled={drop.isPending}
          onYes={() => drop.mutate(source.id, { onError: () => setAsking(false) })}
          onNo={() => {
            setAsking(false);
            focusSoon(`drop-${source.id}`);
          }}
        >
          올린 원본이 지워지고 목차에서도 이 자료가 빠집니다.{" "}
          {used && used.paragraphs + used.objects > 0
            ? `이 자료로 쓴 문단 ${used.paragraphs}곳과 표·그림 ${used.objects}개는 본문에 그대로 남지만, 원문을 볼 수 없게 됩니다.`
            : used
              ? "이 자료로 쓴 글은 아직 없습니다."
              : "이미 쓴 글은 본문에 그대로 남지만, 원문을 볼 수 없게 됩니다."}
        </Ask>
      )}
      <ProblemBanner error={drop.error ?? error} />
    </li>
  );
}

export function Sources({ view, locked, onLeft }: { view: OwnView; locked: boolean; onLeft: (left: number) => void }) {
  const id = React.useId();
  const about = useAbout();
  const { items, start, cancel, retry } = useUploads(view);
  const left = items.filter((u) => u.state !== "refused").length;
  React.useEffect(() => {
    onLeft(left);
    return () => onLeft(0);
  }, [left, onLeft]);
  const names = sourceNames(view.sources);
  useNextFocus(view.sources.map((s) => `source-${s.id}`), id);
  useNextFocus(items.map((u) => `upload-${u.key}`), id);
  const [over, setOver] = React.useState(false);
  const formats = about.data?.formats ?? [];
  const take = (list: FileList | null) => {
    if (!locked && list?.length) start([...list]);
  };
  return (
    <div className="space-y-3">
      <div
        className={cn("space-y-2 rounded-lg border border-dashed p-4", over && "border-primary bg-primary-soft/40")}
        data-testid="drop-zone"
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          take(e.dataTransfer.files);
        }}
      >
        <label htmlFor={id} className="flex items-center gap-2 text-sm font-semibold">
          <FileUp className="size-4" aria-hidden="true" />
          자문·용역보고서 파일 (여러 개를 끌어 놓아도 됩니다)
        </label>
        <input
          id={id}
          type="file"
          multiple
          accept={formats.map((f) => `.${f}`).join(",") || undefined}
          disabled={locked}
          aria-describedby={`${id}-help`}
          className="block w-full min-w-0 text-sm file:mr-3 file:rounded-md file:border file:bg-card file:px-3 file:py-2 file:text-sm"
          onChange={(e) => {
            take(e.target.files);
            e.target.value = "";
          }}
        />
        <p id={`${id}-help`} className="text-xs text-muted-foreground">
          {formats.length > 0 && `${formats.map((f) => f.toUpperCase()).join(" · ")}. `}
          {view.limits.max_sources}개까지, 파일 하나 {megabytes(view.limits.max_file_bytes)}까지. 올린 원본은 본인만 볼 수 있습니다.
        </p>
        {locked && <p className="text-xs text-muted-foreground">쓰는 동안에는 자료를 바꿀 수 없습니다.</p>}
      </div>
      {items.length > 0 && (
        <ul className="divide-y rounded-lg border" aria-label="올리는 파일" aria-live="polite">
          {items.map((u) => (
            <li key={u.key} id={`upload-${u.key}`} tabIndex={-1} className="flex flex-wrap items-start justify-between gap-2 px-3 py-2.5 text-sm">
              <div className="min-w-0 flex-1 basis-48">
                <p className="break-words font-medium">{u.file.name}</p>
                {u.state === "refused" ? (
                  <p className="break-words text-destructive">올리지 못했습니다 — {u.why}</p>
                ) : (
                  <p className="text-muted-foreground">{u.state === "reading" ? "읽는 중…" : "차례를 기다리는 중"}</p>
                )}
              </div>
              <div className="flex flex-wrap gap-1">
                {u.state === "refused" && u.again && (
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={locked}
                    onClick={() => {
                      retry(u.key);
                      focusSoon(`upload-${u.key}`);
                    }}
                    aria-label={`다시 올리기 — ${u.file.name}`}
                  >
                    다시 올리기
                  </Button>
                )}
                <Button variant="ghost" size="sm" onClick={() => cancel(u.key)} aria-label={`${u.state === "refused" ? "목록에서 지우기" : "취소"} — ${u.file.name}`}>
                  <X aria-hidden="true" />
                  {u.state === "refused" ? "지우기" : "취소"}
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}
      {view.sources.length > 0 && (
        <ul className="divide-y rounded-lg border" aria-label="올린 자료">
          {view.sources.map((s) => (
            <SourceRow key={s.id} view={view} source={s} name={names.get(s.id) ?? s.name} locked={locked} />
          ))}
        </ul>
      )}
    </div>
  );
}
