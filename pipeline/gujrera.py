"""Import public GujRERA registry JSON without fetching or redistributing personal data."""
import argparse
import json
import pathlib
import re
from urllib.parse import urlparse

ROOT = pathlib.Path(__file__).parent
DEFAULT_OUTPUT = ROOT.parent / "data" / "verified" / "ahmedabad-gandhinagar-gujrera.json"
OFFICIAL_HOST = "gujrera.gujarat.gov.in"


def rera_key(value):
    return re.sub(r"[^A-Z0-9]", "", str(value or "").upper())


def parse_registry(payload, source_url):
    parsed = urlparse(source_url)
    if parsed.scheme != "https" or parsed.hostname != OFFICIAL_HOST:
        raise ValueError(f"source URL must be on https://{OFFICIAL_HOST}")

    rows = (payload.get("data") or {}).get("gujrera")
    if not isinstance(rows, list):
        raise ValueError("expected GujRERA response data.gujrera to be a list")

    projects = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        registration = row.get("registrationNo")
        region = " ".join((str(row.get("distName") or ""), str(registration or ""))).upper()
        if not any(place in region for place in ("AHMEDABAD", "GANDHINAGAR")):
            continue
        if not row.get("projectName") or not registration:
            continue
        projects.append({
            "id": str(row.get("projectRegId") or row.get("projectId") or registration),
            "name": row["projectName"].strip(),
            "developer": row.get("promotorName"),
            "rera_id": registration,
            "project_type": row.get("projectType"),
            "status": row.get("status") or row.get("projectStatus"),
            "district": row.get("distName"),
            "taluka": row.get("talukaName"),
            "last_updated": row.get("lastUpdatedOn"),
            "source_url": source_url,
        })
    return {
        "source": "GujRERA",
        "coverage_note": "Contains only records in the supplied response; it is not a complete registry or geospatial listing.",
        "projects": projects,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=pathlib.Path, help="saved JSON response from the official GujRERA portal")
    parser.add_argument("--source-url", required=True, help="exact https://gujrera.gujarat.gov.in/ URL for the response")
    parser.add_argument("--output", type=pathlib.Path, default=DEFAULT_OUTPUT)
    args = parser.parse_args(argv)

    catalog = parse_registry(json.loads(args.input.read_text()), args.source_url)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(catalog, indent=2) + "\n")
    print(f"imported {len(catalog['projects'])} Ahmedabad/Gandhinagar GujRERA records to {args.output}")


if __name__ == "__main__":
    main()
