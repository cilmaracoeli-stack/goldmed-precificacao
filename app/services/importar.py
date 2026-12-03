"""Importação de dados reais: relatório analítico de NF-e (FLUXIS) e Tabela de Preço Dinâmica (Excel).

Princípios:
- Nada é inventado: valores vêm do arquivo e cada registro guarda a origem (arquivo, nota, planilha).
- Reimportar o mesmo arquivo não duplica linhas (chave por nota/produto/quantidade/valor).
- Custo de importados segue a regra definida pela empresa (FOB US$ × câmbio do cenário × fator);
  o custo real das notas fica como acompanhamento e comparação.
"""
from __future__ import annotations

import re
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import IO, Iterable, Iterator, Optional, Union

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import CustoProduto, Fornecedor, NotaItem, PrecoReferencia, Produto
from .auditoria import registrar

NS = "{urn:schemas-microsoft-com:office:spreadsheet}"
Fonte = Union[str, IO[bytes]]

# CFOPs (3 últimos dígitos) que indicam mercadoria para revenda / venda de mercadoria
CFOP_COMPRA_REVENDA = {"102", "403"}
CFOP_VENDA = {"101", "102", "106", "108", "110", "403", "404", "405"}


@dataclass
class Relatorio:
    importadas: int = 0
    repetidas: int = 0
    ignoradas: int = 0
    produtos_criados: int = 0
    produtos_atualizados: int = 0
    fornecedores_criados: int = 0
    custos_gravados: int = 0
    precos_gravados: int = 0
    avisos: list[str] = field(default_factory=list)

    def resumo(self) -> str:
        partes = [f"{self.importadas} linhas importadas"]
        for n, rot in [(self.repetidas, "já existentes (ignoradas)"), (self.ignoradas, "sem dados suficientes"),
                       (self.produtos_criados, "produtos criados"), (self.produtos_atualizados, "produtos atualizados"),
                       (self.fornecedores_criados, "fornecedores criados"), (self.custos_gravados, "custos gravados"),
                       (self.precos_gravados, "preços de referência gravados")]:
            if n:
                partes.append(f"{n} {rot}")
        return "; ".join(partes) + "."


# ---------------------------------------------------------------------------------------------------------------
# Utilidades
# ---------------------------------------------------------------------------------------------------------------
def _dec(v) -> Optional[Decimal]:
    if v is None:
        return None
    if isinstance(v, (int, float, Decimal)) and not isinstance(v, bool):
        return Decimal(str(v))
    s = str(v).strip()
    if not s or s.startswith("#"):
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    elif "," in s:
        s = s.replace(",", ".")
    try:
        return Decimal(s)
    except InvalidOperation:
        return None


def _data(v) -> Optional[date]:
    if not v:
        return None
    if isinstance(v, datetime):
        return v.date()
    try:
        return datetime.fromisoformat(str(v)[:19]).date()
    except ValueError:
        return None


def normalizar_ref(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^A-Z0-9]", "", s.upper())


_RE_REF = re.compile(r"^\s*([A-Za-z0-9][\w./]*(?: [\w./]+){0,3}?)\s*-\s")


def extrair_ref(nome: str) -> str:
    """Código do fabricante no início da descrição do ERP (ex.: 'JN150150 - Pharma Jelly Net')."""
    m = _RE_REF.match(re.sub(r"\s+", " ", nome or ""))
    if not m:
        return ""
    ref = m.group(1).strip()
    return ref if re.search(r"\d", ref) and len(ref) <= 25 else ""


def formatar_ncm(ncm: str) -> str:
    d = re.sub(r"\D", "", ncm or "")
    return f"{d[:4]}.{d[4:6]}.{d[6:8]}" if len(d) == 8 else (ncm or "").strip()


def _cfop_final(cfop: str) -> str:
    return re.sub(r"\D", "", cfop or "")[-3:]


