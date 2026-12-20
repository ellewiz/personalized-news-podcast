import time

import requests

# The National Weather Service API is free, keyless, and official U.S. government
# data — no signup, no rate-limit headaches. It does ask for a descriptive
# User-Agent identifying the app (not a real API key, just good citizenship).
USER_AGENT = "personalized-news-podcast (https://github.com/ellewiz/personalized-news-podcast)"
NWS_POINTS_URL = "https://api.weather.gov/points/{lat},{lon}"

# NWS returned 503 on its gridpoint forecast endpoint at 6 AM on both
# 2026-12-17 and 2026-12-18, and with no retry the episode silently shipped
# without weather both days. Retry NWS a few times, then fall back to
# Open-Meteo (also free and keyless) so the closer is almost never missing.
NWS_ATTEMPTS = 3
NWS_RETRY_WAIT_SECONDS = 15

OPEN_METEO_URL = (
    "https://api.open-meteo.com/v1/forecast?latitude={lat}&longitude={lon}"
    "&daily=weather_code,temperature_2m_max,temperature_2m_min,"
    "precipitation_probability_max,wind_speed_10m_max,wind_gusts_10m_max"
    "&temperature_unit=fahrenheit&wind_speed_unit=mph"
    "&timezone=America/New_York&forecast_days=1"
)

# WMO weather codes, as Open-Meteo reports them, in words a forecast would use.
_WMO_CODES = {
    0: "Clear", 1: "Mostly clear", 2: "Partly cloudy", 3: "Cloudy",
    45: "Fog", 48: "Freezing fog",
    51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle",
    56: "Light freezing drizzle", 57: "Freezing drizzle",
    61: "Light rain", 63: "Rain", 65: "Heavy rain",
    66: "Light freezing rain", 67: "Freezing rain",
    71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains",
    80: "Rain showers", 81: "Rain showers", 82: "Heavy rain showers",
    85: "Snow showers", 86: "Heavy snow showers",
    95: "Thunderstorms", 96: "Thunderstorms with hail", 99: "Thunderstorms with hail",
}


def _fetch_nws(lat: float, lon: float) -> dict:
    headers = {"User-Agent": USER_AGENT, "Accept": "application/geo+json"}

    points_resp = requests.get(
        NWS_POINTS_URL.format(lat=lat, lon=lon), headers=headers, timeout=30
    )
    points_resp.raise_for_status()
    forecast_url = points_resp.json()["properties"]["forecast"]

    forecast_resp = requests.get(forecast_url, headers=headers, timeout=30)
    forecast_resp.raise_for_status()
    periods = forecast_resp.json()["properties"]["periods"]

    today = next((p for p in periods if p.get("isDaytime")), periods[0])
    return {
        "period_name": today["name"],
        "temperature": today["temperature"],
        "temperature_unit": today["temperatureUnit"],
        "short_forecast": today["shortForecast"],
        "detailed_forecast": today["detailedForecast"],
    }


def _fetch_open_meteo(lat: float, lon: float) -> dict:
    resp = requests.get(
        OPEN_METEO_URL.format(lat=lat, lon=lon), headers={"User-Agent": USER_AGENT}, timeout=30
    )
    resp.raise_for_status()
    daily = resp.json()["daily"]
    code = daily["weather_code"][0]
    low = round(daily["temperature_2m_min"][0])
    precip = daily["precipitation_probability_max"][0]
    wind = round(daily["wind_speed_10m_max"][0])
    gusts = round(daily["wind_gusts_10m_max"][0])
    detail = [f"Low around {low} degrees Fahrenheit."]
    if precip is not None:
        detail.append(f"Chance of precipitation is {precip} percent.")
    detail.append(f"Wind up to {wind} miles per hour, with gusts as high as {gusts} miles per hour.")
    return {
        "period_name": "Today",
        "temperature": round(daily["temperature_2m_max"][0]),
        "temperature_unit": "F",
        "short_forecast": _WMO_CODES.get(code, "Mixed conditions"),
        "detailed_forecast": " ".join(detail),
    }


class WeatherUnavailable(Exception):
    """Both sources failed. nws_error is the last NWS error, for the alert."""

    def __init__(self, nws_error: Exception, fallback_error: Exception):
        self.nws_error = nws_error
        super().__init__(f"NWS: {nws_error}; Open-Meteo: {fallback_error}")


def fetch_forecast(lat: float, lon: float, log=print) -> tuple[dict, Exception | None]:
    """Today's daytime forecast for a lat/lon: NWS first (with retries), then
    Open-Meteo if NWS is still failing. Returns (forecast, last NWS error or
    None if NWS worked). Raises WeatherUnavailable only if both fail."""
    nws_error = None
    for attempt in range(1, NWS_ATTEMPTS + 1):
        try:
            return _fetch_nws(lat, lon), None
        except Exception as exc:
            nws_error = exc
            log(f"  NWS forecast attempt {attempt}/{NWS_ATTEMPTS} failed ({exc})")
            if attempt < NWS_ATTEMPTS:
                time.sleep(NWS_RETRY_WAIT_SECONDS)
    log("  falling back to Open-Meteo")
    try:
        return _fetch_open_meteo(lat, lon), nws_error
    except Exception as exc:
        raise WeatherUnavailable(nws_error, exc) from exc
