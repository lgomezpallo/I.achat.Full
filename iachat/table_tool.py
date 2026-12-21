"""Exact answers about tables attached to the conversation (CSV, XLSX sheets).

IAchat reads the extracted document text, counts rows and columns, and sums or
averages a named column without asking the model to guess from the text.
"""
from __future__ import annotations

import csv
import io
import re

from .tools import _format_number

_BLOCK = re.compile(r"\[DOCUMENTO: ([^\]]+)\]\n(.*?)(?:\n\[/DOCUMENTO\]|\Z)", re.S)
_ROWS_Q = re.compile(r"(?i)\b(?:cu[aá]nt[ao]s?|n[uú]mero\s+de|contar)\b.{0,25}\b(?:filas|registros|renglones|entradas)\b")
_COLS_Q = re.compile(r"(?i)\b(?:cu[aá]nt[ao]s?|qu[eé]|cu[aá]les|n[uú]mero\s+de|listar|mostrar)\b.{0,25}\bcolumnas?\b")
_AGG_Q = re.compile(r"(?i)\b(suma|sumar|sum[aá]|total|promedio|media|m[aá]ximo|m[ií]nimo|max|min)\b")
_COLUMN_REF = re.compile(r"(?i)\bcolumna\s+(?:llamada\s+|de\s+nombre\s+|de\s+)?[\"'«]?([^\"'».,;:?!\n]+)")
_COLUMN_NUM = re.compile(r"(?i)\bcolumna\s+(?:n[uú]mero\s+)?(\d+)\b")


def _split_sheets(name: str, raw: str) -> list[dict]:
    tables: list[dict] = []
    if "[HOJA:" in raw:
        current = None
        for line in raw.splitlines():
            marker = re.match(r"^\[HOJA: (.+?)\]\s*$", line)
            if marker:
                current = {"name": f"{name} ({marker.group(1)})", "lines": []}
                tables.append(current)
            elif current is not None and line.strip():
                current["lines"].append(line)
        for table in tables:
            rows = [[cell.strip() for cell in line.split(" | ")] for line in table.pop("lines")]
            tables_rows = [[cell for cell in row if cell != ""] for row in rows]
            table["rows"] = [row for row in tables_rows if any(row)]
    else:
        lines = [line for line in raw.splitlines() if line.strip()]
        if not lines:
            return []
        sample = lines[0]
        delimiter = max((",", ";", "\t"), key=sample.count)
        try:
            rows = list(csv.reader(io.StringIO("\n".join(lines[:5000])), delimiter=delimiter))
        except csv.Error:
            return []
        clean = [[cell.strip() for cell in row] for row in rows if any(cell.strip() for cell in row)]
        if clean:
            tables.append({"name": name, "rows": clean})
    return [table for table in tables if table.get("rows")]


def _pick_table(tables: list[dict], text: str) -> dict | None:
    if len(tables) == 1:
        return tables[0]
    lower = text.lower()
    named = [table for table in tables if table["name"].lower() in lower]
    if len(named) == 1:
        return named[0]
    for table in tables:
        base = re.sub(r"\.[a-z0-9]+$", "", table["name"].lower())
        if base and base in lower:
            return table
    return None


def _number(value: str):
    text = value.strip().replace("$", "").replace("%", "").replace(" ", "")
    if not text or text.lower() in ("-", "n/a", "na", "null", "none"):
        return None
    if re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", text):
        text = text.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"-?\d+,\d+", text):
        text = text.replace(",", ".")
    elif re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", text):
        text = text.replace(",", "")
    try:
        return float(text)
    except ValueError:
        return None


def _find_column(headers: list[str], text: str):
    number = _COLUMN_NUM.search(text)
    if number:
        index = int(number.group(1)) - 1
        if 0 <= index < len(headers):
            return index
        return None
    named = _COLUMN_REF.search(text)
    if named:
        wanted = named.group(1).strip().strip("\"'«").lower()
        for index, header in enumerate(headers):
            if wanted and (wanted == header.lower() or wanted in header.lower()):
                return index
        return None
    # A header named in the message without the word "columna".
    lower = text.lower()
    for index, header in enumerate(headers):
        if len(header) >= 2 and header.lower() in lower:
            return index
    return None


def local_table_answer(document_context: str, text: str) -> str | None:
    """Exact answer about an attached table, or None when the model should help."""
    if not document_context or not isinstance(text, str):
        return None
    tables: list[dict] = []
    for name, raw in _BLOCK.findall(document_context):
        tables.extend(_split_sheets(name.strip(), raw))
    if not tables:
        return None
    asks_rows = bool(_ROWS_Q.search(text))
    asks_cols = bool(_COLS_Q.search(text))
    asks_agg = bool(_AGG_Q.search(text))
    if not (asks_rows or asks_cols or asks_agg):
        return None
    table = _pick_table(tables, text)
    if table is None:
        return None
    rows = table["rows"]
    headers = rows[0]
    data = rows[1:]
    if asks_rows and not asks_agg:
        return (
            f"El archivo {table['name']} tiene {len(data)} filas de datos "
            f"(sin contar el encabezado) y {len(headers)} columnas."
        )
    if asks_cols and not asks_rows and not asks_agg:
        return f"Las columnas de {table['name']} son: " + ", ".join(headers) + "."
    if asks_agg:
        index = _find_column(headers, text)
        if index is None:
            return (
                f"No encontré esa columna en {table['name']}. Las columnas son: "
                + ", ".join(headers) + "."
            )
        values = [n for n in (_number(row[index]) for row in data if index < len(row)) if n is not None]
        if not values:
            return f"La columna {headers[index]} de {table['name']} no tiene valores numéricos."
        lower = text.lower()
        label = headers[index]
        count = f" (sobre {len(values)} valores)"
        if re.search(r"(?i)\bpromedio\b|\bmedia\b", lower):
            return f"El promedio de la columna {label} en {table['name']} es {_format_number(sum(values) / len(values))}{count}."
        if re.search(r"(?i)\bm[aá]ximo\b|\bmax\b", lower) and not re.search(r"(?i)\bm[ií]nimo\b", lower):
            return f"El máximo de la columna {label} en {table['name']} es {_format_number(max(values))}{count}."
        if re.search(r"(?i)\bm[ií]nimo\b|\bmin\b", lower):
            return f"El mínimo de la columna {label} en {table['name']} es {_format_number(min(values))}{count}."
        return f"La suma de la columna {label} en {table['name']} es {_format_number(sum(values))}{count}."
    return None
