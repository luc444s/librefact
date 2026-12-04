from __future__ import annotations

from fastapi import APIRouter

router = APIRouter()


@router.get("/products")
def list_products():
    return []


@router.post("/products/{product_id}/prices")
def post_price():
    return None


@router.get("/catalog/categories")
def list_categories():
    return []
