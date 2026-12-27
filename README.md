# marlinspike-dashboard

Dashboard for displaying location-specific weather and public transport data

## Development

To run with docker, first copy `.env.example` to `.env` and change latitude and longitude to your desired location,
then build and run the image:

```bash
docker build -f Dockerfile -t dashboard .
docker run --env-file .env -p 127.0.0.1:5000:5000 dashboard
```

Then visit `localhost:5000` in your browser.


## E-ink display

`/display.png` is a black and white 800x480 picture for a Waveshare 7.5" V2 e-ink display. It shows how long until you
have to leave for the next bus, the weather, the indoor temperature and your next meeting. Set it up in `.env`, see
`.env.example`. The indoor temperature is read from a file, so run the server outside docker to use it:

```bash
uv venv --python 3.12 .venv && uv pip install -p .venv -r requirements.txt
.venv/bin/waitress-serve --listen=127.0.0.1:5000 app:app
```

`dashboard.service` runs it at startup. The app has no login, and the picture tells when you leave home, so only this
computer can reach it. Caddy serves it to others, with HTTPS and a password: see `Caddyfile.example`.

On the Raspberry Pi, turn on SPI in `raspi-config`, copy this repo there, copy `pi/.env.example` to `pi/.env` and fill it in,
and run:

```bash
sudo apt install python3-pil python3-spidev python3-gpiozero python3-lgpio
cd pi && chmod 600 .env && set -a && . ./.env && set +a && python3 eink.py
```

`pi/eink.service` runs that at startup. `pi/waveshare_epd` is Waveshare's own driver, unchanged.

Run the tests with `.venv/bin/python -m unittest`.
