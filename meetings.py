import datetime
import logging
import time
import icalendar
import recurring_ical_events
import requests
from urllib.parse import unquote, urlsplit
from zoneinfo import ZoneInfo


log = logging.getLogger(__name__)

TIMEZONE = ZoneInfo('Europe/Stockholm')
EVENING = 15  # from this hour, a day without more meetings shows tomorrow's first


class Calendar():
    """
    A Google calendar, read from its secret address in iCal format. Anyone with
    the address can read the calendar, so it must not end up in the log.
    """

    def __init__(self, url, update_interval=300):
        self.url = url
        self.update_interval = update_interval
        self.calendar = None
        self.last_attempt = None
        # https://calendar.google.com/calendar/ical/<owner>/private-.../basic.ics
        path = urlsplit(url).path.split('/')
        self.owner = unquote(path[3]).lower() if len(path) > 3 else None


    def update(self):
        if self.last_attempt is not None and time.monotonic() - self.last_attempt < self.update_interval:
            return
        self.last_attempt = time.monotonic()
        try:
            r = requests.get(self.url, timeout=10)
            r.raise_for_status()
            self.calendar = icalendar.Calendar.from_ical(r.content)
        except (requests.RequestException, ValueError) as e:
            log.warning('Could not get the calendar: %s', type(e).__name__)


    def starts(self, day):
        """Returns when each meeting of the day starts, in order."""
        if self.calendar is None:
            return []
        midnight = datetime.datetime.combine(day, datetime.time(), TIMEZONE)
        events = recurring_ical_events.of(self.calendar).between(midnight, midnight + datetime.timedelta(days=1))
        starts = [start for start in map(self.meeting_start, events) if start]
        return sorted(s for s in starts if s.date() == day)


    def meeting_start(self, event):
        """Returns when the event starts, or None if it isn't a meeting."""
        start = event.start
        if not isinstance(start, datetime.datetime):
            return None  # all day
        if event.get('STATUS') == 'CANCELLED' or event.get('TRANSP') == 'TRANSPARENT':
            return None
        attendees = event.get('ATTENDEE', [])
        if not isinstance(attendees, list):
            attendees = [attendees]
        if any(a.lower() == f'mailto:{self.owner}' and a.params.get('PARTSTAT') == 'DECLINED' for a in attendees):
            return None
        return start.replace(tzinfo=TIMEZONE) if start.tzinfo is None else start.astimezone(TIMEZONE)


    def next_meeting(self, now):
        """Returns a label and a time to show, like ('First meeting', '09:30')."""
        self.update()
        if self.calendar is None:
            return 'First meeting', '?'
        today = self.starts(now.date())
        left = [s for s in today if s >= now]
        label = 'First meeting' if left == today else 'Next meeting'
        if left:
            return label, left[0].strftime('%H:%M')
        if now.hour >= EVENING:
            tomorrow = self.starts(now.date() + datetime.timedelta(days=1))
            return 'Tomorrow', tomorrow[0].strftime('%H:%M') if tomorrow else 'None'
        return label, 'None'
