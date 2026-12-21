"""Safe execution of explicit Python snippets for exact calculations."""
from iachat.py_tool import (
    extract_python_code, has_python_request, looks_like_python_math,
    model_python_answer, python_answer, run_python,
)
from iachat.tools import is_tool_request, local_tool_answer
from iachat.web_planner import plan_web_lookup


def test_expression_and_print_are_executed():
    assert local_tool_answer([], "python: factorial(20)") == \
        "Resultado en Python: 2432902008176640000"
    assert local_tool_answer([], "en python: sum(x*x for x in range(1, 11))") == \
        "Resultado en Python: 385"
    assert local_tool_answer([], "python: print('hola', 2 + 2)") == \
        "Resultado en Python: hola 4"
    assert local_tool_answer(
        [], "python: print(round(statistics.mean([2, 4, 6]), 2))"
    ) == "Resultado en Python: 4"


def test_fenced_block_and_prefix_extraction():
    text = "Corré esto en Python:\n```python\nprint(math.sqrt(144))\n```"
    assert extract_python_code(text).startswith("print(math.sqrt(144))")
    assert python_answer(text) == "Resultado en Python: 12.0"
    assert python_answer("calculá con python: factorial(5)") == "Resultado en Python: 120"
    assert extract_python_code("¿Python es un lenguaje de programación?") is None


def test_unsafe_code_is_rejected():
    for text in (
        "python: import os",
        "python: print(open('/etc/passwd').read())",
        "python: print(().__class__.__base__)",
        "python: print(math.__loader__)",
        "python: eval('2+2')",
    ):
        answer = python_answer(text)
        assert answer and answer.startswith("No pude ejecutar ese código de Python:")
    ok, error = run_python("while True: pass", timeout=1.0)
    assert not ok and "tardó" in error


def test_syntax_errors_fall_back_to_the_model():
    assert not has_python_request("python: esto no es código")
    assert python_answer("python: esto no es código") is None


def test_python_requests_skip_web_search():
    assert is_tool_request("python: sum(range(101))")
    plan = plan_web_lookup("python: sum(range(101))")
    assert plan.action == "answer" and plan.reason == "local_tool"


class _FakeBackend:
    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def answer(self, messages):
        self.calls.append(messages)
        return self.reply


def test_word_request_with_numbers_triggers_model_code():
    assert looks_like_python_math(
        "calculá el interés compuesto de 1000 al 5% mensual durante 12 meses"
    )
    assert looks_like_python_math("¿cuántas combinaciones hay de 5 cartas de una baraja de 52?")
    assert not looks_like_python_math("explicá qué es el interés compuesto")
    assert not looks_like_python_math("hola, ¿cómo estás?")
    assert not looks_like_python_math("convertir 100 dólares a euros según https://example.com")


def test_model_written_code_is_executed_exactly():
    backend = _FakeBackend(
        "```python\nprint(round(1000 * (1.05 ** 12), 2))\n```"
    )
    answer = model_python_answer(
        backend, "calculá el interés compuesto de 1000 al 5% mensual durante 12 meses"
    )
    assert answer.startswith("Resultado: 1795.86")
    assert "```python" in answer and "1.05 ** 12" in answer


def test_model_fallbacks_keep_the_normal_flow():
    request = "calculá el interés de 1000 al 5%"
    assert model_python_answer(_FakeBackend("SIN_CODIGO"), request) is None
    assert model_python_answer(_FakeBackend("```python\nimport os\n```"), request) is None
    assert model_python_answer(_FakeBackend("no es codigo"), request) is None

    class Broken:
        def answer(self, messages):
            raise RuntimeError("router_unavailable")

    assert model_python_answer(Broken(), request) is None
