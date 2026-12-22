"""Local tools with exact results: calculator, dates and text statistics.

The model only writes prose. IAchat answers these requests itself so the user
gets a verified number, date or count instead of a guess or a refusal.
"""
from __future__ import annotations

import ast
import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .py_tool import has_python_request, python_answer
from .word_count import target_text

_MONTH_NAMES = ("enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
                "agosto", "septiembre", "octubre", "noviembre", "diciembre")

TZ = ZoneInfo("America/Argentina/Buenos_Aires")
_WEEKDAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_MONTHS = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10,
    "noviembre": 11, "diciembre": 12,
}

# --- calculator -----------------------------------------------------------

_CALC_TRIGGER = re.compile(
    r"(?is)^\s*[¿¡]?\s*(?:cu[aá]nto\s+(?:es|da|sale|son|vale)|"
    r"calcul[aá](?:me)?(?:\s+cu[aá]nto\s+es)?|"
    r"cu[aá]l\s+es\s+el\s+resultado\s+de)\s*:?\s*(.+?)\s*[?.!]*\s*$"
)
_PERCENT = re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(?:%|por\s+ciento\s+de|por\s+ciento)\s*(?:de\s+)?(\d+(?:[.,]\d+)?)"
)
_CALC_WORDS = (
    (re.compile(r"(?i)\bmultiplicado\s+por\b"), "*"),
    (re.compile(r"(?i)\bdividido\s+(?:entre|por)\b"), "/"),
    (re.compile(r"(?i)\bpor\s+ciento\b"), "%"),
    (re.compile(r"(?i)\bm[aá]s\b"), "+"),
    (re.compile(r"(?i)\bmenos\b"), "-"),
    (re.compile(r"(?i)\bpor\b"), "*"),
    (re.compile(r"(?i)\bentre\b"), "/"),
    (re.compile(r"(?i)\bveces\b"), "*"),
    (re.compile(r"(?i)\bpartido\s+por\b"), "/"),
)
_ALLOWED_NODES = (
    ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Add, ast.Sub,
    ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow, ast.USub, ast.UAdd,
)


def _calc_expr(text: str) -> str:
    match = _CALC_TRIGGER.match(text or "")
    if not match:
        return ""
    expr = match.group(1).strip().rstrip("=.").strip()
    expr = re.sub(r"(?i)^el\s+", "", expr)
    expr = _PERCENT.sub(r"(\1 / 100 * \2)", expr)
    for pattern, symbol in _CALC_WORDS:
        expr = pattern.sub(symbol, expr)
    expr = re.sub(r"(?<=\d)\s*[x×·]\s*(?=\d)", "*", expr)
    expr = re.sub(r"(?<=\d),(?=\d)", ".", expr)
    expr = re.sub(r"\s+", " ", expr).strip()
    if not expr or len(expr) > 200 or not re.fullmatch(r"[0-9+\-*/(). %]+", expr):
        return ""
    return expr.replace("%", "/100")


def _eval_node(node):
    if not isinstance(node, _ALLOWED_NODES):
        raise ValueError("unsupported")
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise ValueError("unsupported")
        return node.value
    if isinstance(node, ast.UnaryOp):
        value = _eval_node(node.operand)
        return -value if isinstance(node.op, ast.USub) else value
    left, right = _eval_node(node.left), _eval_node(node.right)
    if isinstance(node.op, ast.Add):
        return left + right
    if isinstance(node.op, ast.Sub):
        return left - right
    if isinstance(node.op, ast.Mult):
        return left * right
    if isinstance(node.op, ast.Div):
        return left / right
    if isinstance(node.op, ast.FloorDiv):
        return left // right
    if isinstance(node.op, ast.Mod):
        return left % right
    if isinstance(node.op, ast.Pow):
        if abs(right) > 100 or abs(left) > 1e9:
            raise ValueError("too big")
        return left ** right
    raise ValueError("unsupported")


def _format_number(value) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("unsupported")
    if value != value or value in (float("inf"), float("-inf")):
        raise ValueError("unsupported")
    if abs(value) < 1e15 and abs(value - round(value)) < 1e-9:
        return f"{int(round(value)):,}".replace(",", ".")
    rounded = f"{value:,.6f}".rstrip("0").rstrip(".")
    whole, _, decimal = rounded.partition(".")
    whole = whole.replace(",", ".")
    return whole + ("," + decimal if decimal else "")


