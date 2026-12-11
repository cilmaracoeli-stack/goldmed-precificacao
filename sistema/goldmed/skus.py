"""Produtos (SKUs) e margem de contribuição diferenciada por SKU e tipo de cliente.

Cada SKU pode ter, para cada tipo de cliente, margem mínima, margem da tabela e margem máxima.
Campo vazio = vale a margem do tipo de cliente (Parâmetros › Tipos de cliente).
"""
import json
import os

from . import banco

BASE = os.path.join(os.path.dirname(__file__), "produtos_teste.json")


def semear():
    with open(BASE, encoding="utf-8") as f:
        return banco.gravar_produtos(json.load(f), "SKUs de teste pedidos pela Cilmara (11/12/2026)")


def listar():
    margens = banco.margens_sku()
    ps = sorted(banco.listar_produtos(), key=lambda p: (p.get("grupo") or "", p["descricao"]))
    for p in ps:
        p["margens"] = margens.get(p["codigo"], {})
    return ps


def _pct(v):
    if v in (None, ""):
        return None
    v = float(v)
    if not 0 <= v < 0.9:
        raise ValueError("As margens devem ficar entre 0% e 90%.")
    return v


def validar(linhas, P, canal="importado"):
    """Confere mínima ≤ tabela ≤ máxima (usando o padrão do tipo quando o campo está vazio)."""
    tipos = {c["id"]: c for c in P["clientes"]}
    limpo = {}
    for cli, v in (linhas or {}).items():
        if cli not in tipos:
            raise ValueError(f"Tipo de cliente desconhecido: {cli}")
        x = {k: _pct(v.get(k)) for k in ("mc_min", "mc", "mc_max")}
        t = tipos[cli]
        suf = "imp" if canal == "importado" else "nac"
        mn = x["mc_min"] if x["mc_min"] is not None else t.get("mc_min_" + suf, 0)
        md = x["mc"] if x["mc"] is not None else t["mc_" + suf]
        if mn > md + 1e-12:
            raise ValueError(f"{t['nome']}: a margem mínima não pode ser maior que a margem da tabela.")
        if x["mc_max"] is not None and x["mc_max"] < md - 1e-12:
            raise ValueError(f"{t['nome']}: a margem máxima não pode ser menor que a margem da tabela.")
        limpo[cli] = x
    return limpo


def margem_para(codigo, cliente):
    if not codigo:
        return None
    return banco.margens_sku(codigo).get(codigo, {}).get(cliente)
