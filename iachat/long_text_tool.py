"""Long-text analysis for attached books, chapters and pasted texts.

A normal chat turn receives at most 18,000 characters of an attachment. An
explicit analysis order ("analizá este capítulo", "resumí el libro por
capítulos", "hacé un análisis profundo") uses this module instead: it reads a
bigger document, finds chapters (or splits the text into parts), summarizes
each bounded chunk with the configured model and writes one synthesis plus a
chapter-by-chapter recap. The report is saved as a downloadable Markdown file
in the owner's workspace. The analysis is bounded: it sends at most
MAX_CHUNKS chunks to the model and says so when the text is longer.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import PurePath

from .translate_tool import split_for_translation

MAX_INPUT_CHARS = 1_000_000
MIN_INLINE_CHARS = 1_200
# The Router takes tens of seconds per call; four 30k-char fragments cover a
# 120k-char text (a long chapter or several short ones) in at most 5 calls.
CHUNK_CHARS = 30_000
MAX_CHUNKS = 4
MAX_NOTE_CHARS = 800
MAX_FOCUS_CHARS = 400
MAX_NOTES_PROMPT_CHARS = 18_000
MAX_SYNTHESIS_CHARS = 12_000


class AnalysisError(RuntimeError):
    """Short error code; it never contains document text or credentials."""


@dataclass(frozen=True)
class Section:
    title: str
    text: str


_ANALYSIS_VERB = re.compile(
    r"(?i)\b(?:analiz\w*|analic\w*|an[aá]lisis|resum\w*|sinteti\w*|s[íi]ntesis|"
    r"desglos\w*|examin\w*|estudi\w*|informe\s+de\s+lectura|"
    r"analy[sz]\w*|summari[sz]\w*)\b"
)
_ANALYSIS_PHRASE = re.compile(
    r"(?i)\b(?:cap[ií]tulo\s+por\s+cap[ií]tulo|por\s+cap[ií]tulos|"
    r"texto\s+largo|libro\s+completo|"
    r"an[aá]lisis\s+(?:completo|detallado|profundo))\b"
)
_META_QUESTION = re.compile(
    r"(?i)^\s*[¿¡]?\s*(?:qu[eé]\s+(?:es|significa|hace|son)|"
    r"c[oó]mo\s+(?:se|funciona|hacer|analizar|resumir)|"
    r"cu[aá]l\s+es|por\s+qu[eé])\b"
)


def analysis_request(text: str) -> str | None:
    """Return the request text when the user asks to analyze a long text."""
    if not isinstance(text, str):
        return None
    full = " ".join(text.split())
    if not full:
        return None
    sample = full[:600]
    if _META_QUESTION.match(full[:200]):
        return None
    if not (_ANALYSIS_VERB.search(sample) or _ANALYSIS_PHRASE.search(sample)):
        return None
    return sample[:MAX_FOCUS_CHARS]


def inline_analysis_text(text: str) -> str | None:
    """Return a long text pasted directly in the message, if there is one."""
    value = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if len(value) < MIN_INLINE_CHARS:
        return None
    match = re.match(r"^([^:\n]{3,180}):[ \t]*\n?(.+)$", value, re.S)
    if match and analysis_request(match.group(1)):
        rest = match.group(2).strip()
        if len(rest) >= MIN_INLINE_CHARS:
            return rest
    return value


_NUMBER_WORD = r"(?:[0-9]+|[ivxlcdm]+|[a-záéíóúüñ]+)"
_HEADING = re.compile(
    r"^[ \t]{0,3}(?:"
    r"#{1,2}[ \t]+\S.{0,110}"
    r"|(?:cap[ií]tulo|chapter|parte|part|libro|book)[ \t]+" + _NUMBER_WORD +
    r"(?:[ \t]*[.:\-–—][ \t]*\S.{0,70}|[ \t]+\S.{0,70})?"
    r"|(?:pr[oó]logo|prefacio|introducci[oó]n|ep[ií]logo|conclusi[oó]n|"
    r"ap[eé]ndice|dedicatoria|nota[ \t]+(?:preliminar|del[ \t]+autor|final))"
    r")[ \t]*$",
    re.IGNORECASE,
)
_NUMBER_HEADING = re.compile(
    r"^(?:cap[ií]tulo|chapter|parte|part|libro|book)[ \t]+" + _NUMBER_WORD + r"\.?$",
    re.IGNORECASE,
)


_ORDINAL_CHAPTERS = {
    "primer": 1, "primero": 1, "primera": 1,
    "segundo": 2, "segunda": 2,
    "tercer": 3, "tercero": 3, "tercera": 3,
    "cuarto": 4, "cuarta": 4,
    "quinto": 5, "quinta": 5,
    "sexto": 6, "sexta": 6,
    "septimo": 7, "séptimo": 7, "septima": 7, "séptima": 7,
    "octavo": 8, "octava": 8,
    "noveno": 9, "novena": 9,
    "decimo": 10, "décimo": 10, "decima": 10, "décima": 10,
    "uno": 1, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5,
    "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10,
}
_CHAPTER_WORD = r"(?:cap[ií]tulo|chapter|parte|part)"
_CHAPTER_SELECT = re.compile(
    r"(?i)\b" + _CHAPTER_WORD + r"\s+(?:n[°º]\s*)?"
    r"(\d{1,3}|[ivxlcdm]{1,6}|[a-záéíóúüñ]+)\b"
)
_ORDINAL_BEFORE = re.compile(
    r"(?i)\b(primer[oa]?|segund[oa]|tercer[oa]|cuart[oa]|quint[oa]|sext[oa]|"
    r"s[ée]ptim[oa]|octav[oa]|noven[oa]|d[ée]cim[oa])\s+" + _CHAPTER_WORD + r"\b"
)
_LAST_CHAPTER = re.compile(r"(?i)\b(?:[uú]ltimo|[uú]ltima)\s+" + _CHAPTER_WORD + r"\b")
_ROMAN = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100, "d": 500, "m": 1000}


def _roman_to_int(value: str) -> int:
    total = 0
    previous = 0
    for char in reversed(value):
        current = _ROMAN.get(char, 0)
        if current < previous:
            total -= current
        else:
            total += current
            previous = current
    return total


def requested_chapter(focus: str):
    """Chapter number, or 'last', asked for in the focus text; else None."""
    text = " ".join(str(focus or "").split())
    if not text:
        return None
    if _LAST_CHAPTER.search(text):
        return "last"
    match = _ORDINAL_BEFORE.search(text)
    if match:
        value = _ORDINAL_CHAPTERS.get(match.group(1).lower())
        if value:
            return value
    for match in _CHAPTER_SELECT.finditer(text):
        token = match.group(1).lower()
        if token.isdigit():
            number = int(token)
            if 1 <= number <= 300:
                return number
        elif token in _ORDINAL_CHAPTERS:
            return _ORDINAL_CHAPTERS[token]
        elif re.fullmatch(r"[ivxlcdm]{1,6}", token):
            number = _roman_to_int(token)
            if number > 0:
                return number
    return None


_ACCENT_FOLD = str.maketrans("áàäâéèëêíìïîóòöôúùüûñ", "aaaaeeeeiiiioooouuuun")
_TITLE_CHAPTER = re.compile(
    r"^(?:capitulo|chapter|parte|part|libro|book|tomo)\s+(?:n[º°.]?\s*)?"
    r"(\d{1,3}|[ivxlcdm]{1,6}|[a-z]+)\b"
)
_TITLE_BARE_NUMBER = re.compile(r"^(\d{1,3})(?:\s*[.:\-–—)]|\s|$)")
_FRONT_MATTER = re.compile(
    r"^(?:portada|portadilla|cubierta|creditos|derechos de autor|copyright|"
    r"indice|tabla de contenidos|contenido|contenidos|sinopsis|contraportada|"
    r"contratapa|dedicatoria|epigrafe|guarda|pagina de titulo|nota preliminar)$"
)


def _title_chapter_number(title: str):
    """Chapter number stated by a section title like «Capítulo 2» or «2. Inicio»."""
    value = " ".join(str(title or "").split()).translate(_ACCENT_FOLD).casefold()
    if not value:
        return None
    match = _TITLE_CHAPTER.match(value)
    if match is None:
        match = _TITLE_BARE_NUMBER.match(value)
        if match is None:
            return None
        token = match.group(1)
        if not token.isdigit():
            return None
        number = int(token)
        return number if 1 <= number <= 300 else None
    token = match.group(1)
    if token.isdigit():
        number = int(token)
        return number if 1 <= number <= 300 else None
    if token in _ORDINAL_CHAPTERS:
        return _ORDINAL_CHAPTERS[token]
    if re.fullmatch(r"[ivxlcdm]{1,6}", token):
        number = _roman_to_int(token)
        return number if number > 0 else None
    return None


def _select_section(sections: list[Section], wanted):
    """Index of the section asked for: by explicit chapter title, else by position."""
    numbered = [_title_chapter_number(section.title) for section in sections]
    if wanted == "last":
        matches = [index for index, number in enumerate(numbered) if number is not None]
        return matches[-1] if matches else len(sections) - 1
    for index, number in enumerate(numbered):
        if number == wanted:
            return index
    # No numbered title: count sections, skipping obvious front matter.
    start = 0
    while start < len(sections) and _FRONT_MATTER.match(
        " ".join(sections[start].title.split()).translate(_ACCENT_FOLD).casefold()
    ):
        start += 1
    return start + int(wanted) - 1


def _heading_title(line: str) -> str | None:
    value = line.strip()
    if not value or len(value) > 120 or not _HEADING.match(value):
        return None
    title = value.lstrip("#").strip()
    if not title:
        return None
    if value.startswith("#"):
        return title[:120]
    if not _NUMBER_HEADING.match(title):
        if title.endswith((".", "?", "!", "…")) or re.search(r"[,;]\s", title):
            return None
    return title[:120]


def _has_body(block: str) -> bool:
    _, _, rest = block.partition("\n")
    return len(rest.strip()) >= 100


def split_chapters(text: str) -> tuple[list[Section], bool]:
    """Split a text on chapter-like headings; fall back to one section."""
    value = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not value:
        return [], False
    marks: list[tuple[int, str]] = []
    offset = 0
    for line in value.split("\n"):
        title = _heading_title(line)
        if title is not None:
            marks.append((offset, title))
        offset += len(line) + 1
    if len(marks) == 1 and marks[0][0] == 0:
        return [Section(title=marks[0][1], text=value)], True
    if len(marks) < 2:
        return [Section(title="Texto completo", text=value)], False
    sections: list[Section] = []
    first_pos, _ = marks[0]
    intro = value[:first_pos].strip()
    if len(intro) >= 200:
        sections.append(Section(title="Introducción", text=intro))
    for index, (position, title) in enumerate(marks):
        end = marks[index + 1][0] if index + 1 < len(marks) else len(value)
        block = value[position:end].strip()
        # Table-of-contents entries look like headings but have no body.
        if _has_body(block):
            sections.append(Section(title=title, text=block))
    if not sections:
        return [Section(title="Texto completo", text=value)], False
    return sections, True


_CHUNK_PROMPT = (
    "Sos un analista de textos. Resumí el siguiente fragmento de «{name}»{label}.\n"
    "Escribí en el idioma del pedido, en 5 a 8 frases corridas, sin título y sin "
    "viñetas: qué pasa, qué ideas o datos aporta, y qué personajes (cómo son o qué "
    "hacen), lugares, nombres o conceptos aparecen. Tené en cuenta el pedido del "
    "usuario. Usá solo lo que está en el fragmento: no inventes hechos, nombres ni "
    "citas.\n"
    "{focus}"
    "FRAGMENTO:\n{text}"
)

_SYNTHESIS_PROMPT = (
    "Sos un analista de textos. Te paso notas por {unit} de «{name}» "
    "({words} palabras, {sections} {units}).\n"
    "{coverage}"
    "{focus}"
    "Escribí en el idioma del pedido un análisis en Markdown, breve y concreto, "
    "que responda al pedido del usuario y sin texto antes del primer título. "
    "Si el pedido nombra puntos concretos (por ejemplo situación, personajes, "
    "ambientes o lugares, diálogos), usá cada punto pedido como título «## ...» y "
    "contestalo. Si el pedido no nombra puntos, usá estas secciones:\n"
    "## Resumen general\n(4 a 6 líneas)\n"
    "## Ideas clave\n(4 a 7 viñetas)\n"
    "## Personajes o conceptos\n(solo si aparecen; 3 a 6 viñetas)\n"
    "## Para tener en cuenta\n(2 a 4 viñetas sobre tono, estructura y usos posibles "
    "según el pedido)\n"
    "Usá solo la información de las notas: no inventes datos, nombres ni citas. "
    "Si algo pedido no está en las notas, decilo. No repitas la lista de {units}.\n\n"
    "NOTAS:\n{notes}"
)


def _clean_output(value) -> str:
    if not isinstance(value, str):
        return ""
    text = value.strip()
    fenced = re.fullmatch(r"```[a-zA-Z]*\s*\n?([\s\S]*?)\n?```", text)
    if fenced:
        text = fenced.group(1).strip()
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _focus_line(focus: str) -> str:
    value = " ".join(str(focus or "").split())[:MAX_FOCUS_CHARS]
    return "Pedido del usuario: " + value + "\n" if value else ""


def _chunk_summary(backend, name: str, title: str, chunk: str, focus: str) -> str:
    prompt = _CHUNK_PROMPT.format(
        name=name,
        label="" if not title or title == "Texto completo" else " — " + title,
        focus=_focus_line(focus),
        text=chunk,
    )
    try:
        raw = backend.answer([{"role": "user", "content": prompt}])
    except Exception as exc:
        raise AnalysisError("analysis_provider_failed") from exc
    note = _clean_output(raw)
    if not note:
        raise AnalysisError("analysis_empty")
    return note[:MAX_NOTE_CHARS]


def _notes_block(sections: list[dict]) -> str:
    blocks = []
    for section in sections:
        notes = " ".join(
            " ".join(str(note).split()) for note in section.get("notes") or []
        )
        blocks.append("### " + str(section["title"]) + "\n" + notes)
    return "\n\n".join(blocks)[:MAX_NOTES_PROMPT_CHARS]


def _synthesis(backend, name: str, sections: list[dict], *, words: int,
               total_chars: int, covered: int, has_chapters: bool,
               focus: str) -> str:
    unit = "capítulo" if has_chapters else "parte"
    units = "capítulos" if has_chapters else "partes"
    coverage = ""
    if covered < total_chars:
        coverage = (
            f"El texto recibido tiene {total_chars} caracteres y estas notas cubren "
            f"los primeros {covered}: no supongas lo que falta.\n"
        )
    prompt = _SYNTHESIS_PROMPT.format(
        unit=unit,
        units=units,
        name=name,
        words=words,
        sections=len(sections),
        coverage=coverage,
        focus=_focus_line(focus),
        notes=_notes_block(sections),
    )
    try:
        raw = backend.answer([{"role": "user", "content": prompt}])
    except Exception as exc:
        raise AnalysisError("analysis_provider_failed") from exc
    synthesis = _clean_output(raw)
    if not synthesis:
        raise AnalysisError("analysis_empty")
    return synthesis[:MAX_SYNTHESIS_CHARS]


def _document_name(name: str) -> str:
    value = PurePath(str(name or "documento").replace("\\", "/")).name.strip()
    return (value or "documento")[:180]


def analyze_text(backend, name: str, text: str, focus: str = "",
                 max_chunks: int = MAX_CHUNKS) -> dict:
    """Analyze a long text with bounded map-reduce calls; raise AnalysisError."""
    source = str(text or "").replace("\r\n", "\n").replace("\r", "\n").strip()
    if not source:
        raise AnalysisError("analysis_empty_text")
    safe_name = _document_name(name)
    working = source[:MAX_INPUT_CHARS]
    sections, has_chapters = split_chapters(working)
    if not has_chapters:
        # Without chapter headings, each bounded fragment is its own part.
        pieces = split_for_translation(working, CHUNK_CHARS)
        sections = [
            Section(title="Parte " + str(number), text=piece)
            for number, piece in enumerate(pieces, 1)
        ]
    chapter_selected = False
    if has_chapters:
        wanted = requested_chapter(focus)
        if wanted is not None:
            target = _select_section(sections, wanted)
            if 0 <= target < len(sections):
                sections = [sections[target]]
                chapter_selected = True
    scoped_text = "\n".join(section.text for section in sections)
    total_chars = len(scoped_text)
    total_words = len(scoped_text.split())
    budget = max(1, min(int(max_chunks or MAX_CHUNKS), MAX_CHUNKS))
    pending: list[tuple[int, str, str]] = []
    counts: list[int] = []
    for index, section in enumerate(sections):
        chunks = split_for_translation(section.text, CHUNK_CHARS)
        counts.append(len(chunks))
        for chunk in chunks:
            pending.append((index, section.title, chunk))
    selected = pending[:budget]
    partial = len(pending) > budget or (not chapter_selected and len(source) > len(working))
    grouped: dict[int, list[str]] = {}
    for index, title, chunk in selected:
        note = _chunk_summary(backend, safe_name, title, chunk, focus)
        grouped.setdefault(index, []).append(note)
    analyzed_sections = [
        {
            "title": sections[index].title,
            "notes": grouped[index],
            "partial": len(grouped[index]) < counts[index],
        }
        for index in sorted(grouped)
    ]
    covered = sum(len(chunk) for _, _, chunk in selected)
    synthesis = _synthesis(
        backend, safe_name, analyzed_sections, words=total_words,
        total_chars=total_chars, covered=covered, has_chapters=has_chapters,
        focus=focus,
    )
    return {
        "name": safe_name,
        "words": total_words,
        "total_chars": total_chars,
        "analyzed_chars": covered,
        "chapters": len(analyzed_sections),
        "has_chapters": has_chapters,
        "partial": partial,
        "sections": analyzed_sections,
        "synthesis": synthesis,
        "chunks_used": len(selected),
    }


def _number(value) -> str:
    return f"{int(value or 0):,}".replace(",", ".")


def analysis_markdown(result: dict) -> str:
    """Build the Markdown report shown inline and saved as a file."""
    name = str(result.get("name") or "documento")
    sections = list(result.get("sections") or [])
    has_chapters = bool(result.get("has_chapters"))
    unit_one = "capítulo" if has_chapters else "parte"
    unit_many = "capítulos" if has_chapters else "partes"
    parts = ["# Análisis de «" + name + "»"]
    meta = (
        _number(result.get("words")) + " palabras · "
        + str(len(sections)) + " " + (unit_one if len(sections) == 1 else unit_many)
        + " · " + _number(result.get("analyzed_chars")) + " caracteres analizados"
    )
    parts.append(meta)
    if result.get("partial") and sections:
        parts.append(
            "El texto recibido es más largo que el análisis: cubrí las primeras "
            + _number(result.get("analyzed_chars"))
            + " letras, hasta «" + str(sections[-1]["title"]) + "». "
            "Mandame la continuación y sigo con el resto."
        )
    synthesis = str(result.get("synthesis") or "").strip()
    if synthesis:
        parts.append(synthesis)
    if sections:
        lines = ["## " + unit_many.capitalize()]
        for number, section in enumerate(sections, 1):
            note = " ".join(
                " ".join(str(item).split()) for item in section.get("notes") or []
            )
            suffix = " (fragmento parcial)" if section.get("partial") else ""
            lines.append(
                str(number) + ". **" + str(section["title"]) + "**" + suffix + ": " + note
            )
        parts.append("\n".join(lines))
    return "\n\n".join(part for part in parts if part).strip() + "\n"


def analysis_answer(result: dict, file_info: dict | None = None) -> str:
    answer = analysis_markdown(result).strip()
    if file_info:
        answer += "\n\n[Descargar análisis](/api/files/" + str(file_info["id"]) + "/download)"
    return answer


def analysis_filename(source_name: str) -> str:
    base = _document_name(source_name)
    base = re.sub(
        r"\.(?:txt|md|csv|json|html|htm|xml|yaml|yml|epub|pdf|docx|xlsx|pptx|"
        r"odt|ods|odp|rtf)$", "", base, flags=re.I,
    )
    stem = re.sub(r"[^\w .()\-]+", "-", base, flags=re.UNICODE).strip(" .-") or "documento"
    head = "analisis-"
    room = max(1, 80 - len(head) - len(".md"))
    stem = stem[:room].rstrip(" .-") or "documento"
    return head + stem + ".md"


def analysis_failure_answer() -> str:
    return (
        "No pude completar el análisis ahora: el proveedor de IA no respondió o no "
        "está disponible. Probá de nuevo en un minuto."
    )
