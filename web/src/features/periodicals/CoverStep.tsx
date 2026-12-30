/** 표지 고르기 — 주제 후보, 제목, 색 묶음, 그림(장수와 비용), 2쪽 머리 띠의 자리. 고르면 바로 저장한다. */
import * as React from "react";
import { ImagePlus, Sparkles } from "lucide-react";
import { UntrustedText } from "@/components/UntrustedText";
import { Card } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { cn } from "@/lib/utils";
import { Act, BUSY } from "./Act";
import { defaultCoverUrl, problemsOf, useCover, useJobAction, type CoverChange, type Strip } from "./api";
import { CoverArt } from "./CoverArt";
import type { StepProps } from "./Maker";
import { pictureOffer, slotId, usd, titleLimit } from "./model";
import { ProblemList } from "./ProblemList";
import { Clashes, Refused } from "./Unsaved";
import { useDraft } from "./useDraft";

const CARD = "relative cursor-pointer rounded-lg border p-3 text-sm has-checked:border-primary has-checked:ring-2 has-checked:ring-primary/30 has-focus-visible:outline-2 has-focus-visible:outline-ring";

const NAMES = { title: "표지 제목", subtitle: "표지 부제" };
const titles = ({ title, subtitle }: { title: string; subtitle: string }) => ({ title, subtitle });

function Titles({ issue, about, busy, onDirty }: Omit<StepProps, "goTo">) {
  const save = useCover(issue.id);
  // 주제를 고르면 서버가 제목을 채운다 — 쓰던 제목이 있으면 겹친 칸으로 보여 고르게 한다
  const draft = useDraft({
    issue,
    name: "cover",
    stored: titles(issue.cover_work),
    onDirty,
    send: async (value, base_version) => {
      const out = await save.mutateAsync({ base_version, ...value });
      return { version: out.version, stored: titles(out.cover_work) };
    },
  });
  const now = draft.value!;
  const uid = React.useId();
  const row = (key: "title" | "subtitle", label: string, max: number) => {
    const over = now[key].length > max;
    return (
      <div className="space-y-1.5">
        <Label htmlFor={`${uid}-${key}`}>{label}</Label>
        <Input
          id={`${uid}-${key}`}
          value={now[key]}
          disabled={busy}
          aria-invalid={over || undefined}
          aria-describedby={`${uid}-${key}-n`}
          onChange={(e) => draft.edit((x) => ({ ...x, [key]: e.target.value }))}
        />
        <p id={`${uid}-${key}-n`} className={cn("text-xs text-muted-foreground", over && "font-semibold text-destructive")}>
          {now[key].length}/{max}자(빈칸 포함){over && " — 글자를 줄여 주십시오"}
        </p>
      </div>
    );
  };
  return (
    <Card className="space-y-3 p-4">
      <h3 id={slotId("cover.title")} tabIndex={-1} className="font-bold outline-none">
        표지 제목
      </h3>
      {issue.cover_suggested && !draft.dirty && <p className="text-sm font-semibold">AI가 첫 후보로 채워 둔 제목입니다. 위에서 표지 주제를 고르거나 제목을 고쳐 써야 확정할 수 있습니다.</p>}
      <div className="grid gap-3 sm:grid-cols-2">
        {row("title", "제목", titleLimit(about, issue.kind))}
        {row("subtitle", "부제", about.limits.cover_subtitle)}
      </div>
      <Clashes draft={draft} place={([key]) => NAMES[key as keyof typeof NAMES] ?? "표지 제목"} why="쓰는 동안 저장된 제목이 바뀌었습니다. 주제를 고르면 그 주제의 제목이 들어갑니다. 어느 것으로 할지 정하면 저장할 수 있습니다." />
      {problemsOf(save.error).length ? <ProblemList problems={problemsOf(save.error)} /> : <Refused error={save.error} mine />}
      <Act variant="outline" why={!busy && draft.clashes.length > 0 && "겹친 칸을 먼저 정해 주십시오."} disabled={!draft.dirty || busy} pending={draft.saving} onClick={() => void draft.save()}>
        제목 저장
      </Act>
    </Card>
  );
}

