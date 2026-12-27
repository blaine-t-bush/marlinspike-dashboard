import datetime
import json
import logging
import resource
import signal
import subprocess
import sys
import time
import icalendar
import recurring_ical_events
import requests
from urllib.parse import unquote, urlsplit
from zoneinfo import ZoneInfo


log = logging.getLogger(__name__)

TIMEZONE = ZoneInfo('Europe/Stockholm')
EVENING = 15  # from this hour, a day without more meetings shows tomorrow's first

# Anyone can send an invitation, so the calendar is read in a process of its own with
# limits: an event that repeats every second would otherwise take all time and memory
EVENT_SECONDS = 1  # an event that takes longer to read is skipped
READ_SECONDS = 15
READ_BYTES = 1024 ** 3


class Calendar():
    """
    A Google calendar, read from its secret address in iCal format. Anyone with
    the address can read the calendar, so it must not end up in the log.
    """

    def __init__(self, url, update_interval=300):
        self.url = url
        self.update_interval = update_interval
        self.starts = None  # of today's and tomorrow's meetings, as of read_day
        self.read_day = None
        self.last_attempt = None
        # https://calendar.google.com/calendar/ical/<owner>/private-.../basic.ics
        path = urlsplit(url).path.split('/')
        self.owner = unquote(path[3]).lower() if len(path) > 3 else ''


    def update(self, today):
        if self.last_attempt is not None and time.monotonic() - self.last_attempt < self.update_interval:
            return
        self.last_attempt = time.monotonic()
        try:
            r = requests.get(self.url, timeout=10)
            r.raise_for_status()
        except requests.RequestException as e:
            log.warning('Could not get the calendar: %s', type(e).__name__)
            return
        self.starts = read_in_process(r.content, today, self.owner)
        self.read_day = today


    def next_meeting(self, now):
        """Returns a label and a time to show, like ('First meeting', '09:30')."""
        self.update(now.date())
        day = datetime.timedelta(days=1)
        if self.starts is None or self.read_day is None or now.date() > self.read_day + day:
            return 'First meeting', '?'
        today = [s for s in self.starts if s.date() == now.date()]
        left = [s for s in today if s >= now]
        label = 'First meeting' if left == today else 'Next meeting'
        if left:
            return label, left[0].strftime('%H:%M')
        if now.hour >= EVENING:
            tomorrow = [s for s in self.starts if s.date() == now.date() + day]
            return 'Tomorrow', tomorrow[0].strftime('%H:%M') if tomorrow else 'None'
        return label, 'None'


def read_in_process(ics, today, owner):
    """Returns what read does, or None if the calendar can't be read within the limits."""
    try:
        p = subprocess.run([sys.executable, __file__, today.isoformat(), owner],
                           input=ics, stdout=subprocess.PIPE, timeout=READ_SECONDS, check=True)
        return [datetime.datetime.fromisoformat(s).astimezone(TIMEZONE) for s in json.loads(p.stdout)]
    except (subprocess.SubprocessError, ValueError) as e:
        log.warning('Could not read the calendar: %s', type(e).__name__)
        return None


def read(ics, today, owner):
    """Returns when each meeting of today and tomorrow starts, in order."""
    # A repeating event and its changed occurrences share a UID
    events = {}
    for event in icalendar.Calendar.from_ical(ics).walk('VEVENT'):
        events.setdefault(str(event.get('UID')), []).append(event)

    midnight = datetime.datetime.combine(today, datetime.time(), TIMEZONE)
    end = midnight + datetime.timedelta(days=2)
    starts = []
    for same_uid in events.values():
        signal.setitimer(signal.ITIMER_REAL, EVENT_SECONDS)
        try:
            calendar = icalendar.Calendar()
            calendar.subcomponents = same_uid
            found = [meeting_start(e, owner) for e in recurring_ical_events.of(calendar).between(midnight, end)]
            starts += [s for s in found if s and midnight <= s < end]
        except Exception as e:  # there's no end to the ways an event can be wrong
            log.warning('Skipped an event that could not be read: %s', type(e).__name__)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
    return sorted(starts)


def meeting_start(event, owner):
    """Returns when the event starts, or None if it isn't a meeting."""
    start = event.start
    if not isinstance(start, datetime.datetime):
        return None  # all day
    if event.get('STATUS') == 'CANCELLED' or event.get('TRANSP') == 'TRANSPARENT':
        return None
    attendees = event.get('ATTENDEE', [])
    if not isinstance(attendees, list):
        attendees = [attendees]
    if any(a.lower() == f'mailto:{owner}' and a.params.get('PARTSTAT') == 'DECLINED' for a in attendees):
        return None
    return start.replace(tzinfo=TIMEZONE) if start.tzinfo is None else start.astimezone(TIMEZONE)


def out_of_time(signum, frame):
    raise TimeoutError


if __name__ == '__main__':
    resource.setrlimit(resource.RLIMIT_AS, (READ_BYTES, READ_BYTES))
    signal.signal(signal.SIGALRM, out_of_time)
    try:
        starts = read(sys.stdin.buffer.read(), datetime.date.fromisoformat(sys.argv[1]), sys.argv[2])
    except (ValueError, MemoryError) as e:
        sys.exit(f'Not a readable calendar: {type(e).__name__}')  # without its contents
    print(json.dumps([s.isoformat() for s in starts]))
