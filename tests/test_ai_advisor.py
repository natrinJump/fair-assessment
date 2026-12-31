"""Tests for Ask AI. No real AI service is called: its answers are imitated."""
import copy
import json
import os
import random

import httpx
import pytest
from fastapi.testclient import TestClient

import app.main as main
from app.services import ai_advisor as ai

client = TestClient(main.app)

PROFILE = {
    "name": "Agriculture Profile", "domain": "agriculture",
    "accepted_identifiers": ["doi"],
    "required_metadata_fields": ["title", "description", "creator", "license"],
    "custom_metadata_fields": ["crop_type"],
    "accepted_formats": ["csv", "json-ld"],
    "required_vocabulary": "AGROVOC",
    "custom_vocabularies": [{"name": "AGROVOC"}],
    "min_vocab_fairness_level": "standard",
    "require_related_resources": False,
    "accepted_licenses": ["cc-by", "cc0"], "required_license": "CC-BY",
    "required_provenance_fields": ["creator", "provenance_date"],
    "community_standard": "AGRIS",
}
ANSWER = {
    "profile": "agriculture", "community": "Crop science",
    "profile_reason": "The dataset is about crop yield.",
    "other_profile": "none", "other_profile_reason": "",
    "settings": {
        "F1": {"identifiers": ["doi"], "reason": "r"},
        "F2": {"metadata_fields": ["title", "description", "creator",
                                   "license", "crop_type"], "reason": "r"},
        "I1": {"formats": ["csv", "json-ld"], "reason": "r"},
        "I2": {"vocabularies": ["AGROVOC"], "minimum_level": "standard",
               "reason": "r"},
        "I3": {"require_references": False, "reason": "r"},
        "R1_1": {"accepted_licenses": ["cc-by", "cc0"],
                 "required_license": "cc-by", "reason": "r"},
        "R1_2": {"provenance_fields": ["creator", "provenance_date"],
                 "reason": "r"},
        "R1_3": {"community_standard": "AGRIS", "reason": "r"},
    },
}
UPLOAD = {"metadata": {"title": "Crop yield", "creator": "Jane Doe",
                       "description": "Yield of maize", "keywords": ["maize"]}}


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("AI_API_KEY", "secret-key")
    for name in ("AI_MODEL", "AI_BASE_URL", "AI_DAILY_LIMIT",
                 "AI_HOURLY_LIMIT"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(ai, "get_profile_by_domain", lambda d: {
        **PROFILE, "domain": d,
        "name": "Agriculture Profile" if d == "agriculture" else d})
    monkeypatch.setattr(ai, "RETRY_SECONDS", 0)
    ai._requests.clear()


def provider(monkeypatch, *replies):
    """Imitates the AI service. Returns the list of requests it received."""
    replies, seen = list(replies), []

    def handle(request):
        seen.append(request)
        status, content = replies.pop(0)
        if status != 200:
            return httpx.Response(status, text="secret-key " + str(content))
        text = content if isinstance(content, str) else json.dumps(content)
        return httpx.Response(
            200, json={"model": "the-model-used",
                       "choices": [{"message": {"content": text}}]})

    real = httpx.AsyncClient
    monkeypatch.setattr(ai.httpx, "AsyncClient", lambda **kw: real(
        transport=httpx.MockTransport(handle), **kw))
    return seen


def rows(answer):
    return {r["title"]: r for r in
            ai.build_rows(answer, PROFILE)}


def test_same_settings_are_reported_as_keep():
    assert not any(r["changed"] for r in rows(ANSWER).values())


def test_changes_are_found_by_profair_itself():
    a = copy.deepcopy(ANSWER)
    a["settings"]["I1"]["formats"] = ["csv", "json-ld", "netcdf"]
    row = rows(a)["Accepted file formats"]
    assert row["changed"] and row["suggested"] == "csv, json-ld, netcdf"


def test_values_profair_does_not_know_are_removed():
    a = copy.deepcopy(ANSWER)
    a["settings"]["F1"]["identifiers"] = ["doi", "magic-id"]
    a["settings"]["I1"]["formats"] = ["unknown"]
    result = rows(a)
    assert not result["Accepted identifiers"]["changed"]
    assert not result["Accepted file formats"]["changed"]


def test_unknown_vocabulary_gets_a_warning():
    a = copy.deepcopy(ANSWER)
    a["settings"]["I2"]["vocabularies"] = ["AGROVOC", "CropWords 3000"]
    row = rows(a)["Vocabularies to check for"]
    assert row["changed"] and "CropWords 3000" in row["note"]
    assert "AGROVOC" not in row["note"]


def test_field_names_are_cleaned_and_standard_fields_stay():
    a = copy.deepcopy(ANSWER)
    a["settings"]["F2"]["metadata_fields"] = ["Growing Season!"]
    row = rows(a)["Required metadata fields"]
    assert "growing_season" in row["suggested"]
    assert "title" in row["suggested"]


def test_damaged_answers_do_not_crash():
    for settings in (None, [], {"F1": None, "I2": "x", "I3": []},
                     {"I2": {"vocabularies": "x"}}):
        assert ai.build_rows({"settings": settings}, PROFILE)


def test_full_request_for_an_uploaded_file(monkeypatch):
    seen = provider(monkeypatch, (200, ANSWER))
    response = client.post("/ai/suggest", json=UPLOAD)
    assert response.status_code == 200
    assert response.json()["profile"]["name"] == "Agriculture Profile"
    assert str(seen[0].url) == (
        "https://openrouter.ai/api/v1/chat/completions")
    assert seen[0].headers["authorization"] == "Bearer secret-key"
    sent = seen[0].content.decode()
    assert response.json()["model"] == "the-model-used"
    assert "maize" in sent and "Jane Doe" not in sent
    assert "secret-key" not in response.text


def test_doi_request_includes_the_keywords(monkeypatch):
    async def fetch(_):
        return {"source": "datacite", "jsonld": {}, "data": {"data": {
            "attributes": {
                "doi": "10.1/x", "titles": [{"title": "T"}],
                "subjects": [{"subject": "wheat",
                              "subjectScheme": "AGROVOC"}]}}}}
    monkeypatch.setattr(main, "fetch_by_doi", fetch)
    seen = provider(monkeypatch, (200, ANSWER))
    assert client.post("/ai/suggest",
                       json={"identifier": "10.1/x"}).status_code == 200
    assert "wheat (AGROVOC)" in seen[0].content.decode()


def test_text_around_the_answer_is_ignored(monkeypatch):
    seen = provider(monkeypatch, (
        200, "Here it is:\n```json\n" + json.dumps(ANSWER) + "\n```\nDone"))
    assert client.post("/ai/suggest", json=UPLOAD).status_code == 200
    assert len(seen) == 1


@pytest.mark.parametrize("first", [
    (200, "not json"), (200, {"profile": "agriculture"}), (429, ""),
    (500, ""), (400, ""), (404, "")])
def test_asks_once_more_after_a_problem(monkeypatch, first):
    seen = provider(monkeypatch, first, (200, ANSWER))
    assert client.post("/ai/suggest", json=UPLOAD).status_code == 200
    requests = [json.loads(r.content) for r in seen]
    assert len(requests) == 2
    # First three named models of two companies, then any free model
    assert len(requests[0]["models"]) == 3
    assert all(m.endswith(":free") for m in requests[0]["models"])
    assert requests[1]["model"] == "openrouter/free"
    assert "models" not in requests[1]


def test_other_providers_get_a_standard_request(monkeypatch):
    monkeypatch.setenv("AI_BASE_URL", "https://api.example.org/v1")
    monkeypatch.setenv("AI_MODEL", "their-model")
    seen = provider(monkeypatch, (429, ""), (200, ANSWER))
    assert client.post("/ai/suggest", json=UPLOAD).status_code == 200
    for request in map(lambda r: json.loads(r.content), seen):
        assert request["model"] == "their-model"
        assert "models" not in request and "reasoning" not in request


@pytest.mark.parametrize("replies", [
    [(401, "")], [(402, "")], [(404, "")] * 2, [(429, "")] * 2, [(500, "")] * 2,
    [(200, "not json")] * 2, [(200, {**ANSWER, "profile": "astrology"})]])
def test_errors_are_clear_and_hide_the_key(monkeypatch, capsys, replies):
    seen = provider(monkeypatch, *replies)
    response = client.post("/ai/suggest", json=UPLOAD)
    assert response.status_code == 503 and len(seen) == len(replies)
    assert "secret-key" not in response.text
    assert "secret-key" not in capsys.readouterr().out


def test_switched_off_without_a_key(monkeypatch):
    monkeypatch.delenv("AI_API_KEY")
    assert client.get("/ai/status").json()["enabled"] is False
    assert client.post("/ai/suggest", json=UPLOAD).status_code == 503


def test_nothing_is_sent_without_useful_metadata(monkeypatch):
    seen = provider(monkeypatch)
    response = client.post("/ai/suggest", json={"metadata": {}})
    assert response.status_code == 400 and not seen


def test_limits(monkeypatch):
    monkeypatch.setenv("AI_HOURLY_LIMIT", "1")
    provider(monkeypatch, (200, ANSWER))
    assert client.post("/ai/suggest", json=UPLOAD).status_code == 200
    assert client.post("/ai/suggest", json=UPLOAD).status_code == 429
    monkeypatch.setenv("AI_HOURLY_LIMIT", "10")
    monkeypatch.setenv("AI_DAILY_LIMIT", "1")
    assert client.post("/ai/suggest", json=UPLOAD).status_code == 429


def test_accepted_suggestions_give_a_working_profile():
    a = copy.deepcopy(ANSWER)
    a["settings"]["F2"]["metadata_fields"] += ["growing_season"]
    a["settings"]["I2"]["vocabularies"] = ["AGROVOC", "Darwin Core"]
    a["settings"]["R1_1"]["required_license"] = "none"
    profile = copy.deepcopy(PROFILE)
    for row in ai.build_rows(a, PROFILE):
        profile.update(row["apply"])
    assert profile["custom_metadata_fields"] == ["crop_type",
                                                 "growing_season"]
    assert profile["required_vocabulary"] == "AGROVOC"
    assert [v["name"] for v in profile["custom_vocabularies"]] == [
        "AGROVOC", "Darwin Core"]
    assert profile["required_license"] is None
    from app.models.metadata import CoreMetadata, NormalizedMetadata
    from app.models.profile import Profile
    from app.services.evaluator import check_i2
    metadata = NormalizedMetadata(source="t", raw_identifier="x", core=(
        CoreMetadata(title="Uses AGROVOC and Darwin Core")))
    assert check_i2(metadata, Profile(**profile)).status == "pass"


def test_unknown_names_are_not_ticked_for_the_user():
    a = copy.deepcopy(ANSWER)
    a["settings"]["I2"]["vocabularies"] = ["AGROVOC", "CropWords 3000"]
    a["settings"]["I1"]["formats"] = ["csv", "json-ld", "xml"]
    result = rows(a)
    assert result["Vocabularies to check for"]["verify"] is True
    assert result["Accepted file formats"]["verify"] is False


def test_kept_settings_change_nothing():
    assert all(r["apply"] == {} for r in rows(ANSWER).values())


def all_profiles():
    for name in sorted(os.listdir("profiles")):
        with open(os.path.join("profiles", name), encoding="utf-8") as f:
            yield json.load(f)


def test_every_profile_works_when_nothing_is_suggested():
    for profile in all_profiles():
        for settings in ({}, {"I2": {"vocabularies": [],
                                     "minimum_level": "standard"}}):
            result = ai.build_rows({"settings": settings}, profile)
            assert not any(r["changed"] for r in result
                           if r["title"] != "Minimum vocabulary FAIR level")


def test_every_profile_works_with_strange_answers():
    """Thousands of random answers, many of them wrong on purpose."""
    from app.models.metadata import CoreMetadata, NormalizedMetadata
    from app.models.profile import Profile
    from app.services.evaluator import check_f2, check_i2, check_r1_1
    rng = random.Random(1)
    metadata = NormalizedMetadata(source="t", raw_identifier="x",
                                  core=CoreMetadata(title="A title"))
    values = [None, "", "none", "doi", "csv", "AGROVOC", "Gene Ontology",
              "Made Up", "cc-by", "title", "New Field", "standard", 5, 0.5,
              True, False, [], {}, "x" * 500, "<b>text</b>", "a, b"]
    keys = ["identifiers", "metadata_fields", "formats", "vocabularies",
            "minimum_level", "require_references", "accepted_licenses",
            "required_license", "provenance_fields", "community_standard",
            "reason"]
    parts = ["F1", "F2", "I1", "I2", "I3", "R1_1", "R1_2", "R1_3"]
    for profile in all_profiles():
        for _ in range(400):
            settings = {part: {key: (rng.choice(values) if rng.random() < .4
                                     else rng.sample(values, rng.randint(0, 5)))
                               for key in keys if rng.random() < .8}
                        for part in parts if rng.random() < .9}
            accepted = copy.deepcopy(profile)
            for row in ai.build_rows({"settings": settings}, profile):
                json.dumps(row)
                assert isinstance(row["suggested"], str)
                accepted.update(row["apply"])
            new = Profile(**accepted)
            for check in (check_f2, check_i2, check_r1_1):
                assert check(metadata, new).status in (
                    "pass", "partial", "fail")


def test_generic_profile_through_the_website(monkeypatch):
    generic = next(p for p in all_profiles() if p["domain"] == "generic")
    monkeypatch.setattr(ai, "get_profile_by_domain", lambda d: generic)
    a = copy.deepcopy(ANSWER)
    a["profile"] = "generic"
    a["settings"]["I2"] = {"vocabularies": [], "minimum_level": "none",
                           "reason": ""}
    provider(monkeypatch, (200, a))
    response = client.post("/ai/suggest", json=UPLOAD)
    assert response.status_code == 200, response.text
    assert response.json()["profile"]["name"] == generic["name"]
