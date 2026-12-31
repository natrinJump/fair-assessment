"""Creating profiles must also work in a database of an earlier version."""
import json
import os

import pytest
from fastapi.testclient import TestClient
from sqlmodel import SQLModel, create_engine

import app.db as db
import app.main as main
from app.services import profile_service


@pytest.fixture
def client(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path}/test.db")
    monkeypatch.setattr(db, "engine", engine)
    monkeypatch.setattr(profile_service, "engine", engine)
    SQLModel.metadata.create_all(engine)
    profile_service.seed_profiles()
    # The column that an earlier version left behind
    with engine.begin() as connection:
        connection.exec_driver_sql(
            "ALTER TABLE profiledb ADD COLUMN r1_3_cap_at_partial "
            "BOOLEAN NOT NULL DEFAULT 0")
    before = profile_service.get_all_profiles()
    assert db.remove_old_columns(engine) == ["r1_3_cap_at_partial"]
    assert db.remove_old_columns(engine) == []
    assert profile_service.get_all_profiles() == before
    return TestClient(main.app)      # without startup: keeps the test database


def test_old_database_accepts_new_profiles(client):
    with open(os.path.join("profiles", "agriculture.json"),
              encoding="utf-8") as f:
        profile = json.load(f)
    profile.update(name="AI Profile 1", domain="ai_profile_1")
    response = client.post("/profiles", json=profile)
    assert response.status_code == 200, response.text
    assert response.json()["required_vocabulary"] == "AGROVOC"
    names = [p["name"] for p in client.get("/profiles").json()]
    assert "AI Profile 1" in names and len(names) == 8


def test_new_profile_can_be_edited_and_deleted(client):
    profile = {"name": "Mine", "domain": "mine", "accepted_formats": ["csv"]}
    assert client.post("/profiles", json=profile).status_code == 200
    assert client.put("/profiles/Mine",
                      json={"accepted_formats": ["xml"]}).status_code == 200
    assert client.get("/profiles/Mine").json()["accepted_formats"] == ["xml"]
    assert client.delete("/profiles/Mine").status_code == 200
    assert client.get("/profiles/Mine").status_code == 404
