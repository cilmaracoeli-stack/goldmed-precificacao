"""Perfis de acesso: Diretoria, Fiscal e contábil, Comercial.

Regra da Cilmara (11/12/2026): o perfil Comercial não vê nem acessa Parâmetros e Margem por SKU.
O perfil fica num cookie assinado pelo servidor. Se a variável GOLDMED_SENHA_PERFIL estiver definida,
entrar como Diretoria ou Fiscal pede essa senha, e quem abre o sistema sem cookie entra como Comercial.
Sem a senha definida, a troca de perfil é livre (modo de teste) e a tela avisa.
"""
import hashlib
import hmac
import os
import secrets

PERFIS = {"diretoria": "Diretoria", "fiscal": "Fiscal e contábil", "comercial": "Comercial"}
SENHA = os.environ.get("GOLDMED_SENHA_PERFIL", "")
COOKIE = "gm_perfil"

# telas e chamadas que o Comercial não pode abrir
PAGINAS_RESTRITAS = ("/propostas-fornecedores", "/parametros", "/margens-sku")
API_RESTRITAS_GET = ("/api/compras", "/api/parametros",)
API_RESTRITAS_POST = ("/api/compras", "/api/parametros", "/api/cambio/atualizar", "/api/fornecedores", "/api/skus", "/api/compor")


def _segredo():
    s = os.environ.get("GOLDMED_SEGREDO")
    if s:
        return s.encode()
    caminho = os.path.join(os.path.dirname(__file__), "..", "dados", ".segredo")
    try:
        with open(caminho, "rb") as f:
            return f.read()
    except OSError:
        os.makedirs(os.path.dirname(caminho), exist_ok=True)
        s = secrets.token_bytes(32)
        with open(caminho, "wb") as f:
            f.write(s)
        return s


def assinar(perfil):
    return perfil + "." + hmac.new(_segredo(), perfil.encode(), hashlib.sha256).hexdigest()[:32]


def perfil_do_cookie(valor):
    if valor and "." in valor:
        p, _ = valor.split(".", 1)
        if p in PERFIS and hmac.compare_digest(assinar(p), valor):
            return p
    return "comercial" if SENHA else "diretoria"


def restrito(caminho, metodo):
    """True quando o caminho é proibido para o perfil Comercial."""
    if any(caminho == p or caminho.startswith(p + "/") for p in PAGINAS_RESTRITAS):
        return True
    if metodo == "GET" and any(caminho == p or caminho.startswith(p + "/") for p in API_RESTRITAS_GET):
        return True
    if metodo == "POST" and any(caminho == p or caminho.startswith(p + "/") for p in API_RESTRITAS_POST):
        return True
    if caminho.startswith("/api/skus/") and (caminho.endswith("/historico") or caminho.endswith("/cadastro")):
        return True
    return False