def calc_answer(text: str) -> str | None:
    expr = _calc_expr(text)
    if not expr:
        return None
    try:
        tree = ast.parse(expr, mode="eval")
        value = _eval_node(tree)
        if isinstance(value, complex):
            return None
        result = _format_number(value)
    except Exception:
        return None
    raw = _CALC_TRIGGER.match(text or "")
    subject = " ".join((raw.group(1) if raw else text).strip().rstrip("=.").split())
    subject = re.sub(r"(?i)^el\s+", "", subject)
    return f"El resultado de {subject} es {result}."


# --- dates and time -------------------------------------------------------

_NOW_QUESTION = re.compile(
    r"(?i)\b(?:qu[eé]\s+hora\s+(?:es|son)|hora\s+actual|"
    r"qu[eé]\s+d[ií]a\s+(?:es\s+hoy|es|estamos)|fecha\s+de\s+hoy|"
    r"hoy\s+qu[eé]\s+d[ií]a\s+es)\b"
)
_DAYS_QUESTION = re.compile(
    r"(?i)\bcu[aá]ntos\s+d[ií]as\s+(?:faltan|quedan|hay|pasaron|transcurrieron|"
    r"desde|entre|hasta)\b|\bd[ií]as\s+(?:faltan|quedan)\s+(?:para|hasta|desde)\b"
)
_AGE_QUESTION = re.compile(
    r"(?i)\b(?:cu[aá]ntos\s+a[ñn]os\s+(?:tengo|cumplo|cumpl[íi])|"
    r"qu[eé]\s+edad\s+tengo|cu[aá]l\s+es\s+mi\s+edad)\b"
)
_DATES = (
    re.compile(r"\b(\d{4})-(\d{1,2})-(\d{1,2})\b"),
    re.compile(r"\b(\d{1,2})/(\d{1,2})/(\d{2,4})\b"),
    re.compile(
        r"(?i)\b(\d{1,2})\s+de\s+(" + "|".join(_MONTHS) + r")(?:\s+(?:de|del)\s+(\d{4}))?\b"
    ),
)


def _extract_dates(text: str) -> list[tuple[date, bool]]:
    found: list[tuple[int, date, bool]] = []
    taken: list[tuple[int, int]] = []
    for pattern in _DATES:
        for match in pattern.finditer(text):
            start, end = match.span()
            if any(start < e and end > s for s, e in taken):
                continue
            try:
                groups = match.groups()
                if pattern.pattern.startswith(r"\b(\d{4})"):
                    y, m, d = int(groups[0]), int(groups[1]), int(groups[2])
                    has_year = True
                elif "/" in pattern.pattern:
                    d, m = int(groups[0]), int(groups[1])
                    y = int(groups[2])
                    if y < 100:
                        y += 2000
                    has_year = True
                else:
                    d, m = int(groups[0]), _MONTHS[groups[1].lower()]
                    has_year = groups[2] is not None
                    y = int(groups[2]) if has_year else date.today().year
                value = date(y, m, d)
            except (ValueError, KeyError):
                continue
            found.append((start, value, has_year))
            taken.append((start, end))
    found.sort(key=lambda item: item[0])
    return [(value, has_year) for _, value, has_year in found]


def _es_date(value: date) -> str:
    return f"{value.day} de {_MONTH_NAMES[value.month - 1]} de {value.year}"


def _es_datetime(now: datetime) -> str:
    return (
        f"{_WEEKDAYS[now.weekday()]} {now.day} de "
        f"{_MONTH_NAMES[now.month - 1]} de {now.year}"
    )


