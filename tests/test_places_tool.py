"""Weather and place lookups: intent parsing, API formatting and HTTP flow."""
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from iachat.places_tool import (
    extract_place_query, has_live_lookup, is_places_request, is_weather_request,
    places_answer, places_chat_answer, weather_answer,
)
from iachat.store import ConversationStore
from iachat.tools import is_tool_request
from iachat.web_planner import plan_web_lookup
import iachat.app as app_module

client = TestClient(app_module.app, base_url="https://testserver")

BASE = date(2026, 12, 22)  # martes


class _Response:
    def __init__(self, payload, status_code=200):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def _geocoding_result(name="Buenos Aires", country="Argentina", admin1="Ciudad Autónoma de Buenos Aires"):
    return {"results": [{
        "name": name, "admin1": admin1, "country": country,
        "latitude": -34.61, "longitude": -58.38,
    }]}


def _forecast_payload():
    days = [BASE + timedelta(days=i) for i in range(7)]
    return {
        "current": {
            "temperature_2m": 24.4, "apparent_temperature": 26.1,
            "relative_humidity_2m": 60, "weather_code": 2, "wind_speed_10m": 12.3,
        },
        "daily": {
            "time": [d.isoformat() for d in days],
            "weather_code": [2, 61, 3, 0, 80, 1, 95],
            "temperature_2m_max": [28, 25, 27, 30, 26, 29, 24],
            "temperature_2m_min": [18, 17, 16, 19, 18, 17, 15],
            "precipitation_probability_max": [10, 60, 20, 0, 70, 5, 80],
        },
    }


def _fake_http(calls, geocode=None, forecast=None):
    def fake_get(url, params=None, timeout=None, headers=None):
        calls.append((url, params or {}, headers or {}))
        if "geocoding-api.open-meteo.com" in url:
            return _Response(geocode if geocode is not None else _geocoding_result())
        if "api.open-meteo.com" in url:
            return _Response(forecast if forecast is not None else _forecast_payload())
        if "nominatim.openstreetmap.org" in url:
            return _Response([
                {"display_name": "Obelisco, Avenida 9 de Julio, Buenos Aires, Argentina",
                 "lat": "-34.60372", "lon": "-58.38159"},
                {"display_name": "Obelisco de Buenos Aires, Argentina",
                 "lat": "-34.6037", "lon": "-58.3816"},
            ])
        raise AssertionError("unexpected URL " + url)
    return fake_get


def test_weather_intents_and_non_weather_phrases():
    for text in (
        "¿Cómo está el clima en Buenos Aires?",
        "clima en Córdoba",
        "¿Qué tiempo hace en Madrid?",
        "¿Va a llover en Rosario mañana?",
        "pronóstico del tiempo para Mendoza",
        "¿Cuál es la temperatura en Salta?",
        "weather in London",
        "will it rain in Paris tomorrow",
    ):
        assert is_weather_request(text), text
    for text in (
        "¿Cuánto tiempo tarda en leerse?",
        "tiempo de lectura del texto",
        "¿Cuál es la temperatura del horno?",
        "hola, ¿cómo estás?",
    ):
        assert not is_weather_request(text), text


def test_place_intents_and_personal_questions():
    for text in (
        "¿Dónde queda el Obelisco?",
        "¿Dónde está la Torre Eiffel?",
        "ubicación de Plaza de Mayo",
        "coordenadas del Aeroparque",
        "¿Cómo llego al Obelisco?",
        "buscá el Teatro Colón en el mapa",
        "where is the Eiffel Tower",
    ):
        assert is_places_request(text), text
    for text in (
        "¿Dónde transmiten el partido?",
        "¿Dónde está mi pedido?",
        "¿Dónde dejé el coche?",
        "hola",
    ):
        assert not is_places_request(text), text


def test_weather_today_includes_current_and_daily(monkeypatch):
    calls = []
    monkeypatch.setattr("iachat.places_tool.httpx.get", _fake_http(calls))
    answer = weather_answer("¿Cómo está el clima en Buenos Aires?")
    assert "**Clima en Buenos Aires, Ciudad Autónoma de Buenos Aires, Argentina**" in answer
    assert "Ahora: 24 °C, sensación térmica 26 °C, parcialmente nublado, humedad 60 %, viento 12 km/h." in answer
    assert "Hoy (martes 22/12): máxima 28 °C, mínima 18 °C, parcialmente nublado, probabilidad de lluvia 10 %." in answer
    assert calls[0][1]["name"] == "Buenos Aires"
    assert calls[0][2]["User-Agent"].startswith("IAchat/")
    assert calls[1][1]["timezone"] == "auto"


