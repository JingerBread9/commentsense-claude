from fastapi.testclient import TestClient

from claimcheck import pipeline, server


def test_check_strips_documents(monkeypatch, tmp_path):
    fake = {
        "comment": "x", "model": "m", "use_citations": True, "usage": {}, "seconds": 1,
        "claims": [{"claim": "c", "verdict": "SUPPORTED", "evidence": [], "documents": [{"chunks": ["big"]}]}],
    }
    monkeypatch.setattr(pipeline, "run", lambda comment, use_citations=True: dict(fake))
    monkeypatch.setattr(pipeline, "save", lambda out: tmp_path / "r.json")
    r = TestClient(server.app).post("/check", json={"comment": "x"})
    assert r.status_code == 200
    assert "documents" not in r.json()["claims"][0]


def test_api_error_becomes_502(monkeypatch):
    def boom(comment, use_citations=True):
        raise RuntimeError("bad key")

    monkeypatch.setattr(pipeline, "run", boom)
    r = TestClient(server.app).post("/check", json={"comment": "x"})
    assert r.status_code == 502 and "bad key" in r.json()["detail"]


def test_empty_comment_rejected():
    assert TestClient(server.app).post("/check", json={"comment": ""}).status_code == 422
