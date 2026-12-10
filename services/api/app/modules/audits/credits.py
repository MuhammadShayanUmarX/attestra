"""Credit reservation inside MongoDB transactions (ADR-0004, threat T9).

Balance update and ledger entry are written atomically; the balance filter
`balance >= n` makes overspending impossible even under concurrent requests.
"""
from pymongo.asynchronous.client_session import AsyncClientSession
from pymongo.asynchronous.database import AsyncDatabase

from app.core.db import new_id
from app.domain.models import utcnow


class InsufficientCredits(Exception):
    pass


async def reserve(db: AsyncDatabase, session: AsyncClientSession, tenant_id: str, credits: int, ref: str) -> None:
    res = await db.credit_balances.update_one(
        {"tenant_id": tenant_id, "balance": {"$gte": credits}},
        {"$inc": {"balance": -credits, "version": 1}},
        session=session,
    )
    if res.modified_count != 1:
        raise InsufficientCredits()
    await db.ledger.insert_one({"_id": new_id("led"), "tenant_id": tenant_id, "kind": "reserve",
                                "credits": -credits, "amount_minor": 0, "currency": "USD",
                                "ref": ref, "created_at": utcnow()}, session=session)


async def refund(db: AsyncDatabase, session: AsyncClientSession, tenant_id: str, credits: int, ref: str) -> None:
    if credits <= 0:
        return
    await db.credit_balances.update_one({"tenant_id": tenant_id},
                                        {"$inc": {"balance": credits, "version": 1}}, session=session)
    await db.ledger.insert_one({"_id": new_id("led"), "tenant_id": tenant_id, "kind": "refund",
                                "credits": credits, "amount_minor": 0, "currency": "USD",
                                "ref": ref, "created_at": utcnow()}, session=session)


async def balance(db: AsyncDatabase, tenant_id: str) -> int:
    doc = await db.credit_balances.find_one({"tenant_id": tenant_id})
    return doc["balance"] if doc else 0
