"""Product Intelligence API (scoped to the active client): catalog list, read-only sync,
CSV import, brand keywords, and product matches for a business."""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from sqlalchemy import asc, desc, func, or_, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..models import Client, Product, User
from ..schemas import Page, ProductOut
from ..security import get_current_user
from ..services import catalog as svc
from ..services.clients import Catalog, get_current_client
from ..services.discovery import jobs
from ..services.fetcher import SafeFetcher
from ..services.logs import audit
from .auth import client_ip
from .businesses import get_business_or_404

router = APIRouter(prefix="/api/products", tags=["product-intelligence"])

SORTS = {"name": Product.name, "price": Product.price_aed, "brand": Product.brand,
         "updated": Product.last_synced_at}


def get_catalog_fetcher_factory():
    """Overridden in tests."""
    return SafeFetcher


@router.get("", response_model=Page)
def list_products(q: str | None = Query(None, max_length=100), brand: str | None = None,
                  category: str | None = None,
                  availability: str | None = Query(None, pattern="^(in_stock|out_of_stock|on_backorder|not_listed)$"),
                  sort: str = Query("name", pattern="^(name|price|brand|updated)$"),
                  order: str = Query("asc", pattern="^(asc|desc)$"),
                  page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
                  db: Session = Depends(get_db), _: User = Depends(get_current_user),
                  client: Client = Depends(get_current_client)):
    stmt = select(Product).where(Product.client_id == client.id)
    if availability:
        stmt = stmt.where(Product.availability == availability)
    else:
        stmt = stmt.where(Product.availability.is_distinct_from("not_listed"))
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Product.name.ilike(like), Product.model.ilike(like),
                              Product.brand.ilike(like), Product.sku.ilike(like)))
    if brand:
        stmt = stmt.where(Product.brand == brand)
    if category:
        stmt = stmt.where(Product.category == category)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    direction = desc if order == "desc" else asc
    rows = db.scalars(stmt.order_by(direction(SORTS[sort]).nulls_last(), Product.id)
                      .offset((page - 1) * page_size).limit(page_size)).all()
    return Page(items=[ProductOut.model_validate(p) for p in rows], total=total, page=page,
                page_size=page_size)


@router.get("/summary")
def summary(db: Session = Depends(get_db), _: User = Depends(get_current_user),
            client: Client = Depends(get_current_client)):
    return {**svc.catalog_summary(db, client.id), "catalog": Catalog(**client.catalog).model_dump()}


@router.post("/sync", status_code=202)
def sync(request: Request, db: Session = Depends(get_db), user: User = Depends(get_current_user),
         client: Client = Depends(get_current_client),
         fetcher_factory=Depends(get_catalog_fetcher_factory)):
    """Start a read-only sync from the client's public WooCommerce store."""
    cat = Catalog(**client.catalog)
    if cat.type != "woocommerce" or not cat.url:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            "Set the catalog type to WooCommerce and enter the store URL in Settings")
    cid = client.id

    def target(job):
        try:
            return svc.sync_woocommerce(cid, job, fetcher_factory)
        except Exception as exc:
            svc.log_sync_failure(cid, str(exc))
            raise

    try:
        job = jobs.start("product_sync", cid, {"store": cat.url}, target)
    except RuntimeError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from None
    audit(db, user.username, "product_sync", "products", job.id, {"store": cat.url},
          client_ip(request), cid)
    db.commit()
    return job.as_dict()


@router.post("/import-csv")
async def import_csv(request: Request, file: UploadFile = File(...), db: Session = Depends(get_db),
                     user: User = Depends(get_current_user),
                     client: Client = Depends(get_current_client)):
    if not (file.filename or "").lower().endswith(".csv"):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "Please upload a .csv file")
    raw = await file.read(5 * 1024 * 1024 + 1)
    try:
        result = svc.import_catalog_csv(db, client, raw)
    except svc.CatalogError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from None
    audit(db, user.username, "product_csv_import", "products", details=result["counts"],
          ip=client_ip(request), client_id=client.id)
    db.commit()
    return result


@router.post("/brands-to-scoring")
def brands_to_scoring(request: Request, db: Session = Depends(get_db),
                      user: User = Depends(get_current_user),
                      client: Client = Depends(get_current_client)):
    """Add the catalog's brands to the lead-scoring brand keywords."""
    added = svc.add_catalog_brands_to_scoring(db, client)
    audit(db, user.username, "brands_to_scoring", "client", client.id, {"added": added},
          client_ip(request), client.id)
    db.commit()
    return {"added": added}


@router.get("/matches/{business_id}")
def matches(business_id: int, db: Session = Depends(get_db), _: User = Depends(get_current_user),
            client: Client = Depends(get_current_client)):
    biz = get_business_or_404(db, client, business_id)
    return svc.product_matches(db, biz)