# ---------------------------------------------------------------------------------------------------------------
# Relatório analítico de NF-e (FLUXIS, formato XML Spreadsheet 2003 com extensão .xls)
# ---------------------------------------------------------------------------------------------------------------
def ler_fluxis(fonte: Fonte) -> tuple[dict, Iterator[dict]]:
    """Lê o relatório. Retorna (metadados, gerador de linhas com as colunas pelo nome do cabeçalho)."""
    meta: dict = {}
    eventos = ET.iterparse(fonte, events=("end",))

    def linhas():
        cab = None
        for _, el in eventos:
            if el.tag != NS + "Row":
                continue
            cel, i = {}, 0
            for c in el.findall(NS + "Cell"):
                i = int(c.get(NS + "Index") or i + 1)
                d = c.find(NS + "Data")
                cel[i] = d.text if d is not None else None
            el.clear()
            if cab is None:
                vals = [v for v in cel.values() if v]
                for k, v in cel.items():  # pares "rótulo:" → valor da célula seguinte preenchida
                    if isinstance(v, str) and v.endswith(":"):
                        prox = [cel[j] for j in sorted(cel) if j > k and cel[j]]
                        if prox:
                            meta[v.rstrip(":")] = prox[0]
                if "#" in vals and "NFe" in vals:
                    cab = {k: (v or "").strip() for k, v in cel.items()}
                continue
            if not (cel.get(1) or "").strip().isdigit():
                continue
            yield {nome: cel.get(k) for k, nome in cab.items() if nome}
        if cab is None:
            raise ValueError("Arquivo não reconhecido como 'Relatório Analítico de NFe' do FLUXIS "
                             "(cabeçalho com colunas '#' e 'NFe' não encontrado).")

    return meta, linhas()


def _tipo_nota(meta: dict, linha: dict) -> str:
    t = (linha.get("Tipo") or "").strip().upper()
    if t in ("E", "S"):
        return "entrada" if t == "E" else "saida"
    m = normalizar_ref(meta.get("Tipo da nota", ""))
    return "saida" if m.startswith("SAI") else "entrada"


class _Cache:
    def __init__(self, db: Session):
        self.db = db
        self.por_erp: dict[str, Produto] = {}
        self.por_ref: dict[str, Produto] = {}
        self.codigos: set[str] = set()
        for p in db.scalars(select(Produto)).all():
            self.add(p)
        self.forn_doc: dict[str, Fornecedor] = {}
        self.forn_nome: dict[str, Fornecedor] = {}
        for f in db.scalars(select(Fornecedor)).all():
            if f.documento:
                self.forn_doc[re.sub(r"\D", "", f.documento)] = f
            self.forn_nome[normalizar_ref(f.nome)] = f

    def add(self, p: Produto):
        self.codigos.add(p.codigo)
        if p.codigo_erp:
            self.por_erp[p.codigo_erp] = p
        for r in (p.ref_fornecedor, p.codigo):
            if r and normalizar_ref(r):
                self.por_ref.setdefault(normalizar_ref(r), p)

    def achar(self, codigo_erp: str = "", ref: str = "") -> Optional[Produto]:
        if codigo_erp and codigo_erp in self.por_erp:
            return self.por_erp[codigo_erp]
        if ref and normalizar_ref(ref) in self.por_ref:
            return self.por_ref[normalizar_ref(ref)]
        return None

    def codigo_livre(self, base: str) -> str:
        base = (base or "SEM-CODIGO")[:55]
        cod, n = base, 2
        while cod in self.codigos:
            cod, n = f"{base}-{n}", n + 1
        return cod


def _fornecedor(cache: _Cache, rel: Relatorio, nome: str, doc: str, uf: str, importacao: bool) -> Fornecedor:
    d = re.sub(r"\D", "", doc or "")
    f = (cache.forn_doc.get(d) if d else None) or cache.forn_nome.get(normalizar_ref(nome))
    if f:
        return f
    f = Fornecedor(nome=(nome or "Fornecedor sem nome")[:200], documento=doc or "",
                   pais="Exterior" if importacao else "Brasil", uf="" if importacao else (uf or "")[:2],
                   canal="importacao_direta" if importacao else "fornecedor_nacional")
    cache.db.add(f)
    cache.db.flush()
    if d:
        cache.forn_doc[d] = f
    cache.forn_nome[normalizar_ref(f.nome)] = f
    rel.fornecedores_criados += 1
    return f


