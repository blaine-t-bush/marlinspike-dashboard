import datetime
import logging
import requests
from dataclasses import dataclass
from zoneinfo import ZoneInfo


log = logging.getLogger(__name__)

# SL gives local times without an offset, whatever timezone the server is in
SL_TIMEZONE = ZoneInfo('Europe/Stockholm')


@dataclass
class Departure:
    destination: str
    scheduled: datetime.datetime
    expected: datetime.datetime
    cancelled: bool
    line: str
    live: bool  # expected is a prediction from tracking the vehicle, not just the timetable

    def minutes_left(self):
        delta = self.expected - datetime.datetime.now(datetime.timezone.utc)
        return max(0, int(delta.total_seconds() // 60))


class stations():

    def __init__(self, update_interval=10):
        self.update_interval = update_interval
        self.stations = [{"name" : "Bredäng",
                          "stop_id": 9289,
                          "line": 13,
                          "direction": 1},
                         {"name": "Ålgrytevägen",
                          "stop_id": 1793,
                          "line": 163,
                          "direction": 2}]
        self.last_update = None


    def update(self):
        for station in self.stations:
            try:
                station['departures'] = fetch_departures(station)
            except (requests.RequestException, KeyError, ValueError) as e:
                log.warning('Could not get departures for %s: %s', station['name'], e)
                station['departures'] = None
        self.last_update = datetime.datetime.now(datetime.timezone.utc)


    def next_departures(self):
        """
        Returns the list of stations tracked by the dashboard, fetching new
        departures if the last ones are older than update_interval seconds.
        Each station's 'departures' is a list of Departure, or None if they
        could not be fetched.
        """
        now = datetime.datetime.now(datetime.timezone.utc)
        if self.last_update is None or (now - self.last_update).total_seconds() > self.update_interval:
            self.update()
        return self.stations


class Stop():
    """
    All departures from one stop in one direction. Keeps the last known ones
    when SL can't be reached.
    """

    def __init__(self, stop_id, direction, update_interval=30):
        self.station = {'stop_id': stop_id, 'direction': direction, 'forecast': 1200}
        self.update_interval = update_interval
        self.departures = None
        self.last_attempt = None
        self.last_update = None


    def update(self):
        now = datetime.datetime.now(SL_TIMEZONE)
        if self.last_attempt and (now - self.last_attempt).total_seconds() < self.update_interval:
            return
        self.last_attempt = now
        try:
            self.departures = fetch_departures(self.station)
            self.last_update = now
        except (requests.RequestException, KeyError, ValueError) as e:
            log.warning('Could not get departures for stop %s: %s', self.station['stop_id'], e)


def fetch_departures(station):
    """
    9289 = Bredäng station
    1793 = Ålgrytevägen
    4466 = Strömmadal
    """
    url = f"https://transport.integration.sl.se/v1/sites/{station['stop_id']}/departures"
    params = {'line': station.get('line'),  # None is left out: all lines
              'direction': station['direction'],
              'forecast': station.get('forecast', 120)}

    r = requests.get(url, params=params, timeout=5)
    r.raise_for_status()

    departures = []
    for i in r.json()['departures']:
        scheduled = parse_time(i['scheduled'])
        expected = parse_time(i['expected']) if 'expected' in i else scheduled
        departures.append(Departure(i['destination'], scheduled, expected, is_cancelled(i),
                                    i['line']['designation'], is_live(i)))

    return departures


def parse_time(time):
    return datetime.datetime.strptime(time, '%Y-%m-%dT%H:%M:%S').replace(tzinfo=SL_TIMEZONE)


def is_cancelled(departure):
    # A cancelled departure often still has the state EXPECTED, with the
    # cancellation only given on its journey or in its deviations
    return (departure['state'] == 'CANCELLED'
            or departure['journey']['state'] == 'CANCELLED'
            or any(d.get('consequence') == 'CANCELLED' for d in departure.get('deviations', [])))


def is_live(departure):
    # Without a prediction_state the vehicle isn't tracked yet, and expected
    # just repeats the timetable
    journey = departure['journey']
    return (journey.get('prediction_state') == 'NORMAL'
            and journey['state'] not in ('FASTPROGRESS', 'SLOWPROGRESS', 'NOPROGRESS'))
