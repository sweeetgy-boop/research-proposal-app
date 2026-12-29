/** 특허 문서 한 건 (ADR 0104) — 맨 위 "변리사 검토용 초안", 세 단계 표시(조사서 → 신고서 → 명세서·청구항),
 *  종류별 본문(고치기 — 치는 동안 저장하지 않고 [저장] 단추로만), [다음 문서로], [한글 파일 내려받기].
 *  명세서는 도면 부호·용어 점검 목록 — 저장하면 서버가 다시 점검하고, [다시 점검]은 저장 전 글을 본다(AI 없음).
 *  출원번호·서명·제출 단추는 없다. */
import * as React from "react";
import { Link, useNavigate, useParams } from "react-router";
import { ArrowRight, Download, ListChecks, Plus, Save, Trash2 } from "lucide-react";
import { useCrumbTitle } from "@/app/crumbTitle";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { EditorLink } from "@/features/editor/EditorLink";
import { ProblemBanner } from "@/components/ProblemBanner";
import { UntrustedText } from "@/components/UntrustedText";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Select } from "@/components/ui/select";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { useAiCall } from "@/lib/useAiCall";
import {
  checkSpec,
  downloadHwpx,
  getPatent,
  makeNext,
  saveContent,
  usePatent,
  usePatentStored,
  type CheckView,
  type DisclosureItem,
  type DisclosureView,
  type PatentDoc as Doc,
  type PriorArtView,
  type RefSign,
  type SpecView,
} from "./api";
import { claimDrafts, linesToText, nextStep, sectionTexts, specDraft, specProblem, textToLines, type ClaimDraft } from "./model";
import { askRating } from "@/features/ratings/ask";
import { card, NoticeList, ReviewBanner, StepBar } from "./parts";

function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

/** 공용 저장 경로로 저장 → 이 기능의 응답으로 다시 읽는다 */
type Saver = ReturnType<typeof useSave>;

function useSave(doc: Doc | undefined) {
  const stored = usePatentStored();
  const [state, setState] = React.useState<{ pending: boolean; error: unknown; saved: boolean }>({ pending: false, error: null, saved: false });
  const docId = doc?.doc_id;
  React.useEffect(() => setState({ pending: false, error: null, saved: false }), [docId]); // 다른 문서로 가면 지운다
  const save = async (content: Record<string, unknown>) => {
    if (!doc) return;
    setState({ pending: true, error: null, saved: false });
    try {
      await saveContent(doc.doc_id, doc.version, content);
      const fresh = await getPatent(doc.doc_id);
      stored(doc, fresh.patent);
      setState({ pending: false, error: null, saved: true });
    } catch (e) {
      setState({ pending: false, error: e, saved: false });
    }
  };
  return { ...state, save };
}

function SaveBar({ docRef, dirty, pending, saved, error, onSave, problem }: { docRef: string; dirty: boolean; pending: boolean; saved: boolean; error: unknown; onSave: () => void; problem?: string | null }) {
  return (
    <div className="space-y-2">
      {problem && (
        <p role="alert" className="text-sm text-destructive">
          {problem}
        </p>
      )}
      <ProblemBanner error={error} />
      <div className="flex flex-wrap items-center gap-2">
        <Button type="button" onClick={onSave} disabled={!dirty || pending || !!problem}>
          <Save aria-hidden="true" />
          {pending ? "저장하는 중…" : "저장"}
        </Button>
        {!dirty && !pending && <EditorLink docRef={docRef} />}
        {dirty && <span className="text-xs text-muted-foreground">저장하지 않은 고침이 있습니다 — 한글 파일에 들어가지 않습니다</span>}
        {saved && !dirty && (
          <span role="status" className="text-xs text-muted-foreground">
            저장했습니다
          </span>
        )}
      </div>
    </div>
  );
}

function Field({ label, value, onChange, readOnly, rows = 3, hint }: { label: string; value: string; onChange: (v: string) => void; readOnly: boolean; rows?: number; hint?: string | null }) {
  const id = React.useId();
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      <Textarea id={id} value={value} rows={rows} readOnly={readOnly} onChange={(e) => onChange(e.target.value)} aria-describedby={hint ? `${id}-hint` : undefined} />
      {hint && (
        <p id={`${id}-hint`} className="text-xs text-muted-foreground">
          {hint}
        </p>
      )}
    </div>
  );
}

