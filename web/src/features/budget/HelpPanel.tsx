/** "산출근거 작성 도움말" (ADR 0119) — 문구·출처·시행일은 모두 서버 설정(`config/budget.yaml help`)에서 온다.
 *  이 파일에는 문구를 두지 않는다. 보여 주기만 하고 표·별첨에는 아무것도 더하지 않는다. */
import type { BudgetSectionProps } from "./sections";
import { safeLink } from "./suggestApi";

export default function HelpPanel({ config }: BudgetSectionProps) {
  const help = config.help;
  if (!help) return <p className="text-sm text-muted-foreground">산출근거 작성 도움말이 준비되지 않았습니다.</p>;
  return (
    <details data-testid="budget-help">
      <summary className="min-h-10 cursor-pointer content-center text-base font-semibold">산출근거 작성 도움말</summary>
      <div className="mt-2 space-y-3 text-sm">
        <ul className="space-y-1" data-testid="budget-help-sources">
          {help.sources.map((s) => {
            const link = safeLink(s.url);
            return (
              <li key={s.title} className="break-words">
                참고 기준: {s.title} ({s.notice_no && `${s.notice_no}, `}
                <strong>{s.effective_label}</strong>
                {s.checked_label && ` — ${s.checked_label}`})
                {link && (
                  <>
                    {" "}
                    <a href={link} target="_blank" rel="noopener noreferrer" aria-label={`${s.title} 원문 보기(새 창)`} className="whitespace-nowrap text-primary underline">
                      원문 보기
                    </a>
                  </>
                )}
              </li>
            );
          })}
        </ul>
        {help.note && <p className="text-muted-foreground">{help.note}</p>}
        <dl className="space-y-2">
          {help.tips.map((t) => (
            <div key={t.key} data-testid={`help-${t.key}`}>
              <dt className="font-medium">{t.name}</dt>
              {t.lines.map((ln) => (
                <dd key={ln.text} className="break-words text-muted-foreground">
                  {ln.text}
                  {ln.article && ` (${ln.article})`}
                </dd>
              ))}
            </div>
          ))}
        </dl>
      </div>
    </details>
  );
}
