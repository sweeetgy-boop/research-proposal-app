"""아무렇게나 고쳐도 출처와 '견주어 볼 곳' 표시가 말없이 없어지지 않는다 (ADR 0140 덧붙임 3).

고친 사람이 한 일을 문장마다 따라가 적어 두고(규칙을 쓰지 않는다) 편집 결과와 견준다.
자료는 모두 지어낸 것이다."""

from __future__ import annotations

import copy
import random
from collections import Counter
from dataclasses import dataclass

from rra.domain.models.edit_doc import EditParagraph, EditRun
from rra.domain.models.final_report import FinalReport
from rra.domain.rules import edit_map, edit_slots, report_edit
from tests.domain.test_edit_report import CFG, MADE, allow, doc, ref

ROUNDS = 3000
CELLS = ("s2.0", "s2.1", "s5.0", "a1.0", "practical.0")
_WHAT = ("배수로", "펌프", "감지기", "점검표", "기록지", "덮개", "전원함", "안내판", "받침대")
_HOW = (
    "비가 온 뒤에",
    "하루에 세 번",
    "밤마다",
    "석 달 동안",
    "두 사람이",
    "장비를 멈추고",
    "아침에",
)
_DID = ("살폈다", "견주었다", "바꾸었다", "적어 두었다", "다시 재었다", "옮겨 놓았다")


@dataclass
class Said:
    text: str
    was: int | None = None  # 몇째 원래 문장인가
    whole: bool = True  # 그대로인가


@dataclass
class Item:
    said: list[Said]
    id: str
    split: str | None = None

    @property
    def text(self) -> str:
        return " ".join(s.text for s in self.said)