def importar_notas(db: Session, fonte: Fonte, arquivo: str = "", usuario: str = "sistema",
                   criar_produtos: bool = True) -> Relatorio:
    meta, linhas = ler_fluxis(fonte)
    rel = Relatorio()
    cache = _Cache(db)
    existentes = set(db.scalars(select(NotaItem.chave)).all())
    ocorrencias: Counter = Counter()
    lote = 0
    for ln in linhas:
        tipo = _tipo_nota(meta, ln)
        nfe, cod = (ln.get("NFe") or "").strip(), (ln.get("#Prod.") or "").strip()
        quant, valor = _dec(ln.get("Quant")) or Decimal(0), _dec(ln.get("$ Prod.")) or Decimal(0)
        if not nfe or not cod:
            rel.ignoradas += 1
            continue
        cfop = (ln.get("CFOP") or "").strip()
        doc = (ln.get("CpfCnpj") or "").strip()
        base = f"{tipo}|{re.sub(r'[^0-9A-Za-z]', '', doc) or normalizar_ref(ln.get('Entidade') or '')}|{nfe}|{cod}|{cfop}|{quant}|{valor}"
        ocorrencias[base] += 1
        chave = f"{base}|{ocorrencias[base]}"[:120]
        if chave in existentes:
            rel.repetidas += 1
            continue
        existentes.add(chave)
        nome = (ln.get("Nome") or "").strip()
        aliq = _dec(ln.get("% ICMS")) or Decimal(0)
        item = NotaItem(
            chave=chave, tipo=tipo, data_emissao=_data(ln.get("Dt Emissão")), numero_nfe=nfe,
            entidade=(ln.get("Entidade") or "")[:200], documento=doc[:30], cidade=(ln.get("Cidade") or "")[:80],
            uf=(ln.get("Estado") or "")[:2], utilizacao=(ln.get("Utilização") or "")[:80], codigo_erp=cod[:30],
            descricao=nome[:300], ncm=formatar_ncm(ln.get("NCM") or ""), cfop=cfop[:10],
            unidade=(ln.get("UN") or "")[:10], quantidade=quant, preco_unitario=_dec(ln.get("Preço")) or 0,
            valor_produtos=valor, desconto=_dec(ln.get("$Desc.")) or 0, frete=_dec(ln.get("Frete")) or 0,
            seguro=_dec(ln.get("Seguro")) or 0, despesas_aduaneiras=_dec(ln.get("Desp. Aduan.")) or 0,
            ii=_dec(ln.get("II")) or 0, aliq_icms=aliq, icms=_dec(ln.get("ICMS")) or 0,
            icms_st=_dec(ln.get("ICMSST")) or 0, ipi=_dec(ln.get("IPI")) or 0, pis=_dec(ln.get("PIS")) or 0,
            cofins=_dec(ln.get("COFINS")) or 0, valor_total=_dec(ln.get("$T")) or 0, arquivo=arquivo[:200])

        final = _cfop_final(cfop)
        mercadoria = (final in CFOP_COMPRA_REVENDA) if tipo == "entrada" else (final in CFOP_VENDA)
        importacao = cfop.startswith("3")
        p = cache.achar(cod, extrair_ref(nome))
        if p is None and criar_produtos and mercadoria:
            ref = extrair_ref(nome)
            p = Produto(codigo=cache.codigo_livre(ref or f"ERP-{cod}"), descricao=nome[:250] or f"Item {cod}",
                        unidade=(item.unidade or "UN").upper()[:10], ncm=item.ncm, codigo_erp=cod[:30],
                        ref_fornecedor=ref[:60], classe_reforma="", classe_reforma_status="pendente",
                        classe_reforma_obs="Criado a partir das notas do ERP: enquadramento na reforma não definido.",
                        origem_produto="importado" if (importacao or aliq == 4) else "nacional")
            db.add(p)
            db.flush()
            cache.add(p)
            rel.produtos_criados += 1
        elif p is not None and not p.codigo_erp:
            p.codigo_erp = cod[:30]
            if not p.ncm and item.ncm:
                p.ncm = item.ncm
            cache.add(p)
            rel.produtos_atualizados += 1
        if p is not None:
            item.produto_id = p.id
        if tipo == "entrada" and mercadoria and criar_produtos:
            _fornecedor(cache, rel, item.entidade, doc, item.uf, importacao)
        db.add(item)
        rel.importadas += 1
        lote += 1
        if lote >= 2000:
            db.flush()
            lote = 0
    registrar(db, usuario, "importacao_notas", None, "importar",
              depois={"arquivo": arquivo, "tipo_relatorio": meta.get("Tipo da nota"), "periodo":
                      f"{meta.get('Início', '')} a {meta.get('Fim', '')}", "resultado": rel.resumo()})
    db.commit()
    return rel


