"""S0236 verifier: the Proposal's `expires_at` is the latest the store keeps the plan: made_at + the policy's TTL
(shared-layer §2.4 item 3; `PlanStore.expires_at`)."""

from datetime import UTC, datetime, timedelta

from app.platform.clock import FrozenClock
from app.platform.plans import PlanId, PlanPolicy, PlanStore, new_plan


def test_expires_at_is_made_at_plus_the_ttl() -> None:
    made = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
    plan = new_plan(
        plan_id=PlanId("p1"),
        workspace="k",
        root="/r",
        mutator="txn.add",
        generation=1,
        fingerprint="f",
        files=(),
        new_error_keys=(),
        made_at=made,
    )
    policy = PlanPolicy(ttl_seconds=900)
    store = PlanStore(FrozenClock(made), policy)
    assert store.expires_at(plan) == made + timedelta(seconds=900)
