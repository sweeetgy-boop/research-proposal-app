"""공유 점검 도우미 (ADR 0125) — 앱의 **라우트 표**에서 문서 번호를 받는 경로를 뽑아 한 사람의
눈으로 모두 부른다. 경로 이름을 손으로 적지 않는다 — 새 경로가 생기면 저절로 함께 부른다.

`crawl` 은 칸 이름이 문서 번호인 경로를 제대로 된 값으로 부르고, `probe` 는 **칸 이름을 보지 않고**
칸이 하나라도 있는 모든 `/v1` 경로(경로·질의·JSON 본문)의 글 칸에 공유 문서 번호를 넣어 부른다.

응답은 머리말 + 본문 글로 모은다. 압축 파일(HWPX·PPTX)은 풀어서 모든 부분의 이름과 글을 본다
(본문·미리보기 글·문서 정보·발표자 노트까지, 글이 여러 조각으로 나뉘어도 찾게 표식을 벗긴 글도)."""

from __future__ import annotations

import asyncio
import io
import re
import zipfile
from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote

from rra.domain.models.project import DOC_KIND_LABEL

DOC_PARAM = re.compile(r"\{(\w*doc_id)\}")
SKIP_STREAM = re.compile(r"/(events|stream)$")
PROBE_TIMEOUT = 20  # 초 — 끝나지 않는 응답(SSE)이 문서를 흘리면 시험이 멈추지 않고 실패한다
# 찔러 보지 않는 경로와 까닭. 새 경로는 여기 적지 않는다 — 부를 수 없는 까닭이 있을 때만
NOT_PROBED: dict[tuple[str, str], str] = {
    ("POST", "/v1/session"): "로그인 — 부르면 받은 사람의 세션이 바뀐다",
    ("DELETE", "/v1/session"): "로그아웃 — 부르면 받은 사람의 세션이 끝난다",
}
# 칸이 정해진 꼴만 받아 문서 번호로는 처리 함수까지 가지 못하는 것 — 꼴에 맞는 빈 값
_PHOTO = "0" * 32
SHAPED: dict[str, Any] = {
    "photos": [],
    "group": {"id": "pg0001", "section": "need", "photos": [{"id": _PHOTO}]},
    "variant": "adopted",
    "ids": _PHOTO,
    "cells": [],  # 편집 화면(ADR 0132)이 보내는 글 — 문서를 여는 번호가 아니다
    "issue_id": "weekly-20260101",  # 정기 보고서의 호(ADR 0147) — 문서 번호가 아니다
    "blocks": [],  # 편집 화면에서 AI 로 고칠 문단(ADR 0134) — 위와 같다
}

# 이름이 흔해 모든 경로에 걸면 안 되는 칸 — 그 경로에서만. 문서 번호가 들어갈 칸은 적지 않는다
_PERIODICAL = "/v1/periodicals/{issue_id}"
SHAPED_AT: dict[tuple[str, str], dict[str, Any]] = {
    ("PUT", f"{_PERIODICAL}/content"): {"content": {"kind": "weekly"}},
    ("PUT", f"{_PERIODICAL}/compared"): {"keys": ["0" * 16]},
    ("PUT", f"{_PERIODICAL}/names"): {"key": "0" * 16},
    ("PUT", f"{_PERIODICAL}/weeks/kept"): {"issues": ["weekly-20260101"]},
}


@dataclass(frozen=True)
class Reply:
    method: str
    path: str  # 라우트 표의 경로 ("/v1/docs/{doc_id}")
    query: str
    status: int
    text: str  # 머리말 + 본문(압축은 풀어서)
    json: Any = None

    @property
    def name(self) -> str:
        return f"{self.method} {self.path}{self.query}"


def routes(app) -> list[tuple[str, str, Any]]:
    """(메서드, 경로, 경로 함수의 openapi 정보)."""
    spec = app.openapi()
    return [
        (method.upper(), path, op)
        for path, ops in spec["paths"].items()
        for method, op in ops.items()
        if method in ("get", "post", "put", "patch", "delete")
    ]


def doc_routes(app) -> list[tuple[str, str]]:
    """문서 번호를 받는 경로 — 경로 칸·질의 칸·요청 본문의 칸 이름이 `…doc_id` 인 것 모두."""
    schemas = app.openapi().get("components", {}).get("schemas", {})
    out = []
    for method, path, op in routes(app):
        names = {p["name"] for p in op.get("parameters", [])} | set(_body(op, schemas))
        if DOC_PARAM.search(path) or any(re.search(r"doc_ids?$|source_docs$", n) for n in names):
            out.append((method, path))
    return out


