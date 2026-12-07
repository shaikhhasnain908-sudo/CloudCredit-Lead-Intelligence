"""Leads management router: filtering, sorting, CRUD, and CSV/JSON import."""

import csv
from datetime import datetime
import io
from typing import Any

from fastapi import APIRouter, Body, Depends, Query, Request, Response, status
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin
from app.core.exceptions import AppError, NotFoundError
from app.crawlers.base import RawPost
from app.db.session import get_db
from app.models.enums import Platform
from app.models.lead import Lead
from app.schemas.lead import (
    LeadImportItem,
    LeadImportRequest,
    LeadListResponse,
    LeadRead,
    LeadUpdate,
)
from app.services.lead_queries import (
    LeadFilterParams,
    apply_lead_filters,
    apply_lead_sorting,
    get_lead_filter_params,
)
from app.services.pipeline import PipelineResult, process_raw_posts

router = APIRouter(
    prefix="/leads",
    tags=["Leads"],
    dependencies=[Depends(get_current_admin)],
)

_IMPORT_OPENAPI_EXTRA = {
    "requestBody": {
        "required": True,
        "content": {
            "application/json": {
                "schema": {
                    "type": "object",
                    "properties": {
                        "platform": {"type": "string", "enum": ["LINKEDIN", "QUORA", "REDDIT"], "default": "LINKEDIN"},
                        "items": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "required": ["url", "text"],
                                "properties": {
                                    "url": {"type": "string"},
                                    "text": {"type": "string"},
                                    "author_name": {"type": "string"},
                                    "author_handle": {"type": "string"},
                                    "posted_at": {"type": "string", "format": "date-time"},
                                },
                            },
                        },
                    },
                    "required": ["items"],
                }
            },
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {
                        "platform": {"type": "string", "default": "LINKEDIN"},
                        "file": {"type": "string", "format": "binary"},
                    },
                }
            },
        },
    }
}


@router.get("", response_model=LeadListResponse, summary="List, search, sort, and filter leads")
def list_leads(
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    page: int | None = Query(default=None, ge=1, description="Optional 1-based page number overriding offset"),
    sort_by: str = Query(
        default="date_found",
        description="Sort field: date_found, date_posted, score, confidence, created_at, platform, status",
    ),
    sort_order: str = Query(default="desc", pattern="^(?i)(asc|desc)$"),
    filters: LeadFilterParams = Depends(get_lead_filter_params),
    db: Session = Depends(get_db),
) -> LeadListResponse:
    effective_offset = (page - 1) * limit if page is not None else offset

    count_stmt = apply_lead_filters(select(func.count()).select_from(Lead), filters)
    total = db.scalar(count_stmt) or 0

    data_stmt = apply_lead_filters(select(Lead), filters)
    data_stmt = apply_lead_sorting(data_stmt, sort_by=sort_by, sort_order=sort_order)
    rows = db.scalars(data_stmt.offset(effective_offset).limit(limit)).all()

    return LeadListResponse(
        items=[LeadRead.model_validate(row) for row in rows],
        total=total,
        limit=limit,
        offset=effective_offset,
    )


def _parse_optional_datetime(raw: str | None) -> datetime | None:
    if not raw or not raw.strip():
        return None
    try:
        return datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
    except ValueError:
        return None


@router.post(
    "/import",
    response_model=PipelineResult,
    summary="Import leads from CSV file or JSON array through the discovery pipeline",
    openapi_extra=_IMPORT_OPENAPI_EXTRA,
)
async def import_leads(
    request: Request,
    db: Session = Depends(get_db),
) -> PipelineResult:
    """Ingest manual LinkedIn (or other platform) leads via CSV upload or JSON payload."""
    content_type = (request.headers.get("content-type") or "").lower()
    raw_posts: list[RawPost] = []
    default_platform = Platform.LINKEDIN

    if "multipart/form-data" in content_type:
        form = await request.form()
        platform_raw = str(form.get("platform") or Platform.LINKEDIN.value).strip().upper()
        try:
            default_platform = Platform(platform_raw)
        except ValueError as exc:
            raise AppError(f"Unsupported platform '{platform_raw}'", status_code=422, code="validation_error") from exc

        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            raise AppError("CSV file field 'file' is required", status_code=422, code="validation_error")

        raw_bytes = await upload.read()
        csv_text = raw_bytes.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(csv_text))
        for row in reader:
            normalized_row = {str(k).strip().lower(): (v or "").strip() for k, v in row.items() if k}
            url = normalized_row.get("url") or normalized_row.get("source_url") or normalized_row.get("post_url") or ""
            text = normalized_row.get("text") or normalized_row.get("post_text") or ""
            if not url or not text:
                continue
            row_platform_raw = (normalized_row.get("platform") or default_platform.value).upper()
            row_platform = Platform(row_platform_raw) if row_platform_raw in {p.value for p in Platform} else default_platform
            raw_posts.append(
                RawPost(
                    platform=row_platform,
                    url=url,
                    author_name=normalized_row.get("author_name") or normalized_row.get("name") or None,
                    author_handle=normalized_row.get("author_handle") or None,
                    text=text,
                    posted_at=_parse_optional_datetime(
                        normalized_row.get("posted_at") or normalized_row.get("date_posted")
                    ),
                    metadata={"source": "manual_csv_import"},
                )
            )
        if not raw_posts:
            raise AppError("No valid rows with url and text found in CSV file", status_code=422, code="validation_error")
    else:
        try:
            payload_raw: Any = await request.json()
        except Exception as exc:
            raise AppError("Invalid JSON payload", status_code=422, code="validation_error") from exc

        try:
            if isinstance(payload_raw, list):
                parsed_items = [LeadImportItem.model_validate(item) for item in payload_raw]
                req_obj = LeadImportRequest(platform=Platform.LINKEDIN, items=parsed_items)
            else:
                req_obj = LeadImportRequest.model_validate(payload_raw)
        except ValidationError as exc:
            raise RequestValidationError(exc.errors()) from exc

        default_platform = req_obj.platform
        for item in req_obj.items:
            raw_posts.append(
                RawPost(
                    platform=item.platform or default_platform,
                    url=item.url,
                    author_name=item.author_name,
                    author_handle=item.author_handle,
                    text=item.text,
                    posted_at=item.posted_at,
                    metadata={"source": "manual_json_import"},
                )
            )

    return await process_raw_posts(raw_posts, default_platform, db=db, enforce_window=False)


@router.get("/{lead_id}", response_model=LeadRead, summary="Get a single lead by ID")
def get_lead(lead_id: int, db: Session = Depends(get_db)) -> Lead:
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise NotFoundError(f"Lead {lead_id} not found")
    return lead


@router.patch("/{lead_id}", response_model=LeadRead, summary="Update lead status, notes, or score")
def update_lead(
    lead_id: int,
    payload: LeadUpdate = Body(...),
    db: Session = Depends(get_db),
) -> Lead:
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise NotFoundError(f"Lead {lead_id} not found")

    if payload.status is not None:
        lead.status = payload.status.value
    if payload.notes is not None:
        lead.notes = payload.notes
    if payload.score is not None:
        lead.score = payload.score.value

    db.commit()
    db.refresh(lead)
    return lead


@router.delete("/{lead_id}", status_code=status.HTTP_204_NO_CONTENT, summary="Delete a lead")
def delete_lead(lead_id: int, db: Session = Depends(get_db)) -> Response:
    lead = db.get(Lead, lead_id)
    if lead is None:
        raise NotFoundError(f"Lead {lead_id} not found")
    db.delete(lead)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