def custos_nacionais_pela_ultima_compra(db: Session, usuario: str = "sistema", sobrescrever: bool = False) -> Relatorio:
    """Cria custos de aquisição (canal fornecedor nacional) pela última NF-e de compra para revenda de cada produto.

    Separa ICMS destacado (crédito potencial, só usado se houver regra de crédito), ICMS-ST, IPI e frete.
    Não altera produtos que já têm custo nacional, salvo com sobrescrever=True.
    """
    rel = Relatorio()
    itens = db.scalars(select(NotaItem).where(NotaItem.tipo == "entrada", NotaItem.produto_id.is_not(None))
                       .order_by(NotaItem.data_emissao)).all()
    ultima: dict[int, NotaItem] = {}
    for it in itens:
        if _cfop_final(it.cfop) in CFOP_COMPRA_REVENDA and not it.cfop.startswith("3") and it.quantidade:
            ultima[it.produto_id] = it
    for pid, it in ultima.items():
        p = db.get(Produto, pid)
        atuais = [c for c in p.custos if c.canal == "fornecedor_nacional"]
        if atuais and not sobrescrever:
            continue
        for c in atuais:
            p.custos.remove(c)
        q = Decimal(str(it.quantidade))
        un = lambda v: (Decimal(str(v or 0)) / q).quantize(Decimal("0.000001"))
        forn = db.scalar(select(Fornecedor).where(Fornecedor.nome == it.entidade))
        origem = f"NF-e {it.numero_nfe} de {it.data_emissao.strftime('%d/%m/%Y') if it.data_emissao else '?'} ({it.entidade[:60]}) – relatório FLUXIS"
        liquido = Decimal(str(it.valor_produtos)) - Decimal(str(it.desconto or 0)) - Decimal(str(it.icms or 0))
        partes = [("Preço de compra sem o ICMS destacado", liquido / q, "aquisicao", "")]
        if it.icms:
            partes.append((f"ICMS destacado na compra ({Decimal(str(it.aliq_icms)).normalize()}%)", un(it.icms),
                           "tributo_recuperavel", "ICMS"))
        if it.icms_st:
            partes.append(("ICMS-ST pago na compra", un(it.icms_st), "tributo_nao_recuperavel", ""))
        if it.ipi:
            partes.append(("IPI pago na compra", un(it.ipi), "tributo_nao_recuperavel", ""))
        if it.frete:
            partes.append(("Frete de entrada (rateado na nota)", un(it.frete), "frete_entrada", ""))
        for desc, valor, cat, trib in partes:
            p.custos.append(CustoProduto(canal="fornecedor_nacional", descricao=desc, categoria=cat,
                                         valor=Decimal(valor).quantize(Decimal("0.000001")), moeda="BRL", fator=1,
                                         tributo=trib, fornecedor_id=forn.id if forn else None,
                                         vigencia_inicio=it.data_emissao, origem_dado=origem[:200]))
            rel.custos_gravados += 1
        if (it.unidade or "").upper() != (p.unidade or "").upper():
            rel.avisos.append(f"{p.codigo}: unidade da nota ({it.unidade}) difere do cadastro ({p.unidade}).")
        rel.produtos_atualizados += 1
    registrar(db, usuario, "custo_produto", None, "custos_pela_ultima_compra", depois={"resultado": rel.resumo()})
    db.commit()
    return rel


