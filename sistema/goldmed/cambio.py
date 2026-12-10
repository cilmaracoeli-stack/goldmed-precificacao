"""Cotação do dólar (PTAX venda do Banco Central) para a regra de custo do importado."""
import json
import urllib.request
from datetime import date, timedelta

URL = ("https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/"
       "CotacaoDolarPeriodo(dataInicial=@dataInicial,dataFinalCotacao=@dataFinalCotacao)"
       "?@dataInicial='{ini}'&@dataFinalCotacao='{fim}'&$format=json&$select=cotacaoVenda,dataHoraCotacao")


def buscar_ptax(dias=30, hoje=None, abrir=urllib.request.urlopen):
    """Média da PTAX venda nos últimos `dias` dias corridos. Lança exceção se não conseguir."""
    hoje = hoje or date.today()
    ini = hoje - timedelta(days=int(dias))
    url = URL.format(ini=ini.strftime("%m-%d-%Y"), fim=hoje.strftime("%m-%d-%Y"))
    with abrir(url, timeout=8) as r:
        dados = json.loads(r.read().decode("utf-8"))
    vals = [(v["dataHoraCotacao"][:10], float(v["cotacaoVenda"])) for v in dados.get("value", [])]
    if not vals:
        raise ValueError("O Banco Central não retornou cotações para o período.")
    media = sum(v for _, v in vals) / len(vals)
    return {"media": round(media, 4), "n": len(vals), "inicio": vals[0][0], "fim": vals[-1][0],
            "ultima": vals[-1][1], "consultado_em": hoje.isoformat(), "dias": int(dias)}
