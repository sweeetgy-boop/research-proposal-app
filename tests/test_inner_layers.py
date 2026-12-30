"""안쪽 층(domain·application)은 파일·현재 시각·임의 번호를 직접 만지지 않는다 (ADR 0139).

import-linter 는 어떤 모듈을 부르는지만 본다. `pathlib`·`datetime` 은 값(경로·날짜)으로 쓰므로
막을 수 없어, 여기서 구문 트리로 부르는 것까지 본다 — 별칭(`import x as y`),
기본값(`clock=datetime.now`), `from x import y`, 변수에 담아 쓰는 것, 다른 모듈을 거친 것
(`pathlib.os`), `getattr` 의 이름 글자도. 실수로 나올 꼴을 잡는 것이고, 일부러 숨긴 꼴(글자를 이어
붙인 이름, `type(x)` 로 얻은 클래스, 함수를 거쳐 받은 모듈 …)까지 막지는 않는다.

봐주는 파일 목록은 없다. 걸리면 포트로 옮긴다(시각·번호는 `application/ports/clock`).
"""

from __future__ import annotations

import ast
import functools
import importlib
from pathlib import Path
from types import ModuleType

import pytest

SRC = Path(__file__).parents[1] / "src" / "rra"

# 안쪽 층이 쓰는 모듈 전부. 순수한 표준 라이브러리를 새로 쓸 때만 늘린다 — 파일·네트워크·
# 프로세스·시각·임의 번호를 다루는 것(os·shutil·io·secrets·uuid·subprocess·yaml …)은 넣지 않는다.
PURE = {
    "__future__", "calendar", "collections", "contextlib", "copy", "dataclasses", "datetime",
    "decimal", "difflib", "enum", "fractions", "functools", "hashlib", "hmac", "html",
    "ipaddress", "itertools", "json",
    "math", "pathlib", "pydantic", "pydantic_core", "random", "re", "statistics", "typing",
    "unicodedata",
}  # fmt: skip
ALLOWED = {
    "domain": PURE | {"rra"},
    # application 은 차례를 맡으므로 비동기·기록을 쓴다. time 은 걸린 시간(ELAPSED)만.
    "application": PURE | {"rra", "asyncio", "logging", "time", "weakref"},
}
ELAPSED = {"time.monotonic", "time.monotonic_ns", "time.perf_counter", "time.perf_counter_ns"}
NOW = {
    f"datetime.{kind}.{name}"
    for kind in ("datetime", "date")
    for name in ("now", "utcnow", "today", "fromtimestamp")
}
BUILTINS = {"open", "eval", "exec", "compile", "input", "print", "__import__", "breakpoint"}
# pathlib 의 파일 일. 이름만으로 알 수 있는 것은 부르지 않고 넘겨도(map(Path.unlink, …)) 막는다
TOUCHES = {
    "read_text", "read_bytes", "write_text", "write_bytes", "unlink", "mkdir", "rmdir", "touch",
    "iterdir", "glob", "rglob", "walk", "exists", "is_file", "is_dir", "is_symlink", "is_mount",
    "is_socket", "is_fifo", "is_block_device", "is_char_device", "is_junction", "stat", "lstat",
    "chmod", "lchmod", "symlink_to", "hardlink_to", "readlink", "samefile", "expanduser", "cwd",
    "home", "rename",
}  # fmt: skip
PATH_METHODS = {"open", "rename", "replace", "resolve", "absolute", "owner", "group"}
ZONE_AT = {  # 시간대를 받는 자리(이름 없이 줄 때 몇 번째 인자인가)
    "datetime.datetime": 7,
    "datetime.datetime.fromtimestamp": 1,
    "datetime.datetime.combine": 2,
}
ASYNC_IO = (
    "subprocess",
    "create_subprocess",
    "open_",
    "start_",
    "create_connection",
    "create_server",
)


