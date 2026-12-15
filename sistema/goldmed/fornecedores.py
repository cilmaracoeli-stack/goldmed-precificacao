"""Cadastro de fornecedores (pessoa jurídica) com razão social e CNPJ.

A carga inicial vem de fornecedores_base.json (emitentes de NF-e de compra de mercadorias
2023–2026). Novos fornecedores entram pela importação do relatório de NF-e de entrada do
FLUXIS (só pessoas jurídicas com compra de mercadorias) ou pelo cadastro manual.
"""
import json
import os
import re
from html import unescape

from . import banco

BASE = os.path.join(os.path.dirname(__file__), "fornecedores_base.json")
UTILIZACOES_COMPRA = {"Compra Mercadorias"}


def so_digitos(x):
    return re.sub(r"\D", "", x or "")


def formata_cnpj(d):
    d = so_digitos(d)
    return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}" if len(d) == 14 else d


def cnpj_valido(d):
    d = so_digitos(d)
    if len(d) != 14 or d == d[0] * 14:
        return False
    def dv(base, pesos):
        s = sum(int(a) * b for a, b in zip(base, pesos)) % 11
        return "0" if s < 2 else str(11 - s)
    p1 = [5, 4, 3, 2, 9, 8, 7, 6, 5, 4, 3, 2]
    return d[12] == dv(d[:12], p1) and d[13] == dv(d[:13], [6] + p1)


def semear():
    """Insere os fornecedores da carga inicial que ainda não estão no banco."""
    with open(BASE, encoding="utf-8") as f:
        base = json.load(f)
    return banco.gravar_fornecedores(base, "carga inicial (NF-e de compra 2023–2026)", sobrescrever=False)


def listar():
    return banco.listar_fornecedores()


def ler_fluxis(texto):
    """Lê o relatório 'Analítico de NFe' (XML Spreadsheet do FLUXIS) e devolve os emitentes PJ de compras de mercadorias."""
    linhas = re.findall(r"<Row[^>]*>(.*?)</Row>", texto, re.S)
    H, achados = None, {}
    for r in linhas:
        cel, i = {}, 0
        for attrs, corpo in re.findall(r"<Cell([^>]*)>(.*?)</Cell>", r, re.S):
            m = re.search(r'ss:Index="(\d+)"', attrs)
            if m:
                i = int(m.group(1)) - 1
            cel[i] = unescape(re.sub(r"<[^>]+>", "", corpo)).strip()
            i += 1
        if cel.get(0) == "#" and cel.get(1) == "#Ent":
            H = {v: k for k, v in cel.items()}
            continue
        if not H or "CpfCnpj" not in H:
            continue
        g = lambda k: cel.get(H.get(k, -1), "")
        if g("Utilização") not in UTILIZACOES_COMPRA:
            continue
        d = so_digitos(g("CpfCnpj"))
        if len(d) != 14 or d == "0" * 14:
            continue  # só pessoa jurídica brasileira (CPF nunca é gravado)
        dt = g("Dt Emissão")[:10]
        atual = achados.get(d)
        if atual and atual["ultima_compra"] >= dt:
            continue
        achados[d] = {"chave": d, "cnpj": formata_cnpj(d), "razao_social": g("Entidade").rstrip("."), "apelido": "",
                      "cidade": g("Cidade"), "uf": g("Estado"), "origem": "nacional", "ultima_compra": dt}
    return list(achados.values())


def importar_fluxis(texto):
    lidos = ler_fluxis(texto)
    if not lidos:
        raise ValueError("Nenhum fornecedor encontrado. Use o relatório 'Analítico de NFe' do FLUXIS, tipo de nota Entrada, exportado em Excel.")
    return banco.gravar_fornecedores(lidos, "importação FLUXIS", sobrescrever=False)


def cadastrar(d):
    cnpj = so_digitos(d.get("cnpj"))
    if not cnpj_valido(cnpj):
        raise ValueError("CNPJ inválido. Confira os 14 números.")
    razao = (d.get("razao_social") or "").strip().upper()
    if len(razao) < 3:
        raise ValueError("Informe a razão social como está no cartão CNPJ.")
    f = {"chave": cnpj, "cnpj": formata_cnpj(cnpj), "razao_social": razao, "apelido": (d.get("apelido") or "").strip().upper(),
         "cidade": (d.get("cidade") or "").strip(), "uf": (d.get("uf") or "").strip().upper()[:2], "origem": "nacional", "ultima_compra": ""}
    banco.gravar_fornecedores([f], "cadastro manual", sobrescrever=True)
    return f


def vincular_frete(dados):
    """Liga as linhas antigas da tabela de frete (só com nome) ao fornecedor cadastrado: CNPJ e razão social."""
    try:
        cad = listar()
    except Exception:
        return dados
    por_chave = {f["chave"]: f for f in cad}
    por_apelido = {f["apelido"]: f for f in cad if f.get("apelido")}
    for linha in dados.get("compra", {}).get("fornecedores_frete", []):
        f = por_chave.get(linha.get("chave")) or por_apelido.get(str(linha.get("apelido") or linha.get("nome", "")).upper())
        if not f:
            norm = lambda s: re.sub(r"[^A-Z]", "", unescape(s).upper().replace("Ú", "U"))
            alvo = norm(linha.get("nome", ""))
            f = next((x for x in cad if alvo and norm(x["razao_social"]).startswith(alvo)), None)
        if f:
            linha["chave"] = f["chave"]
            linha["cnpj"] = f["cnpj"]
            linha["nome"] = f["razao_social"]
            linha["apelido"] = f.get("apelido") or linha.get("apelido", "")
    return dados
