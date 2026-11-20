# Smart Traffic controller (Traffic-SBC, SBC-PT)
#   SBC D0 <-> Webcam D0       (switch the camera on, read its image report)
#   SBC D1 <-  Photo-Sensor D0 (HIGH = ambient light above 20 %, LOW = dark)
#   SBC D2  -> Street-Light D0 (0 = off, 1 = dim, 2 = on)
# The street light is switched on when the camera sees a car AND it is dark.
# Car detection is image based: the camera's field of view is the workspace area in front of the
# Webcam (FIELD); a vehicle in that area (model name containing "Car") is a detected car.
from gpio import *
from time import *
from physical import *
from ioeclient import IoEClient

CAMERA = 0
PHOTO = 1
LAMP = 2
FIELD = [480, 400, 180, 200]   # x, y, width, height of the camera view (logical workspace)
LAMP_OFF = 0
LAMP_ON = 2


def camera_on():
    report = str(customRead(CAMERA))
    return report.startswith("1")


def car_in_view():
    found = devicesAt(FIELD[0], FIELD[1], FIELD[2], FIELD[3])
    names = found.values() if hasattr(found, "values") else found
    for name in names:
        model = str(getDeviceProperty(name, "PT_MODEL"))
        if "Car" in model or "Car" in name:
            return name
    return ""


def decide(lamp, car, dark):
    # lamp on when a car is in view AND it is dark
    if lamp == LAMP_ON:
        # the photo sensor also sees the street light itself: keep it on while the car is in view
        return LAMP_ON if car else LAMP_OFF
    return LAMP_ON if (car and dark) else LAMP_OFF


def setup():
    IoEClient.setup({
        "type": "Smart Traffic Controller",
        "states": [
            {"name": "Car detected", "type": "bool", "controllable": False},
            {"name": "Dark", "type": "bool", "controllable": False},
            {"name": "Street light", "type": "options", "options": {"0": "Off", "2": "On"}, "controllable": False}
        ]
    })
    customWrite(CAMERA, "1")
    customWrite(LAMP, str(LAMP_OFF))


def main():
    setup()
    lamp = LAMP_OFF
    tick = 0
    while True:
        if not camera_on():
            customWrite(CAMERA, "1")
        car = car_in_view() if camera_on() else ""
        dark = digitalRead(PHOTO) == LOW
        wanted = decide(lamp, car, dark)
        if wanted != lamp or tick % 10 == 0:
            customWrite(LAMP, str(wanted))
        if wanted != lamp:
            print("Car: " + (car or "none") + ", dark: " + str(dark) + " -> street light " + ("ON" if wanted == LAMP_ON else "OFF"))
            lamp = wanted
        IoEClient.reportStates(("1" if car else "0") + "," + ("1" if dark else "0") + "," + str(lamp))
        tick = tick + 1
        delay(1000)


if __name__ == "__main__":
    main()
