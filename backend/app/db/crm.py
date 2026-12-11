"""CRM domain: reviews, members, coupons, promo."""

from app.database import (
    add_member,
    add_review,
    crm_snapshot,
    list_coupons,
    list_members,
    list_promo_copies,
    list_reviews,
    review_stats,
    save_coupons,
    save_promo_copies,
    update_coupon_status,
    update_review_reply,
)

__all__ = [
    "list_reviews",
    "add_review",
    "update_review_reply",
    "review_stats",
    "list_members",
    "add_member",
    "save_coupons",
    "list_coupons",
    "update_coupon_status",
    "save_promo_copies",
    "list_promo_copies",
    "crm_snapshot",
]
