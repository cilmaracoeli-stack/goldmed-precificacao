"""Exportação para CSV (padrão brasileiro: ; e vírgula decimal) e Excel."""
import csv
import io
from decimal import Decimal

from openpyxl import Workbook
from openpyxl.styles import Font


def _fmt_csv(v):
    if v is None:
        return ""
    if isinstance(v, (float, Decimal)):
        return str(v).replace(".", ",")
    s = str(v)
    # Evita injeção de fórmula ao abrir no Excel
    return "'" + s if s[:1] in ("=", "+", "-", "@") and not _numerico(s) else s


def _numerico(s: str) -> bool:
    try:
        Decimal(s.replace(",", "."))
        return True
    except Exception:
        return False


def csv_bytes(colunas: list[tuple[str, str]], linhas: list[dict]) -> bytes:
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow([rot for _, rot in colunas])
    for ln in linhas:
        w.writerow([_fmt_csv(ln.get(k)) for k, _ in colunas])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def _cel(v):
    if v is None:
        return None
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, str):
        if v[:1] in ("=", "+", "@"):
            return "'" + v
        try:
            if v.strip() and v.replace(".", "", 1).replace("-", "", 1).isdigit():
                return float(v)
        except ValueError:
            pass
    return v


def xlsx_bytes(abas: dict[str, tuple[list[tuple[str, str]], list[dict]]], aviso: str = "") -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    for nome, (colunas, linhas) in abas.items():
        ws = wb.create_sheet(nome[:31])
        inicio = 1
        if aviso:
            ws.cell(row=1, column=1, value=aviso).font = Font(italic=True)
            inicio = 3
        for j, (_, rot) in enumerate(colunas, 1):
            ws.cell(row=inicio, column=j, value=rot).font = Font(bold=True)
        for i, ln in enumerate(linhas, inicio + 1):
            for j, (k, _) in enumerate(colunas, 1):
                ws.cell(row=i, column=j, value=_cel(ln.get(k)))
        for j, (k, rot) in enumerate(colunas, 1):
            ws.column_dimensions[ws.cell(row=inicio, column=j).column_letter].width = min(60, max(12, len(rot) + 2))
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
