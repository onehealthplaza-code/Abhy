"""Bundles: a product whose `bundle_item` relations list the products it includes.

Buying a bundle grants a download right to the bundle itself and to every included product, all
tied to the same order (so a refund revokes them together). A bundle can only be bought while every
included product is published and real (not a SAMPLE listing), so a customer never pays for
something that can't be delivered.
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import Product, ProductRelation, Stage


class BundleError(Exception):
    pass


def included_ids(db: Session, product_id: int) -> list[int]:
    return list(db.scalars(select(ProductRelation.related_id).where(
        ProductRelation.product_id == product_id, ProductRelation.kind == "bundle_item",
        ProductRelation.related_id != product_id).order_by(ProductRelation.id)))


def included_products(db: Session, product_id: int) -> list[Product]:
    ids = included_ids(db, product_id)
    if not ids:
        return []
    by_id = {p.id: p for p in db.scalars(select(Product).where(Product.id.in_(ids)))}
    return [by_id[i] for i in ids if i in by_id]


def check_purchasable(db: Session, bundle: Product) -> list[Product]:
    items = included_products(db, bundle.id)
    for p in items:
        if p.stage != Stage.published or p.is_sample:
            raise BundleError(f"{bundle.title} is temporarily unavailable: an included product is not available")
    return items
