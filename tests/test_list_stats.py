"""Exact calculations over a list of numbers written in the message."""
from iachat.tools import is_tool_request, local_tool_answer


def test_mean_median_and_standard_deviation():
    assert local_tool_answer([], "¿Cuál es el promedio de 4, 8, 15, 16, 23, 42?") == \
        "El promedio de 4, 8, 15, 16, 23 y 42 es 18 (6 valores).".replace(" y 42", ", 42")
    assert local_tool_answer([], "mediana de 3, 5, 7, 9") == \
        "La mediana de 3, 5, 7, 9 es 6 (4 valores)."
    assert "desviación estándar poblacional" in local_tool_answer([], "desviación estándar de 2, 4, 4, 4, 5, 5, 7, 9")


def test_sum_range_and_decimals():
    assert local_tool_answer([], "sumá los números 1,5, 2,5 y 3") == \
        "La suma de 1,5, 2,5, 3 es 7."
    assert local_tool_answer([], "rango entre 10 y 2") == "El rango de 10, 2 es 8."
    assert local_tool_answer([], "estadísticas de 1, 2, 3") == \
        "Para 1, 2, 3 (3 valores): suma 6; promedio 2; mediana 2; mínimo 1; máximo 3; desviación estándar 0,816497."


def test_non_numeric_requests_are_ignored():
    assert local_tool_answer([], "promedio de ventas 2024") is None
    assert local_tool_answer([], "suma de 5") is None
    assert not is_tool_request("promedio de ventas de la empresa")


def test_list_questions_skip_web_search():
    assert is_tool_request("¿Cuál es el promedio de 10, 20 y 30?")
