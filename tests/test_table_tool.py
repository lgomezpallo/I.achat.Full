"""Exact answers about attached tables (CSV and XLSX sheets)."""
import base64
from fastapi.testclient import TestClient

from iachat import app as app_module
from iachat.store import ConversationStore
from iachat.table_tool import local_table_answer

CSV = "producto;ventas;costo\nA;100;50\nB;250;120\nC;50;30\n"
DOC = "[DOCUMENTO: ventas.csv]\n" + CSV + "\n[/DOCUMENTO]"


def test_table_counts_rows_and_columns():
    assert local_table_answer(DOC, "¿Cuántas filas tiene el archivo?") == \
        "El archivo ventas.csv tiene 3 filas de datos (sin contar el encabezado) y 3 columnas."
    assert local_table_answer(DOC, "¿Cuántas columnas tiene?") == \
        "Las columnas de ventas.csv son: producto, ventas, costo."


def test_table_sums_averages_and_finds_column():
    assert local_table_answer(DOC, "¿Cuánto suma la columna ventas?") == \
        "La suma de la columna ventas en ventas.csv es 400 (sobre 3 valores)."
    assert local_table_answer(DOC, "¿Cuál es el promedio de la columna ventas?") == \
        "El promedio de la columna ventas en ventas.csv es 133,333333 (sobre 3 valores)."
    assert "máximo de la columna costo" in local_table_answer(DOC, "¿Cuál es el máximo de la columna costo?")
    assert "columna ventas" in local_table_answer(DOC, "sumá la columna 2")


def test_table_handles_spanish_numbers_and_xlsx_sheets():
    doc = "[DOCUMENTO: datos.xlsx]\n[HOJA: Enero]\nproducto | total\nA | 1.500,50\nB | 2.000,00\n[/DOCUMENTO]"
    answer = local_table_answer(doc, "¿Cuánto suma la columna total?")
    assert "3.500,5" in answer
    assert "Enero" in answer


def test_chat_answers_table_question_without_model(monkeypatch):
    app_module.store = ConversationStore(":memory:")
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    calls = []

    class Backend:
        def answer(self, messages):
            calls.append(messages)
            return "respuesta del modelo"

    monkeypatch.setattr(app_module, "get_backend", lambda: Backend())
    client = TestClient(app_module.app, base_url="https://testserver")
    response = client.post("/api/chat", json={
        "text": "¿Cuántas filas tiene el archivo?",
        "attachments": [{"name": "ventas.csv", "content_base64": base64.b64encode(CSV.encode()).decode()}],
    })
    assert response.status_code == 200
    assert response.json()["answer"] == \
        "El archivo ventas.csv tiene 3 filas de datos (sin contar el encabezado) y 3 columnas."
    assert calls == []