// ── 1. 선행기술 조사서 ─────────────────────────────────────
function PriorArtBody({ doc, view, save }: { doc: Doc; view: PriorArtView; save: Saver }) {
  const [summary, setSummary] = React.useState(linesToText(view.summary));
  const [comps, setComps] = React.useState(() => Object.fromEntries(view.patents.map((p) => [p.ref, { common: p.common, difference: p.difference }])));
  const ro = !doc.editable;
  const dirty =
    summary !== linesToText(view.summary) || view.patents.some((p) => comps[p.ref]?.common !== p.common || comps[p.ref]?.difference !== p.difference);
  const s = view.search;
  return (
    <div className="space-y-4">
      <section className={`${card} space-y-2`} aria-label="조사 개요">
        <p className="text-sm">
          <span className="font-medium">조사 대상 과제</span> — {view.source.label}: <UntrustedText text={view.source.title} />
        </p>
        <p className="text-sm">
          <span className="font-medium">조사 시각</span> {s.searched_at || "-"} · 선행 특허 {s.found ?? view.patents.length}건
        </p>
        {s.keywords && (
          <div className="text-sm">
            <p className="font-medium">검색식(쓴 검색어)</p>
            <ul className="list-disc pl-5 text-muted-foreground" data-testid="prior-art-queries">
              {s.query_text && <UntrustedText as="li" text={s.query_text} className="break-words" />}
              {s.keywords.map((k, i) => (
                <UntrustedText key={i} as="li" text={k} />
              ))}
            </ul>
          </div>
        )}
        {s.live_label && <p className="text-xs text-muted-foreground">{s.live_label}</p>}
        <NoticeList items={[...(view.notices ?? []).slice(1), view.ai?.notice]} testId="prior-art-notices" />
      </section>
      <section className={`${card} space-y-3`} aria-labelledby="pa-summary">
        <h2 id="pa-summary" className="text-lg font-semibold">
          조사 대상 기술 요약
        </h2>
        <Field label="요약 (한 줄에 한 문장)" value={summary} onChange={setSummary} readOnly={ro} rows={4} />
      </section>
      <section className="space-y-3" aria-labelledby="pa-patents">
        <h2 id="pa-patents" className="text-lg font-semibold">
          선행 특허와 대비 분석
        </h2>
        <p className="text-xs text-muted-foreground">번호·명칭·출원인·요지는 검색 결과 그대로입니다(발명자 이름은 싣지 않습니다). 공통점·차이점은 AI 초안이니 확인해 고치십시오.</p>
        {view.patents.length === 0 && <p className="text-sm text-muted-foreground">요청한 시점의 검색에서 찾은 선행 특허가 없습니다.</p>}
        <ol className="space-y-3" aria-label="선행 특허 표">
          {view.patents.map((p) => (
            <li key={p.ref} className={`${card} space-y-2`} data-testid="prior-patent">
              <p className="break-words font-semibold">
                {p.no}. <UntrustedText text={p.title} />
              </p>
              <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
                <dt className="text-muted-foreground">출원번호</dt>
                <dd>{p.number || "-"}</dd>
                <dt className="text-muted-foreground">출원인</dt>
                <dd className="break-words">
                  <UntrustedText text={p.applicant || "-"} />
                </dd>
                <dt className="text-muted-foreground">요지</dt>
                <dd className="break-words">
                  <UntrustedText text={p.gist || "-"} />
                </dd>
                <dt className="text-muted-foreground">자료원</dt>
                <dd>
                  {p.source_label}
                  {p.year ? ` · ${p.year}` : ""}
                  {p.url && (
                    <>
                      {" · "}
                      <a href={p.url} target="_blank" rel="noopener noreferrer" className="underline">
                        원문
                      </a>
                    </>
                  )}
                </dd>
              </dl>
              {p.no_comparison && comps[p.ref]?.difference === "" && <p className="text-xs text-muted-foreground">AI 대비 분석 없음 — 직접 적어 주십시오</p>}
              <Field label="공통점" value={comps[p.ref]?.common ?? ""} onChange={(v) => setComps({ ...comps, [p.ref]: { ...comps[p.ref]!, common: v } })} readOnly={ro} rows={2} />
              <Field label="차이점" value={comps[p.ref]?.difference ?? ""} onChange={(v) => setComps({ ...comps, [p.ref]: { ...comps[p.ref]!, difference: v } })} readOnly={ro} rows={2} />
            </li>
          ))}
        </ol>
      </section>
      {!ro && (
        <SaveBar
          docRef={doc.doc_id}
          dirty={dirty}
          {...save}
          onSave={() =>
            void save.save({
              summary: textToLines(summary),
              comparisons: view.patents.map((p) => ({ ref: p.ref, common: comps[p.ref]?.common.trim() ?? "", difference: comps[p.ref]?.difference.trim() ?? "" })),
            })
          }
        />
      )}
    </div>
  );
}

