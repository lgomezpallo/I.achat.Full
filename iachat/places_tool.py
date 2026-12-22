"""Live weather and place lookups with free open services (no key).

Open-Meteo provides geocoding and forecasts; Nominatim (OpenStreetMap)
provides place search. Answers carry exact data and links. When the service
fails or the place is unknown, the answer says so instead of guessing.
"""
from __future__ import annotations

import logging
import re
import time
from datetime import date, timedelta

import httpx

logger = logging.getLogger("iachat.places")

GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "IAchat/1.0 (+https://ia-chat.duckdns.org)"
REQUEST_TIMEOUT_S = 15.0
FORECAST_DAYS = 7
REQUEST_SPACING_S = 1.1
# IAchat serves Argentina: a local match wins when its global relevance is comparable.
LOCAL_COUNTRY_CODE = "ar"
LOCAL_BOOST = 1.5
GOOD_IMPORTANCE = 0.2

_WEEKDAYS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
_MONTHS = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "septiembre": 9, "setiembre": 9, "octubre": 10,
    "noviembre": 11, "diciembre": 12,
}
_WEEKDAYS_ES = {name: index for index, name in enumerate(_WEEKDAYS)}
_WEEKDAYS_EN = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}

_WEATHER_INTENT = re.compile(
    r"(?i)(?:"
    r"\bclima\b|\bweather\b"
    r"|\bpron[oó]stico\s+(?:del?\s+tiempo|meteorol[oó]gico)\b|\bforecast\b"
    r"|\b(?:qu[eé]|c[oó]mo)\s+(?:est[aá]|hace|va\s+a\s+hacer|estar[aá]|har[aá])\s+(?:el\s+)?tiempo\b"
    r"|\b(?:qu[eé]|c[oó]mo)\s+tiempo\s+(?:hace|va\s+a\s+hacer|har[aá]|estar[aá])\b"
    r"|\b(?:va\s+a\s+)?(?:llover|nevar)\b|\b(?:llueve|nieva)\b"
    r"|\bwill\s+it\s+(?:rain|snow)\b"
    r"|\b(?:cu[aá]l\s+es|qu[eé])\s+la\s+temperatura\b"
    r"|\btemperatura\s+(?:en|para|hoy|mañana|actual|m[aá]xima|m[ií]nima)\b"
    r"|\btemperature\s+(?:in|for|today|tomorrow|now)\b"
    r"|\bhace\s+(?:fr[ií]o|calor)\s+en\b"
    r"|\b(?:humedad|sensaci[oó]n\s+t[eé]rmica)\b\s+(?:en|de|para)\b"
    r")"
)
_WEATHER_KEYWORDS = (
    r"(?:clima|weather|pron[oó]stico|forecast|tiempo|temperatura|llover|"
    r"nevar|llueve|nieva|fr[ií]o|calor|humedad)"
)
_LOC_AFTER = re.compile(
    r"(?i)" + _WEATHER_KEYWORDS
    + r"[^?¿!¡\n]{0,40}?(?:\ben\b|\bde\b|\bpara\b|\bin\b|\bfor\b)\s*(.+)$"
)
_LOC_FALLBACK = re.compile(r"(?i)\b(?:en|in)\s+([^?¿!¡\n]+)")
_TRAILING_WEATHER = re.compile(
    r"(?i)[\s,]+(?:va\s+a\s+(?:llover|nevar|hacer\s+(?:fr[ií]o|calor))|"
    r"llover[aá]?|llueve|nieva|hace\s+(?:fr[ií]o|calor)|(?:el\s+)?(?:clima|tiempo)|"
    r"will\s+it\s+(?:rain|snow)).*$"
)
_LOCAL_ONLY = re.compile(
    r"(?i)\b(?:clima|weather|llover|lluvia|nevar|pron[oó]stico|forecast|"
    r"el\s+tiempo|tiempo\s+hace)\b"
)

