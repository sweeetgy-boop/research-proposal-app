"""공유 점검 도우미 (ADR 0125) — 앱의 **라우트 표**에서 문서 번호를 받는 경로를 뽑아 한 사람의
눈으로 모두 부른다. 경로 이름을 손으로 적지 않는다 — 새 경로가 생기면 저절로 함께 부른다.

응답은 머리말 + 본문 글로 모은다. 압축 파일(HWPX·PPTX)은 풀어서 모든 부분의 이름과 글을 본다
(본문·미리보기 글·문서 정보·발표자 노트까지, 글이 여러 조각으로 나뉘어도 찾게 표식을 벗긴 글도)."""

from __future__ import annotations

import io
import re
import zipfile
from dataclasses import dataclass
from typing import Any
from urllib.parse import unquote

from rra.domain.models.project import DOC_KIND_LABEL

DOC_PARAM = re.compile(r"\{(\w*doc_id)\}")
SKIP_STREAM = re.compile(r"/(events|stream)$")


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
    읽기 경로(받은 목록·알림·과제 목록 …)도 함께, `write` 면 바꾸는 경로도 부른다."""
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
    return out


KINDS = tuple(DOC_KIND_LABEL)
