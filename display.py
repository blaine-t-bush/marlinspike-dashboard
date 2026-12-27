import datetime
import indoor
import meetings
import sl
import weather
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


# Draws the dashboard for a black and white 800x480 e-ink display.

WIDTH, HEIGHT = 800, 480
LEFT, RIGHT = 20, WIDTH - 20
BLACK, WHITE = 0, 255
FONTS = Path(__file__).parent / 'fonts'

# How many minutes before the bus to leave the house
WALKS = [('Comfortable', 10), ('Brisk trot', 8), ('Flat run', 5)]
CONTACT_LOST = 180  # seconds without new departures before saying so


class Display():

    def __init__(self, stop, lat, lon, smarthome_db=None, smarthome_sensor=None, calendar_url=None):
        self.stop = stop
        self.lat = lat
        self.lon = lon
        self.smarthome_db = smarthome_db
        self.smarthome_sensor = smarthome_sensor
        self.calendar = meetings.Calendar(calendar_url) if calendar_url else None


    def image(self):
        self.stop.update()
        now = datetime.datetime.now(sl.SL_TIMEZONE)
        forecast = weather.get_forecast(self.lat, self.lon)
        current = weather.get_weather(self.lat, self.lon)
        outside = current.air_temperature if current else forecast.now if forecast else None
        inside = None
        if self.smarthome_db and self.smarthome_sensor:
            inside = indoor.get_temperature(self.smarthome_db, self.smarthome_sensor)
        meeting = self.calendar.next_meeting(now) if self.calendar else None
        return draw(now, self.stop.departures, self.stop.last_update, outside, forecast, inside, meeting)


def draw(now, departures, last_update, outside, forecast, inside, meeting):
    image = Image.new('L', (WIDTH, HEIGHT), WHITE)
    d = ImageDraw.Draw(image)

    d.text((LEFT, 48), clock(now), BLACK, font('Bold', 50), 'ls')
    d.text((RIGHT, 41), f'{now:%A} {now.day} {now:%B}', BLACK, font('SemiBold', 26), 'rs')
    d.rectangle((LEFT, 59, RIGHT, 60), BLACK)

    draw_bus(d, now, departures, last_update)

    d.rectangle((LEFT, 382, RIGHT, 383), BLACK)
    draw_weather(d, outside, forecast)
    draw_value(d, 380, 'Inside', degrees(inside))
    if meeting:
        draw_value(d, 612, *meeting)

    # Text edges are drawn in grey, which the display doesn't have
    return image.convert('1', dither=Image.Dither.NONE)


