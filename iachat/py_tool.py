"""Safe local execution of explicit Python snippets.

The user must write the code (after ``python:`` or in a fenced block) and the
message must mention Python.  The code runs in an isolated child process with
CPU, memory and size limits, a restricted set of builtins, no imports and no
attribute access except on the preloaded ``math`` and ``statistics`` modules.
Any rejection or error is reported to the user as-is, without inventing a
result.
"""
from __future__ import annotations

import ast
import json
import re
import subprocess
import sys

MAX_CODE_CHARS = 2000
MAX_OUTPUT_CHARS = 4000
DEFAULT_TIMEOUT = 4.0

_FENCE = re.compile(r"```(?:python|py)?[ \t]*\r?\n?(.*?)```", re.IGNORECASE | re.DOTALL)
_PREFIX = re.compile(
    r"(?is)(?:^|[\s(,;])(?:en\s+python|con\s+python|usando\s+python|python)\s*[:\-]\s*(.+)$"
)
_LEADING_VERB = re.compile(
    r"(?i)^(?:calcul[aá](?:me)?|resolv[eé](?:me)?|ejecut[aá](?:me)?|corr[eé](?:me)?|"
    r"hac[eé](?:me)?|mostr[aá](?:me)?|dame|dec[ií]me|respond[eé](?:me)?)\s+"
)

_RUNNER = r'''
import ast, json, math, statistics, sys

def _safe(node):
    for n in ast.walk(node):
        if isinstance(n, (ast.Import, ast.ImportFrom)):
            raise ValueError("no se permiten importaciones")
        if isinstance(n, ast.Attribute):
            if n.attr.startswith("_") or not (
                isinstance(n.value, ast.Name) and n.value.id in ("math", "statistics")
            ):
                raise ValueError("no se permite el acceso a atributos ni metodos")
        if isinstance(n, ast.Name) and n.id.startswith("_"):
            raise ValueError("nombre no permitido")
        if isinstance(n, (ast.Global, ast.Nonlocal)):
            raise ValueError("no permitido")
    return node

payload = json.loads(sys.stdin.read())
code = payload["code"]
out = []
size = [0]

def _print(*args, sep=" ", end="\n"):
    text = sep.join(str(a) for a in args) + end
    room = 4000 - size[0]
    if room > 0:
        out.append(text[:room])
        size[0] += min(len(text), room)

safe_builtins = {
    "abs": abs, "all": all, "any": any, "bin": bin, "bool": bool, "chr": chr,
    "dict": dict, "divmod": divmod, "enumerate": enumerate, "filter": filter,
    "float": float, "format": format, "frozenset": frozenset, "hex": hex,
    "int": int, "len": len, "list": list, "map": map, "max": max, "min": min,
    "oct": oct, "ord": ord, "pow": pow, "print": _print, "range": range,
    "repr": repr, "reversed": reversed, "round": round, "set": set,
    "slice": slice, "sorted": sorted, "str": str, "sum": sum, "tuple": tuple,
    "zip": zip, "True": True, "False": False, "None": None,
}
names = {
    "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan,
    "log": math.log, "log10": math.log10, "exp": math.exp, "pi": math.pi,
    "e": math.e, "floor": math.floor, "ceil": math.ceil, "factorial": math.factorial,
    "gcd": math.gcd, "comb": math.comb, "perm": math.perm, "hypot": math.hypot,
    "radians": math.radians, "degrees": math.degrees, "fabs": math.fabs,
    "trunc": math.trunc, "isnan": math.isnan, "isinf": math.isinf,
}
result = None
try:
    tree = _safe(ast.parse(code, mode="exec"))
    ns = {"__builtins__": safe_builtins, "math": math, "statistics": statistics}
    ns.update(names)
    exec(compile(tree, "<python>", "exec"), ns, ns)
    if not out:
        try:
            expr = ast.parse(code.strip(), mode="eval")
        except SyntaxError:
            expr = None
        if expr is not None:
            result = eval(compile(_safe(expr), "<python>", "eval"), ns, ns)
except Exception as exc:
    sys.stdout.write(json.dumps({"error": f"{type(exc).__name__}: {exc}"[:500]}))
    sys.exit(0)
if not out and result is not None:
    _print(result if isinstance(result, str) else repr(result))
sys.stdout.write(json.dumps({"output": "".join(out).strip()}))
'''


def extract_python_code(text: str) -> str | None:
    """Return the explicit Python code in the message, or None."""
    if not isinstance(text, str) or "python" not in text.lower():
        return None
    fence = _FENCE.search(text)
    if fence:
        code = fence.group(1)
    else:
        match = _PREFIX.search(text)
        if not match:
            return None
        code = match.group(1)
    code = code.strip()
    code = re.sub(r"(?i)^(?:python|py)\s*\n", "", code).strip()
    code = _LEADING_VERB.sub("", code).strip()
    code = code.strip("`").strip().rstrip("?").strip()
    if not code or len(code) > MAX_CODE_CHARS:
        return None
    return code


def _parse_ok(code: str) -> bool:
    try:
        ast.parse(code, mode="exec")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return False
    return True


def has_python_request(text: str) -> bool:
    """True when the message contains syntactically valid explicit Python."""
    code = extract_python_code(text)
    return bool(code and _parse_ok(code))


def _limits() -> None:  # pragma: no cover - runs in the child process
    import resource

    resource.setrlimit(resource.RLIMIT_CPU, (3, 3))
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))
    try:
        resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))
    except (ValueError, OSError):
        pass


def run_python(code: str, timeout: float = DEFAULT_TIMEOUT) -> tuple[bool, str]:
    """Run code in a restricted subprocess. Return (ok, output_or_error)."""
    env = {"PATH": "/usr/bin:/bin", "PYTHONIOENCODING": "utf-8"}
    kwargs: dict = {
        "input": json.dumps({"code": code}),
        "capture_output": True,
        "text": True,
        "timeout": timeout,
        "env": env,
    }
    if sys.platform.startswith("linux"):
        kwargs["preexec_fn"] = _limits
    try:
        completed = subprocess.run(
            [sys.executable, "-I", "-c", _RUNNER], **kwargs
        )
    except subprocess.TimeoutExpired:
        return False, "el código tardó demasiado y se canceló"
    except OSError as exc:
        return False, f"no se pudo iniciar Python ({exc})"
    raw = (completed.stdout or "").strip()
    if completed.returncode != 0:
        return False, "el código se cerró por exceder los límites de memoria o tiempo"
    try:
        payload = json.loads(raw)
    except (ValueError, TypeError):
        return False, "Python no devolvió un resultado válido"
    if "error" in payload:
        return False, str(payload["error"])[:500]
    return True, str(payload.get("output", ""))[:MAX_OUTPUT_CHARS]


def python_answer(text: str) -> str | None:
    """Answer an explicit Python snippet with its real result."""
    if not has_python_request(text):
        return None
    code = extract_python_code(text)
    if not code:
        return None
    ok, output = run_python(code)
    if not ok:
        return f"No pude ejecutar ese código de Python: {output}."
    if not output:
        return "El código de Python se ejecutó sin errores y no mostró ningún resultado."
    if "\n" in output:
        return f"Resultado en Python:\n{output}"
    return f"Resultado en Python: {output}"
