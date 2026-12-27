import io
import os
import display
import sl
import weather
from dotenv import load_dotenv
from flask import Flask, Response, abort, render_template


app = Flask(__name__)

load_dotenv()
LOC_LAT = os.getenv('LOC_LAT', None)
LOC_LON = os.getenv('LOC_LON', None)
if LOC_LAT is None:
  raise EnvironmentError('Could not parse latitude from environment variables. Make sure the LOC_LAT environment variable is set.')
if LOC_LON is None:
  raise EnvironmentError('Could not parse longitude from environment variables. Make sure the LOC_LON environment variable is set.')

LAT, LON = float(LOC_LAT), float(LOC_LON)

stations = sl.stations()

# The e-ink display is optional: it needs at least a stop
STOP_ID = os.getenv('STOP_ID')
eink = display.Display(stop=sl.Stop(int(STOP_ID), int(os.getenv('STOP_DIRECTION', '2'))),
                       lat=LAT,
                       lon=LON,
                       smarthome_db=os.getenv('SMARTHOME_DB'),
                       smarthome_sensor=os.getenv('SMARTHOME_SENSOR'),
                       calendar_url=os.getenv('CALENDAR_URL')) if STOP_ID else None


@app.route('/')
def index():
  return render_template('index.html',
                         weather_data=weather.get_weather(lat=LAT, lon=LON),
                         stations=stations.next_departures())


@app.route('/display.png')
def display_png():
  if eink is None:
    abort(404, 'Set STOP_ID to use the e-ink display')
  png = io.BytesIO()
  eink.image().save(png, 'PNG')
  return Response(png.getvalue(), mimetype='image/png', headers={'Cache-Control': 'no-store'})


if __name__ == '__main__':
  app.run(debug=True)