def custos_importados_sem_fob(db: Session, usuario: str = "sistema", fator: Decimal = Decimal("1.53"),
                              meses: int = 12) -> Relatorio:
    """Importados diretos sem FOB na tabela: custo = (custo bruto da NF − ICMS da NF) × fator (padrão 1,53).

    Mesma regra da tabela v10: média ponderada das NF-e de importação (CFOP 3.xxx) dos 12 meses anteriores à
    última compra; o fator 1,53 é a mediana Custo Brasil ÷ custo da NF dos produtos com FOB.
    """
    rel = Relatorio()
    por_prod: dict[int, list[NotaItem]] = defaultdict(list)
    for it in db.scalars(select(NotaItem).where(NotaItem.tipo == "entrada", NotaItem.produto_id.is_not(None),
                                                NotaItem.cfop.like("3%"))).all():
        if it.quantidade and it.data_emissao:
            por_prod[it.produto_id].append(it)
    for pid, itens in por_prod.items():
        p = db.get(Produto, pid)
        if any(c.canal == "importacao_direta" and c.moeda == "USD" for c in p.custos):
            continue  # tem FOB: vale a regra FOB × câmbio × fator DI
        ultima = max(i.data_emissao for i in itens)
        inicio = date(ultima.year - 1, ultima.month, min(ultima.day, 28)) if meses == 12 else ultima
        janela = [i for i in itens if i.data_emissao >= inicio]
        q = sum(Decimal(str(i.quantidade)) for i in janela)
        bruto = sum(Decimal(str(i.valor_total)) for i in janela) / q
        icms = sum(Decimal(str(i.icms or 0)) for i in janela) / q
        for c in [c for c in p.custos if c.canal == "importacao_direta"]:
            p.custos.remove(c)
        p.custos.append(CustoProduto(
            canal="importacao_direta", categoria="aquisicao", moeda="BRL", fator=fator,
            valor=(bruto - icms).quantize(Decimal("0.000001")), vigencia_inicio=None,
            descricao="Custo da NF de importação sem ICMS × fator (produto sem FOB na tabela)",
            origem_dado=(f"Média de {len(janela)} NF-e de importação de {inicio.strftime('%d/%m/%Y')} a "
                         f"{ultima.strftime('%d/%m/%Y')}: bruto R$ {bruto:.4f} − ICMS R$ {icms:.4f}; fator {fator} "
                         f"(tabela v10)")[:200]))
        rel.custos_gravados += 1
        rel.produtos_atualizados += 1
    registrar(db, usuario, "custo_produto", None, "custos_importados_sem_fob", depois={"resultado": rel.resumo()})
    db.commit()
    return rel


# ---------------------------------------------------------------------------------------------------------------
# Tabela de Preço Dinâmica (Excel com blocos por linha de produto)
# ---------------------------------------------------------------------------------------------------------------
COLUNAS_TABELA = {
    "codigo": ("CODIGO",), "dimensoes": ("DIMENSOES",), "fob": ("FOBUSD", "FOB"),
    "qtd_caixa": ("QUANTIDADEPORCAIXA",), "ean": ("EAN",),
    "DISTRIBUIDOR": ("PRECOUNITARIODISTRIBUIDOR",), "CIRURGICA": ("PRECOMINIMOCIRURGICA",),
    "HOSPITAL": ("PRECOUNITARIOMINIMOHOSPITAL",), "CLINICA_HOMECARE": ("PRECOMINIMOCLIENTEFINALHOMECARECLINICA",),
}
SEGMENTOS_TABELA = ("DISTRIBUIDOR", "CIRURGICA", "HOSPITAL", "CLINICA_HOMECARE")


@dataclass
class ItemTabela:
    aba: str
    linha: int
    familia: str
    codigo: str
    dimensoes: str
    fob: Decimal
    fator_planilha: Optional[Decimal]
    cambio_planilha: Optional[Decimal]
    ncm: str
    anvisa: str
    qtd_caixa: Optional[int]
    ean: str
    precos: dict