def _dotted(node: ast.expr, names: dict[str, str]) -> str:
    """이름을 원래 자리로 — `import datetime as d` 뒤의 `d.date.today` → datetime.date.today."""
    if isinstance(node, ast.Name):
        return names.get(node.id, "")
    if isinstance(node, ast.Attribute):
        head = _dotted(node.value, names)
        return f"{head}.{node.attr}" if head else ""
    if isinstance(node, ast.NamedExpr):  # (t := time).time()
        return _dotted(node.value, names)
    return ""


def _names(tree: ast.AST) -> dict[str, str]:
    names: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                names[a.asname or a.name.split(".")[0]] = (
                    a.name if a.asname else a.name.split(".")[0]
                )
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            for a in node.names:
                names[a.asname or a.name] = f"{node.module}.{a.name}"
    for _ in range(3):  # when = datetime → when.now  (담아 둔 것을 다시 담은 것까지)
        for node in ast.walk(tree):
            for target, value in _bound(node):
                if found := _dotted(value, names):
                    names[target] = found
    return names


def _bound(node: ast.AST) -> list[tuple[str, ast.expr]]:
    """이름에 담는 모든 꼴 — `a = b = x`, `a, b = x, y`, `a: T = x`, `(a := x)`, 인자의 기본값."""
    pairs: list[tuple[ast.expr, ast.expr | None]] = []
    if isinstance(node, ast.Assign):
        pairs = [(t, node.value) for t in node.targets]
    elif isinstance(node, ast.AnnAssign | ast.NamedExpr):
        pairs = [(node.target, node.value)]
    elif isinstance(node, ast.arguments):
        plain = [*node.posonlyargs, *node.args]
        given = list(zip(reversed(plain), reversed(node.defaults), strict=False))
        given += zip(node.kwonlyargs, node.kw_defaults, strict=True)
        return [(arg.arg, value) for arg, value in given if value is not None]
    out: list[tuple[str, ast.expr]] = []
    while pairs:
        target, value = pairs.pop()
        if isinstance(target, ast.Name) and value is not None:
            out.append((target.id, value))
        elif isinstance(target, ast.Tuple | ast.List) and isinstance(value, ast.Tuple | ast.List):
            pairs += zip(target.elts, value.elts, strict=False)
    return out


@functools.cache
def _borrowed(module: str, name: str) -> bool:
    """남의 모듈을 거쳐 얻는 것인가 — `pathlib.os`·`logging.time`. 제 하위 모듈은 아니다."""
    found = getattr(importlib.import_module(module), name, None)
    own = isinstance(found, ModuleType) and found.__name__.startswith(f"{module}.")
    return isinstance(found, ModuleType) and not own


def _bad_name(dotted: str) -> bool:
    head, _, rest = dotted.partition(".")
    if dotted in NOW:
        return True
    if rest and head in PURE | {"asyncio", "logging", "weakref"}:
        if _borrowed(head, rest.split(".")[0]):
            return True
    if head == "pathlib":  # Path.open 을 부르지 않고 넘긴 것
        kind, _, method = rest.partition(".")
        return not kind.startswith("Pure") and method in PATH_METHODS
    if head == "time":
        return bool(rest) and dotted not in ELAPSED
    if head == "random":  # 씨앗을 받은 Random 만 (아래에서 인자를 본다)
        return bool(rest) and not dotted.startswith("random.Random")
    if head == "asyncio":
        return rest.startswith(ASYNC_IO)
    return head == "logging" and (
        "Handler" in rest or rest in ("basicConfig", "handlers", "config")
    )


