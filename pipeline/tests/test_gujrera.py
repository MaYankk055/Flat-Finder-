import pytest

import gujrera


def test_imports_only_ahmedabad_gandhinagar_and_keeps_source():
    payload = {"data": {"gujrera": [
        {"projectRegId": 10, "projectName": "Ahmedabad Homes", "promotorName": "Builder A",
         "registrationNo": "PR/GJ/AHMEDABAD/AUDA/123", "projectType": "Residential/Group Housing",
         "status": "APPROVED", "distName": "Ahmedabad", "lastUpdatedOn": "2026-01-02"},
        {"projectRegId": 11, "projectName": "Gandhinagar Homes",
         "registrationNo": "PR/GJ/GANDHINAGAR/GUDA/456", "distName": "Gandhinagar"},
        {"projectRegId": 12, "projectName": "Surat Homes",
         "registrationNo": "PR/GJ/SURAT/789", "distName": "Surat"},
    ]}}
    source_url = "https://gujrera.gujarat.gov.in/project_reg/public/registry"

    result = gujrera.parse_registry(payload, source_url)

    assert [p["name"] for p in result["projects"]] == ["Ahmedabad Homes", "Gandhinagar Homes"]
    assert result["projects"][0]["source_url"] == source_url
    assert gujrera.rera_key("PR/GJ/AHMEDABAD/AUDA/123") == "PRGJAHMEDABADAUDA123"


def test_rejects_non_official_source_and_invalid_payload():
    with pytest.raises(ValueError, match="source URL"):
        gujrera.parse_registry({"data": {"gujrera": []}}, "https://example.com/registry")
    with pytest.raises(ValueError, match="data.gujrera"):
        gujrera.parse_registry({}, "https://gujrera.gujarat.gov.in/")