def date_answer(text: str, now: datetime | None = None) -> str | None:
    now = now or datetime.now(TZ)
    today = now.date()
    if _NOW_QUESTION.search(text) and len(text.split()) <= 14:
        clock = f"{now.hour:02d}:{now.minute:02d}"
        if re.search(r"(?i)\bhora\b", text) and not re.search(r"(?i)\bd[ií]a\b|fecha", text):
            return f"Son las {clock} (hora de Argentina). Hoy es {_es_datetime(now)}."
        if re.search(r"(?i)\bhora\b", text):
            return f"Son las {clock} (hora de Argentina). Hoy es {_es_datetime(now)}."
        return f"Hoy es {_es_datetime(now)}."
    if _AGE_QUESTION.search(text):
        dates = _extract_dates(text)
        if len(dates) == 1:
            born = dates[0][0]
            if born > today:
                return None
            years = today.year - born.year - ((today.month, today.day) < (born.month, born.day))
            return (
                f"Si naciste el {_es_date(born)}, hoy tenés {years} años "
                f"(cumplís {years + 1} el {_es_date(born.replace(year=born.year + years + 1))})."
            )
        return None
    if _DAYS_QUESTION.search(text):
        dates = _extract_dates(text)
        if not dates:
            return None
        lower = text.lower()
        if len(dates) >= 2:
            first, second = dates[0][0], dates[1][0]
            days = abs((second - first).days)
            return f"Hay {days} días entre el {_es_date(first)} y el {_es_date(second)}."
        target, has_year = dates[0]
        if re.search(r"(?i)\bpasaron\b|\bdesde\b|\bhace\b", lower) and not re.search(
            r"(?i)\bfaltan\b|\bquedan\b|\bpara\b|\bhasta\b", lower
        ):
            days = (today - target).days
            if days == 0:
                return f"El {_es_date(target)} es hoy."
            if days > 0:
                return f"Pasaron {days} días desde el {_es_date(target)} hasta hoy."
            return f"Faltan {abs(days)} días para el {_es_date(target)}."
        if target < today and not has_year:
            target = target.replace(year=target.year + 1)
        days = (target - today).days
        if days == 0:
            return f"El {_es_date(target)} es hoy."
        if days < 0:
            return f"El {_es_date(target)} ya pasó: fue hace {abs(days)} días."
        return f"Faltan {days} días para el {_es_date(target)}."
    return None


# --- text statistics ------------------------------------------------------

_STATS_QUESTION = re.compile(
    r"(?i)\bcu[aá]nt[oa]s?\s+(?:caracteres|letras|p[aá]rrafos)\b|"
    r"\btiempo\s+de\s+lectura\b|\bcu[aá]nto\s+tarda(?:s)?\s+(?:en\s+)?leer(?:se|lo)?\b"
)
_EDIT_VERBS = re.compile(
    r"(?i)\b(?:acort\w*|reduc\w*|ampli\w*|alarg\w*|reescrib\w*|correg\w*|"
    r"edit\w*|resum\w*|agreg\w*|a[ñn]ad\w*|quit\w*|sac\w*|cambi\w*|continu\w*|"
    r"mejor\w*|tradu\w*|gener\w*|escrib\w*|redact\w*)\b"
)


def stats_answer(history, text: str) -> str | None:
    if not _STATS_QUESTION.search(text or "") or _EDIT_VERBS.search(text or ""):
        return None
    target = target_text(history, text)
    if not target:
        return None
    lower = text.lower()
    if "caracter" in lower or "letras" in lower:
        return f"El texto anterior tiene {len(target)} caracteres (contando espacios)."
    if "párrafo" in lower or "parrafo" in lower:
        paragraphs = [p for p in re.split(r"\n\s*\n", target.strip()) if p.strip()]
        count = len(paragraphs) if paragraphs else (1 if target.strip() else 0)
        return f"El texto anterior tiene {count} párrafos."
    words = len(target.split())
    minutes = words / 200
    if minutes < 1:
        return f"El texto anterior tiene {words} palabras: se lee en menos de 1 minuto."
    whole = int(minutes) if abs(minutes - round(minutes)) < 0.05 else round(minutes, 1)
    whole_text = str(int(whole)) if isinstance(whole, float) and whole == int(whole) else str(whole).replace(".", ",")
    return f"El texto anterior tiene {words} palabras: se lee en alrededor de {whole_text} minutos (a 200 palabras por minuto)."


