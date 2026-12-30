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

ROUNDS = 4000
# 보고서마다 되풀이되는 말 — 넷에 하나는 이것이다 (원래 글에도, 사람이 새로 쓴 글에도)
_COMMON = ("배수로", "두 가지", "비가 왔다.", "결과는 다음과 같다.", "점검 결과를 정리하였다.",
           "자세한 내용은 부록에 실었다.", "이를 바탕으로 방안을 세웠다.")  # fmt: skip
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
        if r.random() < 0.25:
            return r.choice(_COMMON)
        extra = f" {r.choice(_WHAT)} {r.randint(2, 99)}곳도 함께 보았고" if r.random() < 0.4 else ""
        what = f"{r.choice(_WHAT)} {r.randint(2, 99)}개를"
        return f"{what} {r.choice(_HOW)}{extra} {r.choice(_DID)}."

    def _paragraphs(self, key: str) -> list[dict]:
        out = []
        self.counts[key] = []
        for i in range(self.rng.randint(1, 4)):
            n = self.rng.randint(1, 4)
            texts = [self.sentence() for _ in range(n)]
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
                     self.change, self.drop, self.remove, self.add, self.write]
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
        words[self.rng.randrange(max(1, len(words) - 1))] = self.rng.choice(("몇몇", "다른", "새"))
        said.text, said.whole = " ".join(words), False

    def drop(self, items: list[Item], n: int) -> None:
        if len(items[n].said) > 1:
            items[n].said.pop(self.rng.randrange(len(items[n].said)))

    def remove(self, items: list[Item], n: int) -> None:
        items.pop(n)

    def add(self, items: list[Item], n: int) -> None:
        items[n].said.append(self.mine())

    def write(self, items: list[Item], n: int) -> None:
        """문단을 새로 쓴다."""
        said = [self.mine() for _ in range(self.rng.randint(1, 3))]
        items.insert(n + 1, Item(said, self.new_id()))

    def mine(self) -> Said:
        if self.rng.random() < 0.25:
            return Said(self.rng.choice(_COMMON))
        return Said(f"내가 {self.rng.randint(100, 999)}번째로 보탠 말이다.")

    # ── 견주기 ────────────────────────────────────────────
    def result(self) -> Counter[str]:
        sent = {
            key: [
                EditParagraph(id=i.id, runs=[EditRun(text=i.text)], split_from=i.split)
                for i in items
            ]
            for key, items in self.cells.items()
        }
        done = edit_slots.apply(MADE(self.made), 1, self.now, sent)
        saved = report_edit.guard(FinalReport.model_validate(self.made.content), done.content, CFG)
        assert saved.model_dump(mode="json") == done.content  # 미리 보인 것이 저장된다
        after = edit_slots.cells(
            MADE(self.made.model_copy(update={"content": done.content})), 2, allow
        )
        places = {c.key: list(c.places) for c in after}
        kept = {p.id: p for _, p in report_edit.report_layout.paragraphs(saved)}
        self.owns = {
            b.id: name
            for c in self.now.values()
            for name, b in zip(c.places, c.blocks, strict=False)
        }
        self.grounds = {
            p.id: p.refs
            for _, p in report_edit.report_layout.paragraphs(
                FinalReport.model_validate(self.made.content)
            )
        }
        out: Counter[str] = Counter()
        for key, items in self.cells.items():
            if [i.text for i in items] == [edit_map.plain(b.runs) for b in self.now[key].blocks]:
                continue  # 같은 글끼리 자리만 바꿨다 — 고친 것이 없는 칸이다
            for item, name in zip(items, places[key], strict=True):
                assert kept[name].text == item.text
                self._judge(item, kept[name], done.notices, out)
        return out

    def _judge(self, item: Item, p, notices, out: Counter[str]) -> None:
        have = [r.model_dump(mode="json") for r in p.refs]
        own = [r.model_dump(mode="json") for r in self.grounds.get(self.owns.get(item.id, ""), [])]
        from_old = [s for s in item.said if s.was is not None]
        true = own + [r for s in from_old for r in self.first[s.was][1]]
        out["wrong_source"] += any(r not in true for r in have)
        if not from_old and item.id.startswith("n:"):
            out["only_mine"] += 1
            out["only_mine_with_source"] += bool(have or p.checks)
        mine = [n for n in notices if n.block == item.id]
        gone = {n.text for n in notices if n.code == edit_map.CHECK_DROPPED}
        if any(r not in own for r in have) and any(
            s.was is None and s.text[-1] == "." for s in item.said
        ):
            out["mixed"] += 1
            out["mixed_silent"] += all(n.code != edit_map.EVIDENCE_MIXED for n in mine)
        for s in from_old:
            text, refs, marked = self.first[s.was]
            if not s.whole and len(text) < 20:
                out["short_reworded"] += 1  # 짧은 말의 낱말을 바꾼 것은 새로 쓴 글과 가릴 수 없다
                continue
            out["sources"] += 1
            if not all(r in have for r in refs):
                out["source_told"] += 1
                # 마침표가 없는 말은 붙어 있는 문장과 한 문장으로 알린다
                out["source_silent"] += not any(
                    n.code == edit_map.EVIDENCE_DROPPED and (text in n.text or text[-1] != ".")
                    for n in mine
                )
            elif item.id.startswith("n:"):
                out["source_linked"] += 1
            if marked:
                out["checks"] += 1
                stays = any(c.text == text for c in p.checks)
                out["check_silent"] += not stays and text not in gone


def test_random_edits_neither_invent_nor_silently_lose_a_source():
    total: Counter[str] = Counter()
    bad = ("wrong_source", "only_mine_with_source", "source_silent", "check_silent", "mixed_silent")
    for seed in range(ROUNDS):
        page = Page(seed)
        page.edit()
        one = page.result()
        assert not any(one[k] for k in bad), (seed, one)
        total += one
    assert total["checks"] > 10_000 and total["sources"] > 20_000 and total["only_mine"] > 500
    assert total["source_linked"] > 2 * total["source_told"]  # 알리기만 하고 잇지 않는 것이 아니다


def test_the_same_page_put_back_changes_nothing():
    page = Page(1)
    before = copy.deepcopy(page.made.content)
    sent = {k: c.blocks for k, c in page.now.items()}
    done = edit_slots.apply(MADE(page.made), 1, page.now, sent)
    assert done.content == before and not done.notices
