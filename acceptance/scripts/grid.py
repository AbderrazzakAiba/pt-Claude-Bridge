# Smart Grid controller (Grid-MCU, MCU-PT)
#   Solar-Panel D0 -> Solar-Meter D0, Solar-Meter D1 -> MCU A0
#   Wind-Turbine D0 -> Wind-Meter D0,  Wind-Meter D1  -> MCU A1
#   MCU D0 -> Battery D0 (charging input)
# The controller reads both power meters and charges the battery from the source that produces
# more power (the most efficient one at that moment). Values are reported to Grid-IoT-Server.
# Power levels travel on a logarithmic scale (PT things): watts = LOG_BASE ** level,
# level = analogRead * 255 / 1023 (analogWrite 0-255 is read back as 0-1023).
from gpio import *
from time import *
from ioeclient import IoEClient
import math

SOLAR = A0
WIND = A1
BATTERY = 0
LOG_BASE = 1.0749111034571373359815489867558
NAMES = {0: "none", 1: "solar", 2: "wind"}


def level(pin):
    return analogRead(pin) * 255.0 / 1023


def watts(lvl):
    if lvl <= 0:
        return 0
    return int(math.pow(LOG_BASE, lvl))


def choose(solar, wind):
    # (source, level sent to the battery): the source producing more power; a tie goes to solar
    if solar <= 0 and wind <= 0:
        return 0, 0
    if solar >= wind:
        return 1, int(solar)
    return 2, int(wind)


def setup():
    IoEClient.setup({
        "type": "Smart Grid Controller",
        "states": [
            {"name": "Solar power", "type": "number", "unit": "W", "controllable": False},
            {"name": "Wind power", "type": "number", "unit": "W", "controllable": False},
            {"name": "Charging source", "type": "options", "options": {"0": "None", "1": "Solar", "2": "Wind"}, "controllable": False}
        ]
    })


def main():
    setup()
    source = -1
    while True:
        solar = level(SOLAR)
        wind = level(WIND)
        chosen, out = choose(solar, wind)
        analogWrite(BATTERY, out)
        if chosen != source:
            print("Solar " + str(watts(solar)) + " W, wind " + str(watts(wind)) + " W -> battery charged from " + NAMES[chosen])
            source = chosen
        IoEClient.reportStates(str(watts(solar)) + "," + str(watts(wind)) + "," + str(chosen))
        delay(1000)


if __name__ == "__main__":
    main()