# --- numeric lists ---------------------------------------------------------
_STAT_WORD = (
    r"(?:promedio|promedi[aá](?:r)?|media|mediana|suma|sum[aá](?:r)?|total|"
    r"desviaci[oó]n\s+est[aá]ndar|"
    r"varianza|m[aá]ximo|m[ií]nimo|rango|estad[ií]sticas?)"
)
_LIST_STATS = re.compile(
    r"(?is)^\s*[¿¡]?\s*(?:(?:cu[aá]l\s+es|calcul[aá](?:me)?|sac[aá](?:me)?|"
    r"dame|dec[ií]me|obten[eé]|mostr[aá](?:me)?|quiero\s+(?:el|la))\s+)?"
    r"(?:el\s+|la\s+)?(" + _STAT_WORD + r")\s+"
    r"(?:de\s+|entre\s+)?(?:los\s+n[uú]meros\s+|estos\s+n[uú]meros\s+|"
    r"estas\s+cifras\s+|la\s+lista\s+)?:?\s*(.+?)\s*[?.!]*\s*$"
)
_LIST_NOISE = re.compile(
    r"(?i)^(?:\s|,|;|:|\(|\)|\[|\]|y|e|m[aá]s|\+|-)+$"
)


def _list_stats_answer(text: str) -> str | None:
    if not isinstance(text, str):
        return None
    match = _LIST_STATS.match(text)
    if not match:
        return None
    metric = " ".join(match.group(1).lower().split())
    if metric.startswith("sum"):
        metric = "suma"
    elif metric.startswith("promedi"):
        metric = "promedio"
    remainder = match.group(2).strip()
    tokens = re.findall(r"-?\d+(?:[.,]\d+)?", remainder)
    if len(tokens) < 2 or len(tokens) > 10000:
        return None
    if re.search(r"[a-záéíóúñ]", re.sub(r"(?i)\b(?:y|e|m[aá]s)\b", "", remainder)):
        return None
    try:
        values = [float(token.replace(",", ".")) for token in tokens]
    except ValueError:
        return None
    ordered = sorted(values)
    count = len(values)
    total = sum(values)
    mean = total / count
    middle = count // 2
    median = ordered[middle] if count % 2 else (ordered[middle - 1] + ordered[middle]) / 2
    variance = sum((value - mean) ** 2 for value in values) / count
    deviation = variance ** 0.5
    inputs = ", ".join(_format_number(value) for value in values)
    values_label = f"{count} valores"
    if metric in ("suma", "total"):
        return f"La suma de {inputs} es {_format_number(total)}."
    if metric in ("promedio", "media"):
        return f"El promedio de {inputs} es {_format_number(mean)} ({values_label})."
    if metric == "mediana":
        return f"La mediana de {inputs} es {_format_number(median)} ({values_label})."
    if metric == "máximo":
        return f"El máximo de {inputs} es {_format_number(ordered[-1])}."
    if metric == "mínimo":
        return f"El mínimo de {inputs} es {_format_number(ordered[0])}."
    if metric == "rango":
        return f"El rango de {inputs} es {_format_number(ordered[-1] - ordered[0])}."
    if metric == "desviación estándar":
        return (
            f"La desviación estándar poblacional de {inputs} es "
            f"{_format_number(deviation)} ({values_label})."
        )
    if metric == "varianza":
        return f"La varianza poblacional de {inputs} es {_format_number(variance)} ({values_label})."
    return (
        f"Para {inputs} ({values_label}): suma {_format_number(total)}; "
        f"promedio {_format_number(mean)}; mediana {_format_number(median)}; "
        f"mínimo {_format_number(ordered[0])}; máximo {_format_number(ordered[-1])}; "
        f"desviación estándar {_format_number(deviation)}."
    )


# --- shared entry points --------------------------------------------------

def is_tool_request(text: str) -> bool:
    """True when a local tool can handle the request; skip web search."""
    if not isinstance(text, str) or not text.strip():
        return False
    from .image_tool import is_image_request
    from .places_tool import has_live_lookup
    from .translate_tool import translation_request
    from .tts_tool import is_tts_request
    return bool(
        _calc_expr(text)
        or (_NOW_QUESTION.search(text) and len(text.split()) <= 14)
        or _DAYS_QUESTION.search(text)
        or _AGE_QUESTION.search(text)
        or (_STATS_QUESTION.search(text) and not _EDIT_VERBS.search(text))
        or _list_stats_answer(text)
        or has_python_request(text)
        or is_image_request(text)
        or has_live_lookup(text)
        or bool(translation_request(text))
        or is_tts_request(text)
    )


def local_tool_answer(history, text: str, now: datetime | None = None) -> str | None:
    return (python_answer(text) or calc_answer(text) or _list_stats_answer(text)
            or date_answer(text, now=now) or stats_answer(history, text))
