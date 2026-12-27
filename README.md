# marlinspike-dashboard

Dashboard for displaying location-specific weather and public transport data

## Development

To run with docker, first copy `.env.example` to `.env` and change latitude and longitude to your desired location,
then build and run the image:

```bash
docker build -f Dockerfile -t dashboard .
docker run -p 5000:5000 dashboard
```

Then visit `localhost:5000` in your browser.


## E-ink display

`/display.png` is a black and white 800x480 picture for a Waveshare 7.5" V2 e-ink display. It shows how long until you
have to leave for the next bus, the weather, the indoor temperature and your next meeting. Set it up in `.env`, see
`.env.example`. The indoor temperature is read from a file, so run the server outside docker to use it:

```bash
uv venv --python 3.12 .venv && uv pip install -p .venv -r requirements.txt
.venv/bin/flask run --host=0.0.0.0
```

`dashboard.service` runs it at startup. There is no login: anyone on the network can see the picture.

On the Raspberry Pi, turn on SPI in `raspi-config`, copy this repo there, and run:

```bash
sudo apt install python3-pil python3-spidev python3-gpiozero python3-lgpio
cd pi && python3 eink.py http://<server>:5000/display.png
```

`pi/eink.service` runs that at startup. `pi/waveshare_epd` is Waveshare's own driver, unchanged.

Run the tests with `.venv/bin/python -m unittest`.