def test_weather_tomorrow_weekday_week_and_weekend(monkeypatch):
    calls = []
    monkeypatch.setattr("iachat.places_tool.httpx.get", _fake_http(calls))
    tomorrow = weather_answer("¿Va a llover en Buenos Aires mañana?")
    assert "Mañana (miércoles 23/12)" in tomorrow
    assert "lluvia leve" in tomorrow and "probabilidad de lluvia 60 %" in tomorrow
    saturday = weather_answer("clima en Buenos Aires el sábado")
    assert "sábado 26/12" in saturday and "chubascos leves" in saturday
    week = weather_answer("clima en Buenos Aires esta semana")
    assert "martes 22/12" in week and "lunes 28/12" in week
    weekend = weather_answer("clima en Buenos Aires el fin de semana")
    assert "sábado 26/12" in weekend and "domingo 27/12" in weekend


def test_weather_location_with_country_falls_back_to_city(monkeypatch):
    calls = []

    def fake_get(url, params=None, timeout=None, headers=None):
        calls.append(params)
        if "geocoding" in url and params["name"] == "Córdoba, Argentina":
            return _Response({})
        if "geocoding" in url:
            return _Response(_geocoding_result(name="Córdoba", admin1="Córdoba"))
        return _Response(_forecast_payload())

    monkeypatch.setattr("iachat.places_tool.httpx.get", fake_get)
    answer = weather_answer("clima en Córdoba, Argentina")
    assert "**Clima en Córdoba, Argentina**" in answer
    assert [call["name"] for call in calls[:2]] == ["Córdoba, Argentina", "Córdoba"]


def test_weather_without_location_asks_city_and_unknown_place_is_honest(monkeypatch):
    monkeypatch.setattr(
        "iachat.places_tool.httpx.get",
        lambda *a, **k: (_ for _ in ()).throw(AssertionError("no HTTP call expected")),
    )
    assert "¿De qué ciudad" in weather_answer("¿Cómo está el clima hoy?")
    monkeypatch.setattr(
        "iachat.places_tool.httpx.get",
        lambda *a, **k: _Response({}),
    )
    assert "No encontré el lugar «Atlantis»" in weather_answer("clima en Atlantis")


def test_weather_service_failure_is_reported(monkeypatch):
    monkeypatch.setattr(
        "iachat.places_tool.httpx.get",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("offline")),
    )
    answer = weather_answer("clima en Buenos Aires")
    assert "No pude consultar el clima ahora" in answer


def test_places_answer_has_coordinates_links_and_directions(monkeypatch):
    calls = []
    monkeypatch.setattr("iachat.places_tool.REQUEST_SPACING_S", 0)
    monkeypatch.setattr("iachat.places_tool.httpx.get", _fake_http(calls))
    answer = places_answer("¿Dónde queda el Obelisco?")
    assert "**Obelisco, Avenida 9 de Julio, Buenos Aires, Argentina**" in answer
    assert "Coordenadas: -34.60372, -58.38159" in answer
    assert "https://www.openstreetmap.org/?mlat=-34.60372&mlon=-58.38159" in answer
    assert "Otras coincidencias: Obelisco de Buenos Aires, Argentina." in answer
    assert calls[0][1]["q"] == "el Obelisco"
    directions = places_answer("¿Cómo llego al Obelisco?")
    assert "google.com/maps/dir" in directions
    assert "el Obelisco" not in calls[-1][1]["q"]  # "al" leaves the bare name


def test_places_not_found_and_failure_are_honest(monkeypatch):
    monkeypatch.setattr("iachat.places_tool.REQUEST_SPACING_S", 0)
    monkeypatch.setattr("iachat.places_tool.httpx.get", lambda *a, **k: _Response([]))
    assert "No encontré «Xyzzy» en el mapa" in places_answer("¿Dónde queda Xyzzy?")
    monkeypatch.setattr(
        "iachat.places_tool.httpx.get",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("offline")),
    )
    assert "No pude consultar el mapa ahora" in places_answer("¿Dónde queda Xyzzy?")


