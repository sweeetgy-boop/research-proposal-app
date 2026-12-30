/** 고쳐야 할 것들 — 까닭과 자리는 서버의 말 그대로. 갈 곳이 있으면 [고치러 가기]를 붙인다. */
import { UntrustedText } from "@/components/UntrustedText";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import type { Problem } from "./api";

export function ProblemList({ problems, onGo, onNotName, busy, label = "고쳐야 할 것" }: { problems: Problem[]; onGo?: (p: Problem) => void; /** 사람 이름으로 보인 말이 이름이 아니라고 확인한다 */ onNotName?: (key: string) => void; busy?: boolean; label?: string }) {
  if (!problems.length) return null;
  return (
    <Alert variant="destructive" role="alert">
      <AlertDescription className="min-w-0 flex-1">
        <p className="font-semibold">
          {label} {problems.length}가지
        </p>
        <ul className="mt-1 divide-y" aria-label={label}>
          {problems.map((p, i) => (
            <li key={i} className="flex flex-wrap items-center justify-between gap-2 py-1.5">
              <span className="min-w-0 flex-1 basis-52 break-words">
                {p.names?.length ? <strong>{p.label} — </strong> : null}
                <UntrustedText text={p.text} />
                {p.names?.map((n) => (
                  <span key={n.key} className="block text-muted-foreground">
                    ‘<UntrustedText text={n.word} />’ 의 앞뒤 글: “<UntrustedText text={n.near} />”
                  </span>
                ))}
                {p.quote && !p.names?.length && (
                  <span className="block text-muted-foreground">
                    “<UntrustedText text={p.quote} />”
                  </span>
                )}
              </span>
              {onNotName &&
                (p.names ?? []).map((n) => (
                  <Button key={n.key} size="sm" variant="outline" disabled={busy} aria-label={`‘${n.word}’ 사람 이름이 아님 — ${p.label}`} onClick={() => onNotName(n.key)}>
                    ‘<UntrustedText text={n.word} />’ 사람 이름이 아님
                  </Button>
                ))}
              {onGo && (
                <Button size="sm" variant="outline" aria-label={`고치러 가기 — ${p.label || p.text}`} onClick={() => onGo(p)}>
                  고치러 가기
                </Button>
              )}
            </li>
          ))}
        </ul>
      </AlertDescription>
    </Alert>
  );
}
