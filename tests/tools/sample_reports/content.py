"""지어낸 보고서의 내용 — 형식과 무관한 조각 목록. 기관·사람·과제 이름은 없다."""

from __future__ import annotations

import io
from dataclasses import dataclass


@dataclass(frozen=True)
class H:
    level: int  # 1 장 · 2 절 · 3 항
    text: str


@dataclass(frozen=True)
class P:
    text: str
    note: str = ""  # 각주


@dataclass(frozen=True)
class L:
    text: str
    marker: str = "○"


@dataclass(frozen=True)
class T:
    caption: str
    rows: tuple[tuple[str, ...], ...]  # 모든 칸 — 합쳐져 없는 칸은 None 이 아니라 빈칸
    spans: tuple[tuple[int, int, int, int], ...] = ()  # (행, 열, 행 병합, 열 병합)
    unit: str = ""  # 제목 밑의 "(단위: 건)"

    def cells(self) -> list[tuple[int, int, int, int, str]]:
        """합쳐진 칸은 왼쪽 위 하나만."""
        merged = {(r, c): (rs, cs) for r, c, rs, cs in self.spans}
        hidden = {
            (r + i, c + j)
            for r, c, rs, cs in self.spans
            for i in range(rs)
            for j in range(cs)
            if (i, j) != (0, 0)
        }
        return [
            (r, c, *merged.get((r, c), (1, 1)), text)
            for r, row in enumerate(self.rows)
            for c, text in enumerate(row)
            if (r, c) not in hidden
        ]


@dataclass(frozen=True)
class F:
    caption: str
    seed: int = 1
    size: tuple[int, int] = (480, 240)
    photo: bool = False  # 사진처럼 잘 줄지 않는 그림 (JPEG)


@dataclass(frozen=True)
class Break:
    """쪽 나눔."""


type Item = H | P | L | T | F | Break


@dataclass(frozen=True)
class Report:
    title: str
    header: str  # 머리말
    items: tuple[Item, ...]
    styled: bool = True  # 제목에 스타일(개요 수준)을 준다. False 면 글자 크기만
    toc: bool = True


