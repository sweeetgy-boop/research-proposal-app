/** 연구과제 홍보문 초안 화면 (ADR 0106, 덧붙임) — 맨 위 "홍보 단계: 시작|중간|종료", 특허 안내(출원 전 주의 또는 출원 완료 안내 한 줄),
 *  공개 확인("홍보해도 되는 과제임을 확인했습니다" — 시작·중간·과제 문서 기반 종료는 확인 전 내려받기 막힘, 서버도 409),
 *  안내("초안 — 홍보 담당 확인 전 배포하지 마십시오")·근거 출처·뺀 문장 수,
 *  갈래별 탭(보도자료·사내 소식·영상 대본), 갈래별 [고치기](치는 동안 저장하지 않는다 — [저장]으로만), [한글 파일 내려받기]·[다시 만들기].
 *  글은 모두 비신뢰 — 글자로만 그린다. 저장소 문서 번호는 서버가 보내지 않는다. */
import * as React from "react";
import { useParams } from "react-router";
import { Download, Pencil, Plus, RefreshCw, Trash2 } from "lucide-react";
import { useCrumbTitle } from "@/app/crumbTitle";
import { AiCancelledNote, AiWaiting } from "@/components/AiWaiting";
import { EditorLink } from "@/features/editor/EditorLink";
import { ProblemBanner } from "@/components/ProblemBanner";
import { Alert, AlertDescription } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Dialog } from "@/components/ui/dialog";
import { Eyebrow } from "@/components/ui/eyebrow";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { SkeletonBlock } from "@/components/ui/skeleton";
import { TabPanel, Tabs } from "@/components/ui/tabs";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/components/ui/toast";
import { askRating } from "@/features/ratings/ask";
import { useAiCall } from "@/lib/useAiCall";
import { confirmPromo, downloadHwpx, redraft, savePromo, usePromo, usePromoStored, type Promo, type PromoEdit, type PromoKind } from "./api";
import { PatentNoticeView } from "./PatentNoticeView";
import {
  downloadBlocked,
  lengthProblem,
  newsEdit,
  newsForm,
  pressEdit,
  pressForm,
  SCENE_MAX,
  sceneForms,
  SENTENCE_MAX,
  TITLE_MAX,
  videoEdit,
  linesOf,
  type SceneForm,
} from "./model";

const EMPTY = "비어 있음 — 직접 적어 주십시오";

function Blank({ text }: { text: string }) {
  return text ? <>{text}</> : <span className="text-muted-foreground">{EMPTY}</span>;
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="space-y-1">
      <p className="text-xs font-semibold text-muted-foreground">{label}</p>
      <div className="break-words">{children}</div>
    </div>
  );
}

function Sentences({ items, label }: { items: string[]; label: string }) {
  if (items.length === 0) return <p className="text-sm text-muted-foreground">{EMPTY}</p>;
  return (
    <ul className="space-y-2" aria-label={label}>
      {items.map((s, i) => (
        <li key={i} className="break-words leading-relaxed">
          {s}
        </li>
      ))}
    </ul>
  );
}

/** 저장 단추 하나로만 보낸다 — 치는 동안은 화면 안의 값만 바뀐다 */
function useSave(promo: Promo, onDone: () => void) {
  const [error, setError] = React.useState<unknown>(null);
  const [saving, setSaving] = React.useState(false);
  const stored = usePromoStored();
  const save = async (edit: PromoEdit) => {
    if (saving) return;
    setSaving(true);
    setError(null);
    try {
      const out = await savePromo(promo.doc_id, promo.version, edit);
      stored(out.promo);
      onDone();
    } catch (e) {
      setError(e);
    } finally {
      setSaving(false);
    }
  };
  return { error, saving, save };
}

function EditorButtons({ saving, disabled, onSave, onCancel }: { saving: boolean; disabled: boolean; onSave: () => void; onCancel: () => void }) {
  return (
    <div className="flex flex-wrap gap-2">
      <Button type="button" size="sm" onClick={onSave} disabled={disabled || saving}>
        {saving ? "저장하는 중…" : "저장"}
      </Button>
      <Button type="button" size="sm" variant="outline" onClick={onCancel}>
        취소
      </Button>
    </div>
  );
}

