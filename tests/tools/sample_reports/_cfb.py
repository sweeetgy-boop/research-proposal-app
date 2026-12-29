"""최소한의 OLE 복합문서 쓰기 — HWP 시험 파일을 담을 통. (MS-CFB 판 3, 구역 512바이트)"""

from __future__ import annotations

import struct

SECTOR, MINI, CUTOFF = 512, 64, 4096
FREE, END, FATSECT = 0xFFFFFFFF, 0xFFFFFFFE, 0xFFFFFFFD
NONE = 0xFFFFFFFF


def _pad(data: bytes, size: int) -> bytes:
    return data + b"\0" * (-len(data) % size)


def _entry(name: str, kind: int, start: int, size: int, child: int, right: int) -> bytes:
    raw = name.encode("utf-16-le") + b"\0\0"
    return struct.pack(
        "<64sHBBIII16sIQQIQ",
        raw,
        len(raw) if name else 0,
        kind,
        1,  # 검은 마디
        NONE,
        right,
        child,
        b"",
        0,
        0,
        0,
        start,
        size,
    )


def build(streams: dict[str, bytes]) -> bytes:
    """{"BodyText/Section0": 바이트, …} → 복합문서. 폴더는 한 단계만."""
    tree: dict[str, dict[str, bytes] | bytes] = {}
    for path, data in streams.items():
        folder, _, name = path.rpartition("/")
        if folder:
            tree.setdefault(folder, {})[name] = data  # type: ignore[index]
        else:
            tree[name] = data

    fat: list[int] = []
    body: list[bytes] = []
    mini, minifat = b"", []

    def big(data: bytes) -> int:
        if not data:
            return END
        first, count = len(fat), len(_pad(data, SECTOR)) // SECTOR
        fat.extend([*range(first + 1, first + count), END])
        body.append(_pad(data, SECTOR))
        return first

    def place(data: bytes) -> int:
        nonlocal mini
        if len(data) >= CUTOFF:
            return big(data)
        if not data:
            return END
        first, count = len(minifat), len(_pad(data, MINI)) // MINI
        minifat.extend([*range(first + 1, first + count), END])
        mini += _pad(data, MINI)
        return first

    # 차례: 0 뿌리, 그다음 뿌리의 자식들, 그다음 폴더의 자식들. 형제는 오른쪽으로만 잇는다
    tops = sorted(tree, key=lambda n: (len(n), n.upper()))
    entries: list[bytes] = []
    next_child = 1 + len(tops)
    inner: list[bytes] = []
    for n, name in enumerate(tops):
        right = n + 2 if n + 1 < len(tops) else NONE
        node = tree[name]
        if isinstance(node, bytes):
            entries.append(_entry(name, 2, place(node), len(node), NONE, right))
            continue
        names = sorted(node, key=lambda x: (len(x), x.upper()))
        entries.append(_entry(name, 1, 0, 0, next_child, right))
        for k, child in enumerate(names):
            follow = next_child + k + 1 if k + 1 < len(names) else NONE
            data = node[child]
            inner.append(_entry(child, 2, place(data), len(data), NONE, follow))
        next_child += len(names)
    mini_start = big(mini)
    root = _entry("Root Entry", 5, mini_start, len(mini), 1 if tops else NONE, NONE)
    directory = b"".join([root, *entries, *inner])
    while len(directory) % SECTOR:
        directory += _entry("", 0, 0, 0, NONE, NONE)
    dir_start = big(directory)
    minifat_raw = b"".join(struct.pack("<I", v) for v in minifat)
    minifat_raw += b"\xff" * (-len(minifat_raw) % SECTOR)
    minifat_start = big(minifat_raw)
    minifat_count = len(minifat_raw) // SECTOR

    # FAT 자신이 차지하는 구역까지 센다
    each = SECTOR // 4
    count = 1
    while (len(fat) + count) > count * each:
        count += 1
    if count > 109:
        raise ValueError("시험 파일이 너무 큽니다 (DIFAT 구역을 쓰지 않는다).")
    at = len(fat)
    fat.extend([FATSECT] * count)
    fat.extend([FREE] * (count * each - len(fat)))
    difat = [*range(at, at + count), *[FREE] * (109 - count)]
    header = struct.pack(
        "<8s16sHHHHH6sIIIIIIIII",
        b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1",
        b"",
        0x3E,
        3,
        0xFFFE,
        9,
        6,
        b"",
        0,
        count,
        dir_start,
        0,
        CUTOFF,
        minifat_start,
        minifat_count,
        END,
        0,
    ) + struct.pack("<109I", *difat)
    return header + b"".join(body) + struct.pack(f"<{len(fat)}I", *fat)
