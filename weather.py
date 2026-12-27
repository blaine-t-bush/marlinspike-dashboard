import datetime
import logging
import time
import requests
from dataclasses import dataclass
from zoneinfo import ZoneInfo

log = logging.getLogger(__name__)

TIMEZONE = ZoneInfo('Europe/Stockholm')

CACHE_SECONDS = 300  # the nowcast is updated every five minutes
_cache = {}

FORECAST_CACHE_SECONDS = 1800
FORECAST_MAX_AGE = 6 * 3600  # an older forecast than this isn't shown when met.no can't be reached
FORECAST_HOURS = 16  # from the morning, the rest of the day; from the evening, the next morning
_forecast_cache = {}

@dataclass
class Weather:
  air_temperature: float
  precipitation_rate: float
  wind_speed: float
  wind_speed_of_gust: float
  wind_from_direction: float

@dataclass
class Forecast:
  now: float
  high: float
  low: float
  expect: list[str]  # one or two short lines, like ['Expect rain', 'from 12:00']

def get_weather(lat: float = 59.0, lon: float = 18.0) -> Weather | None:
  """Returns the current weather, or None if it could not be fetched."""
  cached = _cache.get((lat, lon))
  if cached and time.monotonic() - cached[0] < CACHE_SECONDS:
    return cached[1]

  try:
    weather = fetch_weather(lat, lon)
  except (requests.RequestException, KeyError, IndexError, ValueError) as e:
    log.warning('Could not get weather: %s', e)
    return None

  _cache[(lat, lon)] = (time.monotonic(), weather)
  return weather

def fetch_weather(lat: float, lon: float) -> Weather:
  response = requests.get(f'https://api.met.no/weatherapi/nowcast/2.0/complete?lat={lat}&lon={lon}', timeout=5, headers={
    'User-Agent': 'https://github.com/blaine-t-bush/marlinspike-dashboard'
  })
  response.raise_for_status()
  data_now = response.json()["properties"]["timeseries"][0]["data"]["instant"]["details"]
  return Weather(data_now["air_temperature"],
                 data_now["precipitation_rate"],
                 data_now["wind_speed"],
                 data_now["wind_speed_of_gust"],
                 data_now["wind_from_direction"])

def get_forecast(lat: float, lon: float) -> Forecast | None:
  """Returns the forecast for the next FORECAST_HOURS, or None if it could not be fetched."""
  cached = _forecast_cache.get((lat, lon))
  if not cached or time.monotonic() - cached[0] >= FORECAST_CACHE_SECONDS:
    try:
      cached = (time.monotonic(), fetch_hours(lat, lon))
      _forecast_cache[(lat, lon)] = cached
    except (requests.RequestException, KeyError, ValueError) as e:
      log.warning('Could not get forecast: %s', e)
      if not cached or time.monotonic() - cached[0] >= FORECAST_MAX_AGE:
        return None
  return summarise(cached[1], datetime.datetime.now(datetime.timezone.utc))

def fetch_hours(lat: float, lon: float) -> list[tuple[datetime.datetime, float, str]]:
  """Returns the start, temperature and weather symbol of each forecast hour."""
  response = requests.get(f'https://api.met.no/weatherapi/locationforecast/2.0/complete?lat={lat}&lon={lon}', timeout=5, headers={
    'User-Agent': 'https://github.com/blaine-t-bush/marlinspike-dashboard'
  })
  response.raise_for_status()
  return [(datetime.datetime.fromisoformat(t["time"]),
           t["data"]["instant"]["details"]["air_temperature"],
           t["data"]["next_1_hours"]["summary"]["symbol_code"])
          for t in response.json()["properties"]["timeseries"] if "next_1_hours" in t["data"]]

def summarise(hours: list[tuple[datetime.datetime, float, str]], now: datetime.datetime) -> Forecast | None:
  hour = datetime.timedelta(hours=1)
  hours = [h for h in hours if now - hour < h[0] <= now + FORECAST_HOURS * hour]
  if not hours:
    return None
  temperatures = [h[1] for h in hours]
  return Forecast(temperatures[0], max(temperatures), min(temperatures), expect(hours))

def expect(hours: list[tuple[datetime.datetime, float, str]]) -> list[str]:
  """Describes the worst precipitation of the hours, and when it starts, or stops if it's already here."""
  falling = [precipitation(symbol) for _, _, symbol in hours]
  severity, name = max(falling, key=lambda p: p[0])
  if severity == 0:
    return ['Stays dry']
  clock = lambda i: hours[i][0].astimezone(TIMEZONE).strftime('%H:%M')
  if falling[0][0] < severity:
    return [f'Expect {name}', f'from {clock(falling.index((severity, name)))}']
  dry = next((i for i, p in enumerate(falling) if p[0] == 0), None)
  return [name.capitalize(), 'all day' if dry is None else f'until {clock(dry)}']

def precipitation(symbol: str) -> tuple[int, str]:
  """Returns how bad the precipitation of a met.no weather symbol is, from 0 to 3, and its name."""
  kind = next((k for k in ('snow', 'sleet', 'rain') if k in symbol), None)
  if kind is None:
    return 0, 'dry'
  if symbol.startswith('heavy'):
    return 3, f'heavy {kind}'
  if symbol.startswith('light'):
    return 1, f'light {kind}'
  return 2, kind
