"""Tests for the FIP Turtle export and for reading DOI records and landing pages."""
import json
import os
import re

from fastapi.testclient import TestClient

import app.main as main

client = TestClient(main.app)

CONFIG = re.compile(
    r'<' + re.escape(main.PROFAIR_CONFIG) + r'>\s+("(?:[^"\\]|\\.)*")')


def load(name: str) -> dict:
    with open(os.path.join("profiles", name), encoding="utf-8") as f:
        return json.load(f)


def test_export_contains_the_complete_profile():
    for name in os.listdir("profiles"):
        profile = load(name)
        text = main.generate_turtle(profile)
        config = json.loads(json.loads(CONFIG.search(text).group(1)))
        assert config == profile, name


def test_export_of_a_past_run_uses_the_snapshot():
    snapshot = load("life_sciences.json")
    snapshot["required_vocabulary"] = "Darwin Core"
    response = client.post("/export/turtle", json=snapshot)
    assert response.status_code == 200
    assert "Required vocabulary: Darwin Core" in response.text


def test_export_needs_a_named_profile():
    assert client.post("/export/turtle", json={}).status_code == 400


def test_domain_fields_are_read_from_a_doi_record():
    raw = {"source": "datacite", "data": {"data": {"attributes": {
        "titles": [{"title": "Fish survey"}],
        "subjects": [{"subject": "species: Gadus morhua"}],
    }}}}
    metadata = main.normalize_by_source(raw, "10.1234/x", ["organism"])
    assert metadata.custom["organism"] == "species: Gadus morhua"


def test_vocabularies_in_json_ld_must_start_a_word():
    from app.services.normalizer import extract_jsonld_extras
    extras = extract_jsonld_extras({
        "@context": "http://schema.org",
        "description": "Additional interviews about a mesh of towns",
    })
    assert extras["_jsonld_vocabularies"] == "schema.org"
    extras = extract_jsonld_extras({"keywords": "DDI, survey"})
    assert "ddi" in extras["_jsonld_vocabularies"]


def zenodo_like_record():
    return main.normalize_by_source({
        "source": "datacite",
        "data": {"data": {"attributes": {"titles": [{"title": "T"}]}}},
        "jsonld": {"@context": "http://schema.org", "@type": "Dataset"},
    }, "10.1234/x")


def test_schema_org_counts_for_fairchecker_but_not_for_fuji():
    from app.models.profile import Profile
    from app.services.evaluator import check_i2
    record = zenodo_like_record()
    result = check_i2(record, Profile(**load("fairchecker_equivalent.json")))
    assert result.status == "pass"
    result = check_i2(record, Profile(**load("fuji_equivalent.json")))
    assert result.status == "fail"
    assert "schema.org" in result.evidence


class FakePage:
    headers = {"content-type": "text/turtle"}
    text = ""
    url = "https://example.org"

    def __init__(self, status_code):
        self.status_code = status_code


def fake_requests(monkeypatch, status_codes):
    import requests
    import app.services.evaluator as evaluator
    evaluator._PAGE_CACHE.clear()
    monkeypatch.setattr(evaluator.time, "sleep", lambda seconds: None)
    pages = iter(status_codes)
    monkeypatch.setattr(requests, "get",
                        lambda *a, **k: FakePage(next(pages)))
    return evaluator


def test_busy_landing_page_is_tried_again(monkeypatch):
    evaluator = fake_requests(monkeypatch, [429, 200])
    formats, _ = evaluator.fetch_landing_page_formats("https://example.org/a")
    assert formats
    # the second look uses the stored page: no third request is available
    assert evaluator.fetch_landing_page_formats(
        "https://example.org/a")[0] == formats


def test_unreachable_landing_page_is_reported(monkeypatch):
    evaluator = fake_requests(monkeypatch, [429, 429, 503])
    formats, note = evaluator.fetch_landing_page_formats(
        "https://example.org/b")
    assert formats == []
    assert "could not be checked" in note


def test_i1_uses_json_ld_when_landing_page_is_busy(monkeypatch):
    from app.models.profile import Profile
    evaluator = fake_requests(monkeypatch, [429, 429, 429])
    result = evaluator.check_i1(zenodo_like_record(),
                                Profile(**load("fuji_equivalent.json")))
    assert result.status == "pass"