def ler_tabela_dinamica(fonte: Fonte) -> tuple[list[ItemTabela], list[str]]:
    import openpyxl
    wb = openpyxl.load_workbook(fonte, data_only=True, read_only=True)
    itens, avisos = [], []
    for ws in wb.worksheets:
        familia, fator, cambio, ncm, anvisa, cols = "", None, None, "", "", None
        for n, row in enumerate(ws.iter_rows(values_only=True), start=1):
            vals = list(row)
            primeiro = vals[0] if vals else None
            chave = normalizar_ref(str(primeiro)) if primeiro is not None else ""

            def depois(rotulo):
                for i, v in enumerate(vals):
                    if v is not None and normalizar_ref(str(v)) == rotulo:
                        for w in vals[i + 1:]:
                            if w not in (None, ""):
                                return w
                return None

            if isinstance(primeiro, str) and primeiro.strip().lower().startswith("produto:"):
                resto = primeiro.split(":", 1)[1].strip()
                familia = resto or str(vals[1] or "").strip()
                fator = _dec(depois("DI")) or fator  # a planilha costuma informar o DI só no primeiro bloco
                cols = None
                continue
            if chave == "REGISTROANVISA":
                anvisa = str(vals[1]).strip() if vals[1] not in (None, "") else ""
                ncm = formatar_ncm(str(depois("NCM") or ""))
                cambio = _dec(depois("DOLAR")) or cambio
                continue
            if chave == "CODIGO":
                cols = {}
                for i, v in enumerate(vals[:14]):
                    nv = normalizar_ref(str(v)) if v is not None else ""
                    for campo, nomes in COLUNAS_TABELA.items():
                        if nv in nomes and campo not in cols:
                            cols[campo] = i
                continue
            if not cols or primeiro in (None, "") or "codigo" not in cols or "fob" not in cols:
                continue
            fob = _dec(vals[cols["fob"]])
            if fob is None or fob <= 0:
                continue
            precos = {}
            for seg in SEGMENTOS_TABELA:
                if seg in cols:
                    v = _dec(vals[cols[seg]])
                    if v is not None and v > 0:
                        precos[seg] = v
            if isinstance(vals[cols["fob"]], str):
                avisos.append(f"{ws.title.strip()} linha {n} ({primeiro}): FOB digitado como texto "
                              f"('{vals[cols['fob']]}'); preços da planilha com erro não foram importados.")
            qtd = _dec(vals[cols["qtd_caixa"]]) if "qtd_caixa" in cols else None
            itens.append(ItemTabela(
                aba=ws.title.strip(), linha=n, familia=familia, codigo=str(primeiro).strip(),
                dimensoes=str(vals[cols["dimensoes"]] or "").strip() if "dimensoes" in cols else "",
                fob=fob, fator_planilha=fator, cambio_planilha=cambio, ncm=ncm, anvisa=anvisa,
                qtd_caixa=int(qtd) if qtd else None,
                ean=str(vals[cols["ean"]] or "").strip() if "ean" in cols else "", precos=precos))
    if not itens:
        raise ValueError("Nenhum item encontrado. A planilha deve ter blocos com 'Produto:', 'Registro ANVISA:/NCM:' "
                         "e a linha de cabeçalho 'Código | Dimensões | FOB USD ...'.")
    return itens, avisos


def _familia_curta(f: str) -> str:
    return re.split(r"\s*\(", f or "", maxsplit=1)[0].strip()[:80]


