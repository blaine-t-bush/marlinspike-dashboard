import datetime
import unittest
from datetime import timedelta
from unittest import mock

import display
import meetings
import weather
from sl import SL_TIMEZONE, Departure

NOW = datetime.datetime(2026, 12, 28, 7, 26, 40, tzinfo=SL_TIMEZONE)


def bus(hour, minute, line='163', late=0, cancelled=False, live=True):
    scheduled = NOW.replace(hour=hour, minute=minute, second=56)
    return Departure('Kärrtorp', scheduled, scheduled + timedelta(minutes=late), cancelled, line, live)


def texts(now, departures, last_update=None, **kwargs):
    """Everything written on the display."""
    written = []
    real = display.ImageDraw.ImageDraw.text
    values = dict(outside=7.2, forecast=None, inside=19.4, meeting=('First meeting', '09:30')) | kwargs

    def text(self, xy, text, *args):
        box = self.textbbox(xy, text, args[1], args[2])
        assert box[0] >= 0 and box[2] <= 800 and box[3] <= 480, f'{text} is outside the display: {box}'
        written.append(text)
        real(self, xy, text, *args)

    with mock.patch.object(display.ImageDraw.ImageDraw, 'text', text):
        image = display.draw(now, departures, last_update or now, **values)
    assert image.size == (800, 480) and image.mode == '1'
    return written


class BusTest(unittest.TestCase):

    def test_time_left(self):
        t = texts(NOW, [bus(8, 55, '161'), bus(7, 53, late=2)])
        for expected in ('19', '21', '24', 'leave by 07:45', 'by 07:47', 'by 07:50', 'Live, 2 min late',
                         'Then 161 at 08:55, leave by 08:45'):
            self.assertIn(expected, t)

    def test_last_minute_and_too_late(self):
        self.assertIn('Now', texts(NOW.replace(minute=45), [bus(7, 55)]))
        t = texts(NOW.replace(minute=46), [bus(7, 55)])
        self.assertEqual(t.count('Too late'), 1)
        self.assertIn('leave by 07:47', t)

    def test_moves_on_when_even_running_is_too_late(self):
        departures = [bus(7, 55), bus(8, 55, '161')]
        self.assertIn('163', texts(NOW.replace(minute=50), departures))
        self.assertIn('161', texts(NOW.replace(minute=51), departures))

    def test_cancelled(self):
        t = texts(NOW, [bus(7, 53, cancelled=True), bus(8, 55, '161', live=False)])
        for expected in ('163 at 07:53 cancelled', '~79', 'leave by 08:45'):
            self.assertIn(expected, t)

    def test_out_of_contact(self):
        t = texts(NOW, [bus(7, 55)], NOW - timedelta(minutes=7))
        self.assertIn('No contact with SL since 07:19', t)
        self.assertIn('~19', t)

    def test_nothing_known(self):
        self.assertIn('No contact with SL', texts(NOW, None, outside=None, inside=None, meeting=None))
        self.assertIn('No buses for a while', texts(NOW, []))

    def test_fits(self):
        forecast = weather.Forecast(-12, -10, -21, ['Expect heavy sleet', 'from 09:00'])
        texts(NOW, [bus(17, 55, '161X', live=False)], outside=-12.4, forecast=forecast, inside=-10,
              meeting=('Next meeting', 'None'))
        texts(NOW, [bus(9, 25, live=False)])


class WeatherTest(unittest.TestCase):

    def expect(self, *symbols):
        start = NOW.replace(hour=9, minute=0, second=0)
        return weather.expect([(start + timedelta(hours=i), 0.0, s) for i, s in enumerate(symbols)])

    def test_expect(self):
        self.assertEqual(self.expect('cloudy', 'fair_day'), ['Stays dry'])
        self.assertEqual(self.expect('fog', 'rain'), ['Expect rain', 'from 10:00'])
        self.assertEqual(self.expect('fog', 'lightrain', 'heavysnowshowers_day'), ['Expect heavy snow', 'from 11:00'])
        self.assertEqual(self.expect('lightrain', 'heavyrainandthunder'), ['Expect heavy rain', 'from 10:00'])
        self.assertEqual(self.expect('snow', 'lightsnow', 'cloudy'), ['Snow', 'until 11:00'])
        self.assertEqual(self.expect('lightsleet', 'lightsleet'), ['Light sleet', 'all day'])