function StripPicker({ issue, image, own, busy, onDirty }: Pick<StepProps, "issue" | "busy" | "onDirty"> & { image: string; /** 정하지 않았을 때의 자리 */ own: Strip }) {
  const put = useCover(issue.id);
  // 글이 아니라 자리 하나다 — 함께 옮겼으면 묻지 않고 마지막에 움직인 이 화면의 것으로 한다
  const { value, edit, dirty, saving, save } = useDraft({
    issue,
    name: "strip",
    stored: issue.cover_work.strip ?? own,
    onDirty,
    mineWins: true,
    send: async (strip, base_version) => {
      const out = await put.mutateAsync({ base_version, strip });
      return { version: out.version, stored: out.cover_work.strip };
    },
  });
  const now = value!;
  const uid = React.useId();
  // 손을 떼면 저장한다. 저장하는 동안 더 움직였으면 끝난 뒤에 그 자리를 이어서 저장한다
  const [held, setHeld] = React.useState(false);
  const left = dirty && !held && !saving && !busy && !put.isError;
  React.useEffect(() => {
    if (left) void save();
  }, [left, save]);
  const release = () => setHeld(false);
  return (
    <Card className="space-y-3 p-4">
      <h3 className="font-bold">2쪽 머리 띠</h3>
      <p className="text-sm text-muted-foreground">표지 그림의 어느 부분을 2쪽 위에 가로로 길게 실을지 정합니다.</p>
      <div data-testid="strip" className="w-full rounded-md border bg-cover" style={{ aspectRatio: "1240 / 400", backgroundImage: `url("${image}")`, backgroundPosition: `${now.x * 100}% ${now.y * 100}%` }} />
      {(
        [
          ["y", "위아래"],
          ["x", "좌우"],
        ] as const
      ).map(([axis, label]) => (
        <div key={axis} className="flex items-center gap-3">
          <Label htmlFor={`${uid}-${axis}`} className="w-16 shrink-0">
            {label}
          </Label>
          <input
            id={`${uid}-${axis}`}
            type="range"
            min={0}
            max={100}
            value={Math.round(now[axis] * 100)}
            disabled={busy}
            className="h-8 w-full accent-primary"
            onChange={(e) => {
              setHeld(true);
              put.reset();
              edit((x) => ({ ...x, [axis]: Number(e.target.value) / 100 }));
            }}
            onPointerUp={release}
            onKeyUp={release}
            onBlur={release}
          />
        </div>
      ))}
      <Refused error={put.error} mine again="자리를 한 번 더 옮기면 저장됩니다." />
    </Card>
  );
}