def importar_tabela_dinamica(db: Session, fonte: Fonte, arquivo: str = "", usuario: str = "sistema",
                             fator: Optional[Decimal] = Decimal("1.56"), fornecedor: str = "",
                             data_ref: Optional[date] = None) -> Relatorio:
    """Importa produtos, custo FOB (US$) e preços praticados por segmento.

    fator: fator de custo Brasil aplicado ao FOB (regra da empresa; padrão 1,56). None = usar o DI de cada bloco.
    """
    itens, avisos = ler_tabela_dinamica(fonte)
    rel = Relatorio(avisos=avisos)
    cache = _Cache(db)
    data_ref = data_ref or date.today()
    forn_cache: dict[str, Fornecedor] = {}
    rotulo = (arquivo.rsplit(".", 1)[0] if arquivo else "Tabela de preço dinâmica")[:80]
    vistos: dict[str, ItemTabela] = {}
    for it in itens:
        k = normalizar_ref(it.codigo)
        if k in vistos:
            rel.avisos.append(f"Código {it.codigo} repetido (aba {vistos[k].aba} linha {vistos[k].linha} e aba "
                              f"{it.aba} linha {it.linha}); valeu a última ocorrência.")
        vistos[k] = it
        nome_forn = fornecedor or it.aba
        if nome_forn not in forn_cache:
            forn_cache[nome_forn] = _fornecedor(cache, rel, nome_forn, "", "", True)
        forn = forn_cache[nome_forn]
        p = cache.achar("", it.codigo)
        desc = f"{_familia_curta(it.familia)} – {it.dimensoes}".strip(" –") or it.codigo
        if p is None:
            p = Produto(codigo=cache.codigo_livre(it.codigo), descricao=desc[:250], familia=_familia_curta(it.familia),
                        ncm=it.ncm, origem_produto="importado", ref_fornecedor=it.codigo[:60],
                        registro_anvisa=it.anvisa[:30], qtd_caixa=it.qtd_caixa, ean=it.ean[:20],
                        classe_reforma="", classe_reforma_status="pendente",
                        classe_reforma_obs="Criado a partir da tabela de preço: enquadramento na reforma não definido.")
            db.add(p)
            db.flush()
            cache.add(p)
            rel.produtos_criados += 1
        else:
            for campo, valor in [("familia", _familia_curta(it.familia)), ("ncm", it.ncm), ("ref_fornecedor", it.codigo),
                                 ("registro_anvisa", it.anvisa), ("ean", it.ean)]:
                if valor and not getattr(p, campo):
                    setattr(p, campo, valor[:60] if campo != "familia" else valor)
            if it.qtd_caixa and not p.qtd_caixa:
                p.qtd_caixa = it.qtd_caixa
            if p.origem_produto != "importado":
                p.origem_produto = "importado"
            rel.produtos_atualizados += 1
        f_aplicado = fator if fator is not None else (it.fator_planilha or Decimal(1))
        origem = (f"{rotulo}, aba {it.aba} linha {it.linha}: FOB US$ {it.fob}; fator da planilha "
                  f"{it.fator_planilha or '—'}, fator aplicado {f_aplicado}")[:200]
        for c in [c for c in p.custos if c.canal == "importacao_direta" and c.moeda == "USD"]:
            p.custos.remove(c)
        p.custos.append(CustoProduto(canal="importacao_direta", categoria="aquisicao", valor=it.fob, moeda="USD",
                                     fator=f_aplicado, fornecedor_id=forn.id, vigencia_inicio=None,
                                     descricao="FOB × fator (custo Brasil: cobre hedge cambial e nacionalização)",
                                     origem_dado=origem))
        rel.custos_gravados += 1
        desc_ref = f"{rotulo} (câmbio {it.cambio_planilha or '—'}, DI {it.fator_planilha or '—'})"[:200]
        db.flush()
        for antigo in db.scalars(select(PrecoReferencia).where(PrecoReferencia.produto_id == p.id,
                                                               PrecoReferencia.descricao == desc_ref)).all():
            db.delete(antigo)
        for seg, valor in it.precos.items():
            db.add(PrecoReferencia(produto_id=p.id, segmento=seg, descricao=desc_ref,
                                   valor=valor.quantize(Decimal("0.0001")), data=data_ref))
            rel.precos_gravados += 1
        rel.importadas += 1
    registrar(db, usuario, "importacao_tabela", None, "importar",
              depois={"arquivo": arquivo, "fator": str(fator) if fator is not None else "DI da planilha",
                      "resultado": rel.resumo()})
    db.commit()
    return rel


# ---------------------------------------------------------------------------------------------------------------
# Resumo por produto (custo real das notas x custo pela regra, preço praticado)
# ---------------------------------------------------------------------------------------------------------------
def resumo_por_produto(db: Session, desde: Optional[date] = None) -> list[dict]:
    q = select(NotaItem).where(NotaItem.produto_id.is_not(None))
    if desde:
        q = q.where(NotaItem.data_emissao >= desde)
    agg: dict[int, dict] = defaultdict(lambda: {"qe": Decimal(0), "ve": Decimal(0), "qs": Decimal(0),
                                                "vs": Decimal(0), "ult_e": None, "ult_s": None})
    for it in db.scalars(q).all():
        final = _cfop_final(it.cfop)
        a = agg[it.produto_id]
        qt, val = Decimal(str(it.quantidade or 0)), Decimal(str(it.valor_produtos or 0)) - Decimal(str(it.desconto or 0))
        if it.tipo == "entrada" and final in CFOP_COMPRA_REVENDA:
            a["qe"] += qt
            a["ve"] += val
            if not a["ult_e"] or (it.data_emissao or date.min) >= (a["ult_e"].data_emissao or date.min):
                a["ult_e"] = it
        elif it.tipo == "saida" and final in CFOP_VENDA:
            a["qs"] += qt
            a["vs"] += val
            if not a["ult_s"] or (it.data_emissao or date.min) >= (a["ult_s"].data_emissao or date.min):
                a["ult_s"] = it
    out = []
    for pid, a in agg.items():
        p = db.get(Produto, pid)
        out.append({
            "produto": p,
            "qtd_compra": a["qe"], "preco_medio_compra": (a["ve"] / a["qe"]) if a["qe"] else None,
            "ultima_compra": a["ult_e"],
            "qtd_venda": a["qs"], "faturamento": a["vs"], "preco_medio_venda": (a["vs"] / a["qs"]) if a["qs"] else None,
            "ultima_venda": a["ult_s"],
        })
    out.sort(key=lambda r: r["faturamento"], reverse=True)
    return out
