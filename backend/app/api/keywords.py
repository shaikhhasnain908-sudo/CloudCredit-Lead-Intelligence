"""Keywords management router (protected CRUD over DB-backed search terms)."""

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin
from app.db.session import get_db
from app.models.enums import Platform
from app.models.keyword import Keyword
from app.schemas.keyword import KeywordCreate, KeywordRead, KeywordUpdate
from app.services.keyword_engine import KeywordEngine

router = APIRouter(
    prefix="/keywords",
    tags=["Keywords"],
    dependencies=[Depends(get_current_admin)],
)


@router.get("", response_model=list[KeywordRead], summary="List tracked cloud-credit keywords")
def list_keywords(
    platform: Platform | None = Query(default=None),
    active_only: bool = Query(default=False),
    db: Session = Depends(get_db),
) -> list[Keyword]:
    return KeywordEngine.list_keywords(db, platform=platform, active_only=active_only)


@router.post(
    "",
    response_model=KeywordRead,
    status_code=status.HTTP_201_CREATED,
    summary="Add a tracked keyword",
)
def create_keyword(payload: KeywordCreate, db: Session = Depends(get_db)) -> Keyword:
    return KeywordEngine.create_keyword(db, payload)


@router.patch("/{keyword_id}", response_model=KeywordRead, summary="Update or enable/disable a keyword")
def update_keyword(
    keyword_id: int, payload: KeywordUpdate, db: Session = Depends(get_db)
) -> Keyword:
    return KeywordEngine.update_keyword(db, keyword_id, payload)


@router.delete(
    "/{keyword_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a tracked keyword",
)
def delete_keyword(keyword_id: int, db: Session = Depends(get_db)) -> Response:
    KeywordEngine.delete_keyword(db, keyword_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