function TextField({ id, label, value, onChange, rows }: { id: string; label: string; value: string; onChange: (v: string) => void; rows?: number }) {
  return (
    <div className="space-y-1.5">
      <Label htmlFor={id}>{label}</Label>
      {rows ? (
        <Textarea id={id} value={value} rows={rows} onChange={(e) => onChange(e.target.value)} />
      ) : (
        <Input id={id} value={value} onChange={(e) => onChange(e.target.value)} />
      )}
    </div>
  );
}

const EDIT_HELP = "자료에 없는 수치는 넣을 수 없습니다. 본문은 한 줄에 한 문장씩 적습니다.";

/** 공개 확인 — 작성자만 체크한다(공유받은 사람은 상태만 본다). 치는 즉시 서버에 남긴다(체크 하나라 저장 단추 없음) */
function ConfirmBox({ promo }: { promo: Promo }) {
  const stored = usePromoStored();
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<unknown>(null);
  const id = React.useId();
  if (!promo.confirm.needed) return null;
  const toggle = async (ok: boolean) => {
    setBusy(true);
    setError(null);
    try {
      stored((await confirmPromo(promo.doc_id, ok)).promo);
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="space-y-1 rounded-lg border p-3" data-testid="promo-confirm">
      <div className="flex items-start gap-2">
        <Checkbox
          id={id}
          checked={promo.confirm.confirmed}
          disabled={busy || !promo.editable}
          onChange={(e) => void toggle(e.target.checked)}
          className="mt-0.5"
        />
        <label htmlFor={id} className="text-sm font-medium">
          {promo.confirm.label}
        </label>
      </div>
      {!promo.editable && !promo.confirm.confirmed && <p className="text-xs text-muted-foreground">작성자가 확인하면 내려받을 수 있습니다.</p>}
      <ProblemBanner error={error} />
    </div>
  );
}

function PressEditor({ promo, onDone }: { promo: Promo; onDone: () => void }) {
  const [form, setForm] = React.useState(() => pressForm(promo.press!));
  const { error, saving, save } = useSave(promo, onDone);
  const id = React.useId();
  const problem = lengthProblem([
    { label: "제목", text: form.title, max: TITLE_MAX },
    { label: "부제", text: form.subtitle, max: TITLE_MAX },
    ...linesOf(form.body).map((t, i) => ({ label: `본문 ${i + 1}번째 줄`, text: t, max: SENTENCE_MAX })),
  ]);
  return (
    <div role="group" aria-label="보도자료 고치기" className="space-y-3 rounded-lg border border-dashed p-3">
      <p className="text-xs text-muted-foreground">{EDIT_HELP}</p>
      <TextField id={`${id}-t`} label="보도자료 제목" value={form.title} onChange={(v) => setForm({ ...form, title: v })} />
      <TextField id={`${id}-s`} label="보도자료 부제" value={form.subtitle} onChange={(v) => setForm({ ...form, subtitle: v })} />
      <TextField id={`${id}-b`} label="보도자료 본문" value={form.body} rows={8} onChange={(v) => setForm({ ...form, body: v })} />
      {problem && (
        <p role="alert" className="text-sm text-destructive">
          {problem}
        </p>
      )}
      <ProblemBanner error={error} />
      <EditorButtons saving={saving} disabled={!!problem} onSave={() => void save(pressEdit(form))} onCancel={onDone} />
    </div>
  );
}

function NewsEditor({ promo, onDone }: { promo: Promo; onDone: () => void }) {
  const [form, setForm] = React.useState(() => newsForm(promo.news!));
  const { error, saving, save } = useSave(promo, onDone);
  const id = React.useId();
  const problem = lengthProblem([
    { label: "제목", text: form.title, max: TITLE_MAX },
    ...linesOf(form.body).map((t, i) => ({ label: `본문 ${i + 1}번째 줄`, text: t, max: SENTENCE_MAX })),
  ]);
  return (
    <div role="group" aria-label="사내 소식 고치기" className="space-y-3 rounded-lg border border-dashed p-3">
      <p className="text-xs text-muted-foreground">{EDIT_HELP}</p>
      <TextField id={`${id}-t`} label="사내 소식 제목" value={form.title} onChange={(v) => setForm({ ...form, title: v })} />
      <TextField id={`${id}-b`} label="사내 소식 본문" value={form.body} rows={5} onChange={(v) => setForm({ ...form, body: v })} />
      {problem && (
        <p role="alert" className="text-sm text-destructive">
          {problem}
        </p>
      )}
      <ProblemBanner error={error} />
      <EditorButtons saving={saving} disabled={!!problem} onSave={() => void save(newsEdit(form))} onCancel={onDone} />
    </div>
  );
}

function VideoEditor({ promo, onDone }: { promo: Promo; onDone: () => void }) {
  const [scenes, setScenes] = React.useState<SceneForm[]>(() => {
    const s = sceneForms(promo.video!);
    return s.length ? s : [{ scene: "", caption: "", narration: "" }];
  });
  const { error, saving, save } = useSave(promo, onDone);
  const id = React.useId();
  const set = (i: number, patch: Partial<SceneForm>) => setScenes((ss) => ss.map((s, j) => (j === i ? { ...s, ...patch } : s)));
  const problem = lengthProblem(
    scenes.flatMap((s, i) => [
      { label: `장면 ${i + 1} 화면`, text: s.scene, max: SCENE_MAX },
      { label: `장면 ${i + 1} 자막`, text: s.caption, max: SCENE_MAX },
      { label: `장면 ${i + 1} 내레이션`, text: s.narration, max: SCENE_MAX },
    ]),
  );
  return (
    <div role="group" aria-label="영상 대본 고치기" className="space-y-3 rounded-lg border border-dashed p-3">
      <p className="text-xs text-muted-foreground">자료에 없는 수치는 넣을 수 없습니다. 세 칸을 모두 비우면 그 장면을 뺍니다.</p>
      {scenes.map((s, i) => (
        <div key={i} className="space-y-2 rounded-md border p-2">
          <p className="text-sm font-semibold">장면 {i + 1}</p>
          <TextField id={`${id}-${i}-s`} label={`장면 ${i + 1} 화면`} value={s.scene} onChange={(v) => set(i, { scene: v })} />
          <TextField id={`${id}-${i}-c`} label={`장면 ${i + 1} 자막`} value={s.caption} onChange={(v) => set(i, { caption: v })} />
          <TextField id={`${id}-${i}-n`} label={`장면 ${i + 1} 내레이션`} value={s.narration} rows={2} onChange={(v) => set(i, { narration: v })} />
          <Button type="button" size="sm" variant="ghost" onClick={() => setScenes((ss) => ss.filter((_, j) => j !== i))}>
            <Trash2 aria-hidden="true" />
            장면 빼기
          </Button>
        </div>
      ))}
      {problem && (
        <p role="alert" className="text-sm text-destructive">
          {problem}
        </p>
      )}
      <ProblemBanner error={error} />
      <div className="flex flex-wrap gap-2">
        <Button type="button" size="sm" variant="outline" onClick={() => setScenes((ss) => [...ss, { scene: "", caption: "", narration: "" }])}>
          <Plus aria-hidden="true" />
          장면 더하기
        </Button>
      </div>
      <EditorButtons saving={saving} disabled={!!problem} onSave={() => void save(videoEdit(scenes))} onCancel={onDone} />
    </div>
  );
}

function KindView({ promo, kind }: { promo: Promo; kind: PromoKind }) {
  if (kind === "press" && promo.press) {
    const p = promo.press;
    return (
      <div className="space-y-3" data-testid="promo-press">
        <Field label="제목">
          <span className="text-lg font-semibold">
            <Blank text={p.title} />
          </span>
        </Field>
        <Field label="부제">
          <Blank text={p.subtitle} />
        </Field>
        <Field label="본문">
          <Sentences items={p.body} label="보도자료 본문" />
        </Field>
        <Field label="문의처">
          <span className="text-muted-foreground">빈칸 — 홍보 담당이 적습니다</span>
        </Field>
      </div>
    );
  }
  if (kind === "news" && promo.news) {
    return (
      <div className="space-y-3" data-testid="promo-news">
        <Field label="제목">
          <span className="text-lg font-semibold">
            <Blank text={promo.news.title} />
          </span>
        </Field>
        <Field label="본문">
          <Sentences items={promo.news.body} label="사내 소식 본문" />
        </Field>
      </div>
    );
  }
  if (kind === "video" && promo.video) {
    const scenes = promo.video.scenes;
    if (scenes.length === 0) return <p className="text-sm text-muted-foreground" data-testid="promo-video">{EMPTY}</p>;
    return (
      <table className="w-full table-fixed border-collapse text-sm" data-testid="promo-video" aria-label="영상 대본">
        <thead>
          <tr className="border-b text-left text-xs text-muted-foreground">
            <th scope="col" className="w-8 py-2 pr-1 font-semibold">
              번호
            </th>
            <th scope="col" className="py-2 pr-2 font-semibold">
              화면
            </th>
            <th scope="col" className="py-2 pr-2 font-semibold">
              자막
            </th>
            <th scope="col" className="py-2 font-semibold">
              내레이션
            </th>
          </tr>
        </thead>
        <tbody>
          {scenes.map((s, i) => (
            <tr key={i} className="border-b align-top">
              <td className="py-2 pr-1 tabular-nums">{i + 1}</td>
              <td className="break-words py-2 pr-2">
                <Blank text={s.scene} />
              </td>
              <td className="break-words py-2 pr-2">
                <Blank text={s.caption} />
              </td>
              <td className="break-words py-2">
                <Blank text={s.narration} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    );
  }
  return null;
}

function PromoView({ promo }: { promo: Promo }) {
  const [tab, setTab] = React.useState<PromoKind>(promo.kinds[0]?.key ?? "press");
  const [editing, setEditing] = React.useState<PromoKind | null>(null);
  const [downloading, setDownloading] = React.useState(false);
  const [downloadError, setDownloadError] = React.useState<unknown>(null);
  const { toast } = useToast();
  const stored = usePromoStored();
  const again = useAiCall((_: void, signal) => redraft(promo.doc_id, promo.version, signal));
  const [confirming, setConfirming] = React.useState(false);
  useCrumbTitle(promo.source.title || null);
  const current = promo.kinds.some((k) => k.key === tab) ? tab : (promo.kinds[0]?.key ?? "press");

  const download = async () => {
    setDownloading(true);
    setDownloadError(null);
    try {
      const out = await downloadHwpx(promo.doc_id);
      const url = URL.createObjectURL(out.blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = out.filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 10_000);
      askRating({ source: "doc", id: promo.doc_id });
      toast(`${out.filename} 을 내려받았습니다.`, "success");
    } catch (e) {
      setDownloadError(e);
    } finally {
      setDownloading(false);
    }
  };
  const remake = async () => {
    setConfirming(false);
    const out = await again.run(undefined);
    if (out) {
      setEditing(null);
      stored(out.promo);
    }
  };
  const label = promo.kinds.find((k) => k.key === current)?.label ?? "";
  const blocked = downloadBlocked(promo);

  return (
    <div className="space-y-5">
      <div className="space-y-2">
        <p className="text-sm font-semibold text-primary" data-testid="promo-stage-line">
          {promo.stage_line}
        </p>
        <Eyebrow>연구과제 홍보문</Eyebrow>
        <h1 className="break-words text-2xl font-bold tracking-tight">{promo.source.title || promo.title}</h1>
        <PatentNoticeView caution={promo.caution} />
        {promo.caution.method_warning && (
          <Alert variant="warning" role="status" aria-label="기술 세부 낱말" data-testid="promo-method-warning">
            <AlertDescription>{promo.caution.method_warning} — 특허 출원 전에는 빼는 것이 좋습니다.</AlertDescription>
          </Alert>
        )}
        {promo.stage_warning && (
          <Alert variant="warning" role="status" aria-label="단계 규칙 경고" data-testid="promo-stage-warning">
            <AlertDescription>{promo.stage_warning} — 홍보 단계에 맞게 고쳐 주십시오.</AlertDescription>
          </Alert>
        )}
        <ConfirmBox promo={promo} />
        <div className="flex flex-wrap gap-2">
          <Button type="button" onClick={() => void download()} disabled={downloading || !!blocked} aria-describedby={blocked ? "promo-download-blocked" : undefined}>
            <Download aria-hidden="true" />
            {downloading ? "만드는 중…" : "한글 파일 내려받기"}
          </Button>
          {promo.editable && !again.pending && (
            <Button type="button" variant="outline" onClick={() => (promo.edited ? setConfirming(true) : void remake())}>
              <RefreshCw aria-hidden="true" />
              다시 만들기
            </Button>
          )}
          {promo.editable && !again.pending && !editing && <EditorLink docRef={promo.doc_id} />}
        </div>
        <Dialog
          open={confirming}
          onClose={() => setConfirming(false)}
          title="고친 글이 있습니다"
          description="다시 만들면 지금 글 대신 AI 새 초안이 됩니다. 고친 글은 이전 버전에 남습니다. AI 가 만들지 못하면 지금 글을 그대로 둡니다. 다시 만들면 공개 확인도 다시 해야 합니다."
          footer={
            <>
              <Button type="button" variant="outline" onClick={() => setConfirming(false)}>
                취소
              </Button>
              <Button type="button" onClick={() => void remake()}>
                다시 만들기
              </Button>
            </>
          }
        />
        {blocked && (
          <p id="promo-download-blocked" className="text-xs text-muted-foreground">
            {blocked}
          </p>
        )}
        <AiWaiting pending={again.pending} elapsed={again.elapsed} onCancel={again.cancel} what="AI 초안 작성" />
        <AiCancelledNote show={again.cancelled} />
        <ProblemBanner error={again.error ?? downloadError} />
      </div>

      <Alert role="status" aria-label="초안 안내">
        <AlertDescription className="space-y-1">
          <p className="font-semibold text-foreground">{promo.notice}</p>
          <p className="break-words">{promo.source.line}</p>
          {promo.dropped_notice && <p data-testid="promo-dropped">{promo.dropped_notice}</p>}
        </AlertDescription>
      </Alert>
      {promo.ai?.notice && (
        <Alert variant="warning" role="alert">
          <AlertDescription>{promo.ai.notice}</AlertDescription>
        </Alert>
      )}

      <section className="rounded-xl border bg-card p-4 shadow-card">
        <Tabs
          label="갈래"
          items={promo.kinds.map((k) => ({ id: k.key, label: k.label }))}
          value={current}
          onChange={(id) => {
            setTab(id as PromoKind);
            setEditing(null);
          }}
        />
        {promo.kinds.map((k) => (
          <TabPanel key={k.key} id={k.key} active={current === k.key} className="space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h2 className="text-lg font-semibold">{k.label}</h2>
              {promo.editable && editing !== k.key && (
                <Button type="button" size="sm" variant="ghost" onClick={() => setEditing(k.key)} aria-label={`${k.label} 고치기`}>
                  <Pencil aria-hidden="true" />
                  고치기
                </Button>
              )}
            </div>
            {editing === "press" && k.key === "press" ? (
              <PressEditor promo={promo} onDone={() => setEditing(null)} />
            ) : editing === "news" && k.key === "news" ? (
              <NewsEditor promo={promo} onDone={() => setEditing(null)} />
            ) : editing === "video" && k.key === "video" ? (
              <VideoEditor promo={promo} onDone={() => setEditing(null)} />
            ) : (
              <KindView promo={promo} kind={k.key} />
            )}
          </TabPanel>
        ))}
        {promo.kinds.length === 0 && <p className="pt-3 text-sm text-muted-foreground">만든 갈래가 없습니다.</p>}
        <span className="sr-only" aria-live="polite">
          {label}
        </span>
      </section>
    </div>
  );
}

export default function PromoDoc() {
  const { id = "" } = useParams();
  const q = usePromo(id);
  if (q.isPending) return <SkeletonBlock lines={8} />;
  if (q.error || !q.data) return <ProblemBanner error={q.error ?? new Error("홍보문을 찾을 수 없습니다.")} onRetry={() => q.refetch()} />;
  return <PromoView promo={q.data.promo} />;
}