def picture(item: F) -> bytes:
    """그림 하나 — 막대그래프 비슷한 무늬. 크기와 색이 씨앗마다 다르다."""
    from PIL import Image, ImageDraw

    wide, high = item.size
    if item.photo:
        noise = Image.effect_noise((wide, high), 40 + item.seed % 7)
        out = io.BytesIO()
        Image.merge("RGB", (noise, noise.rotate(180), noise)).save(out, format="JPEG", quality=88)
        return out.getvalue()
    image = Image.new("RGB", item.size, (250, 250, 250))
    draw = ImageDraw.Draw(image)
    for n in range(8):
        tall = (item.seed * 37 + n * 53) % (high - 40) + 20
        left = 20 + n * (wide - 40) // 8
        color = ((item.seed * 60) % 200, 90 + n * 15, 160)
        draw.rectangle((left, high - tall, left + wide // 12, high - 8), fill=color)
    draw.line((10, high - 8, wide - 10, high - 8), fill=(40, 40, 40), width=2)
    out = io.BytesIO()
    image.save(out, format="PNG")
    return out.getvalue()


def small(*, styled: bool = True) -> Report:
    """계약 시험용 — 제목 세 단계, 문단, 목록, 합친 칸이 있는 표, 그림, 여러 꼴의 제목, 각주."""
    return Report(
        title="가온 구간 배수시설 점검 방법 연구",
        header="배수시설 점검 연구",
        styled=styled,
        items=(
            H(1, "제 1 장 서론"),
            H(2, "1.1 연구 목적 및 배경"),
            P(
                "이 연구는 비가 많이 온 뒤 배수로가 막히는 까닭을 살피고 점검 순서를 다시 정하는 "
                "것을 목적으로 한다. 지금은 점검자가 걸어서 모든 구간을 살피므로 한 번 도는 데 "
                "열흘이 걸리고, 막힌 곳을 늦게 알게 된다.",
                note="점검 기록은 이 연구에서 지어낸 자료이다.",
            ),
            H(2, "1.2 연구 내용 및 범위"),
            L("배수로 점검 기록 정리"),
            L("막힘이 잦은 구간의 특징 분석"),
            P("범위는 가온 구간의 배수로 120곳으로 한다."),
            H(1, "제 2 장 점검 현황"),
            H(2, "2.1 점검 기록"),
            H(3, "2.1.1 연도별 건수"),
            P("연도별 막힘 건수는 표 2-1과 같다."),
            T(
                "<표 2-1> 연도별 막힘 건수",
                (
                    ("구분", "점검 결과", "", "비고"),
                    ("", "막힘", "정상", ""),
                    ("1년차", "42", "78", "-"),
                    ("2년차", "35", "85", "장비 교체"),
                    ("3년차", "18", "102", "-"),
                ),
                spans=((0, 0, 2, 1), (0, 1, 1, 2), (0, 3, 2, 1)),
            ),
            P("막힘은 해마다 줄었으나 낙엽이 쌓이는 구간에서는 줄지 않았다."),
            F("[그림 2.1] 구간별 막힘 분포", seed=3),
            H(1, "제 3 장 결론"),
            P("점검 순서를 막힘이 잦은 구간부터로 바꾸면 한 번 도는 날이 열흘에서 엿새로 준다."),
            T("표 3. 점검 순서 비교", (("방법", "걸린 날"), ("지금", "10일"), ("바꾼 뒤", "6일"))),
            F("그림 3. 점검 순서", seed=5, size=(420, 200)),
        ),
    )


_THEMES = (
    ("배수로", "막힘", "낙엽과 흙이 쌓이는 양"),
    ("난간", "부식", "바닷바람이 닿는 정도"),
    ("조명", "꺼짐", "켜 둔 시간"),
    ("표지판", "바램", "햇빛을 받는 시간"),
    ("계단", "마모", "오르내리는 사람 수"),
)


def long(which: str = "a", chapters: int = 5) -> Report:
    """30쪽이 넘는 보고서. `a` 와 `b` 는 같은 조사를 다룬 두 자료로, **일부 숫자가 서로 다르다**
    (둘째 표의 셋째 줄과 그것을 말하는 문단)."""
    second = which == "b"
    items: list[Item] = [
        H(1, "제 1 장 서론"),
        H(2, "1.1 연구 목적 및 배경"),
        *_prose("시설 점검", "순서", "지난 기록", 6),
        H(2, "1.2 연구 내용 및 범위"),
        L("시설 다섯 가지의 점검 기록 정리"),
        L("시설마다 고장이 잦은 자리의 특징 분석"),
        L("점검 순서를 바꾸었을 때의 효과 추정"),
        *_prose("조사 범위", "구간", "시설 수", 4),
    ]
    for n, (name, fault, cause) in enumerate(_THEMES[:chapters], 2):
        base = 30 + n * 11
        other = base + (4 if second and n in (2, 4) else 0)  # 두 자료의 숫자가 다른 자리
        items += [
            Break(),
            H(1, f"제 {n} 장 {name} 점검"),
            H(2, f"{n}.1 {name} 점검 기록"),
            H(3, f"{n}.1.1 해마다의 건수"),
            P(f"{name}에서 확인한 {fault} 건수는 표 {n}-1과 같다. 셋째 해의 건수는 {other}건이다."),
            T(
                f"<표 {n}-1> {name} {fault} 건수",
                (
                    ("해", "조사한 곳", f"{fault} 건수", "비고"),
                    ("첫째 해", str(base * 4), str(base + 21), "-"),
                    ("둘째 해", str(base * 4), str(base + 9), "일부 교체"),
                    ("셋째 해", str(base * 4), str(other), "-"),
                ),
            ),
            *_prose(name, fault, cause, 5),
            F(f"[그림 {n}-1] {name} {fault} 추이", seed=n),
            H(3, f"{n}.1.2 자리마다의 차이"),
            *_prose(name, fault, cause, 5),
            H(2, f"{n}.2 {name} 원인 분석"),
            T(
                f"<표 {n}-2> {name} {fault}의 원인",
                (
                    ("원인", "건수", "", "순위"),
                    ("", "봄·여름", "가을·겨울", ""),
                    (cause, str(base // 2), str(base // 3), "1"),
                    ("설치한 지 오래됨", str(base // 4), str(base // 5), "2"),
                    ("그 밖", "3", "2", "3"),
                ),
                spans=((0, 0, 2, 1), (0, 1, 1, 2), (0, 3, 2, 1)),
            ),
            *_prose(name, fault, cause, 5),
            F(f"[그림 {n}-2] {name} 원인별 비중", seed=n + 20, size=(900, 420)),
            L(f"{cause}이 가장 큰 원인으로 나타났다"),
            L("설치한 지 오래된 것은 바꾸는 편이 싸다"),
            H(2, f"{n}.3 {name} 점검 방법 제안"),
            *_prose(name, fault, cause, 6),
        ]
    last = chapters + 2
    items += [
        Break(),
        H(1, f"제 {last} 장 결론"),
        H(2, f"{last}.1 요약"),
        *_prose("점검 순서", "효과", "고장이 잦은 자리", 4),
        H(2, f"{last}.2 앞으로의 과제"),
        *_prose("점검 기록", "정리 방법", "기록의 꼴", 4),
        H(1, "참고문헌"),
        L("지어낸 점검 기록집, 첫째 권", marker="1."),
        L("지어낸 시설 관리 안내서, 둘째 권", marker="2."),
    ]
    title = f"다섯 가지 시설의 점검 순서 개선 연구 ({'둘째' if second else '첫째'} 자료)"
    return Report(title=title, header="시설 점검 순서 개선", items=tuple(items))


def big(megabytes: float, pages: int = 200) -> Report:
    """그림이 많은 보고서 — 상한을 잴 때. 쪽마다 사진 한 장과 글, 다섯 쪽마다 표."""
    items: list[Item] = [H(1, "제 1 장 사진 기록")]
    side = int((megabytes * 1024 * 1024 / (pages - 3) / 0.7) ** 0.5)  # 사진 한 장이 이만큼
    for n in range(1, pages - 2):
        if n % 20 == 0:
            items.append(H(1, f"제 {n // 20 + 1} 장 사진 기록"))
        items.append(F(f"[그림 {n}] {n}번째 자리", seed=n, size=(side, side), photo=True))
        items += _prose("시설", "변화", "살핀 날", 2)
        if n % 5 == 0:
            rows = tuple((f"{k}번째", str(n * k), str(n + k)) for k in range(1, 9))
            items.append(T(f"<표 {n}> 자리마다의 값", (("자리", "처음", "나중"), *rows)))
        items.append(Break())
    return Report(title="사진이 많은 지어낸 점검 기록", header="점검 기록", items=tuple(items))


_LINES = (
    "{a}의 {b}에 가장 크게 영향을 주는 것은 {c}이다.",
    "같은 자리에서 되풀이되는 {b}은 한 번 고친 뒤에도 석 달 안에 다시 나타나는 일이 많았다.",
    "점검자는 {a}을 살필 때 정해진 표에 {b}의 정도를 세 단계로 적었다.",
    "기록이 빠진 날은 앞뒤 날의 기록으로 채우지 않고 빈칸으로 두었다.",
    "{c}에 따라 구간을 셋으로 나누어 견주면 차이가 더 뚜렷하게 드러난다.",
    "따라서 모든 자리를 같은 간격으로 살피는 지금의 방법은 {a}에는 맞지 않는다.",
    "살피는 간격을 자리마다 다르게 두면 같은 사람 수로 더 많은 {b}을 일찍 찾을 수 있다.",
)


def _prose(a: str, b: str, c: str, count: int) -> list[P]:
    out = []
    for n in range(count):
        picked = [_LINES[(n * 2 + k) % len(_LINES)].format(a=a, b=b, c=c) for k in range(5)]
        out.append(P(" ".join(picked)))
    return out
