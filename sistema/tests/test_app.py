from fastapi.testclient import TestClient


def test_tela_e_versoes(tmp_path, monkeypatch):
    from goldmed import banco
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "t.db"))
    from goldmed.app import app
    c = TestClient(app)
    assert c.get("/parametros").status_code == 200
    assert c.get("/inicio").status_code == 200
    v = c.get("/api/parametros").json()
    v["dados"]["federais"]["cbs"] = 0.104
    assert c.post("/api/parametros", json={"dados": v["dados"], "autor": "teste", "nota": "CBS Senado"}).status_code == 200
    assert c.get("/api/parametros").json()["dados"]["federais"]["cbs"] == 0.104
    r = c.post("/api/compor", json={"item": {"canal": "importado", "fob_usd": 10}, "venda": {"uf": "MG", "perfil": "pj_cf", "cliente": "hospital"}})
    assert r.json()["cbs_pct"] == 0.104
