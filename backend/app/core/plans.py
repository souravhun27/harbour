"""Harbour plans (v2). A catalog only: no online payment yet.

HQ sets each workspace's plan and status by hand on the HQ "Plans" page;
automatic billing (Razorpay/Stripe, invoices, failed-payment handling) comes
later. ``seats`` and ``buildings`` are the limits we will sell; they are shown
but not enforced yet.
"""

from __future__ import annotations

TRIAL_DAYS = 14

PLANS: dict[str, dict] = {
    "TRIAL": {"label": "Free trial", "price_inr_month": 0, "seats": 25, "buildings": 2},
    "STARTER": {"label": "Starter", "price_inr_month": 2999, "seats": 50, "buildings": 3},
    "GROWTH": {"label": "Growth", "price_inr_month": 7999, "seats": 250, "buildings": 15},
    "ENTERPRISE": {"label": "Enterprise", "price_inr_month": None, "seats": None, "buildings": None},
}


def catalog() -> list[dict]:
    return [{"key": key, **value} for key, value in PLANS.items()]


def label(plan: str | None) -> str:
    return PLANS.get(plan or "", {}).get("label", plan or "—")
