import logging
import sqlite3
import time


log = logging.getLogger(__name__)

MAX_AGE = 45 * 60  # the sensors report about every 20 minutes


def get_temperature(db_file, sensor):
    """
    Returns the sensor's latest temperature from the smarthome app's database,
    or None if there isn't a recent one.
    """
    try:
        db = sqlite3.connect(f'file:{db_file}?mode=ro', uri=True, timeout=5)
        try:
            row = db.execute('SELECT ts, temp FROM sensor_samples WHERE sensor = ? AND temp IS NOT NULL '
                             'ORDER BY ts DESC LIMIT 1', (sensor,)).fetchone()
        finally:
            db.close()
    except sqlite3.Error as e:
        log.warning('Could not get indoor temperature: %s', e)
        return None

    if row is None or time.time() - row[0] > MAX_AGE:
        return None
    return row[1]