_TIME_TOKEN = (
    r"(?:hoy|ahora(?:\s+mismo)?|pasado\s+mañana|mañana|"
    r"esta\s+(?:semana|mañana|tarde|noche)|toda\s+la\s+semana|"
    r"pr[oó]ximos?\s+d[ií]as?|(?:el\s+)?fin\s+de\s+semana|"
    r"por\s+la\s+(?:mañana|tarde|noche)|"
    r"(?:el\s+)?(?:lunes|martes|mi[eé]rcoles|jueves|viernes|s[aá]bado|domingo)|"
    r"(?:on\s+)?(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)|"
    r"(?:today|tonight|tomorrow|now|this\s+week|weekend)|"
    r"(?:el\s+)?\d{1,2}\s+de\s+(?:" + "|".join(_MONTHS) + r")(?:\s+de\s+\d{4})?|"
    r"\d{1,2}/\d{1,2}(?:/\d{2,4})?|\d{4}-\d{2}-\d{2}|"
    r"(?:para|de|for)\s+(?:hoy|mañana|tomorrow|today)|"
    r"(?:por\s+favor|gracias|please))"
)
_TRAILING_TIME = re.compile(r"(?i)[\s,;]+" + _TIME_TOKEN + r"\s*$")
_LEADING_FILLER = re.compile(
    r"(?i)^(?:la\s+ciudad\s+de|ciudad\s+de|el\s+municipio\s+de|the\s+city\s+of)\s+"
)

_ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_SLASH_DATE = re.compile(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?\b")
_TEXT_DATE = re.compile(
    r"(?i)\b(\d{1,2})\s+de\s+(" + "|".join(_MONTHS) + r")(?:\s+(?:de|del)\s+(\d{4}))?\b"
)

_WEATHER_CODES = {
    0: "despejado", 1: "mayormente despejado", 2: "parcialmente nublado",
    3: "nublado", 45: "niebla", 48: "niebla con escarcha",
    51: "llovizna leve", 53: "llovizna moderada", 55: "llovizna intensa",
    56: "llovizna helada leve", 57: "llovizna helada intensa",
    61: "lluvia leve", 63: "lluvia moderada", 65: "lluvia fuerte",
    66: "lluvia helada leve", 67: "lluvia helada fuerte",
    71: "nieve leve", 73: "nieve moderada", 75: "nieve fuerte",
    77: "granos de nieve", 80: "chubascos leves", 81: "chubascos moderados",
    82: "chubascos fuertes", 85: "chubascos de nieve leves",
    86: "chubascos de nieve fuertes", 95: "tormenta",
    96: "tormenta con granizo leve", 99: "tormenta con granizo fuerte",
}


class PlacesError(RuntimeError):
    """Safe, short error code; it never contains credentials or raw responses."""


def _clean_query(value: str) -> str:
    value = re.sub(r"(?i)^[\s¿¡\"'(]+", "", str(value or ""))
    value = re.sub(r"[?¿!¡\"')]+$", "", value)
    for _ in range(5):
        before = value
        value = _TRAILING_TIME.sub("", value).strip(" ,;:-")
        if value == before:
            break
    value = _LEADING_FILLER.sub("", value).strip()
    return " ".join(value.split())


def _parse_when(text: str) -> tuple[str, object]:
    lower = text.lower()
    today = date.today()
    if re.search(r"(?i)\bpasado\s+ma[ñn]ana\b", lower):
        return ("offset", 2)
    for pattern, kind in ((_ISO_DATE, "iso"), (_SLASH_DATE, "slash"), (_TEXT_DATE, "text")):
        match = pattern.search(text)
        if not match:
            continue
        try:
            if kind == "iso":
                parsed = date(int(match.group(1)), int(match.group(2)), int(match.group(3)))
            elif kind == "slash":
                day_value, month_value = int(match.group(1)), int(match.group(2))
                year_value = int(match.group(3)) if match.group(3) else today.year
                if year_value < 100:
                    year_value += 2000
                parsed = date(year_value, month_value, day_value)
            else:
                day_value = int(match.group(1))
                month_value = _MONTHS[match.group(2).lower()]
                year_value = int(match.group(3)) if match.group(3) else today.year
                parsed = date(year_value, month_value, day_value)
            return ("date", parsed.isoformat())
        except (ValueError, KeyError):
            continue
    for name, index in _WEEKDAYS_ES.items():
        if re.search(r"(?i)\b" + name + r"\b", lower):
            return ("weekday", index)
    for name, index in _WEEKDAYS_EN.items():
        if re.search(r"(?i)\b" + name + r"\b", lower):
            return ("weekday", index)
    if re.search(r"(?i)\b(?:fin\s+de\s+semana|weekend)\b", lower):
        return ("weekend", None)
    if re.search(r"(?i)\b(?:esta\s+semana|toda\s+la\s+semana|pr[oó]ximos?\s+d[ií]as?|this\s+week)\b", lower):
        return ("week", None)
    if re.search(r"(?i)\bma[ñn]ana\b", lower) and not re.search(
        r"(?i)\b(?:esta|por\s+la|a\s+la|de\s+la)\s+ma[ñn]ana\b", lower
    ):
        return ("offset", 1)
    if re.search(r"(?i)\btomorrow\b", lower):
        return ("offset", 1)
    return ("today", None)


def _extract_location(text: str) -> str:
    match = _LOC_AFTER.search(text)
    if not match:
        match = _LOC_FALLBACK.search(text)
        if not match:
            return ""
        location = _TRAILING_WEATHER.sub("", match.group(1))
    else:
        location = match.group(1)
    location = re.sub(r"[.]+$", "", location.strip())
    return _clean_query(location)


def parse_weather_request(text: str) -> tuple[str, tuple[str, object], bool] | None:
    """Return ``(location, (kind, value), allow_missing)`` or None."""
    if not isinstance(text, str):
        return None
    value = " ".join(text.split())
    if not value or len(value) > 500:
        return None
    if not _WEATHER_INTENT.search(value):
        return None
    location = _extract_location(value)
    allow_missing = bool(_LOCAL_ONLY.search(value))
    return location, _parse_when(value), allow_missing


def is_weather_request(text: str) -> bool:
    parsed = parse_weather_request(text)
    if parsed is None:
        return False
    location, _, allow_missing = parsed
    return bool(location or allow_missing)


# --- place search (Nominatim) -------------------------------------------

_PLACE_TRIGGERS = (
    re.compile(r"(?i)\bd[oó]nde\s+(?:queda|se\s+encuentra|se\s+ubica)\b\s*(.+)$"),
    re.compile(r"(?i)\bd[oó]nde\s+est[aá]\s+ubicad[oa]\b\s*(.+)$"),
    re.compile(r"(?i)\bd[oó]nde\s+est[aá]\b\s*(.+)$"),
    re.compile(r"(?i)\bubicaci[oó]n\s+(?:de|del)\b\s*(.+)$"),
    re.compile(r"(?i)\bcoordenadas\s+(?:de|del)\b\s*(.+)$"),
    re.compile(r"(?i)\bc[oó]mo\s+(?:llego|llegar)\s+(?:a|hasta|al)\b\s*(.+)$"),
    re.compile(r"(?i)\b(?:busc[aá](?:me)?|mostr[aá](?:me)?|encontr[aá](?:me)?)\b\s*(.+?)\s*\ben\s+(?:el\s+|un\s+)?mapa\b.*$"),
    re.compile(r"(?i)\b(?:where\s+is|location\s+of|coordinates\s+of|how\s+to\s+get\s+to)\b\s*(.+)$"),
)
_PLACE_PERSONAL = re.compile(r"(?i)^\s*(?:mi|mis|tu|tus|su|sus|nuestro|nuestra|nuestros|nuestras)\b")
_PLACE_LEADING_ARTICLE = re.compile(r"(?i)^(?:el|la|los|las|the)\s+(.+)$")


def extract_place_query(text: str) -> str | None:
    if not isinstance(text, str):
        return None
    value = " ".join(text.split())
    if not value or len(value) > 500:
        return None
    for pattern in _PLACE_TRIGGERS:
        match = pattern.search(value)
        if not match:
            continue
        query = _clean_query(match.group(1))
        query = re.sub(r"(?i)^en\s+el\s+mapa\s+", "", query)
        if len(query) < 2 or len(query) > 200:
            return None
        if _PLACE_PERSONAL.match(query):
            return None
        return query
    return None


def is_places_request(text: str) -> bool:
    return extract_place_query(text) is not None


def has_live_lookup(text: str) -> bool:
    """True when a local live service (weather or places) handles the message."""
    return is_weather_request(text) or is_places_request(text)


# --- HTTP -----------------------------------------------------------------

def _get_json(url: str, params: dict, timeout: float = REQUEST_TIMEOUT_S):
    try:
        response = httpx.get(
            url, params=params, timeout=timeout,
            headers={"User-Agent": USER_AGENT, "Accept-Language": "es"},
        )
    except Exception as exc:
        raise PlacesError("places_unavailable") from exc
    if response.status_code != 200:
        raise PlacesError("places_http_%d" % response.status_code)
    try:
        return response.json()
    except ValueError as exc:
        raise PlacesError("places_invalid_response") from exc


def geocode_place(query: str) -> dict | None:
    """Resolve a place name with Open-Meteo geocoding; None when not found."""
    candidates = [query]
    if "," in query:
        head = query.split(",", 1)[0].strip()
        if head and head != query:
            candidates.append(head)
    for name in candidates:
        data = _get_json(GEOCODING_URL, {
            "name": name, "count": 1, "language": "es", "format": "json",
        })
        results = data.get("results") if isinstance(data, dict) else None
        if results:
            return results[0]
    return None


def fetch_forecast(place: dict) -> dict:
    return _get_json(FORECAST_URL, {
        "latitude": place["latitude"],
        "longitude": place["longitude"],
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,weather_code,wind_speed_10m",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "timezone": "auto",
        "forecast_days": FORECAST_DAYS,
    })


def _number(value) -> int | None:
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        return None


def _describe(code) -> str:
    try:
        return _WEATHER_CODES.get(int(code), "")
    except (TypeError, ValueError):
        return ""


def _place_label(place: dict) -> str:
    parts = [str(place.get("name") or "").strip()]
    for key in ("admin1", "country"):
        value = str(place.get(key) or "").strip()
        if value and value not in parts:
            parts.append(value)
    return ", ".join(part for part in parts if part)


def _day_line(daily: dict, index: int, prefix: str = "") -> str:
    def at(key):
        values = daily.get(key) or []
        return values[index] if index < len(values) else None
    high, low = _number(at("temperature_2m_max")), _number(at("temperature_2m_min"))
    description = _describe(at("weather_code"))
    rain = _number(at("precipitation_probability_max"))
    try:
        day = date.fromisoformat(str(at("time")))
        label = _WEEKDAYS[day.weekday()] + " " + "%02d/%02d" % (day.day, day.month)
    except (TypeError, ValueError):
        label = ""
    pieces = []
    if high is not None and low is not None:
        pieces.append("máxima %d °C, mínima %d °C" % (high, low))
    if description:
        pieces.append(description)
    if rain is not None:
        pieces.append("probabilidad de lluvia %d %%" % rain)
    head = (prefix + " (" + label + ")") if prefix else label
    return head + ": " + ", ".join(pieces) + "." if pieces else head


def _format_weather(place: dict, data: dict, when: tuple[str, object]) -> str:
    header = "**Clima en " + _place_label(place) + "**"
    daily = data.get("daily") if isinstance(data, dict) else None
    if not isinstance(daily, dict) or not daily.get("time"):
        return header + "\n\nEl servicio no devolvió un pronóstico válido. Probá de nuevo en un minuto."
    times = [str(item) for item in daily.get("time") or []]
    dates = []
    for item in times:
        try:
            dates.append(date.fromisoformat(item))
        except ValueError:
            dates.append(None)
    today_date = dates[0] if dates and dates[0] else date.today()
    kind, value = when
    lines = []
    target_index = None
    if kind == "today":
        current = data.get("current") if isinstance(data.get("current"), dict) else {}
        if current:
            now_parts = []
            temperature = _number(current.get("temperature_2m"))
            feels = _number(current.get("apparent_temperature"))
            humidity = _number(current.get("relative_humidity_2m"))
            wind = _number(current.get("wind_speed_10m"))
            description = _describe(current.get("weather_code"))
            if temperature is not None:
                now_parts.append("%d °C" % temperature)
            if feels is not None:
                now_parts.append("sensación térmica %d °C" % feels)
            if description:
                now_parts.append(description)
            if humidity is not None:
                now_parts.append("humedad %d %%" % humidity)
            if wind is not None:
                now_parts.append("viento %d km/h" % wind)
            if now_parts:
                lines.append("Ahora: " + ", ".join(now_parts) + ".")
        target_index = 0
        prefix = "Hoy"
    elif kind == "offset":
        target_index = int(value)
        target_date = today_date + timedelta(days=target_index)
        target_index = next((i for i, d in enumerate(dates) if d == target_date), None)
        prefix = "Mañana" if target_index == 1 else ""
        if target_index is None:
            return header + "\n\nEl pronóstico llega hasta %d días adelante. Decime una fecha dentro de ese rango." % FORECAST_DAYS
    elif kind == "date":
        target = date.fromisoformat(str(value))
        target_index = next((i for i, d in enumerate(dates) if d == target), None)
        prefix = ""
        if target_index is None:
            if target < today_date:
                return header + "\n\nEl pronóstico arranca hoy: para fechas pasadas no hay datos. Decime una fecha de hoy en adelante."
            return header + "\n\nEl pronóstico llega hasta %d días adelante. Decime una fecha dentro de ese rango." % FORECAST_DAYS
    elif kind == "weekday":
        target_index = next((i for i, d in enumerate(dates) if d and d.weekday() == value), None)
        prefix = ""
        if target_index is None:
            return header + "\n\nEse día queda fuera del pronóstico: llego hasta %d días adelante. Decime un día dentro de ese rango." % FORECAST_DAYS
    elif kind == "weekend":
        indexes = [i for i, d in enumerate(dates) if d and d.weekday() in (5, 6)]
        if not indexes:
            return header + "\n\nEl fin de semana queda fuera del pronóstico: llego hasta %d días adelante. Decime un día dentro de ese rango." % FORECAST_DAYS
        lines += [_day_line(daily, i) for i in indexes]
        return "\n\n".join([header, "\n".join(lines)])
    elif kind == "week":
        lines += [_day_line(daily, i) for i in range(len(dates))]
        return "\n\n".join([header, "\n".join(lines)])
    else:
        target_index = 0
        prefix = ""
    if target_index is not None:
        lines.append(_day_line(daily, target_index, prefix))
    return "\n\n".join([header, "\n".join(lines)])


def weather_answer(text: str) -> str | None:
    parsed = parse_weather_request(text)
    if parsed is None:
        return None
    location, when, allow_missing = parsed
    if not location:
        if not allow_missing:
            return None
        return "¿De qué ciudad o lugar querés el clima? Escribí, por ejemplo: «clima en Buenos Aires»."
    try:
        place = geocode_place(location)
        if place is None:
            return (
                "No encontré el lugar «" + location + "». Revisá el nombre o "
                "probá con la ciudad y el país."
            )
        data = fetch_forecast(place)
    except Exception:
        logger.warning("IACHAT_WEATHER_FAILED")
        return (
            "No pude consultar el clima ahora: el servicio meteorológico no "
            "respondió. Probá de nuevo en un minuto."
        )
    return _format_weather(place, data, when)


def _importance(item: dict) -> float:
    try:
        return float(item.get("importance") or 0)
    except (TypeError, ValueError):
        return 0.0


def _score(item: dict) -> float:
    score = _importance(item)
    address = item.get("address") if isinstance(item.get("address"), dict) else {}
    if str(address.get("country_code") or "").lower() == LOCAL_COUNTRY_CODE:
        score *= LOCAL_BOOST
    return score


def _nominatim_search(query: str) -> list:
    data = _get_json(NOMINATIM_URL, {
        "q": query, "format": "jsonv2", "limit": 5,
        "addressdetails": 1, "accept-language": "es",
    })
    return [item for item in data if isinstance(item, dict)] if isinstance(data, list) else []


def search_places(query: str) -> list[dict]:
    """Search Nominatim, retry without a leading article when the top hit is weak."""
    results = _nominatim_search(query)
    stripped = _PLACE_LEADING_ARTICLE.match(query)
    if results and _importance(results[0]) >= GOOD_IMPORTANCE:
        return results
    if stripped:
        if REQUEST_SPACING_S > 0:
            # Respect the Nominatim usage policy: at most one request per second.
            time.sleep(REQUEST_SPACING_S)
        try:
            extra = _nominatim_search(stripped.group(1))
        except Exception:
            extra = []
        if extra:
            results = extra
    elif not results:
        return results
    unique = {}
    for item in results:
        key = (item.get("display_name"), item.get("lat"), item.get("lon"))
        unique.setdefault(key, item)
    return sorted(unique.values(), key=_score, reverse=True)


def places_answer(text: str) -> str | None:
    query = extract_place_query(text)
    if query is None:
        return None
    try:
        results = search_places(query)
    except Exception:
        logger.warning("IACHAT_PLACES_FAILED")
        return (
            "No pude consultar el mapa ahora: el servicio de lugares no "
            "respondió. Probá de nuevo en un minuto."
        )
    if not results:
        return (
            "No encontré «" + query + "» en el mapa. Probá con el nombre "
            "completo o agregá la ciudad o el país."
        )
    top = results[0]
    try:
        lat, lon = float(top.get("lat")), float(top.get("lon"))
    except (TypeError, ValueError):
        return "No pude leer la ubicación que devolvió el mapa. Probá de nuevo."
    name = re.sub(r"[\[\]\r\n]+", " ", str(top.get("display_name") or query)).strip()
    coordinate = "%.5f, %.5f" % (lat, lon)
    lines = [
        "**" + name + "**",
        "Coordenadas: " + coordinate,
        "[Ver en OpenStreetMap](https://www.openstreetmap.org/?mlat=%.5f&mlon=%.5f#map=16/%.5f/%.5f)"
        % (lat, lon, lat, lon),
    ]
    if re.search(r"(?i)\b(?:c[oó]mo\s+llego|c[oó]mo\s+llegar|how\s+to\s+get)\b", text):
        lines.append(
            "[Cómo llegar con Google Maps](https://www.google.com/maps/dir/?api=1&destination=%.5f,%.5f)"
            % (lat, lon)
        )
    extras = []
    for item in results[1:4]:
        other = re.sub(r"[\[\]\r\n]+", " ", str(item.get("display_name") or "")).strip()
        if other and other != name:
            extras.append(other)
    if extras:
        lines.append("Otras coincidencias: " + "; ".join(extras) + ".")
    return "\n\n".join(lines)


def places_chat_answer(text: str) -> str | None:
    """Weather or place request answer, or None when the message is not one."""
    answer = weather_answer(text)
    if answer is not None:
        return answer
    return places_answer(text)