// ── 2. 직무발명 신고서 ─────────────────────────────────────
function itemText(item: DisclosureItem): string {
  return linesToText(item.value);
}

function DisclosureBody({ doc, view, save }: { doc: Doc; view: DisclosureView; save: Saver }) {
  const [values, setValues] = React.useState(() => Object.fromEntries(view.items.filter((i) => i.editable).map((i) => [i.key, itemText(i)])));
  const ro = !doc.editable;
  const dirty = view.items.some((i) => i.editable && values[i.key] !== itemText(i));
  const groups = [...new Set(view.items.map((i) => i.group))];
  return (
    <div className="space-y-4">
      <section className={`${card} space-y-2`} aria-label="신고서 안내">
        <p className="text-sm" data-testid="form-note">
          {view.form_note}
        </p>
        <p className="text-sm font-medium">{view.blank_note}</p>
        <NoticeList items={[view.dropped_notice, view.ai?.notice]} testId="disclosure-notices" />
      </section>
      {groups.map((g) => (
        <section key={g} className={`${card} space-y-4`} aria-labelledby={`dg-${g}`}>
          <h2 id={`dg-${g}`} className="text-lg font-semibold">
            {g}
          </h2>
          {view.items
            .filter((i) => i.group === g)
            .map((item) =>
              item.editable ? (
                <Field
                  key={item.key}
                  label={item.title}
                  value={values[item.key] ?? ""}
                  onChange={(v) => setValues({ ...values, [item.key]: v })}
                  readOnly={ro}
                  rows={item.kind === "text" ? 1 : 4}
                  hint={item.hint}
                />
              ) : item.who === "blank" ? (
                <div key={item.key} className="space-y-1.5" data-testid={`disclosure-blank-${item.key}`}>
                  <p className="text-sm font-medium">{item.title}</p>
                  <div className="min-h-12 rounded-md border border-dashed px-3 py-2 text-sm text-muted-foreground">(빈칸)</div>
                  {item.hint && <p className="text-xs text-muted-foreground">{item.hint}</p>}
                </div>
              ) : (
                <div key={item.key} className="space-y-1.5" data-testid={`disclosure-app-${item.key}`}>
                  <p className="text-sm font-medium">
                    {item.title} {item.editable === false && <span className="text-xs font-normal text-muted-foreground">(앱이 채운 칸)</span>}
                  </p>
                  <UntrustedText as="div" className="break-words text-sm" text={itemText(item) || "-"} />
                </div>
              ),
            )}
        </section>
      ))}
      {!ro && (
        <SaveBar
          docRef={doc.doc_id}
          dirty={dirty}
          {...save}
          onSave={() =>
            void save.save({
              values: Object.fromEntries(
                view.items.filter((i) => i.editable).map((i) => [i.key, i.kind === "text" ? (values[i.key] ?? "").trim() : textToLines(values[i.key] ?? "")]),
              ),
            })
          }
        />
      )}
    </div>
  );
}

