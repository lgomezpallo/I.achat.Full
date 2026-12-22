"""Turn capability refusals into useful answers instead of showing "I can't".

The model sometimes answers that it cannot do something or does not know a
topic. That answer helps nobody. IAchat checks the text before showing it:
when it finds an incapacity statement, it asks for one bounded extra search
and one resolution pass, and if the model still refuses, IAchat answers by
asking for the missing piece or naming the real tools it has. Honest failures
of an operation ("no pude leer el archivo") are not refusals and stay as-is.
"""
from __future__ import annotations

import re
import unicodedata

# Phrases about a missing fact ("no puedo confirmar") are uncertainty, not a
# capability refusal: gap_research already searches and repairs those.
_EPISTEMIC = (
    r"(?:confirmar|verificar|comprobar|chequear|asegurar|garantizar|predecir|"
    r"saber\s+con\s+certeza|decir\s+con\s+certeza|dar\s+fe|"
    r"determinar\s+con\s+certeza|afirmar\s+con\s+certeza)"
    r"(?:te|lo|la|los|las|le|les)?"
)

CAPABILITY_REFUSAL = re.compile(
    r"(?i)(?:\bno\s+puedo\b(?!\s+" + _EPISTEMIC + r"\b)"
    r"|\bno\s+podr[eé]\b(?!\s+" + _EPISTEMIC + r"\b)"
    r"|\bno\s+(?:soy|ser[eé])\s+capaz\b"
    r"|\bno\s+estoy\s+capacitad[oa]\b"
    r"|\bno\s+tengo\s+(?:la\s+)?(?:capacidad|posibilidad|habilidad|habilidades|"
    r"herramientas?|acceso|manera|maneras)\b"
    r"|\bno\s+cuento\s+con\s+(?:la\s+)?(?:capacidad|herramientas?|acceso)\b"
    r"|\bno\s+dispongo\s+de\s+(?:herramientas?|capacidad|acceso)\b"
    r"|\bno\s+conozco\b"
    r"|\bno\s+s[eé]\s+(?:c[oó]mo\s+)?hacer(?:lo|la|los|las|eso|esto)?\b"
    r"|\bno\s+est[aá]\s+a\s+mi\s+alcance\b"
    r"|\b(?:i\s+can'?t|cannot|i\s+am\s+unable\s+to|i\s+don'?t\s+know\s+how\s+to)\b"
    r")"
)

# Quoted expressions are mentions ("«No puedo» se traduce..."), not a stance.
_QUOTED = re.compile(r"«[^»]*»|“[^”]*”|\"[^\"\n]{0,160}\"|`[^`\n]{0,160}`")

# Real things IAchat can do today. The resolution pass uses this list so the
# model offers an actual path instead of a refusal.
CAPABILITIES = (
    "buscar en internet",
    "analizar textos largos, libros y capítulos adjuntos (resumen, ideas clave, personajes y repaso por capítulo)",
    "leer fotos (OCR), PDFs y documentos adjuntos",
    "traducir texto, documentos, fotos y audios",
    "transcribir audios",
    "quitar el fondo de fotos",
    "generar imágenes",
    "generar archivos descargables PDF, Word (.docx), Excel (.xlsx), TXT, CSV y HTML",
    "convertir documentos o fotos a PDF, Word o Excel con habilidades",
    "leer respuestas en voz alta",
    "consultar clima y lugares",
    "calcular, contar palabras y fechas",
    "guardar recuerdos, notas, recordatorios, plantillas y archivos",
)

RESOLUTION_GUIDANCE = (
    "Instrucción de IAchat: tu respuesta anterior decía que no podés hacer algo "
    "o que no conocés el tema, y ese texto no se muestra al usuario. Resolvelo "
    "ahora con lo que tengas. Nunca digas que no podés, que no conocés, que no "
    "tenés capacidad, acceso o herramientas. Si es una pregunta, contestá con lo "
    "útil que sabés y, si hace falta, agregá qué dato falta o cómo averiguarlo. "
    "Si hay evidencia nueva, usala y no inventes lo que no dice. Si es un pedido "
    "de acción, dá el camino concreto: pasos, una alternativa práctica o cómo se "
    "hace con IAchat. IAchat puede: " + "; ".join(CAPABILITIES) + ". Si falta un "
    "dato, un archivo o una foto, pedilo directamente. Respondé en el idioma del "
    "usuario, breve y concreto."
)

_ACTION_FILE = re.compile(
    r"(?i)\b(?:archivo|archivos|documento|documentos|foto|fotos|imagen|imagenes|"
    r"pdf|excel|word|planilla|convert\w*|pasar|pasa\b|pasa\b|adjunt\w*|exporta\w*)\b"
)


def _fold(value: str) -> str:
    text = unicodedata.normalize("NFD", str(value or ""))
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn").lower()


def capability_gap(answer: str, question: str = "") -> bool:
    """True when the answer refuses a capability or claims ignorance.

    A phrase the user themselves used is ignored, so asking what an expression
    means never turns a normal explanation into a refusal.
    """
    if not isinstance(answer, str) or not answer.strip():
        return False
    text = _QUOTED.sub(" ", _fold(answer))
    asked = _fold(question or "")
    for match in CAPABILITY_REFUSAL.finditer(text):
        phrase = " ".join(match.group(0).split())
        if phrase and asked and phrase in asked:
            continue
        return True
    return False


def resolution_note() -> dict:
    """System message for the resolution retry."""
    return {"role": "system", "content": RESOLUTION_GUIDANCE}


def better_resolution(candidate: str, current: str) -> bool:
    """Keep a retry only when it is a real answer without refusals."""
    if not isinstance(candidate, str):
        return False
    text = candidate.strip()
    if len(text) < 30 or capability_gap(text):
        return False
    return True


def resolution_fallback(question: str = "") -> str:
    """Last answer when the model still refuses: ask or offer a real path.

    It never says "no puedo" or "no conozco"; it asks for the missing piece or
    lists tools that exist.
    """
    folded = _fold(question)
    if _ACTION_FILE.search(folded):
        return (
            "Para hacerlo, adjuntá el archivo o la foto y decime qué resultado "
            "querés (PDF, Word o Excel). Lo preparo y te dejo el enlace de descarga."
        )
    return (
        "Te ayudo a resolverlo: contame el dato que falta o pasame el archivo, y "
        "lo trabajo con lo que tengo. Puedo buscar en internet, analizar textos "
        "largos y capítulos, leer fotos y PDF, traducir, transcribir audio, generar "
        "imágenes, leer en voz alta y armar archivos PDF, Word y Excel."
    )