def _body(op: dict[str, Any], schemas: dict[str, Any]) -> dict[str, Any]:
    body = op.get("requestBody", {}).get("content", {}).get("application/json", {})
    schema = body.get("schema", {})
    ref = schema.get("$ref") or next(
        (x["$ref"] for x in schema.get("anyOf", []) if "$ref" in x), ""
    )
    return schemas.get(ref.rsplit("/", 1)[-1], {}).get("properties", {}) if ref else {}


def _value(name: str, info: dict[str, Any], ids: dict[str, str]) -> Any:
    if name in ids:
        return ids[name]
    if name.endswith("doc_id"):
        return ids["doc_id"]
    kinds = {info.get("type"), *(x.get("type") for x in info.get("anyOf", []))}
    if "array" in kinds:
        return [ids["doc_id"]] if re.search(r"doc", name) else []
    if "object" in kinds or "$ref" in info:
        return {}
    if "integer" in kinds:
        return 1
    if "boolean" in kinds:
        return False
    if info.get("enum"):
        return info["enum"][0]
    return "가"


def text_of(response) -> str:
    head = "\n".join(f"{k}: {v}\n{unquote(v)}" for k, v in response.headers.items())
    data = response.content
    if not data.startswith(b"PK"):
        return f"{head}\n{response.text}"
    parts = [head]
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        parts.append(z.comment.decode("utf-8", "replace"))
        for info in z.infolist():
            raw = z.read(info).decode("utf-8", "replace")
            parts += [info.filename, raw, re.sub(r"<[^>]*>", "", raw)]
    return "\n".join(parts)


async def call(client, method: str, path: str, *, headers, ids, op=None, schemas=None, query=""):
    url = re.sub(r"\{(\w+)\}", lambda m: ids.get(m[1], ids["doc_id"]), path)
    kw: dict[str, Any] = {}
    if op is not None and method != "GET":
        props = _body(op, schemas or {})
        if props:
            kw["json"] = {n: _value(n, i, ids) for n, i in props.items()}
    needed = [
        p["name"]
        for p in (op or {}).get("parameters", [])
        if p.get("in") == "query" and (p.get("required") or p["name"].endswith("doc_id"))
    ]
    params = {n: ids.get(n, ids["doc_id"]) for n in needed}
    if query:
        params["version"] = "1"
    r = await client.request(method, url, headers=headers, params=params, **kw)
    body = None
    if "json" in r.headers.get("content-type", ""):
        body = r.json()
    return Reply(method, path, query, r.status_code, text_of(r), body)


async def crawl(
    app, client, headers, ids: dict[str, str], *, write: bool = True, lists: bool = True
) -> list[Reply]:
    """문서 번호를 받는 경로를 모두 부른다(읽기 먼저, 옛 버전 질의도). `lists` 면 경로 칸이 없는
    읽기 경로(받은 목록·알림·과제 목록 …)도 함께, `write` 면 바꾸는 경로도 부른다. 끝에 칸 이름을
    보지 않는 `probe` 를 더한다."""
    schemas = app.openapi().get("components", {}).get("schemas", {})
    wanted = set(doc_routes(app))
    out: list[Reply] = []
    ordered = sorted(routes(app), key=lambda r: (r[0] != "GET", r[0] == "DELETE", r[1]))
    for method, path, op in ordered:
        if SKIP_STREAM.search(path) or path.endswith("/session"):
            continue
        plain = lists and method == "GET" and "{" not in path
        if (method, path) not in wanted and not plain:
            continue
        if method != "GET" and not write:
            continue
        kw = {"headers": headers, "ids": ids, "op": op, "schemas": schemas}
        out.append(await call(client, method, path, **kw))
        if any(p["name"] == "version" for p in op.get("parameters", [])):
            out.append(await call(client, method, path, query="?version=1", **kw))
    return out + await probe(app, client, headers, ids, write=write)


KINDS = tuple(DOC_KIND_LABEL)


# ── 이름을 보지 않는 찔러 보기 ─────────────────────────────────
def probe_routes(app) -> list[tuple[str, str, Any]]:
    """칸(경로·질의·본문)을 가진 모든 `/v1` 경로 — `NOT_PROBED` 만 뺀다."""
    return [
        (method, path, op)
        for method, path, op in routes(app)
        if path.startswith("/v1/")
        and (method, path) not in NOT_PROBED
        and (op.get("requestBody") or any(p["in"] != "header" for p in op.get("parameters", [])))
    ]


