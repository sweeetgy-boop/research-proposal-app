import * as React from "react";
import { Search, X } from "lucide-react";
import type { SearchTermsInput, SearchTermsView } from "@/api/types-precheck";
import { AiWaiting } from "@/components/AiWaiting";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { UntrustedText } from "@/components/UntrustedText";
import { addTerm, autoTerms, originOf, removeTerm, sameTerms, termCount, viewTerms, type TermLang } from "./searchTerms";

const ORIGIN_LABEL: Record<string, string> = { auto: "자동", user: "직접 추가" };
/** 자동 검색어를 외부 AI 가 아닌 쪽이 만들었을 때 칩에 붙이는 표시 (ADR 0085) */
const AUTO_SOURCE_LABEL: Record<string, string> = { local: "자동 · 로컬 모델", rule: "자동 · 단순" };
export const LOCAL_TERMS_NOTE = "AI 응답이 늦어 로컬 모델이 만든 검색어입니다. 필요하면 고쳐서 다시 검색해 보세요.";
/** 칩의 출처 글 — 직접 추가 · 자동(외부 AI) · 자동 · 로컬 모델 · 자동 · 단순(규칙) */
export function chipLabel(origin: "auto" | "user", source: string | null | undefined): string {
  if (origin === "auto" && source && AUTO_SOURCE_LABEL[source]) return AUTO_SOURCE_LABEL[source];
  return ORIGIN_LABEL[origin] ?? "자동";
}
export const SIMPLE_TERMS_NOTE = "자동 검색어가 단순하게 만들어졌습니다. 고쳐서 다시 검색해 보세요.";
export const EMPTY_TERMS_NOTE = "검색어가 없습니다 — 검색어를 하나 이상 넣거나 [처음 검색어로 되돌리기] 를 눌러 주세요.";

/** ② 검색어 (ADR 0082) — 지금 쓰인 검색어를 칩으로 보이고, × 로 지우고 입력 칸으로 더한 뒤 [다시 검색].
 *  칩 출처: 자동(입력에서 앱이 뽑음) · 직접 추가 · 자동으로 넓힘(결과가 적을 때 앱이 덧붙인 짧은 검색어 — 지울 수 없다).
 *  겹치는 과제 확인(차단)은 검색어와 무관하게 제안 내용으로 판정한다 — 그 사실을 여기 적어 둔다.
 *  검색어는 모델·제안자가 만든 글이라 텍스트로만 그린다. */
