"""Append-only, hash-chained audit log (PRD §6).

hash = sha256(prev_hash + canonical JSON of {at, actor, action, entity, before, after}).
Editing or deleting any row breaks every hash after it, which verify_chain() reports.
In PostgreSQL the app's role should have INSERT and SELECT only on audit_log.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, utcnow

GENESIS = "0" * 64


def _default(o: Any) -> str:
    if isinstance(o, (Decimal, datetime)):
        return str(o)
    if hasattr(o, "isoformat"):
        return o.isoformat()
    raise TypeError(type(o).__name__)


def _jsonable(v: Any) -> Any:
    return None if v is None else json.loads(json.dumps(v, default=_default))


def compute_hash(prev: str, at: datetime, actor: str, action: str, entity: str,
                 before: Any, after: Any) -> str:
    body = json.dumps(
        {"at": at.isoformat(timespec="microseconds"), "actor": actor, "action": action,
         "entity": entity, "before": before, "after": after},
        sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    return hashlib.sha256((prev + body).encode()).hexdigest()


def record(db: Session, actor: str, action: str, entity: str,
           before: Any = None, after: Any = None) -> AuditLog:
    """Add an audit row in the caller's transaction (so it commits or rolls back with the change).
    Callers must commit; concurrent writers are serialised by the database's write lock (SQLite)
    or should take an advisory lock (PostgreSQL)."""
    last = db.scalar(select(AuditLog).order_by(AuditLog.id.desc()).limit(1))
    prev = last.hash if last else GENESIS
    at = utcnow()
    before, after = _jsonable(before), _jsonable(after)
    row = AuditLog(at=at, actor=actor, action=action, entity=entity, before=before, after=after,
                   prev_hash=prev, hash=compute_hash(prev, at, actor, action, entity, before, after))
    db.add(row)
    db.flush()
    return row


def verify_chain(db: Session) -> dict[str, Any]:
    prev = GENESIS
    n = 0
    for row in db.scalars(select(AuditLog).order_by(AuditLog.id)):
        n += 1
        expected = compute_hash(prev, row.at, row.actor, row.action, row.entity,
                                row.before, row.after)
        if row.prev_hash != prev or row.hash != expected:
            return {"ok": False, "rows_checked": n, "broken_at_id": row.id}
        prev = row.hash
    return {"ok": True, "rows_checked": n, "broken_at_id": None}
