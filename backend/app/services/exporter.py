"""CSV and formatted Excel (.xlsx) export service for discovered leads."""

from collections.abc import Sequence
from datetime import datetime
from io import BytesIO
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
import pandas as pd

from app.models.lead import Lead

EXPORT_COLUMNS: tuple[str, ...] = (
    "Platform",
    "Name",
    "Company",
    "Requirement",
    "Post Summary",
    "Post URL",
    "Cloud Provider",
    "Score",
    "Score Reason",
    "Keyword",
    "Status",
    "Date Posted",
    "Date Found",
)

_SCORE_STYLES: dict[str, tuple[str, str]] = {
    "HOT": ("FEE2E2", "B91C1C"),
    "WARM": ("FEF3C7", "B45309"),
    "COLD": ("DBEAFE", "1D4ED8"),
}

_DEFAULT_COL_WIDTHS: dict[str, int] = {
    "Platform": 13,
    "Name": 22,
    "Company": 22,
    "Requirement": 42,
    "Post Summary": 46,
    "Post URL": 38,
    "Cloud Provider": 16,
    "Score": 12,
    "Score Reason": 38,
    "Keyword": 24,
    "Status": 14,
    "Date Posted": 20,
    "Date Found": 20,
}

_WRAP_COLUMNS = frozenset({"Requirement", "Post Summary", "Score Reason"})


def _fmt_dt(dt: datetime | None) -> str:
    if dt is None:
        return ""
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def leads_to_export_rows(leads: Sequence[Lead]) -> list[dict[str, Any]]:
    """Transform Lead ORM rows into exact export dictionaries."""
    rows: list[dict[str, Any]] = []
    for lead in leads:
        rows.append(
            {
                "Platform": lead.platform,
                "Name": lead.author_name or lead.author_handle or "",
                "Company": lead.company or "",
                "Requirement": lead.requirement or "",
                "Post Summary": lead.post_summary or "",
                "Post URL": lead.source_url,
                "Cloud Provider": lead.cloud_provider,
                "Score": lead.score,
                "Score Reason": lead.score_reason or "",
                "Keyword": lead.keyword_matched or "",
                "Status": lead.status,
                "Date Posted": _fmt_dt(lead.date_posted),
                "Date Found": _fmt_dt(lead.date_found),
            }
        )
    return rows


class LeadExporter:
    """Exports filtered lead records to CSV or formatted Excel (.xlsx) workbooks."""

    def to_csv_bytes(self, rows: list[dict[str, Any]]) -> bytes:
        df = pd.DataFrame(rows, columns=list(EXPORT_COLUMNS))
        return df.to_csv(index=False).encode("utf-8")

    def to_excel_bytes(self, rows: list[dict[str, Any]]) -> bytes:
        wb = Workbook()
        ws = wb.active
        ws.title = "Leads"

        header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
        header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
        thin_border = Border(
            left=Side(style="thin", color="E2E8F0"),
            right=Side(style="thin", color="E2E8F0"),
            top=Side(style="thin", color="E2E8F0"),
            bottom=Side(style="thin", color="E2E8F0"),
        )

        # Header row
        ws.append(list(EXPORT_COLUMNS))
        ws.row_dimensions[1].height = 24
        for col_idx in range(1, len(EXPORT_COLUMNS) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="left", vertical="center")
            cell.border = thin_border

        score_col_idx = EXPORT_COLUMNS.index("Score") + 1

        # Data rows
        for row_idx, row_dict in enumerate(rows, start=2):
            values = [row_dict.get(col, "") for col in EXPORT_COLUMNS]
            ws.append(values)
            for col_idx, col_name in enumerate(EXPORT_COLUMNS, start=1):
                cell = ws.cell(row=row_idx, column=col_idx)
                cell.border = thin_border
                wrap = col_name in _WRAP_COLUMNS
                cell.alignment = Alignment(
                    horizontal="center" if col_idx == score_col_idx else "left",
                    vertical="top",
                    wrap_text=wrap,
                )
                if col_idx == score_col_idx:
                    score_val = str(cell.value or "").upper()
                    if score_val in _SCORE_STYLES:
                        bg_hex, fg_hex = _SCORE_STYLES[score_val]
                        cell.fill = PatternFill(
                            start_color=bg_hex, end_color=bg_hex, fill_type="solid"
                        )
                        cell.font = Font(name="Calibri", size=11, bold=True, color=fg_hex)

        # Sensible column widths
        for col_idx, col_name in enumerate(EXPORT_COLUMNS, start=1):
            col_letter = get_column_letter(col_idx)
            base_width = _DEFAULT_COL_WIDTHS.get(col_name, 18)
            max_content = max(
                [len(col_name)] + [len(str(r.get(col_name, ""))) for r in rows[:200]]
            )
            ws.column_dimensions[col_letter].width = max(
                base_width, min(52, max_content + 3)
            )

        # Frozen header row and auto-filter
        ws.freeze_panes = "A2"
        last_col_letter = get_column_letter(len(EXPORT_COLUMNS))
        ws.auto_filter.ref = f"A1:{last_col_letter}{max(1, ws.max_row)}"

        buffer = BytesIO()
        wb.save(buffer)
        return buffer.getvalue()
