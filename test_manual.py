
import RPi.GPIO as GPIO
import time

CLK = 11
DO = 9
CS = 8

GPIO.setmode(GPIO.BCM)

GPIO.setup(CS, GPIO.OUT, initial=GPIO.HIGH)
GPIO.setup(CLK, GPIO.OUT, initial=GPIO.LOW)
GPIO.setup(DO, GPIO.IN, pull_up_down=GPIO.PUD_UP)

def read_sensor():
    raw = 0

    GPIO.output(CLK, GPIO.LOW)
    GPIO.output(CS, GPIO.HIGH)
    time.sleep(0.25)

    GPIO.output(CS, GPIO.LOW)
    time.sleep(0.0001)

    for i in range(32):
        GPIO.output(CLK, GPIO.HIGH)
        time.sleep(0.0001)

        raw = (raw << 1) | GPIO.input(DO)

        GPIO.output(CLK, GPIO.LOW)
        time.sleep(0.0001)

    GPIO.output(CS, GPIO.HIGH)

    return raw

try:
    while True:
        raw = read_sensor()

        print(f"Raw: {raw:08X}")
        print(f"Binary: {raw:032b}")

        if raw in (0, 0xFFFFFFFF):
            print("Invalid response")

        elif raw & 0x00020008:
            print("Corrupted data: reserved bits set")

        elif raw & 0x10000:
            print("Thermocouple fault")

            if raw & 1:
                print("Open circuit")
            if raw & 2:
                print("Short to ground")
            if raw & 4:
                print("Short to VCC")

        else:
            temp = (raw >> 18) & 0x3FFF

            if temp & 0x2000:
                temp -= 0x4000

            temp *= 0.25

            internal = (raw >> 4) & 0xFFF

            if internal & 0x800:
                internal -= 0x1000

            internal *= 0.0625

            print(f"Probe: {temp * 9/5 + 32:.2f} F")
            print(f"Chip:  {internal * 9/5 + 32:.2f} F")

        print("-------------------------")
        time.sleep(2)

except KeyboardInterrupt:
    pass

finally:
    GPIO.cleanup()