export function CoverStep(props: StepProps) {
  const { issue, about, busy, goTo, onDirty } = props;
  const job = useJobAction(issue.id);
  const save = useCover(issue.id);
  const { cost } = issue;
  // 저장하는 동안 고른 것을 먼저 보인다. 칸을 잠그면 키보드로 고르던 자리를 잃는다
  const sending = save.isPending ? save.variables : null;
  const cover = { ...issue.cover_work, topic: sending?.topic ?? issue.cover_work.topic, image: sending?.image ?? issue.cover_work.image, palette: sending?.palette ?? issue.cover_work.palette };
  const own = about.kinds.find((k) => k.id === issue.kind);
  const palette = about.palettes.find((p) => p.id === (cover.palette || own?.palette)) ?? about.palettes[0];
  const put = (change: CoverChange) => save.mutate({ base_version: issue.version, ...change });
  const picture = cover.image && cover.image !== "default" ? (cover.images.find((i) => i.sha === cover.image)?.url ?? defaultCoverUrl(issue.id)) : defaultCoverUrl(issue.id);
  const offer = pictureOffer(about, issue.pictures_left);
  const pictures = [
    ...cover.images.map((i, n) => ({ id: i.sha, url: i.url, label: `그림 ${n + 1}`, note: i.cost_usd === null ? "비용 모름" : usd(i.cost_usd), notices: i.notices })),
    { id: "default", url: defaultCoverUrl(issue.id), label: "기본 표지", note: "비용 없음", notices: [] as string[] },
  ];
  return (
    <div className="space-y-4">
      <Card className="space-y-3 p-4">
        <h3 className="font-bold">표지 주제</h3>
        <Act variant={cover.topics.length ? "outline" : "default"} why={busy ? BUSY : !issue.picks.length && "먼저 소식을 골라 주십시오."} disabled={job.isPending} onClick={() => job.mutate({ do: "topics" })}>
          <Sparkles aria-hidden="true" />
          {cover.topics.length ? "다른 후보 받기" : "AI에게 주제 후보 받기"}
        </Act>
        {cover.topics.length > 0 && (
          <fieldset disabled={busy} className="grid gap-2 lg:grid-cols-3">
            <legend className="sr-only">표지 주제 고르기</legend>
            {cover.topics.map((t) => (
              <label key={t.id} className={CARD}>
                <span className="flex gap-2">
                  <input type="radio" name="cover-topic" className="mt-1 size-4 shrink-0 accent-primary" checked={cover.topic === t.id} onChange={() => put({ topic: t.id })} />
                  <span className="min-w-0 space-y-1">
                    <UntrustedText as="span" className="block text-lg font-bold" text={t.title} />
                    <UntrustedText as="span" className="block font-medium" text={t.subtitle} />
                    <UntrustedText as="span" className="block text-muted-foreground" text={t.reason} />
                  </span>
                </span>
              </label>
            ))}
          </fieldset>
        )}
      </Card>
      <Titles {...props} />
      <Card className="space-y-3 p-4">
        <h3 className="font-bold">색 묶음</h3>
        <fieldset disabled={busy} className="flex flex-wrap gap-2">
          <legend className="sr-only">색 묶음 고르기</legend>
          {about.palettes.map((p) => (
            <label key={p.id} className={cn(CARD, "flex items-center gap-2 py-2")}>
              <input type="radio" name="palette" className="size-4 accent-primary" checked={palette?.id === p.id} onChange={() => put({ palette: p.id })} />
              <span aria-hidden="true" className="flex overflow-hidden rounded border">
                {[p.paper, p.dark, p.accent, p.second].map((c, i) => (
                  <span key={i} className="size-5" style={{ background: c }} />
                ))}
              </span>
              {p.label}
            </label>
          ))}
        </fieldset>
      </Card>
      <Card className="space-y-3 p-4">
        <h3 id={slotId("cover.image")} tabIndex={-1} className="font-bold outline-none">
          표지 그림
        </h3>
        <p className="text-sm" data-testid="picture-cost">
          지금까지 {cost.pictures}장 그림 · 최대 {about.limits.pictures}장 · 남은 {issue.pictures_left}장 · 그림 비용 {usd(cost.pictures_usd)}
          {cost.unpriced_pictures > 0 && ` (값을 모르는 ${cost.unpriced_pictures}장은 뺌)`}
        </p>
        <Act why={busy ? BUSY : !cover.topic ? "먼저 표지 주제를 골라 주십시오." : !issue.pictures_left && "그릴 수 있는 장수를 다 썼습니다."} variant="outline" disabled={job.isPending} onClick={() => job.mutate({ do: "cover" })}>
          <ImagePlus aria-hidden="true" />
          AI로 그림 그리기
        </Act>
        {offer && (
          <p className="text-sm font-medium" data-testid="picture-offer">
            {offer}
          </p>
        )}
        <Refused error={job.error} />
        <p className="text-sm text-muted-foreground">마음에 드는 그림이 없거나 그리지 못하면 기본 표지로 발행할 수 있습니다. 그림에 글자나 상표, 실제 사람이 보이면 쓰지 마십시오.</p>
        <fieldset disabled={busy} className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
          <legend className="sr-only">표지 그림 고르기</legend>
          {pictures.map((p) => (
            <label key={p.id} className={cn(CARD, "space-y-2 p-2")}>
              <CoverArt src={p.url} label={issue.kind_label} title={cover.title} />
              <span className="flex items-center gap-2">
                <input type="radio" name="cover-image" className="size-4 accent-primary" checked={cover.image === p.id} onChange={() => put({ image: p.id })} />
                <span className="font-medium">{p.label}</span>
                <span className="text-muted-foreground">{p.note}</span>
              </span>
              {p.notices.map((n, i) => (
                <UntrustedText key={i} as="span" className="block font-medium text-destructive" text={n} />
              ))}
            </label>
          ))}
        </fieldset>
      </Card>
      {cover.image && own && <StripPicker issue={issue} image={picture} own={own.strip} busy={busy} onDirty={onDirty} />}
      {problemsOf(save.error).length ? <ProblemList problems={problemsOf(save.error)} /> : <Refused error={save.error} />}
      <Act why={!issue.content && "글과 도해 초안을 먼저 써 주십시오(앞 단계의 단추)."} onClick={() => goTo("edit")}>
        다음: 고치기
      </Act>
    </div>
  );
}
