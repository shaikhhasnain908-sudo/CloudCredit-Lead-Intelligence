"""API tests for leads filtering/CRUD/import, stats, settings, crawler endpoints, and CSV/XLSX export."""

import csv
from datetime import datetime, timedelta, timezone
import io
import os

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.db.session import get_session_factory
from app.models.enums import CloudProvider, LeadScore, LeadStatus, Platform
from app.models.lead import Lead
from app.services.dedupe import compute_content_hash
from app.services.exporter import EXPORT_COLUMNS


def _admin_headers(client: TestClient) -> dict[str, str]:
    res = client.post(
        "/auth/login",
        json={"email": os.environ["ADMIN_EMAIL"], "password": os.environ["ADMIN_PASSWORD"]},
    )
    assert res.status_code == 200
    return {"Authorization": f"Bearer {res.json()['access_token']}"}


def _seed_sample_leads() -> None:
    now = datetime.now(timezone.utc)
    session_factory = get_session_factory()
    samples = [
        Lead(
            platform=Platform.REDDIT.value,
            source_url="https://reddit.com/r/aws/comments/s1",
            content_hash=compute_content_hash("REDDIT", "Need $25k AWS credits for GPU training ASAP."),
            author_name="Alice Vance",
            author_handle="u/alicev",
            company="TensorOps",
            post_text="Need $25k AWS credits for GPU training ASAP.",
            post_summary="TensorOps needs $25k AWS credits for GPU training.",
            requirement="Needs $25k AWS credits",
            cloud_provider="AWS,GCP",
            cloud_providers=[CloudProvider.AWS.value, CloudProvider.GCP.value],
            score=LeadScore.HOT.value,
            score_reason="Urgent GPU spend",
            confidence=95,
            keyword_matched="AWS credits",
            status=LeadStatus.NEW.value,
            date_posted=now - timedelta(days=1),
            date_found=now,
        ),
        Lead(
            platform=Platform.QUORA.value,
            source_url="https://quora.com/How-to-get-Azure-credits-s2",
            content_hash=compute_content_hash("QUORA", "How to apply for Microsoft for Startups Azure credits?"),
            author_name=None,
            author_handle=None,
            company=None,
            post_text="How to apply for Microsoft for Startups Azure credits?",
            post_summary="Question on applying for Azure startup credits.",
            requirement="Azure credit eligibility inquiry",
            cloud_provider="AZURE",
            cloud_providers=[CloudProvider.AZURE.value],
            score=LeadScore.WARM.value,
            score_reason="Genuine inquiry without deadline",
            confidence=79,
            keyword_matched="Azure credits",
            status=LeadStatus.CONTACTED.value,
            date_posted=now - timedelta(days=5),
            date_found=now - timedelta(days=5),
        ),
        Lead(
            platform=Platform.LINKEDIN.value,
            source_url="https://linkedin.com/posts/s3",
            content_hash=compute_content_hash("LINKEDIN", "Curious in general about GCP credits for side projects."),
            author_name="Bob Martin",
            author_handle="bob-martin",
            company="SideLab",
            post_text="Curious in general about GCP credits for side projects.",
            post_summary="General curiosity about GCP credits.",
            requirement="Exploratory GCP credits info",
            cloud_provider="GCP",
            cloud_providers=[CloudProvider.GCP.value],
            score=LeadScore.COLD.value,
            score_reason="Older exploratory post",
            confidence=60,
            keyword_matched="GCP credits",
            status=LeadStatus.QUALIFIED.value,
            date_posted=now - timedelta(days=40),
            date_found=now - timedelta(days=40),
        ),
    ]
    with session_factory() as db:
        db.add_all(samples)
        db.commit()


