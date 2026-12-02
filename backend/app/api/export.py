"""Lead export router supporting filtered CSV and formatted Excel (.xlsx) downloads."""

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_admin
from app.db.session import get_db
from app.models.lead import Lead
from app.services.exporter import LeadExporter, leads_to_export_rows
from app.services.lead_queries import (
    LeadFilterParams,
    apply_lead_filters,
    apply_lead_sorting,
    get_lead_filter_params,
)

router = APIRouter(
    prefix="/export",
    tags=["Export"],
    dependencies=[Depends(get_current_admin)],
)


@router.get("", summary="Export filtered leads as CSV or formatted Excel (.xlsx)")
def export_leads(
    format: Literal["csv", "xlsx"] = Query(default="csv", description="Export file format: csv or xlsx"),
    sort_by: str = Query(default="date_found"),
    sort_order: str = Query(default="desc", pattern="^(?i)(asc|desc)$"),
    filters: LeadFilterParams = Depends(get_lead_filter_params),
    db: Session = Depends(get_db),
) -> Response:
    stmt = apply_lead_filters(select(Lead), filters)
    stmt = apply_lead_sorting(stmt, sort_by=sort_by, sort_order=sort_order)
    leads = list(db.scalars(stmt).all())

    rows = leads_to_export_rows(leads)
    exporter = LeadExporter()
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    if format == "xlsx":
        content = exporter.to_excel_bytes(rows)
        media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        filename = f"cloudcredit_leads_{timestamp}.xlsx"
    else:
        content = exporter.to_csv_bytes(rows)
        media_type = "text/csv; charset=utf-8"
        filename = f"cloudcredit_leads_{timestamp}.csv"

    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
