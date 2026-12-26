"""Location-aware current weather and short forecasts via Open-Meteo.

No API key is required. Geocoding and forecast data are fetched directly,
rather than asking a general search engine to guess a weather page.
"""
from __future__ import annotations

import json
import re
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError
from datetime import datetime

TIMEOUT = 12


class WeatherLookupError(RuntimeError):
    """Raised when a reliable location-specific forecast cannot be obtained."""


def _json_request(url: str) -> dict:
    request = Request(url, headers={"User-Agent": "AERIS-Local-Assistant/1.0", "Accept": "application/json"})
    try:
        with urlopen(request, timeout=TIMEOUT) as response:
            value = json.loads(response.read().decode("utf-8"))
    except (HTTPError, URLError, TimeoutError, json.JSONDecodeError, OSError) as exc:
        raise WeatherLookupError("The weather service could not be reached.") from exc
    if not isinstance(value, dict):
        raise WeatherLookupError("The weather service returned an invalid response.")
    return value


def _normalise(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", value.casefold()).strip()


def _geocode(location: str) -> dict:
    pieces = [location.strip()]
    first = location.split(",", 1)[0].strip()
    if first and first.casefold() != location.strip().casefold():
        pieces.append(first)

    results = []
    for query in pieces:
        payload = _json_request(
            "https://geocoding-api.open-meteo.com/v1/search?"
            + urlencode({"name": query, "count": 10, "language": "en", "format": "json"})
        )
        results = payload.get("results") or []
        if results:
            break

    if not results:
        raise WeatherLookupError(
            f"No reliable place match was found for '{location}'. Please provide a nearby town or district."
        )

    tokens = _normalise(location).split()
    exact = [item for item in results if _normalise(str(item.get("name", ""))) == _normalise(first)]
    candidates = exact or results

    def score(item: dict) -> tuple[int, int]:
        fields = " ".join(str(item.get(key, "")) for key in ("name", "admin1", "admin2", "admin3", "country"))
        normalized = _normalise(fields)
        matched = sum(1 for token in tokens if token and token in normalized)
        country_bonus = 2 if ("india" in tokens and item.get("country_code") == "IN") else 0
        return matched + country_bonus, int(item.get("population") or 0)

    ranked = sorted(candidates, key=score, reverse=True)
    if len(ranked) > 1 and score(ranked[0])[0] == score(ranked[1])[0]:
        first_place = (ranked[0].get("name"), ranked[0].get("admin1"), ranked[0].get("country"))
        second_place = (ranked[1].get("name"), ranked[1].get("admin1"), ranked[1].get("country"))
        if first_place != second_place and not any(token in _normalise(location) for token in ("india", "district", "tamil nadu", "kerala", "karnataka")):
            raise WeatherLookupError(
                f"'{location}' matches multiple places. Please add its district or state."
            )
    return ranked[0]


def weather_code_description(code: int | None) -> str:
    descriptions = {
        0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast",
        45: "Fog", 48: "Depositing rime fog", 51: "Light drizzle",
        53: "Moderate drizzle", 55: "Dense drizzle", 56: "Light freezing drizzle",
        57: "Dense freezing drizzle", 61: "Slight rain", 63: "Moderate rain",
        65: "Heavy rain", 66: "Light freezing rain", 67: "Heavy freezing rain",
        71: "Slight snow", 73: "Moderate snow", 75: "Heavy snow",
        77: "Snow grains", 80: "Slight rain showers", 81: "Moderate rain showers",
        82: "Violent rain showers", 85: "Slight snow showers", 86: "Heavy snow showers",
        95: "Thunderstorm", 96: "Thunderstorm with slight hail",
        99: "Thunderstorm with heavy hail",
    }
    return descriptions.get(code, "Conditions unavailable")


def lookup_weather(location: str) -> dict:
    """Return current conditions and a three-day forecast for one geocoded place."""
    if not isinstance(location, str) or not location.strip():
        raise WeatherLookupError("Please specify a town, city, or district.")
    place = _geocode(location.strip())
    params = {
        "latitude": place["latitude"],
        "longitude": place["longitude"],
        "current": ",".join((
            "temperature_2m", "relative_humidity_2m", "apparent_temperature",
            "is_day", "precipitation", "weather_code", "wind_speed_10m",
            "wind_direction_10m",
        )),
        "daily": ",".join(("weather_code", "temperature_2m_max", "temperature_2m_min", "precipitation_probability_max", "sunrise", "sunset")),
        "forecast_days": 3,
        "timezone": "auto",
        "wind_speed_unit": "kmh",
        "temperature_unit": "celsius",
    }
    forecast_url = "https://api.open-meteo.com/v1/forecast?" + urlencode(params)
    data = _json_request(forecast_url)
    current = data.get("current")
    daily = data.get("daily")
    if not isinstance(current, dict) or not isinstance(daily, dict):
        raise WeatherLookupError("The weather service did not return current conditions.")
    place_name = ", ".join(str(place.get(key)) for key in ("name", "admin1", "country") if place.get(key))
    current_time = str(current.get("time", ""))
    try:
        local_time = datetime.fromisoformat(current_time)
        display_time = local_time.strftime("%d/%m/%Y, %I:%M %p")
    except ValueError:
        display_time = current_time
    forecast = []
    dates = daily.get("time", [])
    codes = daily.get("weather_code", [])
    highs = daily.get("temperature_2m_max", [])
    lows = daily.get("temperature_2m_min", [])
    rain = daily.get("precipitation_probability_max", [])
    for index, date in enumerate(dates[:3]):
        try:
            display_date = datetime.fromisoformat(date).strftime("%d/%m/%Y")
        except (TypeError, ValueError):
            display_date = str(date)
        code = codes[index] if index < len(codes) else None
        forecast.append({
            "date": display_date,
            "conditions": weather_code_description(code),
            "high_c": highs[index] if index < len(highs) else None,
            "low_c": lows[index] if index < len(lows) else None,
            "precipitation_probability": rain[index] if index < len(rain) else None,
        })
    return {
        "location": place_name,
        "timezone": data.get("timezone", "local time"),
        "current_time": display_time,
        "current": {
            "temperature_c": current.get("temperature_2m"),
            "feels_like_c": current.get("apparent_temperature"),
            "humidity_percent": current.get("relative_humidity_2m"),
            "conditions": weather_code_description(current.get("weather_code")),
            "precipitation_mm": current.get("precipitation"),
            "wind_speed_kmh": current.get("wind_speed_10m"),
            "wind_direction_degrees": current.get("wind_direction_10m"),
        },
        "forecast": forecast,
        "source_url": forecast_url,
        "provider": "Open-Meteo",
    }
}
