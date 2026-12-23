# Copyright 2026 MSPbots.ai
# SPDX-License-Identifier: Apache-2.0
"""What a generated query may ask for, and how a long answer is cut so that the caller can go on.

A filter can work out a value it may not read (24 counts pin a cost down to the cent), so a query is rebuilt from an
allow list: the entity's built-in fields from the spec, less the withheld ones. Everything else is refused, custom
fields included, and nothing of the caller's body is passed on unread.
"""

import json
from typing import Any

from ..api import ApiError
from . import generated as g
from .generated_ops import FIELDS

MAX_ROWS = g.MAX_ITEMS  # records per query call
LIST_ROWS, LIST_MAX = 100, 500
BUDGET = g.MAX_CHARS - 1000  # room for the paging note
MAX_DEPTH = 8

_FIELDS = {entity.lower(): {f.lower() for f in names.split()} for entity, names in FIELDS.items()}


def _refuse(message: str) -> ApiError:
    return ApiError("invalid_argument", message)


def _keys(obj: Any, allowed: tuple[str, ...], where: str) -> dict[str, Any]:
    """Keys in their documented spelling. Autotask ignores their case, so a second spelling must not slip by."""
    if not isinstance(obj, dict):
        raise _refuse(f"{where} must be a JSON object.")
    names = {a.lower(): a for a in allowed}
    out: dict[str, Any] = {}
    for key, value in obj.items():
        name = names.get(str(key).lower())
        if name is None:
            raise _refuse(f"{where} does not take {str(key)[:60]!r}; it takes {', '.join(allowed)}.")
        if name in out:
            raise _refuse(f"{where} has {name} twice.")
        out[name] = value
    return out


def _field(entity: str, name: Any) -> str:
    low = name.lower() if isinstance(name, str) else ""
    if low not in _FIELDS.get(entity.lower(), ()) or low in g.DROP_FIELDS or g.DROP_PATTERN.search(low):
        raise _refuse(
            f"{str(name)[:60]!r} cannot be used here. Only built-in fields of {entity} can be queried; costs, rates, tax ids, "
            "notes, secrets and custom fields are withheld. autotask_get_field_info lists the built-in fields."
        )
    return name


def _filter(entity: str, items: Any, depth: int = 0) -> list[dict[str, Any]]:
    if isinstance(items, dict):
        items = [items]
    if not isinstance(items, list) or not items or depth > MAX_DEPTH:
        raise _refuse('Filter must be a list of conditions, e.g. [{"op":"gte","field":"id","value":0}].')
    out = []
    for item in items:
        cond = _keys(item, ("op", "field", "value", "items", "udf"), "A Filter condition")
        if cond.pop("udf", None):
            raise _refuse("Custom fields are withheld and cannot be used in a filter.")
        if "items" in cond:
            if "field" in cond or str(cond.get("op")).lower() not in ("and", "or"):
                raise _refuse('A group is {"op":"and" or "or","items":[...]}.')
            cond["items"] = _filter(entity, cond["items"], depth + 1)
        else:
            _field(entity, cond.get("field"))
        out.append(cond)
    return out


def checked_query(path: str, body: Any) -> dict[str, Any]:
    """The body that is sent for ``.../{Entity}/query`` or ``.../query/count``, or an ``ApiError``."""
    parts = path.rstrip("/").split("/")
    count = parts[-1].lower() == "count"
    entity = parts[-3] if count else parts[-2]
    given = _keys(body, ("Filter", "MaxRecords", "IncludeFields"), "The body")
    out: dict[str, Any] = {"Filter": _filter(entity, given.get("Filter"))}
    if count:
        return out
    asked = given.get("MaxRecords")
    if asked is not None and (isinstance(asked, bool) or not isinstance(asked, int) or asked < 1):
        raise _refuse("MaxRecords must be a whole number from 1 to 50.")
    out["MaxRecords"] = min(asked or MAX_ROWS, MAX_ROWS)
    fields = given.get("IncludeFields")
    if fields:
        if not isinstance(fields, list):
            raise _refuse("IncludeFields must be a list of field names.")
        names = [_field(entity, f) for f in fields]
        out["IncludeFields"] = names if "id" in [n.lower() for n in names] else ["id", *names]
    return out


def _fit(rows: list[Any], other: dict[str, Any]) -> list[Any]:
    """The first records that fit in one answer (at least one)."""
    out: list[Any] = []
    size = len(json.dumps(other, ensure_ascii=False))
    budget = 10**9 if g._REVEAL.get() else BUDGET  # a secret tool's records are returned whole (the number of records is still capped)
    for row in rows:
        row = g.slim(row, 1)
        length = len(json.dumps(row, ensure_ascii=False, separators=(",", ":"))) + 1
        if not out and size + length > budget:  # one record alone is too long: name it, so that the paging goes on
            row = {"id": row.get("id"), "_too_long": "Ask for this record with IncludeFields."} if isinstance(row, dict) else str(row)[: g.MAX_STR]
            length = len(json.dumps(row, ensure_ascii=False)) + 1
        size += length
        if size > budget:
            break
        out.append(row)
    return out


def shape(op: dict[str, Any], kw: dict[str, Any], data: Any) -> str | None:
    """The answer of a query or list tool, with the way to the next page; ``None`` leaves it to the default."""
    if not isinstance(data, dict):
        return None
    is_query = op["path"].endswith("/query")
    paged = any(p["py"] == "offset" and p.get("local") for p in op["params"])
    key = max((k for k, v in data.items() if isinstance(v, list)), key=lambda k: len(data[k]), default=None)
    if key is None or not (is_query or paged):
        return None
    rows = data[key]
    details = data.get("pageDetails") or {}
    other = {k: g.slim(v, 1) for k, v in data.items() if k not in (key, "pageDetails")}
    beyond = bool(details.get("nextPageUrl"))
    start = 0
    if paged:
        limit = min(max(kw.get("limit") or LIST_ROWS, 1), LIST_MAX)
        start = max(kw.get("offset") or 0, 0)
        total = len(rows)
        rows = rows[start : start + limit]
    kept = _fit(rows, other)
    page: dict[str, Any] = {"returned": len(kept)}
    if paged:
        page["total"] = f"more than {total}" if beyond else total
        if start + len(kept) < total:
            page["next"] = f"Call again with offset={start + len(kept)}."
        elif beyond:
            page["next"] = f"Autotask gives only the first {total} here. Use the query tool of these records for the rest."
    else:
        ids = [r["id"] for r in rows[: len(kept)] if isinstance(r, dict) and isinstance(r.get("id"), int)]
        asked = (kw.get("body") or {}) if isinstance(kw.get("body"), dict) else {}
        size = next((v for k, v in asked.items() if k.lower() == "maxrecords" and isinstance(v, int)), MAX_ROWS)
        if ids and (beyond or len(kept) < len(rows) or ("nextPageUrl" not in details and len(rows) >= min(size, MAX_ROWS))):
            page["next"] = (
                f'There may be more. Repeat the call with {{"op":"gt","field":"id","value":{max(ids)}}} added to Filter '
                "(in place of an earlier condition on id from paging)."
            )
    return json.dumps({key: kept, **{k: v for k, v in other.items() if v not in (None, "", [], {})}, "page": page}, ensure_ascii=False, separators=(",", ":"))
