# Smart Parking controller (Parking-MCU, MCU-PT)
# Each parking space has a Metal Sensor (car body = metal) and an RGB LED.
#   Metal-Sensor-1 A0 -> MCU A0      Metal-Sensor-2 A0 -> MCU A1
#   MCU D0/D1 -> Parking-LED-1 A0 (red) / A1 (green)
#   MCU D2/D3 -> Parking-LED-2 A0 (red) / A1 (green)
# Space occupied -> LED red, free -> LED green. States are reported to City-IoT-Server.
from gpio import *
from time import *
from ioeclient import IoEClient

SENSORS = [A0, A1]
LEDS = [[0, 1], [2, 3]]   # [red pin, green pin] of each space
THRESHOLD = 50            # metal level (0-1023) above which a car is parked


def occupied(metal_level):
    return metal_level > THRESHOLD


def show(space, busy):
    red = LEDS[space][0]
    green = LEDS[space][1]
    if busy:
        analogWrite(red, 255)
        analogWrite(green, 0)
    else:
        analogWrite(red, 0)
        analogWrite(green, 255)


def setup():
    IoEClient.setup({
        "type": "Smart Parking Controller",
        "states": [
            {"name": "Space 1", "type": "options", "options": {"0": "Free", "1": "Occupied"}, "controllable": False},
            {"name": "Space 2", "type": "options", "options": {"0": "Free", "1": "Occupied"}, "controllable": False}
        ]
    })


def main():
    setup()
    last = ""
    while True:
        states = []
        for i in range(len(SENSORS)):
            busy = occupied(analogRead(SENSORS[i]))
            show(i, busy)
            states.append("1" if busy else "0")
        report = ",".join(states)
        if report != last:
            print("Parking spaces (1 = occupied): " + report)
            last = report
        IoEClient.reportStates(report)
        delay(1000)


if __name__ == "__main__":
    main()