def test_live_lookups_skip_web_search():
    assert is_tool_request("clima en Buenos Aires")
    assert is_tool_request("¿Dónde queda el Obelisco?")
    assert has_live_lookup("weather in London")
    assert plan_web_lookup("clima en Buenos Aires").action == "answer"
    assert plan_web_lookup("clima en Buenos Aires").reason == "local_tool"
    assert plan_web_lookup("¿Dónde queda el Obelisco?").action == "answer"


def test_weather_chat_returns_answer_without_model(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, "store", ConversationStore(str(tmp_path / "places.db")))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    monkeypatch.setattr(
        app_module, "get_backend",
        lambda: (_ for _ in ()).throw(AssertionError("model must not be called")),
    )
    calls = []
    monkeypatch.setattr("iachat.places_tool.httpx.get", _fake_http(calls))
    response = client.post("/api/chat", json={"text": "clima en Buenos Aires"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert "Ahora: 24 °C" in body["answer"]
    assert body["history"][-1]["content"] == body["answer"]
    assert len(body["history"]) == 2


def test_place_chat_returns_answer_without_model(monkeypatch, tmp_path):
    monkeypatch.setattr(app_module, "store", ConversationStore(str(tmp_path / "places2.db")))
    monkeypatch.setattr(app_module, "_signed_user", lambda cookie: "admin")
    monkeypatch.setattr(
        app_module, "get_backend",
        lambda: (_ for _ in ()).throw(AssertionError("model must not be called")),
    )
    calls = []
    monkeypatch.setattr("iachat.places_tool.REQUEST_SPACING_S", 0)
    monkeypatch.setattr("iachat.places_tool.httpx.get", _fake_http(calls))
    response = client.post("/api/chat", json={"text": "¿Dónde queda el Obelisco?"})
    assert response.status_code == 200, response.text
    assert "Coordenadas:" in response.json()["answer"]


def test_non_live_question_returns_none():
    assert places_chat_answer("contame un chiste") is None


def test_weak_top_hit_retries_without_article_and_prefers_local_match(monkeypatch):
    calls = []

    def fake_get(url, params=None, timeout=None, headers=None):
        calls.append(params["q"])
        if params["q"] == "el Obelisco":
            return _Response([{
                "display_name": "El Obelisco, Managua, Nicaragua",
                "lat": "12.08365", "lon": "-86.24589", "importance": 0.133,
                "osm_id": 1, "address": {"country_code": "ni"},
            }])
        return _Response([
            {
                "display_name": "Obelisco, Villafranca di Verona, Italia",
                "lat": "45.35", "lon": "10.84", "importance": 0.547,
                "osm_id": 2, "address": {"country_code": "it"},
            },
            {
                "display_name": "Obelisco, Avenida Corrientes, Buenos Aires, Argentina",
                "lat": "-34.60372", "lon": "-58.38159", "importance": 0.429,
                "osm_id": 3, "address": {"country_code": "ar"},
            },
        ])

    monkeypatch.setattr("iachat.places_tool.REQUEST_SPACING_S", 0)
    monkeypatch.setattr("iachat.places_tool.httpx.get", fake_get)
    answer = places_answer("¿Dónde queda el Obelisco?")
    assert calls == ["el Obelisco", "Obelisco"]
    assert "**Obelisco, Avenida Corrientes, Buenos Aires, Argentina**" in answer
    assert "Obelisco, Villafranca di Verona, Italia" in answer
    assert "Managua" not in answer


def test_strong_top_hit_uses_a_single_request(monkeypatch):
    calls = []

    def fake_get(url, params=None, timeout=None, headers=None):
        calls.append(params["q"])
        return _Response([{
            "display_name": "Torre Eiffel, París, Francia",
            "lat": "48.8584", "lon": "2.2945", "importance": 0.62,
            "osm_id": 9, "address": {"country_code": "fr"},
        }])

    monkeypatch.setattr("iachat.places_tool.httpx.get", fake_get)
    answer = places_answer("¿Dónde queda la Torre Eiffel?")
    assert calls == ["la Torre Eiffel"]
    assert "Torre Eiffel, París, Francia" in answer
