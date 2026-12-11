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


def test_migracao_frete_vincula_cnpj_e_razao_social(tmp_path, monkeypatch):
    from goldmed import banco
    from goldmed.padroes import padroes
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "f.db"))
    antigo = padroes()
    antigo["compra"]["fornecedores_frete"] = [{"nome": "CIRÚRGICA FERNANDES", "regra": "pct", "pct": 0.02},
                                              {"nome": "POOLFIX", "regra": "media_se", "pct": 0.0}]
    banco.salvar(antigo, "Cilmara", "versão anterior")
    from goldmed.app import app
    c = TestClient(app)
    linhas = c.get("/api/parametros").json()["dados"]["compra"]["fornecedores_frete"]
    assert linhas[0]["cnpj"] == "61.418.042/0001-31" and linhas[0]["nome"].startswith("CIRURGICA FERNANDES")
    assert linhas[1]["chave"] == "09107943000192" and linhas[1]["nome"] == "POOLTEX INDUSTRIA E COMERCIO"
    assert "CNPJ" in banco.historico()[0]["nota"]
    lista = c.get("/api/fornecedores").json()
    assert len(lista) >= 30 and all(len(f["cnpj"]) in (0, 18) for f in lista)


def test_importa_fluxis_so_pj_de_compra(tmp_path, monkeypatch):
    from goldmed import banco
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "i.db"))
    cab = "".join(f"<Cell><Data>{h}</Data></Cell>" for h in ["#", "#Ent", "Entidade", "CpfCnpj", "Cidade", "Estado", "I.E", "Dt Emissão", "Utilização"])
    def linha(*v): return "<Row>" + "".join(f"<Cell><Data>{x}</Data></Cell>" for x in v) + "</Row>"
    xml = "<Row>" + cab + "</Row>" + linha(1, 9, "NOVO FORNECEDOR LTDA", "11.222.333/0001-81", "Curitiba", "PR", "", "2026-12-01T00:00:00", "Compra Mercadorias") \
        + linha(2, 8, "Fulano de Tal", "123.456.789-09", "BH", "MG", "", "2026-12-01T00:00:00", "Devolução de venda - Entrada") \
        + linha(3, 7, "OUTRA LTDA", "06.065.466/0001-51", "BH", "MG", "", "2026-12-01T00:00:00", "Compra Uso e Consumo")
    from goldmed.app import app
    c = TestClient(app)
    r = c.post("/api/fornecedores/importar", content=xml.encode()).json()
    assert r["novos"] == 1 and any(f["cnpj"] == "11.222.333/0001-81" for f in r["lista"])
    assert not any("Fulano" in f["razao_social"] or f["cnpj"] == "06.065.466/0001-51" for f in r["lista"])
    assert c.post("/api/fornecedores", json={"cnpj": "11.222.333/0001-80", "razao_social": "X LTDA"}).status_code == 400


def test_migracao_cbs_11_35_para_10_40(tmp_path, monkeypatch):
    from goldmed import banco
    from goldmed.padroes import padroes
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "c.db"))
    antigo = padroes(); antigo["federais"]["cbs"] = 0.1135
    banco.salvar(antigo, "Cilmara", "versão anterior")
    from goldmed.app import app
    v = TestClient(app).get("/api/parametros").json()
    assert v["dados"]["federais"]["cbs"] == 0.104


def test_margem_por_sku_permissao_e_uso_no_calculo(tmp_path, monkeypatch):
    from goldmed import banco
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "s.db"))
    from goldmed.app import app
    c = TestClient(app)
    assert c.get("/margens-sku").status_code == 200
    skus = c.get("/api/skus").json()
    assert {"1108", "1161", "1109", "1110", "2215", "2216", "823"} <= {p["codigo"] for p in skus}
    linhas = {"hospital": {"mc_min": 0.20, "mc": 0.30, "mc_max": 0.35}}
    corpo = {"perfil": "comercial", "autor": "X", "linhas": linhas}
    assert c.post("/api/skus/1108/margens", json=corpo).status_code == 403
    assert c.post("/api/skus/1108/margens", json={**corpo, "perfil": "diretoria", "linhas": {"hospital": {"mc_min": 0.4, "mc": 0.3}}}).status_code == 400
    r = c.post("/api/skus/1108/margens", json={**corpo, "perfil": "diretoria", "aplicar_em": ["1108", "1161"]}).json()
    assert r["gravados"] == ["1108", "1161"]
    item = {"canal": "importado", "fob_usd": 1.11, "codigo": "1108"}
    d = c.post("/api/compor", json={"item": item, "venda": {"uf": "MG", "perfil": "pj_cf", "cliente": "hospital"}}).json()
    assert d["tabela"]["mc_padrao"] == 0.30 and d["tabela"]["origem"] == "SKU"
    assert [p for p in d["partes"] if p["k"] == "mc"][0]["pct"] == 0.30
    outro = c.post("/api/compor", json={"item": item, "venda": {"uf": "MG", "perfil": "pj_cf", "cliente": "clinica"}}).json()
    assert outro["tabela"]["origem"] == "tipo de cliente"
    assert c.get("/api/skus/1161/historico").json()[0]["autor"] == "X"