def test_leads_filtering_pagination_sorting_and_crud(client: TestClient) -> None:
    _seed_sample_leads()
    headers = _admin_headers(client)
    now = datetime.now(timezone.utc)

    # All leads sorted by score desc (HOT -> WARM -> COLD)
    all_res = client.get("/leads?sort_by=score&sort_order=desc", headers=headers)
    assert all_res.status_code == 200
    data = all_res.json()
    assert data["total"] == 3
    assert [item["score"] for item in data["items"]] == ["HOT", "WARM", "COLD"]

    # Pagination
    page2 = client.get("/leads?limit=2&page=2", headers=headers)
    assert page2.status_code == 200
    assert len(page2.json()["items"]) == 1

    # Individual filters
    assert client.get("/leads?platform=QUORA", headers=headers).json()["total"] == 1
    assert client.get("/leads?score=HOT", headers=headers).json()["total"] == 1
    assert client.get("/leads?status=QUALIFIED", headers=headers).json()["total"] == 1
    assert client.get("/leads?keyword=Azure", headers=headers).json()["total"] == 1
    assert client.get("/leads?q=TensorOps", headers=headers).json()["total"] == 1
    # Multi-cloud GCP matches both Alice (AWS,GCP) and Bob (GCP)
    assert client.get("/leads?cloud_provider=GCP", headers=headers).json()["total"] == 2

    # Date range filter (last 10 days -> excludes 40d-old Bob)
    date_from = (now - timedelta(days=10)).date().isoformat()
    date_to = now.date().isoformat()
    date_res = client.get(
        f"/leads?date_from={date_from}&date_to={date_to}&cloud_provider=GCP",
        headers=headers,
    )
    assert date_res.status_code == 200
    assert date_res.json()["total"] == 1
    lead_id = date_res.json()["items"][0]["id"]

    # GET / PATCH / DELETE /leads/{id}
    assert client.get(f"/leads/{lead_id}", headers=headers).status_code == 200
    patch_res = client.patch(
        f"/leads/{lead_id}",
        headers=headers,
        json={"status": "QUALIFIED", "notes": "Reached out via Reddit DM"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["status"] == "QUALIFIED"
    assert patch_res.json()["notes"] == "Reached out via Reddit DM"

    assert client.delete(f"/leads/{lead_id}", headers=headers).status_code == 204
    assert client.get(f"/leads/{lead_id}", headers=headers).status_code == 404


def test_leads_import_json_and_csv(client: TestClient) -> None:
    headers = _admin_headers(client)

    json_res = client.post(
        "/leads/import",
        headers=headers,
        json={
            "platform": "LINKEDIN",
            "items": [
                {
                    "url": "https://www.linkedin.com/posts/manual-1",
                    "author_name": "Elena Foster",
                    "text": "Our startup is running out of credits on AWS and needs AWS Activate ASAP!",
                },
                {
                    "url": "https://www.linkedin.com/posts/manual-noise",
                    "text": "Happy Friday everyone!",
                },
            ],
        },
    )
    assert json_res.status_code == 200
    assert json_res.json()["fetched"] == 2
    assert json_res.json()["created"] == 1
    assert json_res.json()["filtered_out"] == 1

    csv_content = (
        "url,author_name,text\n"
        "https://www.linkedin.com/posts/manual-1,Elena Foster,Our startup is running out of credits on AWS and needs AWS Activate ASAP!\n"
        "https://www.linkedin.com/posts/manual-csv-2,Sam Patel,Looking for Google Cloud credits for our seed AI startup.\n"
    )
    csv_res = client.post(
        "/leads/import",
        headers=headers,
        data={"platform": "LINKEDIN"},
        files={"file": ("linkedin_leads.csv", csv_content.encode("utf-8"), "text/csv")},
    )
    assert csv_res.status_code == 200
    assert csv_res.json()["fetched"] == 2
    assert csv_res.json()["duplicates"] == 1
    assert csv_res.json()["created"] == 1


def test_stats_and_filtered_csv_xlsx_exports(client: TestClient) -> None:
    _seed_sample_leads()
    headers = _admin_headers(client)

    # Trigger a run so last_run is populated in stats
    client.post("/crawler/run", headers=headers, json={"platforms": ["REDDIT"]})

    stats_res = client.get("/stats", headers=headers)
    assert stats_res.status_code == 200
    stats = stats_res.json()
    assert stats["total_leads"] >= 3
    assert stats["hot_leads"] >= 1
    assert stats["by_cloud_provider"]["AWS"] >= 1
    assert len(stats["trend_by_day"]) >= 1
    assert len(stats["top_keywords"]) >= 1
    assert stats["last_run"] is not None

    # Filtered stats
    filtered_stats = client.get("/stats?platform=QUORA&score=WARM", headers=headers).json()
    assert filtered_stats["total_leads"] == 1
    assert filtered_stats["warm_leads"] == 1
    assert filtered_stats["hot_leads"] == 0

    # Filtered CSV export (only QUORA WARM)
    csv_res = client.get("/export?format=csv&platform=QUORA&score=WARM", headers=headers)
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    rows = list(csv.DictReader(io.StringIO(csv_res.text)))
    assert list(rows[0].keys()) == list(EXPORT_COLUMNS)
    assert len(rows) == 1
    assert rows[0]["Platform"] == "QUORA"
    assert rows[0]["Score"] == "WARM"

    # Filtered XLSX export (HOT + WARM + COLD check across seeded rows)
    xlsx_res = client.get("/export?format=xlsx&cloud_provider=GCP", headers=headers)
    assert xlsx_res.status_code == 200
    assert (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        in xlsx_res.headers["content-type"]
    )
    wb = load_workbook(io.BytesIO(xlsx_res.content))
    ws = wb["Leads"]
    headers_row = [ws.cell(row=1, column=i).value for i in range(1, len(EXPORT_COLUMNS) + 1)]
    assert headers_row == list(EXPORT_COLUMNS)
    assert ws.freeze_panes == "A2"
    assert ws.auto_filter.ref is not None
    assert ws.max_row >= 3  # header + at least Alice (HOT, AWS,GCP) & Bob (COLD, GCP)

    score_col_idx = EXPORT_COLUMNS.index("Score") + 1
    score_colors = {
        ws.cell(row=r, column=score_col_idx).value: ws.cell(row=r, column=score_col_idx).fill.start_color.rgb
        for r in range(2, ws.max_row + 1)
    }
    assert score_colors["HOT"].endswith("FEE2E2")
    assert score_colors["COLD"].endswith("DBEAFE")


def test_crawler_endpoints_require_jwt(client: TestClient) -> None:
    assert client.get("/leads").status_code == 401
    assert client.get("/stats").status_code == 401
    assert client.get("/settings/crawler").status_code == 401
    assert client.post("/crawler/run").status_code == 401
    assert client.get("/crawler/runs").status_code == 401
    assert client.get("/crawler/status").status_code == 401
    assert client.get("/export?format=csv").status_code == 401