class Page:
    """지어낸 보고서 하나와 그것을 고치는 사람."""

    def __init__(self, seed: int):
        self.rng = random.Random(seed)
        self.first: list[tuple[str, list, bool]] = []  # (문장, 출처, 표시가 있는가)
        self.made = doc(self._fill)
        self.now = {c.key: c for c in edit_slots.cells(MADE(self.made), 1, allow)}
        self.cells: dict[str, list[Item]] = {}
        n = 0
        for key in CELLS:
            self.cells[key] = []
            for b in self.now[key].blocks:
                count = self.counts[key].pop(0)
                said = [Said(self.first[n + i][0], n + i) for i in range(count)]
                assert " ".join(s.text for s in said) == edit_map.plain(b.runs)
                self.cells[key].append(Item(said, b.id))
                n += count
        self.fresh = 0

    def sentence(self) -> str:
        r = self.rng
        extra = f" {r.choice(_WHAT)} {r.randint(2, 99)}곳도 함께 보았고" if r.random() < 0.4 else ""
        what = f"{r.choice(_WHAT)} {r.randint(2, 99)}개를"
        return f"{what} {r.choice(_HOW)}{extra} {r.choice(_DID)}."

    def _paragraphs(self, key: str) -> list[dict]:
        out = []
        self.counts[key] = []
        for i in range(self.rng.randint(1, 4)):
            n, seen = self.rng.randint(1, 4), {s for s, _, _ in self.first}
            texts: list[str] = []
            while len(texts) < n:
                if (s := self.sentence()) not in seen and s not in texts:
                    texts.append(s)
            refs = [ref(len(self.first) + 1)]
            marked = [self.rng.random() < 0.5 for _ in texts]
            self.first += [(t, refs, m) for t, m in zip(texts, marked, strict=True)]
            checks = [{"text": t, "reason": "견주어 보십시오."}
                      for t, m in zip(texts, marked, strict=True) if m]  # fmt: skip
            name = f"{key.split('.')[0]}{'b' if key.endswith('1') else 'a'}{i}"
            out.append({"kind": "paragraph", "id": name, "text": " ".join(texts), "refs": refs,
                        "checks": checks})  # fmt: skip
            self.counts[key].append(n)
        return out

    def _fill(self, content: dict) -> None:
        self.counts: dict[str, list[int]] = {}
        blocks = content["chapters"][1]["sections"][0]["blocks"]
        table, figure = blocks[3], blocks[5]
        content["chapters"][1]["sections"][0]["blocks"] = [
            *self._paragraphs("s2.0"), table, *self._paragraphs("s2.1"), figure,
        ]  # fmt: skip
        content["chapters"][2]["sections"] = [
            {"id": "s5", "title": "맺음", "blocks": self._paragraphs("s5.0")}
        ]
        content["appendices"][0]["blocks"] = self._paragraphs("a1.0")
        content["practical"] = self._paragraphs("practical.0")

    # ── 고치기 ────────────────────────────────────────────
    def edit(self) -> None:
        for _ in range(self.rng.randint(1, 6)):
            key = self.rng.choice([k for k in CELLS if self.cells[k]] or [CELLS[0]])
            if items := self.cells[key]:
                self.rng.choice(
                    [self.split, self.merge, self.merge, self.move, self.move, self.change,
                     self.change, self.drop, self.remove, self.add]
                )(items, self.rng.randrange(len(items)))  # fmt: skip

    def new_id(self) -> str:
        self.fresh += 1
        return f"n:{self.fresh}"

    def split(self, items: list[Item], n: int) -> None:
        old = items[n]
        if len(old.said) > 1:
            at = self.rng.randint(1, len(old.said) - 1)
            origin = old.split or (None if old.id.startswith("n:") else old.id)
            items.insert(n + 1, Item(old.said[at:], self.new_id(), origin))
            old.said = old.said[:at]

    def merge(self, items: list[Item], n: int) -> None:
        if n + 1 < len(items):
            items[n].said += items.pop(n + 1).said

    def move(self, items: list[Item], n: int) -> None:
        """잘라서 아무 칸에나 붙인다 — 화면은 새 번호를 준다."""
        there = self.cells[self.rng.choice(CELLS)]
        old = items.pop(n)
        there.insert(self.rng.randint(0, len(there)), Item(old.said, self.new_id()))

    def change(self, items: list[Item], n: int) -> None:
        said = self.rng.choice(items[n].said)
        words = said.text.split()
        words[self.rng.randrange(len(words) - 1)] = self.rng.choice(("몇몇", "다른", "새"))
        said.text, said.whole = " ".join(words), False

    def drop(self, items: list[Item], n: int) -> None:
        if len(items[n].said) > 1:
            items[n].said.pop(self.rng.randrange(len(items[n].said)))

    def remove(self, items: list[Item], n: int) -> None:
        items.pop(n)

    def add(self, items: list[Item], n: int) -> None:
        items[n].said.append(Said(f"내가 {self.rng.randint(100, 999)}번째로 보탠 말이다."))

    # ── 견주기 ────────────────────────────────────────────
    def silent(self) -> Counter[str]:
        """말없이 잃은 것의 수 — 그리고 견준 수(`checks`·`sources`)."""
        sent = {
            key: [
                EditParagraph(id=i.id, runs=[EditRun(text=i.text)], split_from=i.split)
                for i in items
            ]
            for key, items in self.cells.items()
        }
        layout = MADE(self.made)
        done = edit_slots.apply(layout, 1, self.now, sent)
        saved = report_edit.guard(FinalReport.model_validate(self.made.content), done.content, CFG)
        assert saved.model_dump(mode="json") == done.content  # 미리 보인 것이 저장된다
        after = edit_slots.cells(
            MADE(self.made.model_copy(update={"content": done.content})), 2, allow
        )
        found = {c.key: list(c.places) for c in after}
        kept = {p.id: p for _, p in report_edit.report_layout.paragraphs(saved)}
        told = {(n.code, n.text) for n in done.notices}
        out: Counter[str] = Counter()
        for key, items in self.cells.items():
            for item, name in zip(items, found[key], strict=True):
                p = kept[name]
                assert p.text == item.text
                if all(s.was is None for s in item.said) and item.id.startswith("n:"):
                    assert not p.refs and not p.checks
                for s in item.said:
                    if s.was is None:
                        continue
                    text, refs, marked = self.first[s.was]
                    out["sources"] += 1
                    have = [r.model_dump(mode="json") for r in p.refs]
                    if not all(r in have for r in refs):
                        out["source_missing" if s.whole else "source_changed"] += 1
                        out["source_silent"] += (edit_map.EVIDENCE_DROPPED, text) not in told
                    if marked:
                        out["checks"] += 1
                        if s.whole:
                            out["check_silent"] += all(c.text != text for c in p.checks)
                        else:
                            out["check_silent"] += (edit_map.CHECK_DROPPED, text) not in told
        return out


def test_random_edits_never_lose_a_source_or_a_check_in_silence():
    total: Counter[str] = Counter()
    for seed in range(ROUNDS):
        page = Page(seed)
        page.edit()
        one = page.silent()
        assert not one["check_silent"] and not one["source_silent"], (seed, one)
        assert not one["source_missing"], (seed, one)  # 그대로 옮긴 문장은 늘 이어진다
        total += one
    assert total["checks"] > 10_000 and total["sources"] > 20_000


def test_the_same_page_put_back_changes_nothing():
    page = Page(1)
    before = copy.deepcopy(page.made.content)
    sent = {k: c.blocks for k, c in page.now.items()}
    done = edit_slots.apply(MADE(page.made), 1, page.now, sent)
    assert done.content == before and not done.notices