class MeetingTest(unittest.TestCase):

    def calendar(self, *events, read=meetings.read):
        body = ''.join(f'BEGIN:VEVENT\r\nUID:{i}\r\nDTSTAMP:20261201T000000Z\r\n{e}\r\nEND:VEVENT\r\n'
                       for i, e in enumerate(events))
        ics = f'BEGIN:VCALENDAR\r\nVERSION:2.0\r\nPRODID:x\r\n{body}END:VCALENDAR\r\n'.encode()
        c = meetings.Calendar('https://calendar.google.com/calendar/ical/me%40example.com/private-x/basic.ics')
        c.starts, c.read_day = read(ics, NOW.date(), c.owner), NOW.date()
        c.update = lambda today: None
        return c

    def test_first_and_next(self):
        weekly = 'DTSTART:20261130T083000Z\r\nDTEND:20261130T090000Z\r\nRRULE:FREQ=WEEKLY'
        c = self.calendar(weekly, 'DTSTART:20261228T120000Z\r\nDTEND:20261228T130000Z')
        self.assertEqual(c.next_meeting(NOW), ('First meeting', '09:30'))
        self.assertEqual(c.next_meeting(NOW.replace(hour=10)), ('Next meeting', '13:00'))
        self.assertEqual(c.next_meeting(NOW.replace(hour=14)), ('Next meeting', 'None'))

    def test_tomorrow_in_the_evening(self):
        c = self.calendar('DTSTART:20261229T070000Z\r\nDTEND:20261229T080000Z')
        self.assertEqual(c.next_meeting(NOW), ('First meeting', 'None'))
        self.assertEqual(c.next_meeting(NOW.replace(hour=20)), ('Tomorrow', '08:00'))

    def test_not_meetings(self):
        at_eight = 'DTSTART:20261228T070000Z\r\nDTEND:20261228T080000Z\r\n'
        c = self.calendar('DTSTART;VALUE=DATE:20261228\r\nDTEND;VALUE=DATE:20261229',
                          at_eight + 'STATUS:CANCELLED',
                          at_eight + 'TRANSP:TRANSPARENT',
                          at_eight + 'ATTENDEE;PARTSTAT=DECLINED:mailto:me@example.com\r\n'
                                     'ATTENDEE;PARTSTAT=ACCEPTED:mailto:you@example.com')
        self.assertEqual(c.next_meeting(NOW), ('First meeting', 'None'))

    def test_bad_events_are_skipped(self):
        at_ten = 'DTSTART:20261228T090000Z\r\n'
        with self.assertNoLogs('meetings', 'ERROR'):
            c = self.calendar('DTSTART:20261228T083000Z\r\nDTEND:20261228T090000Z',
                              'SUMMARY:No start',
                              'DTSTART:garbage',
                              at_ten + at_ten,
                              at_ten + 'RRULE:FREQ=NOPE',
                              at_ten + 'RRULE:FREQ=DAILY;INTERVAL=0',
                              'DTSTART:19700101T000000Z\r\nRRULE:FREQ=SECONDLY',
                              read=meetings.read_in_process)
        self.assertEqual(c.next_meeting(NOW), ('First meeting', '09:30'))

    def test_unreadable_or_old(self):
        self.assertIsNone(meetings.read_in_process(b'not a calendar', NOW.date(), ''))
        c = self.calendar()
        self.assertEqual(c.next_meeting(NOW + timedelta(days=2)), ('First meeting', '?'))


if __name__ == '__main__':
    unittest.main()