def fill(info: dict[str, Any], schemas: dict[str, Any], known: dict[str, str], doc_id: str) -> Any:
    """요청 스키마 → 값. 글은 모두 문서 번호(이름이 `known` 에 있으면 그 번호)."""
    if "$ref" in info:
        return fill(schemas[info["$ref"].rsplit("/", 1)[-1]], schemas, known, doc_id)
    for many in ("anyOf", "oneOf", "allOf"):
        if many in info:
            options = [x for x in info[many] if x.get("type") != "null"]
            text = [x for x in options if x.get("type") == "string"]
            return fill((text or options or [{}])[0], schemas, known, doc_id)
    if info.get("format") == "date":
        return "2026-12-26"
    if "const" in info:
        return info["const"]
    if info.get("enum"):
        return info["enum"][0]
    kind = info.get("type")
    if kind == "object" or "properties" in info:
        return {
            n: _named(n, p, schemas, known, doc_id) for n, p in info.get("properties", {}).items()
        }
    if kind == "array":
        return [fill(info.get("items", {}), schemas, known, doc_id)]
    if kind in ("integer", "number"):
        return max(1, info.get("minimum", 1))
    if kind == "boolean":
        return True
    return doc_id[: info.get("maxLength", len(doc_id))]


def _named(name: str, info: dict[str, Any], schemas, known: dict[str, str], doc_id: str) -> Any:
    if name in known:
        return known[name]
    return SHAPED[name] if name in SHAPED else fill(info, schemas, known, doc_id)


async def probe(app, client, headers, ids: dict[str, str], *, write: bool = True) -> list[Reply]:
    """칸을 가진 모든 경로에 공유 문서 번호를 넣어 부른다 — 한 번은 모든 글 칸에, 한 번은 이름을
    아는 칸(과제·공유 번호 …)에는 그 번호를 넣고 나머지에만."""
    schemas = app.openapi().get("components", {}).get("schemas", {})
    doc_id = ids["doc_id"]
    others = {k: v for k, v in ids.items() if k != "doc_id"}
    ordered = sorted(probe_routes(app), key=lambda r: (r[0] != "GET", r[0] == "DELETE", r[1]))
    out: list[Reply] = []
    for method, path, op in ordered:
        if method != "GET" and not write:
            continue
        done = set()
        for known in ({}, others):
            params = op.get("parameters", [])
            query = {
                p["name"]: _named(p["name"], p.get("schema", {}), schemas, known, doc_id)
                for p in params
                if p["in"] == "query"
            }
            url = path
            for p in params:
                if p["in"] == "path":
                    value = _named(p["name"], p.get("schema", {}), schemas, known, doc_id)
                    url = url.replace(f"{{{p['name']}}}", str(value))
            body = op.get("requestBody", {}).get("content", {}).get("application/json")
            kw = {"json": fill(body.get("schema", {}), schemas, known, doc_id)} if body else {}
            if shaped := SHAPED_AT.get((method, path)):
                kw["json"] |= shaped
            if (key := repr((url, query, kw))) in done:
                continue
            done.add(key)
            sent = client.request(method, url, headers=headers, params=query, **kw)
            r = await asyncio.wait_for(sent, PROBE_TIMEOUT)
            json = r.json() if "json" in r.headers.get("content-type", "") else None
            name = "?probe-ids" if known else "?probe"
            out.append(Reply(method, path, name, r.status_code, text_of(r), json))
    return out


def free_bodies(app) -> dict[tuple[str, str], list[str]]:
    """본문에 **이름 없는 칸**(정해진 칸이 없는 사전·아무 값)이 있는 경로 → 그 자리. 무엇을 넣어야
    문서가 열리는지 알 수 없어 `probe` 가 눈먼 곳이다."""
    schemas = app.openapi().get("components", {}).get("schemas", {})

    def walk(info: dict[str, Any], at: str, seen: tuple[str, ...]) -> list[str]:
        if "$ref" in info:
            name = info["$ref"].rsplit("/", 1)[-1]
            return [] if name in seen else walk(schemas[name], at, (*seen, name))
        for many in ("anyOf", "oneOf", "allOf"):
            if many in info:
                return [x for part in info[many] for x in walk(part, at, seen)]
        if info.get("type") == "array":
            return walk(info.get("items", {}), f"{at}[]", seen)
        if info.get("properties"):
            return [x for n, p in info["properties"].items() for x in walk(p, f"{at}.{n}", seen)]
        if info.get("type", "object") == "object" and "enum" not in info and "const" not in info:
            return [at]
        return []

    out = {}
    for method, path, op in probe_routes(app):
        for body in op.get("requestBody", {}).get("content", {}).values():
            if found := walk(body.get("schema", {}), "body", ()):
                out[method, path] = sorted(set(found))
    return out
