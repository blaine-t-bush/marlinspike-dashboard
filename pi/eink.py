"""
Shows the dashboard's picture on a Waveshare 7.5" V2 e-ink display.

    DASHBOARD_URL=https://<server>/dashboard/display.png python3 eink.py

DASHBOARD_USER and DASHBOARD_PASSWORD are its login, if it has one.

Waveshare's rules for not damaging the panel: only a few partial refreshes in a row
before a full one, put it to sleep between refreshes, and refresh it at least daily.
"""
import base64
import http.client
import io
import logging
import os
import signal
import sys
import threading
import time
import urllib.request
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
from waveshare_epd import epd7in5_V2


log = logging.getLogger('eink')

FONT = Path(__file__).parent.parent / 'fonts' / 'Barlow-Bold.ttf'
PARTIALS = 5  # partial refreshes between full ones
NIGHT = range(0, 5)  # hours with an update only every half hour
MAX_BYTES = 1_000_000
FAILURES = 3  # failed fetches in a row before saying so on the display


class Panel():

    def __init__(self):
        self.epd = epd7in5_V2.EPD()
        self.shown = None
        self.partials = 0


    def show(self, image, full=False):
        buffer = self.epd.getbuffer(image)
        if buffer == self.shown and not full:
            return
        try:
            if full or self.shown is None or self.partials >= PARTIALS:
                self.epd.init()
                self.epd.display(buffer)
                self.partials = 0
            else:
                self.epd.init_part()
                # The panel forgets the old picture when it sleeps, and needs it to know
                # which pixels to change
                self.epd.send_command(0x10)
                self.epd.send_data2(bytes(b ^ 0xFF for b in self.shown))
                self.epd.display_Partial(buffer, 0, 0, self.epd.width, self.epd.height)
                self.partials += 1
            self.shown = buffer
        finally:
            self.epd.sleep()


def fetch(request):
    with urllib.request.urlopen(request, timeout=40) as r:
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise OSError('the picture is too large')
    image = Image.open(io.BytesIO(data), formats=['PNG'])
    if image.size != (800, 480):
        raise OSError(f'the picture is {image.size}')
    return image.convert('1')


def make_request(url, user, password):
    request = urllib.request.Request(url)
    if password:
        if not url.startswith('https://'):
            sys.exit('The password would be sent unencrypted: use https')
        login = base64.b64encode(f'{user}:{password}'.encode()).decode()
        request.add_unredirected_header('Authorization', f'Basic {login}')
    return request


def out_of_contact(image, since):
    """The last picture with a banner over it, so that old times aren't taken for current ones."""
    image = image.copy() if image else Image.new('1', (800, 480), 1)
    d = ImageDraw.Draw(image)
    d.rectangle((0, 0, 800, 60), 0)
    text = f'Dashboard out of contact since {since}' if since else 'Can\'t reach the dashboard'
    d.text((400, 42), text, 1, ImageFont.truetype(str(FONT), 34), 'ms')
    return image


def main(request):
    stop = threading.Event()
    for s in (signal.SIGTERM, signal.SIGINT):
        signal.signal(s, lambda *_: stop.set())  # finish the refresh, so that the panel is asleep

    panel = Panel()
    image, since, failures = None, None, 0
    while not stop.is_set():
        now = time.localtime()
        night = now.tm_hour in NIGHT
        if not night or now.tm_min % 30 == 0 or panel.shown is None:
            try:
                image = fetch(request)
                since, failures = time.strftime('%H:%M', now), 0
                panel.show(image, full=night)
            except (OSError, http.client.HTTPException) as e:
                failures += 1
                log.warning('Could not get the picture: %s', e)
                if failures == FAILURES or (failures > FAILURES and night):
                    panel.show(out_of_contact(image, since), full=night)
        # Just after the next minute starts, when the picture has changed
        stop.wait(61 - time.time() % 60)


if __name__ == '__main__':
    logging.basicConfig(level=logging.INFO, format='%(levelname)s %(message)s')
    if 'DASHBOARD_URL' not in os.environ:
        sys.exit(__doc__)
    main(make_request(os.environ['DASHBOARD_URL'], os.getenv('DASHBOARD_USER', ''), os.getenv('DASHBOARD_PASSWORD')))
