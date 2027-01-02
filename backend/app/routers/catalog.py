"""Admin lists: the hearing aid, implant, processor, ProAccessory and charger/accessory models the clinic deals in.

Staff pick from these lists when recording a patient's device. Only the main administrator can
add to or change them. Entries are never deleted, because patient records point at them; an entry
no longer sold is marked as retired and stops appearing in the pick lists.
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from .. import schemas
from ..db import get_db
from ..models import CatalogItem, User
from ..security import require_main_admin, require_module

router = APIRouter(prefix="/api/catalog", tags=["admin lists"])


@router.get("", response_model=list[schemas.CatalogOut])
def list_items(
    kind: str = "",
    include_retired: bool = False,
    _: User = Depends(require_module("leads_patients")),
    db: Session = Depends(get_db),
):
    stmt = select(CatalogItem).options(selectinload(CatalogItem.fits))
    if kind:
        stmt = stmt.where(CatalogItem.kind == kind)
    if not include_retired:
        stmt = stmt.where(CatalogItem.active.is_(True))
    return db.scalars(stmt.order_by(CatalogItem.kind, CatalogItem.manufacturer, CatalogItem.model)).all()


def _apply(item: CatalogItem, body: schemas.CatalogIn, db: Session) -> None:
    model = " ".join(body.model.split())
    clash = db.scalar(
        select(CatalogItem.id).where(
            CatalogItem.kind == body.kind,
            func.lower(CatalogItem.model) == model.lower(),
            func.lower(CatalogItem.manufacturer) == body.manufacturer.strip().lower(),
            CatalogItem.id != (item.id or 0),
        )
    )
    if clash:
        raise HTTPException(409, "This model is already in the list")
    code = body.product_code.strip()
    if body.kind == "processor":
        # ProAccessories are tied to a processor by its product code, so every processor needs one of its own.
        if not code:
            raise HTTPException(400, "A processor needs a product code, because ProAccessories are linked to it")
        same_code = db.scalar(
            select(CatalogItem.id).where(
                CatalogItem.kind == "processor", func.lower(CatalogItem.product_code) == code.lower(), CatalogItem.id != (item.id or 0)
            )
        )
        if same_code:
            raise HTTPException(409, "Another processor already has this product code")
    fits: list[CatalogItem] = []
    if body.kind == "pro_accessory":
        if not body.fits:
            raise HTTPException(400, "Link the ProAccessory to at least one processor product code")
        fits = list(db.scalars(select(CatalogItem).where(CatalogItem.id.in_(body.fits or [0]))))
        if len(fits) != len(set(body.fits)) or any(f.kind != "processor" for f in fits):
            raise HTTPException(400, "A ProAccessory can only be linked to processor models from the Processors list")
    elif body.fits:
        raise HTTPException(400, "Only ProAccessories are linked to processor models")
    item.kind = body.kind
    item.manufacturer = body.manufacturer.strip()
    item.model = model
    item.product_code = code
    item.notes = body.notes
    item.active = body.active
    item.fits = fits


@router.post("", response_model=schemas.CatalogOut, status_code=201)
def create_item(body: schemas.CatalogIn, _: User = Depends(require_main_admin), db: Session = Depends(get_db)):
    item = CatalogItem()
    _apply(item, body, db)
    db.add(item)
    db.commit()
    return item


@router.put("/{item_id}", response_model=schemas.CatalogOut)
def update_item(item_id: int, body: schemas.CatalogIn, _: User = Depends(require_main_admin), db: Session = Depends(get_db)):
    item = db.get(CatalogItem, item_id)
    if item is None:
        raise HTTPException(404, "Entry not found")
    if item.kind != body.kind:
        raise HTTPException(400, "An entry cannot be moved to a different list")
    _apply(item, body, db)
    db.commit()
    return item
