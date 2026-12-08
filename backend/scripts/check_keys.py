"""CLI diagnostic verifying configured Reddit, SerpAPI, and LLM API keys via tiny real requests.

Usage:
    cd backend
    python -m scripts.check_keys
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
import sys

# Ensure backend package root is importable regardless of cwd
_BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from app.services.key_checker import run_all_key_checks


async def _main() -> int:
    os.environ.setdefault("APP_ENV", "development")
    report = await run_all_key_checks()
    print(f"API Key Verification @ {report['checked_at']} (DEMO_MODE={report['demo_mode']})")
    print("-" * 78)
    for item in report["results"]:
        mode_tag = f" [mode={item['active_mode']}]" if item.get("active_mode") else ""
        print(f"[{item['status']:4s}] {item['service']:<16s} | {item['reason']}{mode_tag} ({item['detail']})")
    print("-" * 78)
    return 0 if report["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