// ── 3. 명세서·청구항 ──────────────────────────────────────
function CheckPanel({ check, draftChecked }: { check: CheckView; draftChecked: boolean }) {
  return (
    <section className={`${card} space-y-2`} aria-labelledby="term-check-title" data-testid="term-check">
      <h2 id="term-check-title" className="text-lg font-semibold">
        도면 부호·용어 점검
      </h2>
      <p className="text-xs text-muted-foreground">
        {draftChecked ? "저장하지 않은 글을 점검한 결과입니다." : `저장한 글의 점검 결과입니다${check.checked_at ? ` (${check.checked_at})` : ""}.`}
      </p>
      {check.ok ? (
        <p role="status" className="text-sm font-medium">
          점검에서 찾은 문제가 없습니다.
        </p>
      ) : (
        <>
          <p className="text-sm">
            문제 {check.total}건 —{" "}
            {check.counts
              .filter((c) => c.count > 0)
              .map((c) => `${c.label} ${c.count}`)
              .join(", ")}
          </p>
          <ul className="space-y-2" aria-label="점검 문제 목록">
            {check.issues.map((i, n) => (
              <li key={n} className="rounded-md border px-3 py-2 text-sm" data-testid="term-issue" data-code={i.code}>
                <p className="text-xs font-semibold text-muted-foreground">{i.label}</p>
                <UntrustedText as="p" text={i.message} className="break-words" />
                {i.where.length > 0 && <p className="text-xs text-muted-foreground">나온 곳: {i.where.join(", ")}</p>}
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}

function SpecBody({ doc, view, save }: { doc: Doc; view: SpecView; save: Saver }) {
  const [sections, setSections] = React.useState(() => sectionTexts(view));
  const [signs, setSigns] = React.useState<RefSign[]>(() => view.reference_signs.map((s) => ({ ...s })));
  const [claims, setClaims] = React.useState<ClaimDraft[]>(() => claimDrafts(view.claims));
  const [draftCheck, setDraftCheck] = React.useState<CheckView | null>(null);
  const [checking, setChecking] = React.useState<{ pending: boolean; error: unknown }>({ pending: false, error: null });
  const ro = !doc.editable;
  const draft = specDraft(sections, signs, claims);
  const original = specDraft(sectionTexts(view), view.reference_signs, claimDrafts(view.claims));
  const dirty = JSON.stringify(draft) !== JSON.stringify(original);
  const problem = ro ? null : specProblem(signs, claims);

  const recheck = async () => {
    setChecking({ pending: true, error: null });
    try {
      const out = await checkSpec(doc.doc_id, draft);
      setDraftCheck(out.check);
      setChecking({ pending: false, error: null });
    } catch (e) {
      setChecking({ pending: false, error: e });
    }
  };
  const setClaim = (i: number, patch: Partial<ClaimDraft>) => setClaims(claims.map((c, j) => (j === i ? { ...c, ...patch } : c)));
  const setSign = (i: number, patch: Partial<RefSign>) => setSigns(signs.map((s, j) => (j === i ? { ...s, ...patch } : s)));

  return (
    <div className="space-y-4">
      <section className={`${card} space-y-2`} aria-label="명세서 안내">
        <p className="text-sm font-medium" data-testid="drawings-note">
          {view.drawings_note}
        </p>
        <NoticeList items={[view.dropped_notice, view.ai?.notice]} testId="spec-notices" />
      </section>
      {(draftCheck ?? view.check) && <CheckPanel check={(draftCheck ?? view.check)!} draftChecked={!!draftCheck} />}
      {!ro && (
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="outline" onClick={() => void recheck()} disabled={checking.pending || !!problem}>
            <ListChecks aria-hidden="true" />
            {checking.pending ? "점검하는 중…" : "다시 점검"}
          </Button>
          <span className="text-xs text-muted-foreground">고치는 중인 글을 점검합니다(저장하지 않음, AI 없음).</span>
        </div>
      )}
      <ProblemBanner error={checking.error} />
      <section className={`${card} space-y-4`} aria-labelledby="spec-body">
        <h2 id="spec-body" className="text-lg font-semibold">
          발명의 설명
        </h2>
        {view.sections.map((s) => (
          <Field key={s.key} label={s.title} value={sections[s.key] ?? ""} onChange={(v) => { setSections({ ...sections, [s.key]: v }); setDraftCheck(null); }} readOnly={ro} rows={s.key === "embodiment" ? 6 : 3} />
        ))}
      </section>
      <section className={`${card} space-y-3`} aria-labelledby="spec-signs">
        <h2 id="spec-signs" className="text-lg font-semibold">
          부호의 설명
        </h2>
        <ul className="space-y-2" aria-label="부호 목록">
          {signs.map((s, i) => (
            <li key={i} className="flex flex-wrap items-end gap-2">
              <div className="w-24 space-y-1">
                <Label htmlFor={`sign-${i}`}>부호</Label>
                <Input id={`sign-${i}`} value={s.sign} readOnly={ro} onChange={(e) => { setSign(i, { sign: e.target.value }); setDraftCheck(null); }} />
              </div>
              <div className="min-w-40 flex-1 space-y-1">
                <Label htmlFor={`sign-name-${i}`}>이름</Label>
                <Input id={`sign-name-${i}`} value={s.name} readOnly={ro} onChange={(e) => { setSign(i, { name: e.target.value }); setDraftCheck(null); }} />
              </div>
              {!ro && (
                <Button type="button" variant="ghost" size="icon" aria-label={`부호 ${s.sign || i + 1} 빼기`} onClick={() => { setSigns(signs.filter((_, j) => j !== i)); setDraftCheck(null); }}>
                  <Trash2 aria-hidden="true" />
                </Button>
              )}
            </li>
          ))}
        </ul>
        {!ro && (
          <Button type="button" variant="outline" size="sm" onClick={() => setSigns([...signs, { sign: "", name: "" }])}>
            <Plus aria-hidden="true" />
            부호 더하기
          </Button>
        )}
      </section>
      <section className={`${card} space-y-3`} aria-labelledby="spec-claims">
        <h2 id="spec-claims" className="text-lg font-semibold">
          청구범위
        </h2>
        <p className="text-xs text-muted-foreground">독립항 {view.independent}개 · 청구항 {view.claims.length}개 (저장한 글 기준). 종속항은 앞의 청구항만 인용합니다.</p>
        <ol className="space-y-3" aria-label="청구항 목록">
          {claims.map((c, i) => (
            <li key={i} className="space-y-2 rounded-md border p-3" data-testid="claim">
              <div className="flex flex-wrap items-end gap-2">
                <p className="font-semibold">청구항 {i + 1}</p>
                <div className="space-y-1">
                  <Label htmlFor={`claim-kind-${i}`} className="sr-only">
                    청구항 {i + 1} 종류
                  </Label>
                  <Select id={`claim-kind-${i}`} value={c.kind} disabled={ro} className="h-9 w-28" onChange={(e) => { setClaim(i, { kind: e.target.value as ClaimDraft["kind"] }); setDraftCheck(null); }}>
                    <option value="independent">독립항</option>
                    <option value="dependent">종속항</option>
                  </Select>
                </div>
                {c.kind === "dependent" && (
                  <div className="flex items-center gap-1 text-sm">
                    <span>제</span>
                    <Label htmlFor={`claim-refers-${i}`} className="sr-only">
                      청구항 {i + 1} 인용 번호
                    </Label>
                    <Input id={`claim-refers-${i}`} inputMode="numeric" className="h-9 w-16" value={c.refers} readOnly={ro} onChange={(e) => { setClaim(i, { refers: e.target.value.replace(/[^0-9]/g, "") }); setDraftCheck(null); }} />
                    <span>항에 있어서</span>
                  </div>
                )}
                {!ro && (
                  <Button type="button" variant="ghost" size="icon" aria-label={`청구항 ${i + 1} 빼기`} onClick={() => { setClaims(claims.filter((_, j) => j !== i)); setDraftCheck(null); }}>
                    <Trash2 aria-hidden="true" />
                  </Button>
                )}
              </div>
              <Label htmlFor={`claim-text-${i}`} className="sr-only">
                청구항 {i + 1} 글
              </Label>
              <Textarea id={`claim-text-${i}`} value={c.text} rows={3} readOnly={ro} onChange={(e) => { setClaim(i, { text: e.target.value }); setDraftCheck(null); }} />
            </li>
          ))}
        </ol>
        {!ro && (
          <Button type="button" variant="outline" size="sm" onClick={() => setClaims([...claims, { kind: claims.length ? "dependent" : "independent", refers: claims.length ? "1" : "", text: "" }])}>
            <Plus aria-hidden="true" />
            청구항 더하기
          </Button>
        )}
      </section>
      {!ro && (
        <SaveBar
          docRef={doc.doc_id}
          dirty={dirty}
          {...save}
          problem={problem}
          onSave={() => {
            setDraftCheck(null);
            void save.save({ ...draft });
          }}
        />
      )}
    </div>
  );
}

// ── 다음 문서·내려받기 ─────────────────────────────────────
function NextStep({ doc }: { doc: Doc }) {
  const step = nextStep(doc.kind);
  const stored = usePatentStored();
  const navigate = useNavigate();
  const call = useAiCall((_: null, signal) => makeNext(doc.doc_id, step ?? "disclosure", signal));
  if (!step || !doc.next_kind || doc.shared) return null;
  const made = doc.chain?.[doc.next_kind];
  const go = async () => {
    const out = await call.run(null);
    if (out) {
      stored(out.patent, out.patent);
      stored(doc);
      navigate(`/patents/${out.patent.doc_id}`);
    }
  };
  return (
    <section className={`${card} space-y-2`} aria-labelledby="next-step">
      <h2 id="next-step" className="text-lg font-semibold">
        다음 문서로
      </h2>
      <p className="text-sm text-muted-foreground">
        {doc.kind === "prior_art"
          ? "이 조사서의 과제 글·선행 특허·대비 분석으로 직무발명 신고서 초안을 만듭니다. 발명자·기여도는 비워 둡니다."
          : "이 신고서(저장한 글)로 명세서와 청구항 초안을 만들고 도면 부호·용어를 점검합니다. 도면은 만들지 않습니다."}
      </p>
      {made && (
        <Link to={`/patents/${made}`} className={buttonVariants({ variant: "outline" })}>
          만든 {doc.next_label} 열기
        </Link>
      )}
      <AiWaiting pending={call.pending} elapsed={call.elapsed} onCancel={call.cancel} what={`${doc.next_label} 만들기`} />
      <AiCancelledNote show={call.cancelled} />
      <ProblemBanner error={call.error} />
      {!call.pending && (
        <Button type="button" onClick={() => void go()}>
          <ArrowRight aria-hidden="true" />
          {made ? `${doc.next_label} 새로 만들기` : `${doc.next_label} 만들기`}
        </Button>
      )}
    </section>
  );
}

function DownloadButton({ doc }: { doc: Doc }) {
  const [state, setState] = React.useState<{ pending: boolean; error: unknown }>({ pending: false, error: null });
  const run = async () => {
    setState({ pending: true, error: null });
    try {
      const file = await downloadHwpx(doc.doc_id);
      downloadBlob(file.blob, file.filename);
      askRating({ source: "doc", id: doc.doc_id });
      setState({ pending: false, error: null });
    } catch (e) {
      setState({ pending: false, error: e });
    }
  };
  return (
    <div className="space-y-2">
      <ProblemBanner error={state.error} />
      <Button type="button" variant="outline" disabled={state.pending} onClick={() => void run()}>
        <Download aria-hidden="true" />
        {state.pending ? "만드는 중…" : "한글 파일 내려받기"}
      </Button>
      <p className="text-xs text-muted-foreground">저장한 글로 만듭니다. 파일의 첫 줄에도 "변리사 검토용 초안"이 들어갑니다.</p>
    </div>
  );
}

export default function PatentDoc() {
  const { id = "" } = useParams();
  const q = usePatent(id);
  const doc = q.data?.patent;
  // 저장 상태는 본문 밖에 둔다 — 저장하면 새 버전으로 본문이 다시 그려진다(key)
  const save = useSave(doc);
  useCrumbTitle(doc?.kind_label ?? "");
  if (q.isLoading) return <SkeletonBlock className="h-64" />;
  if (!doc) return <ProblemBanner error={q.error ?? new Error("문서를 찾을 수 없습니다.")} />;
  const title = doc.prior_art?.source.title ?? doc.disclosure?.source.title ?? doc.spec?.source.title ?? "";
  return (
    <div className="space-y-4">
      <ReviewBanner text={doc.banner} />
      <div className="space-y-1">
        <p className="text-sm font-semibold text-muted-foreground">
          {doc.step}. {doc.kind_label}
        </p>
        <h1 className="break-words text-2xl font-bold tracking-tight">
          <UntrustedText text={title || doc.kind_label} />
        </h1>
        {doc.project_id && (
          <Link to={`/projects/${doc.project_id}`} className="text-sm text-muted-foreground underline-offset-4 hover:underline">
            과제 폴더
          </Link>
        )}
      </div>
      {doc.chain && <StepBar current={doc.kind} chain={doc.chain} />}
      {doc.prior_art && <PriorArtBody key={doc.version} doc={doc} view={doc.prior_art} save={save} />}
      {doc.disclosure && <DisclosureBody key={doc.version} doc={doc} view={doc.disclosure} save={save} />}
      {doc.spec && <SpecBody key={doc.version} doc={doc} view={doc.spec} save={save} />}
      <DownloadButton doc={doc} />
      <NextStep doc={doc} />
    </div>
  );
}
