"""Autenticação simples por sessão e controle de acesso por papel."""
import hashlib
import hmac
import os

PAPEIS = {
    "admin": "Administrador",
    "fiscal": "Fiscal / tributário (cadastra e valida regras)",
    "comercial": "Comercial / financeiro (produtos, políticas, simulações)",
    "consulta": "Consulta (somente leitura)",
}

# Quem pode escrever em cada área
PERMISSOES = {
    "regras": {"admin", "fiscal"},
    "validar": {"admin", "fiscal"},
    "cadastros": {"admin", "fiscal", "comercial"},
    "comercial": {"admin", "comercial"},
    "simular": {"admin", "fiscal", "comercial"},
    "usuarios": {"admin"},
}


def hash_senha(senha: str, sal: bytes | None = None) -> str:
    sal = sal or os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", senha.encode(), sal, 200_000)
    return f"pbkdf2${sal.hex()}${dk.hex()}"


def conferir_senha(senha: str, armazenado: str) -> bool:
    try:
        _, sal, dk = armazenado.split("$")
    except ValueError:
        return False
    calc = hashlib.pbkdf2_hmac("sha256", senha.encode(), bytes.fromhex(sal), 200_000)
    return hmac.compare_digest(calc.hex(), dk)


def pode(papel: str, area: str) -> bool:
    return papel in PERMISSOES.get(area, set())
