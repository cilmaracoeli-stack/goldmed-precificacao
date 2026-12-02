"""Seleção de regras tributárias aplicáveis a uma operação.

Princípios (ver docs/PREMISSAS.md):
- Nenhuma alíquota é fixa no código: regras são dados com vigência, jurisdição e fonte legal.
- Uma regra só é usada se estiver vigente na data de referência e se todos os seus filtros
  (regime, UF, município, operação, perfil, NCM, origem, canal) baterem com o contexto.
- Filtro vazio significa "qualquer valor". Entre várias regras do mesmo tributo, vence a de maior
  prioridade (campo configurável, padrão 0) e, depois, a mais específica (mais filtros preenchidos).
  Empate em ambos = conflito, que bloqueia o cálculo.
- Regras em rascunho ou pendentes são usadas, mas o resultado vira "preliminar".
- Regras expiradas ou revogadas nunca são usadas.
- Tributo exigido (cadastro de tributos) sem regra aplicável bloqueia o cálculo: o sistema
  não presume alíquota zero. Para "não incide", cadastre uma regra com alíquota 0 e fonte legal.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Optional

from .pricing import ATENCAO, BLOQUEANTE, Pendencia, RegraAplicada

STATUS_RASCUNHO = "rascunho"
STATUS_PENDENTE = "pendente"
STATUS_VALIDADO = "validado"
STATUS_EXPIRADO = "expirado"
STATUS_REVOGADO = "revogado"
STATUS_REGRA = {
    STATUS_RASCUNHO: "Rascunho",
    STATUS_PENDENTE: "Pendente de validação",
    STATUS_VALIDADO: "Validado",
    STATUS_EXPIRADO: "Expirado",
    STATUS_REVOGADO: "Revogado",
}
STATUS_INUTILIZAVEIS = {STATUS_EXPIRADO, STATUS_REVOGADO}

FILTROS = ("regime", "uf_origem", "uf_destino", "municipio", "operacao", "natureza", "perfis", "adquirente",
           "ncm_prefixos", "cest_prefixos", "classe_reforma", "origem_produto", "canal", "regime_especial")

NATUREZAS = {
    "venda": "Venda de mercadoria",
    "devolucao": "Devolução",
    "bonificacao": "Bonificação / brinde",
    "transferencia": "Transferência entre estabelecimentos",
    "remessa": "Remessa (demonstração, consignação, comodato)",
}


@dataclass
class Contexto:
    data_ref: date
    regime: str
    uf_origem: str
    uf_destino: str
    municipio: Optional[str] = None
    perfil: str = ""
    ncm: str = ""
    origem_produto: str = ""   # "importado" | "nacional"
    canal: str = ""            # "importacao_direta" | "fornecedor_nacional"
    natureza: str = "venda"
    cest: str = ""
    classe_reforma: str = ""   # ex.: cheia | reducao_60 | zero
    adquirente: str = ""       # ex.: publico_cebas
    regimes_especiais: tuple = ()

    @property
    def operacao(self) -> str:
        return "interna" if self.uf_origem == self.uf_destino else "interestadual"

    def descricao(self) -> str:
        return (f"{self.data_ref.isoformat()} · regime {self.regime} · {self.uf_origem}→{self.uf_destino} "
                f"({self.operacao}, {self.natureza}) · perfil {self.perfil} · NCM {self.ncm or '—'} · "
                f"origem {self.origem_produto or '—'}")


@dataclass
class RegraCandidata:
    """Representação de uma regra cadastrada, independente do banco."""
    id: int
    chave: str
    versao: int
    tributo: str
    esfera: str
    jurisdicao: str
    tipo: str
    forma: str
    efeito: str
    aliquota: Decimal
    vigencia_inicio: date
    vigencia_fim: Optional[date]
    status: str
    reducao_base: Decimal = Decimal(0)
    mva: Decimal = Decimal(0)
    carga_efetiva: Optional[Decimal] = None
    base_inclui: tuple = ()
    base_exclui: tuple = ()
    deduz: tuple = ()
    filtros: dict = field(default_factory=dict)
    fonte: str = ""
    prioridade: int = 0

    def vigente_em(self, d: date) -> bool:
        return self.vigencia_inicio <= d and (self.vigencia_fim is None or d <= self.vigencia_fim)

    def status_efetivo(self, hoje: date) -> str:
        if self.status in STATUS_INUTILIZAVEIS:
            return self.status
        if self.vigencia_fim is not None and self.vigencia_fim < hoje:
            return STATUS_EXPIRADO
        return self.status

    def especificidade(self) -> int:
        return sum(1 for k in FILTROS if self.filtros.get(k))

    def ordem(self) -> tuple:
        return (self.prioridade, self.especificidade())

    def casa(self, ctx: Contexto) -> bool:
        f = self.filtros
        def lista(v):
            return [x.strip().upper() for x in str(v).split(",") if x.strip()]
        if f.get("regime") and ctx.regime.upper() not in lista(f["regime"]):
            return False
        if f.get("uf_origem") and ctx.uf_origem.upper() not in lista(f["uf_origem"]):
            return False
        if f.get("uf_destino") and ctx.uf_destino.upper() not in lista(f["uf_destino"]):
            return False
        if f.get("municipio") and (ctx.municipio or "").upper() not in lista(f["municipio"]):
            return False
        if f.get("operacao") and ctx.operacao.upper() not in lista(f["operacao"]):
            return False
        if f.get("natureza") and (ctx.natureza or "").upper() not in lista(f["natureza"]):
            return False
        if f.get("adquirente") and (ctx.adquirente or "").upper() not in lista(f["adquirente"]):
            return False
        if f.get("classe_reforma") and (ctx.classe_reforma or "").upper() not in lista(f["classe_reforma"]):
            return False
        if f.get("cest_prefixos"):
            cest = (ctx.cest or "").replace(".", "")
            if not cest or not any(cest.startswith(p.replace(".", "")) for p in lista(f["cest_prefixos"])):
                return False
        if f.get("regime_especial"):
            ativos = {x.strip().upper() for x in ctx.regimes_especiais}
            if not set(lista(f["regime_especial"])) & ativos:
                return False
        if f.get("perfis") and ctx.perfil.upper() not in lista(f["perfis"]):
            return False
        if f.get("ncm_prefixos"):
            ncm = (ctx.ncm or "").replace(".", "")
            if not any(ncm.startswith(p.replace(".", "")) for p in lista(f["ncm_prefixos"])):
                return False
        if f.get("origem_produto") and ctx.origem_produto.upper() not in lista(f["origem_produto"]):
            return False
        if f.get("canal") and ctx.canal.upper() not in lista(f["canal"]):
            return False
        return True

    def para_aplicacao(self) -> RegraAplicada:
        return RegraAplicada(
            id=self.id, chave=self.chave, versao=self.versao, tributo=self.tributo, esfera=self.esfera,
            jurisdicao=self.jurisdicao, tipo=self.tipo, forma=self.forma, efeito=self.efeito,
            aliquota=self.aliquota, reducao_base=self.reducao_base, mva=self.mva,
            carga_efetiva=self.carga_efetiva, base_inclui=self.base_inclui, base_exclui=self.base_exclui,
            deduz=self.deduz, status=self.status, fonte=self.fonte,
            vigencia=f"{self.vigencia_inicio.isoformat()} a {self.vigencia_fim.isoformat() if self.vigencia_fim else 'indeterminado'}",
        )


@dataclass
class TributoExigido:
    codigo: str
    exigir_de: Optional[date] = None
    exigir_ate: Optional[date] = None
    extinto_em: Optional[date] = None

    def exigido_em(self, d: date) -> bool:
        if self.exigir_de and d < self.exigir_de:
            return False
        if self.exigir_ate and d > self.exigir_ate:
            return False
        return True


def selecionar(candidatas: list[RegraCandidata], ctx: Contexto, tributos: list[TributoExigido],
               hoje: Optional[date] = None) -> tuple[list[RegraAplicada], list[Pendencia]]:
    hoje = hoje or date.today()
    pend: list[Pendencia] = []
    grupos: dict[tuple, list[RegraCandidata]] = {}
    descartadas: dict[tuple, list[RegraCandidata]] = {}
    for r in candidatas:
        if not r.vigente_em(ctx.data_ref) or not r.casa(ctx):
            continue
        chave = (r.tipo, r.tributo)
        if r.status_efetivo(hoje) in STATUS_INUTILIZAVEIS and r.status in STATUS_INUTILIZAVEIS:
            descartadas.setdefault(chave, []).append(r)
            continue
        grupos.setdefault(chave, []).append(r)

    escolhidas: list[RegraAplicada] = []
    for (tipo, trib), regras in sorted(grupos.items()):
        regras.sort(key=lambda r: r.ordem(), reverse=True)
        topo = [r for r in regras if r.ordem() == regras[0].ordem()]
        if len(topo) > 1:
            ids = ", ".join(f"#{r.id} v{r.versao}" for r in topo)
            pend.append(Pendencia(BLOQUEANTE, f"Conflito: {len(topo)} regras de {trib} ({tipo}) igualmente "
                                              f"específicas para o contexto ({ids}). Ajuste filtros ou vigências.",
                                  "regras"))
            continue
        r = topo[0]
        st = r.status_efetivo(hoje)
        if st != STATUS_VALIDADO:
            pend.append(Pendencia(ATENCAO, f"Regra de {trib} ({tipo}) #{r.id} v{r.versao} está "
                                           f"'{STATUS_REGRA.get(st, st)}': resultado não pode ser tratado como validado.",
                                  "regras"))
        escolhidas.append(r.para_aplicacao())

    codigos_venda = {a.tributo for a in escolhidas if a.tipo == "venda"}
    for t in tributos:
        if t.exigido_em(ctx.data_ref) and t.codigo not in codigos_venda:
            extra = ""
            if (("venda", t.codigo) in descartadas):
                extra = " Há regra encontrada, mas expirada ou revogada."
            pend.append(Pendencia(BLOQUEANTE, f"Sem regra vigente de {t.codigo} para o contexto "
                                              f"({ctx.descricao()}).{extra} Cadastre a regra (use alíquota 0 com fonte "
                                              f"legal se não incidir).", "regras"))
        if t.extinto_em and ctx.data_ref >= t.extinto_em:
            for a in escolhidas:
                if a.tributo == t.codigo and a.tipo == "venda" and a.aliquota > 0 and a.efeito == "onera":
                    pend.append(Pendencia(BLOQUEANTE, f"{t.codigo} está marcado como extinto desde "
                                                      f"{t.extinto_em.isoformat()}, mas há regra onerando a operação "
                                                      f"(#{a.id}). Risco de dupla tributação na transição.", "transição"))
    return escolhidas, pend
