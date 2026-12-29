/** 공유받은 제안서의 본문 한 항목 (ADR 0128) — 고른 항목 이름, 문장(굵은 구절), 사진 묶음(문장 사이), 그림 순서로 그린다.
 *  서버가 허용한 글만 온다. 모두 비신뢰 텍스트 — 글자로만 그린다. */
import * as React from "react";
import { UntrustedText } from "@/components/UntrustedText";
import { PhotoGroupView } from "@/features/photos/PhotoGroupView";
import type { ProposalItem, ProposalPhotos } from "./api";
import { hasBody } from "./model";

function Photos({ group }: { group: ProposalPhotos }) {
  // 칸 비율은 본문 폭 기준이라 한 장이면 합이 1 보다 작다 — 묶음 폭 안에서는 합을 1 로 맞춘다
  const total = group.columns.reduce((sum, [, share]) => sum + share, 0) || 1;
  return (
    <PhotoGroupView
      view={{
        kind: group.kind,
        number: group.number,
        caption: group.caption,
        aspect: group.aspect,
        blockShare: group.block_share,
        columns: group.columns.map(([kind, share]) => [kind, share / total]),
        cells: group.cells,
        // 칸에 맞게 자른 사진이 온다 — 다시 자르지 않는다
        photos: group.photos.map((p) => ({ id: p.image, url: p.image, labelText: p.label, focusX: 0.5, focusY: 0.5 })),
      }}
    />
  );
}

export function ProposalBody({ item }: { item: ProposalItem }) {
  const photosAt = (n: number | null) => item.photos.filter((g) => g.after === n).map((g) => <Photos key={g.number} group={g} />);
  if (!hasBody(item)) return <p className="text-sm text-muted-foreground">(비어 있음)</p>;
  return (
    <div className="space-y-2 text-sm leading-relaxed">
      {item.choices.length > 0 && (
        <ul className="flex flex-wrap gap-1.5" aria-label={`${item.title}에서 고른 항목`}>
          {item.choices.map((name) => (
            <li key={name} className="rounded-lg border px-2 py-0.5">
              {name}
            </li>
          ))}
        </ul>
      )}
      {photosAt(0)}
      {item.sentences.map((s, i) => (
        <React.Fragment key={i}>
          {s.text.trim() && <UntrustedText as="p" className="break-words" text={s.text} bold={s.bold} />}
          {photosAt(i + 1)}
        </React.Fragment>
      ))}
      {photosAt(null)}
      {item.figures.map((f) => (
        <figure key={f.image} className="my-3 space-y-1.5">
          <img src={f.image} alt={f.caption} loading="lazy" className="w-full rounded border bg-white object-contain" />
          <figcaption className="break-words text-center">{f.caption}</figcaption>
        </figure>
      ))}
    </div>
  );
}