def _bad_call(node: ast.Call, names: dict[str, str]) -> bool:
    dotted = _dotted(node.func, names)
    args = len(node.args) + len(node.keywords)
    if dotted == "random.Random":
        first = [*node.args, *(k.value for k in node.keywords)][:1]
        starred = any(isinstance(a, ast.Starred) for a in first)  # Random(*[])
        return (
            not first or starred or (isinstance(first[0], ast.Constant) and first[0].value is None)
        )
    if isinstance(node.func, ast.Name) and node.func.id == "getattr" and len(node.args) > 1:
        name = node.args[1]
        return isinstance(name, ast.Constant) and name.value in TOUCHES | {"open", "now", "today"}
    if not isinstance(node.func, ast.Attribute):
        return False
    match node.func.attr:
        case "open":
            return True
        case "resolve" | "absolute" | "owner":  # 인자 없는 것은 Path 의 것
            return args == 0
        case "replace":  # str.replace 는 인자 둘, datetime.replace 는 이름 붙은 인자
            one = len(node.args) == 1 and not isinstance(node.args[0], ast.Starred)
            return (one and not node.keywords) or any(k.arg == "target" for k in node.keywords)
        case "astimezone":  # 인자가 없거나 None 이면 서버의 시간대를 읽는다
            given = [*node.args, *(k.value for k in node.keywords)]
            return all(isinstance(a, ast.Constant) and a.value is None for a in given)
        case "timestamp":  # 시간대 없는 시각을 초로 바꾸면 서버의 시간대를 읽는다
            return not _aware(node.func.value, names)
    return False


def _aware(node: ast.expr, names: dict[str, str]) -> bool:
    """시간대를 그 자리에서 붙인 시각인가 — `datetime(…, tzinfo=UTC)`·`.replace(tzinfo=UTC)`·
    `.astimezone(UTC)`. 변수나 `strptime` 은 글만 보고 알 수 없으니 붙인 뒤에 쓰게 한다."""
    if not isinstance(node, ast.Call):
        return False
    zone = [k.value for k in node.keywords if k.arg in ("tzinfo", "tz")]
    dotted = _dotted(node.func, names)
    if dotted in ZONE_AT:
        zone += node.args[ZONE_AT[dotted] :][:1]
    elif not isinstance(node.func, ast.Attribute) or node.func.attr not in (
        "replace",
        "astimezone",
    ):
        return False
    elif node.func.attr == "astimezone":
        zone += node.args
    return any(not (isinstance(z, ast.Constant) and z.value is None) for z in zone)


def _zoned(tree: ast.AST, names: dict[str, str]) -> set[int]:
    """시간대를 준 `datetime.fromtimestamp(초, UTC)` — 받은 값을 바꿀 뿐 시계를 읽지 않는다."""
    return {
        id(node.func)
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and _dotted(node.func, names) == "datetime.datetime.fromtimestamp"
        and _aware(node, names)
    }


def _conditions(tree: ast.AST) -> set[int]:
    """참·거짓으로만 쓰는 자리 — 여기의 `state.open` 은 파일을 여는 것이 아니라 값이다."""
    found: list[ast.expr] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.If | ast.IfExp | ast.While | ast.Assert):
            found.append(node.test)
        elif isinstance(node, ast.comprehension):
            found += node.ifs
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            found.append(node.operand)
    for node in found:  # 늘어나는 목록을 그대로 돈다
        if isinstance(node, ast.BoolOp):
            found += node.values
    return {id(node) for node in found}