export function SearchTermsBar({
  view,
  pending,
  elapsed,
  onCancel,
  onSearch,
  onReset,
}: {
  view: SearchTermsView;
  pending: boolean;
  elapsed: number;
  onCancel: () => void;
  onSearch: (terms: SearchTermsInput) => void;
  onReset: () => void;
}) {
  const applied = React.useMemo(() => viewTerms(view), [view]);
  const [draft, setDraft] = React.useState<SearchTermsInput>(applied);
  const [text, setText] = React.useState("");
  const [error, setError] = React.useState<string | null>(null);
  // 서버가 다시 준 목록(다시 검색·되돌리기 뒤)으로 맞춘다
  React.useEffect(() => {
    setDraft(applied);
    setError(null);
  }, [applied]);

  const limit = view.limit || 5;
  const maxChars = view.max_chars || 40;
  const changed = !sameTerms(draft, applied);
  const empty = termCount(draft) === 0;
  const canReset = view.edited || !sameTerms(draft, autoTerms(view));

  const add = () => {
    const out = addTerm(draft, text, limit, maxChars);
    setError(out.error);
    if (!out.error) {
      setDraft(out.terms);
      setText("");
    }
  };
  const remove = (lang: TermLang, term: string) => {
    setDraft((d) => removeTerm(d, lang, term));
    setError(null);
  };

  const row = (lang: TermLang, label: string) => (
    <div className="flex flex-wrap items-baseline gap-1.5">
      <dt className="w-10 shrink-0 text-xs text-muted-foreground">{label}</dt>
      <dd className="flex min-w-0 flex-1 flex-wrap gap-1.5">
        {draft[lang].length === 0 ? (
          <span className="text-xs text-muted-foreground">없음</span>
        ) : (
          draft[lang].map((term) => {
            const origin = originOf(view, lang, term);
            return (
              <Badge key={term} variant={origin === "user" ? "default" : "outline"} className="gap-1 whitespace-normal py-1" data-testid="term-chip" data-origin={origin} data-source={origin === "auto" ? (view.source ?? "ai") : undefined}>
                <UntrustedText text={term} />
                <span className="text-[0.65rem] opacity-70">{chipLabel(origin, view.source)}</span>
                <button
                  type="button"
                  className="-mr-1 rounded-full p-0.5 hover:bg-foreground/10 focus-visible:outline focus-visible:outline-2"
                  aria-label={`검색어 ‘${term}’ 삭제`}
                  disabled={pending}
                  onClick={() => remove(lang, term)}
                >
                  <X className="size-3" aria-hidden="true" />
                </button>
              </Badge>
            );
          })
        )}
      </dd>
    </div>
  );

  return (
    <section className="space-y-3 rounded-lg border bg-card p-4" aria-labelledby="search-terms-heading" data-testid="search-terms">
      <div>
        <h2 id="search-terms-heading" className="flex items-center gap-2 text-base font-semibold">
          <Search aria-hidden="true" className="size-4" />
          검색어
        </h2>
        <p className="text-xs text-muted-foreground">
          이 검색어로 유사과제의 겹친 핵심어를 세고 외부 자료원을 조회합니다(국문 → ScienceON·NTIS·KIPRIS, 영문 → OpenAlex, 앞에서부터 {view.sent}개).
          지우거나 더한 뒤 [다시 검색] 을 누르세요. 겹치는 과제 확인은 검색어와 무관하게 제안 내용으로 판정합니다 — 검색어를 지워도 확인은 그대로 받습니다.
        </p>
      </div>
      {view.simple && !changed && (
        <p role="status" className="rounded-md border border-warning/30 bg-apricot px-3 py-2 text-sm text-apricot-foreground" data-testid="search-terms-simple">
          {SIMPLE_TERMS_NOTE}
        </p>
      )}
      {view.source === "local" && !view.edited && !changed && (
        <p role="status" className="text-xs text-muted-foreground" data-testid="search-terms-local">
          {LOCAL_TERMS_NOTE}
        </p>
      )}
      <dl className="space-y-1.5">
        {row("ko", "국문")}
        {row("en", "영문")}
        {view.widened.length > 0 && (
          <div className="flex flex-wrap items-baseline gap-1.5">
            <dt className="w-10 shrink-0 text-xs text-muted-foreground">넓힘</dt>
            <dd className="flex min-w-0 flex-1 flex-wrap gap-1.5">
              {view.widened.map((q) => (
                <Badge key={q} variant="secondary" className="gap-1 whitespace-normal py-1" data-testid="term-chip" data-origin="widened">
                  <UntrustedText text={q} />
                  <span className="text-[0.65rem] opacity-70">자동으로 넓힘</span>
                </Badge>
              ))}
            </dd>
          </div>
        )}
      </dl>
      <form
        className="flex flex-wrap items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          add();
        }}
      >
        <label htmlFor="search-term-input" className="sr-only">
          추가할 검색어
        </label>
        <Input
          id="search-term-input"
          value={text}
          maxLength={maxChars + 20}
          onChange={(e) => {
            setText(e.target.value);
            setError(null);
          }}
          placeholder={`검색어 추가 (한 번에 하나, ${maxChars}자까지)`}
          className="h-9 w-64 max-w-full"
          disabled={pending}
          aria-describedby="search-term-help"
        />
        <Button type="submit" size="sm" variant="outline" disabled={pending}>
          추가
        </Button>
        <Button type="button" size="sm" disabled={pending || empty || !changed} onClick={() => onSearch(draft)}>
          다시 검색
        </Button>
        {canReset && (
          <Button type="button" size="sm" variant="ghost" disabled={pending} onClick={onReset}>
            처음 검색어로 되돌리기
          </Button>
        )}
      </form>
      <p id="search-term-help" className="text-xs text-muted-foreground">
        국문·영문 각 {limit}개까지. 한글이 들어 있으면 국문, 영문만 있으면 영문 검색어로 들어갑니다. 특수문자와 검색 연산자는 뺍니다.
      </p>
      <p role="alert" aria-live="assertive" className="text-sm text-destructive" data-testid="search-terms-error">
        {error ?? (empty && changed ? EMPTY_TERMS_NOTE : "")}
      </p>
      {changed && !empty && !pending && <p className="text-xs text-muted-foreground">검색어를 바꿨습니다 — [다시 검색] 을 눌러야 반영됩니다.</p>}
      <AiWaiting pending={pending} elapsed={elapsed} onCancel={onCancel} what="다시 검색" />
    </section>
  );
}