def draw_bus(d, now, departures, last_update):
    now = minute(now)
    lost = last_update is None or (now - last_update).total_seconds() > CONTACT_LOST
    if departures is None:
        d.text((LEFT, 230), 'No contact with SL', BLACK, font('Bold', 60), 'ls')
        return

    last_walk = datetime.timedelta(minutes=WALKS[-1][1])
    departures = sorted(departures, key=lambda departure: departure.expected)
    catchable = [i for i in departures if not i.cancelled and minute(i.expected) - last_walk >= now]
    if not catchable:
        d.text((LEFT, 230), 'No buses for a while', BLACK, font('Bold', 60), 'ls')
        return

    bus = catchable[0]
    departs = minute(bus.expected)
    cancelled = [i for i in departures if i.cancelled and now <= i.scheduled < bus.expected]
    live = bus.live and not lost

    # Line, destination and time
    text = font('Bold', 32)
    x = LEFT + d.textlength(bus.line, text) + 20
    d.rectangle((LEFT, 67, x, 104), BLACK)
    d.text((LEFT + 10, 97), bus.line, WHITE, text, 'ls')
    destination = f'to {bus.destination}  {clock(departs)}'
    d.text((x + 12, 97), destination, BLACK, text, 'ls')
    x += 12 + d.textlength(destination, text) + 20

    # Whether to trust it
    note = ''
    if lost:
        status, weight = f'No contact with SL since {clock(last_update)}', 'Bold'
        note = 'Last known times. '
    elif cancelled:
        status, weight = f'{cancelled[-1].line} at {clock(cancelled[-1].scheduled)} cancelled', 'Bold'
        note = '' if live else 'Timetable time, not tracked yet. '
    else:
        status, weight = punctuality(bus) if live else 'Timetable time', 'SemiBold'
    d.text((RIGHT, 95), status, BLACK, fit(d, status, weight, 26, RIGHT - x), 'rs')

    # Time left for each way of getting there; the calmest one still possible is highlighted
    left = [int((departs - now).total_seconds() // 60) - walk for _, walk in WALKS]
    highlighted = next(i for i, minutes in enumerate(left) if minutes >= 0)
    x = LEFT
    for i, (name, walk) in enumerate(WALKS):
        width = 340 if i == highlighted else 200
        draw_walk(d, x, width, name, left[i], departs - datetime.timedelta(minutes=walk), i == highlighted, live)
        x += width + 10

    if len(catchable) > 1:
        then = catchable[1]
        leave = minute(then.expected) - datetime.timedelta(minutes=WALKS[0][1])
        note += f'Then {then.line} at {clock(then.expected)}, leave by {clock(leave)}'
    d.text((LEFT, 367), note, BLACK, fit(d, note, 'SemiBold', 26, RIGHT - LEFT), 'ls')


def draw_walk(d, x, width, name, left, leave, highlighted, live):
    top, bottom = 112, 336
    foreground, background = (WHITE, BLACK) if highlighted else (BLACK, WHITE)
    d.rectangle((x, top, x + width - 1, bottom), background, BLACK, 2)
    x += 16
    width -= 32

    d.text((x, top + 35), name, foreground, font('Bold', 28), 'ls')
    if left < 0:
        d.rectangle((x, top + 25, x + d.textlength(name, font('Bold', 28)), top + 27), foreground)
        d.text((x, 240), 'Too late', foreground, font('SemiBold', 44), 'ls')
    else:
        value, unit = (str(left), 'min') if left < 120 else (str(left // 60), 'h')
        if left == 0:
            value, unit = 'Now', ''
        value = value if live else '~' + value
        size, unit_font = (144, font('Bold', 34)) if highlighted else (76, font('Bold', 28))
        value_font = fit(d, value, 'Bold', size, width - d.textlength(unit, unit_font) - 8)
        baseline = 268 if highlighted else 246
        d.text((x, baseline), value, foreground, value_font, 'ls')
        d.text((x + d.textlength(value, value_font) + 8, baseline), unit, foreground, unit_font, 'ls')
    d.text((x, bottom - 14), ('leave by ' if highlighted else 'by ') + clock(leave), foreground, font('SemiBold', 26), 'ls')


def draw_weather(d, outside, forecast):
    label, value = font('SemiBold', 24), font('Bold', 58)
    d.text((LEFT, 409), 'Outside', BLACK, label, 'ls')
    d.text((LEFT, 470), degrees(outside), BLACK, value, 'ls')
    x = LEFT + max(d.textlength('Outside', label), d.textlength(degrees(outside), value)) + 18
    lines = ['No forecast']
    if forecast:
        d.text((x, 409), f'High {degrees(forecast.high)}, low {degrees(forecast.low)}', BLACK, label, 'ls')
        lines = forecast.expect
    for i, line in enumerate(lines):
        d.text((x, 440 + 31 * i), line, BLACK, fit(d, line, 'Bold', 28, 370 - x), 'ls')


def draw_value(d, x, label, value):
    d.rectangle((x, 384, x + 1, HEIGHT), BLACK)
    d.text((x + 20, 409), label, BLACK, font('SemiBold', 24), 'ls')
    d.text((x + 20, 470), value, BLACK, font('Bold', 58), 'ls')


def punctuality(departure):
    late = round((departure.expected - departure.scheduled).total_seconds() / 60)
    if late == 0:
        return 'Live, on time'
    return f'Live, {abs(late)} min {"late" if late > 0 else "early"}'


def minute(time):
    return time.replace(second=0, microsecond=0)


def clock(time):
    return time.strftime('%H:%M')


def degrees(temperature):
    if temperature is None:
        return '?'
    return f'{round(temperature)}°'.replace('-', '\N{MINUS SIGN}')


def font(weight, size):
    return ImageFont.truetype(str(FONTS / f'Barlow-{weight}.ttf'), size)


def fit(d, text, weight, size, width):
    """Returns the font, made smaller if the text would otherwise be wider than width."""
    while size > 12 and d.textlength(text, font(weight, size)) > width:
        size -= 1
    return font(weight, size)