def test_importa_skus_novos_do_fluxis_e_cadastro_manual(tmp_path, monkeypatch):
    from goldmed import banco, skus
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "p.db"))
    monkeypatch.setattr(skus, "BASE_LOCAL", str(tmp_path / "nao_existe.json"))
    cab = "".join(f"<Cell><Data>{h}</Data></Cell>" for h in ["#", "#Ent", "Entidade", "CpfCnpj", "Cidade", "Estado", "Dt Emissão", "Utilização", "#Prod.", "Nome", "NCM", "CFOP", "UN", "Preço", "% ICMS"])
    def linha(*v): return "<Row>" + "".join(f"<Cell><Data>{x}</Data></Cell>" for x in v) + "</Row>"
    xml = "<Row>" + cab + "</Row>" + linha(1, 9, "FORN LTDA", "11.222.333/0001-81", "X", "SP", "2026-12-01T00:00:00", "Compra Mercadorias", "9999", "PRODUTO NOVO", "30059090", "2102", "Un", "10.5", "12") \
        + linha(2, 9, "FORN LTDA", "11.222.333/0001-81", "X", "SP", "2026-12-01T00:00:00", "Compra Uso e Consumo", "8888", "CANETA", "", "2102", "Un", "1", "0")
    from goldmed.app import app
    c = TestClient(app)
    r = c.post("/api/skus/importar", content=xml.encode()).json()
    assert r["novos"] == 1
    p = next(x for x in r["produtos"] if x["codigo"] == "9999")
    assert p["nf_valor"] == 10.5 and p["aliq_icms_compra"] == 0.12 and p["canal"] == "nacional"
    assert not any(x["codigo"] == "8888" for x in r["produtos"])
    assert c.post("/api/skus/importar", content=xml.encode()).json()["novos"] == 0
    assert c.post("/api/skus", json={"perfil": "comercial", "codigo": "7777", "descricao": "X"}).status_code == 403
    ok = c.post("/api/skus", json={"perfil": "diretoria", "codigo": "7777", "descricao": "Curativo teste", "canal": "importado", "fob_usd": 1.2}).json()
    assert ok["produto"]["fob_usd"] == 1.2
    assert c.post("/api/skus", json={"perfil": "diretoria", "codigo": "7777", "descricao": "dup"}).status_code == 400


def test_base_local_vincula_importados_e_anvisa_goldmed(tmp_path, monkeypatch):
    import json
    from goldmed import banco, skus
    monkeypatch.setattr(banco, "CAMINHO", str(tmp_path / "v.db"))
    base = tmp_path / "base.json"
    base.write_text(json.dumps([{"codigo": "1100", "descricao": "Silo1010 - Silotull", "canal": "importado", "fob_usd": 0.47}]), encoding="utf-8")
    monkeypatch.setattr(skus, "BASE_LOCAL", str(base))
    skus.semear()
    # o arquivo da base atualizado (vínculo à tabela de importados) completa o SKU já cadastrado
    base.write_text(json.dumps([{"codigo": "1100", "descricao": "Silo1010 - Silotull", "canal": "importado", "fob_usd": 0.474,
                                 "anvisa": "81606090038", "codigo_fornecedor": "Silo 1010", "linha": "Silotull"},
                                {"codigo": "1178", "descricao": "DOCETAXEL", "canal": "importado", "fora_da_lista": True},
                                {"codigo": "PP-SILO7550", "descricao": "Silo 7550 - Silotull", "canal": "importado", "sem_sku": True, "fob_usd": 0.172}]), encoding="utf-8")
    skus.semear()
    ps = {p["codigo"]: p for p in skus.listar()}
    assert ps["1100"]["anvisa"] == "81606090038" and ps["1100"]["fob_usd"] == 0.474
    assert ps["PP-SILO7550"]["sem_sku"] and "1178" not in ps
    # registro com raiz 816060900 = importado GoldMed (regime especial), mesmo se vier como nacional
    assert skus.anvisa_da_descricao("POREPU1020 - rms: 816060090019") == "81606090019"
    assert skus.anvisa_da_descricao("RMS 10150470516") is None
    p = skus.marcar_goldmed({"codigo": "x", "descricao": "IVFS79 - RMS:81606090022", "canal": "nacional"})
    assert p["canal"] == "importado" and p["regime_especial"] and p["anvisa_goldmed"]
    assert skus.marcar_goldmed({"codigo": "y", "descricao": "Curativo Pharmapore RMS 10150470516", "canal": "nacional"})["canal"] == "nacional"
