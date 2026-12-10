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


def test_migracao_acrescimo_22_para_10(tmp_path, monkeypatch):
    from goldmed import banco
    from goldmed.padroes import padroes
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "m.db"))
    antigo = padroes(); antigo["compra"]["cambio_acrescimo"] = 0.22
    banco.salvar(antigo, "Cilmara", "versão anterior")
    from goldmed.app import app
    c = TestClient(app)
    v = c.get("/api/parametros").json()
    assert v["dados"]["compra"]["cambio_acrescimo"] == 0.10 
    assert v["dados"]["compra"]["fator_cambio_logistica"] == 0.22 and v["dados"]["compra"]["fator_operacional"] == 0.20
    assert len(banco.historico()) == 3  # versão antiga + 2 migrações
    c.get("/api/parametros")
    assert len(banco.historico()) == 3  # só uma vez
