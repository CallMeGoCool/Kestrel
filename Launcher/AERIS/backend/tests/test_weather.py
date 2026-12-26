import unittest
from unittest.mock import patch

from app.services.weather import lookup_weather, weather_code_description


class WeatherServiceTests(unittest.TestCase):
    def test_lookup_uses_exact_geocoded_place_and_returns_metric_forecast(self):
        geocoding = {
            "results": [{
                "name": "Kirathoor", "admin1": "Tamil Nadu", "admin2": "Kanyakumari",
                "country": "India", "country_code": "IN", "latitude": 8.2, "longitude": 77.2,
                "population": 12000,
            }]
        }
        forecast = {
            "timezone": "Asia/Kolkata",
            "current": {
                "time": "2026-12-26T19:58", "temperature_2m": 27.1,
                "relative_humidity_2m": 78, "apparent_temperature": 30.0,
                "weather_code": 2, "precipitation": 0.0,
                "wind_speed_10m": 12.0, "wind_direction_10m": 210,
            },
            "daily": {
                "time": ["2026-12-26", "2026-12-27"],
                "weather_code": [2, 61], "temperature_2m_max": [30, 29],
                "temperature_2m_min": [24, 24], "precipitation_probability_max": [10, 40],
            },
        }
        with patch("app.services.weather._json_request", side_effect=[geocoding, forecast]):
            result = lookup_weather("Kirathoor, Kanyakumari, India")
        self.assertIn("Kirathoor", result["location"])
        self.assertEqual(result["timezone"], "Asia/Kolkata")
        self.assertEqual(result["current_time"], "26/12/2026, 07:58 PM")
        self.assertEqual(result["current"]["temperature_c"], 27.1)
        self.assertEqual(result["forecast"][0]["high_c"], 30)
        self.assertTrue(result["source_url"].startswith("https://api.open-meteo.com/"))

    def test_weather_codes_are_described(self):
        self.assertEqual(weather_code_description(0), "Clear sky")
        self.assertEqual(weather_code_description(95), "Thunderstorm")


if __name__ == "__main__":
    unittest.main()