def touches(source: str, layer: str) -> list[str]:
    """그 층에서 하면 안 되는 일 — `줄: 글`."""
    tree = ast.parse(source)
    names = _names(tree)
    conditions = _conditions(tree)
    zoned = _zoned(tree, names)
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        bad = False
        if id(node) in zoned:
            continue
        if isinstance(node, ast.Import):
            bad = any(a.name.split(".")[0] not in ALLOWED[layer] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            bad = not node.level and (root not in ALLOWED[layer] or root == "time")
            bad = bad and not (
                layer == "application"
                and all(f"{node.module}.{a.name}" in ELAPSED for a in node.names)
            )
            bad = bad or any(
                a.name == "*" or _bad_name(f"{node.module}.{a.name}") for a in node.names
            )
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            bad = node.id in BUILTINS and node.id not in names or _bad_name(names.get(node.id, ""))
        elif isinstance(node, ast.Attribute) and isinstance(node.ctx, ast.Load):
            bad = node.attr in TOUCHES | {"run_in_executor"} or _bad_name(_dotted(node, names))
            bad = bad or (node.attr == "open" and id(node) not in conditions)
            if node.attr in ("now", "utcnow", "today"):  # 넣어 받은 시계(self.now)만 된다
                bad = not (isinstance(node.value, ast.Name) and node.value.id == "self")
        elif isinstance(node, ast.Call):
            bad = _bad_call(node, names)
        if bad:
            found.append((node.lineno, ast.unparse(node).splitlines()[0]))
    return [f"{line}: {text}" for line, text in sorted(set(found))]


@pytest.mark.parametrize("layer", list(ALLOWED))
def test_inner_layer_never_touches_files_clock_or_random_numbers(layer):
    files = sorted((SRC / layer).rglob("*.py"))
    assert len(files) > 100
    bad = [
        f"{f.relative_to(SRC)}:{line}"
        for f in files
        for line in touches(f.read_text(encoding="utf-8"), layer)
    ]
    assert bad == []


# ── 막기 자체를 본다: 이런 글은 모두 걸려야 한다 ────────────
CAUGHT = """
from datetime import datetime; x = datetime.now()
from datetime import datetime as dt; x = dt.now()
import datetime as d; x = d.datetime.now(d.UTC)
import datetime; x = datetime.date.today()
from datetime import date; f = lambda clock=date.today: clock()
from datetime import date; D = date; x = D.today()
from datetime import datetime; x = datetime.utcnow()
from datetime import datetime; x = datetime.fromtimestamp(0)
from datetime import datetime; x = getattr(datetime, "now")()
def f(at): return at.astimezone()
import time; x = time.time()
import time as t; x = t.time
import time; x = time.strftime("%Y")
from time import time; x = time()
from time import time as now
from time import monotonic, time
import uuid
from uuid import uuid4
import secrets
from secrets import token_hex as t
import os
import os.path as p
from os import path
import shutil, json
import tempfile
import yaml
import subprocess
import sqlite3
import socket
import urllib.request
from urllib.parse import urlsplit
import io
import importlib
import sys
import random; x = random.random()
import random; x = random.Random()
import random; x = random.Random(None)
import random as r; r.shuffle([])
from random import choice
from random import *
from random import SystemRandom
x = open("a")
f = open
x = __import__("os")
from pathlib import Path; x = Path("a").open()
from pathlib import Path; x = Path("a").read_text()
from pathlib import Path; read = Path.read_bytes
from pathlib import Path; f = lambda p: p.write_text("a")
from pathlib import Path; list(map(Path.unlink, []))
from pathlib import Path; x = Path("a").exists()
from pathlib import Path; x = [p for p in Path("a").glob("*")]
from pathlib import Path; Path("a").replace("b")
from pathlib import Path; Path("a").rename("b")
from pathlib import Path; x = Path("a").resolve()
from pathlib import Path; x = Path.home()
from pathlib import Path; x = getattr(Path("a"), "unlink")()
import asyncio; asyncio.create_subprocess_exec("ls")
from asyncio import create_subprocess_exec
import logging; logging.FileHandler("a")
from logging import FileHandler
from datetime import date, datetime; a, b = date, datetime; x = b.fromtimestamp(0)
import random; pick: object = random; x = pick.random()
import time; x = (t := time).time()
import random; f = lambda r=random: r.random()
import random; f = lambda *, r=random: r.random()
def f(a, when=__import__): return when
from datetime import *
from pathlib import *
from rra.domain.models import *
from pathlib import Path; f = map(Path.open, [])
from pathlib import Path; f = Path.rename
from pathlib import Path; Path("a").replace(target="b")
def f(at): return at.astimezone(None)
def f(at): return at.astimezone(tz=None)
from datetime import datetime; x = datetime(2026, 1, 1).timestamp()
from datetime import datetime; x = datetime(2026, 1, 1, tzinfo=None).timestamp()
import pathlib; x = pathlib.os.getcwd()
from pathlib import os
import contextlib; x = contextlib.os
import calendar; x = calendar.datetime
import logging; x = logging.time
def f(loop, fn): return loop.run_in_executor(None, fn)
import asyncio; x = asyncio.subprocess
from asyncio import subprocess
def f(row): return row.now()
def f(self): return self.clock.today()
f = lambda when: when.now
from datetime import datetime; x = datetime.strptime("2026", "%Y").timestamp()
from datetime import datetime; x = datetime.fromisoformat("2026-12-30").timestamp()
from datetime import datetime; d = datetime(2026, 1, 1); x = d.timestamp()
def f(at): return at.replace(tzinfo=None).timestamp()
from datetime import datetime; f = lambda s: datetime.fromtimestamp(s, None).timestamp()
from datetime import datetime; f = lambda s: datetime.fromtimestamp(s, tz=None)
from datetime import datetime; f = lambda s: datetime.fromtimestamp(s).timestamp()
from datetime import datetime; f = lambda d, t: datetime.combine(d, t).timestamp()
from datetime import datetime; f = lambda d, t: datetime.combine(d, t, None).timestamp()
from datetime import datetime; f = lambda d, t: datetime.combine(d, t, tzinfo=None).timestamp()
from datetime import UTC, date; f = lambda s: date.fromtimestamp(s)
f = lambda p: p.rename
f = lambda p: p.open
def f(p): return p.open if p else None
import random; x = random.Random(*[])
""".strip().splitlines()

FINE = """
from datetime import datetime; x = datetime.fromisoformat("2026-12-30")
from datetime import UTC; f = lambda at: at.astimezone(UTC).replace(tzinfo=None)
from datetime import date; f = lambda today: today() - date(2026, 1, 1)
import random; x = random.Random(7).random()
from random import Random; f = lambda seed: Random(seed)
from pathlib import Path; x = Path("a").with_name("b").suffix
from pathlib import PurePosixPath; x = PurePosixPath("a/b").parts
x = "a-b".replace("-", "")
x = "a-b".replace(*("-", ""))
import re; x = re.match("a", "a").group()
f = lambda self: self.now()
f = lambda job, rows: job.resolve(rows)
f = lambda state: 1 if state.open else 2
def f(a, b): return [c for c in a if b and not c.open]
from datetime import UTC; f = lambda at: at.astimezone(UTC).timestamp()
from datetime import UTC; f = lambda at: at.replace(tzinfo=UTC).timestamp()
from datetime import UTC, datetime; x = datetime(2026, 1, 1, tzinfo=UTC).timestamp()
from datetime import UTC, datetime; f = lambda s: datetime.fromtimestamp(s, UTC).timestamp()
from datetime import UTC, datetime as d; f = lambda s: d.fromtimestamp(s, tz=UTC)
import datetime as d; f = lambda a, t: d.datetime.combine(a, t, tzinfo=d.UTC).timestamp()
from datetime import UTC, datetime; f = lambda d, t: datetime.combine(d, t, UTC).timestamp()
import collections; x = collections.abc.Sequence
from dataclasses import replace; f = lambda row: replace(row, target=1)
from pathlib import PurePosixPath; f = PurePosixPath.with_name
a, b = 1, 2
""".strip().splitlines()


@pytest.mark.parametrize("layer", list(ALLOWED))
@pytest.mark.parametrize("source", CAUGHT)
def test_guard_catches(layer, source):
    assert touches(source, layer)


@pytest.mark.parametrize("layer", list(ALLOWED))
@pytest.mark.parametrize("source", FINE)
def test_guard_leaves_values_alone(layer, source):
    assert touches(source, layer) == []


def test_only_application_may_measure_elapsed_time():
    for source in ("import time; x = time.monotonic()", "from time import perf_counter"):
        assert touches(source, "application") == []
        assert touches(source, "domain")
    assert touches("import asyncio", "domain") and touches("import logging", "domain")
