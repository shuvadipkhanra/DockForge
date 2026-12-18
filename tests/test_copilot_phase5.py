from fastapi.testclient import TestClient

from backend.api import copilot as copilot_mod
from backend.main import app


def test_scientific_system_prompt_grounds_consensus_and_prolif_context():
    prompt = copilot_mod.build_scientific_system_prompt(
        {
            "project_name": "4JX9 Multi-Engine Benchmark",
            "engines": ["gnina", "vina"],
            "pose_count": 18,
            "consensus_recommended": {
                "compound": "4jx9_lig",
                "engine": "gnina",
                "record": 1,
                "file": "docked-gnina.sdf",
                "tier": 1,
                "tier_label": "High Confidence — Consensus Validated",
                "affinity": -6.4,
                "cnn_score": 0.92,
                "partner_rmsd": 0.85,
                "rrf_score": 0.2857,
            },
            "prolif_summary": {
                "ligand": "docked-gnina.sdf",
                "pose_index": 1,
                "total_interactions": 5,
                "residues": ["ASP112 (HBDonor)", "PHE145 (Hydrophobic)"],
            },
        }
    )
    assert "4JX9 Multi-Engine Benchmark" in prompt
    assert "Tier 1" in prompt
    assert "Cross-Engine RMSD=0.85 A" in prompt
    assert "ASP112 (HBDonor)" in prompt


def test_copilot_status_reports_local_ollama_models(monkeypatch):
    def fake_http_json(url, payload=None, headers=None, timeout=45.0):
        assert url.endswith("/api/tags")
        return {"models": [{"name": "llama3.1:latest"}, {"name": "qwen2.5:7b"}]}

    monkeypatch.setattr(copilot_mod, "_http_json", fake_http_json)
    client = TestClient(app, base_url="http://127.0.0.1:8505")
    resp = client.get("/api/v1/copilot/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ollama_reachable"] is True
    assert "llama3.1:latest" in body["ollama_models"]
    assert {p["id"] for p in body["providers"]} == {"ollama", "openai_compat", "gemini"}


def test_copilot_chat_routes_ollama_openai_and_gemini(monkeypatch):
    calls = []

    def fake_http_json(url, payload=None, headers=None, timeout=45.0):
        calls.append((url, payload, headers))
        if url.endswith("/api/chat"):
            return {"message": {"content": "Ollama consensus analysis: Tier 1 pose is strongly supported."}}
        if url.endswith("/chat/completions"):
            return {"choices": [{"message": {"content": "OpenAI analysis: RMSD 0.85 A confirms convergence."}}]}
        if ":generateContent" in url:
            return {"candidates": [{"content": {"parts": [{"text": "Gemini analysis: ASP112 hydrogen bond is key."}]}}]}
        raise AssertionError(f"Unexpected URL: {url}")

    monkeypatch.setattr(copilot_mod, "_http_json", fake_http_json)
    client = TestClient(app, base_url="http://127.0.0.1:8505")
    hdrs = {"X-Studio-Request": "review-project"}
    ctx = {"project_name": "4JX9", "engines": ["gnina", "vina"], "pose_count": 10}

    # 1. Local Ollama
    r1 = client.post(
        "/api/v1/copilot/chat",
        headers=hdrs,
        json={"provider": "ollama", "model": "llama3.1", "messages": [{"role": "user", "content": "Interpret top pose"}], "context": ctx},
    )
    assert r1.status_code == 200
    assert "Tier 1" in r1.json()["reply"]

    # 2. OpenAI-compatible
    r2 = client.post(
        "/api/v1/copilot/chat",
        headers=hdrs,
        json={"provider": "openai_compat", "model": "gpt-4o-mini", "api_key": "sk-test", "messages": [{"role": "user", "content": "Compare engines"}], "context": ctx},
    )
    assert r2.status_code == 200
    assert "RMSD 0.85 A" in r2.json()["reply"]
    assert calls[-1][2]["Authorization"] == "Bearer sk-test"

    # 3. Gemini
    r3 = client.post(
        "/api/v1/copilot/chat",
        headers=hdrs,
        json={"provider": "gemini", "model": "gemini-2.5-flash", "api_key": "AIza-test", "messages": [{"role": "user", "content": "Explain contacts"}], "context": ctx},
    )
    assert r3.status_code == 200
    assert "ASP112" in r3.json()["reply"]


def test_copilot_chat_rejects_missing_gemini_key_and_bad_scheme():
    client = TestClient(app, base_url="http://127.0.0.1:8505")
    hdrs = {"X-Studio-Request": "review-project"}

    r_no_key = client.post(
        "/api/v1/copilot/chat",
        headers=hdrs,
        json={"provider": "gemini", "messages": [{"role": "user", "content": "Hi"}]},
    )
    assert r_no_key.status_code == 400

    r_bad_url = client.post(
        "/api/v1/copilot/chat",
        headers=hdrs,
        json={"provider": "ollama", "base_url": "file:///etc/passwd", "messages": [{"role": "user", "content": "Hi"}]},
    )
    assert r_bad_url.status_code == 400
