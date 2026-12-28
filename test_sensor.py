
import spidev
import time

spi = spidev.SpiDev()
spi.open(0, 0)
spi.max_speed_hz = 100000
spi.mode = 0

print("MAX31855 Temperature Test")
print("Press Ctrl+C to stop\n")

try:
    while True:
        data = spi.readbytes(4)
        raw = int.from_bytes(bytes(data), "big")
        print(f"Raw bytes: {data} | Hex: {raw:08X}")
        if raw & 0x10000:
            print("Sensor fault:")

            if raw & 0x01:
                print("  Thermocouple disconnected")
            if raw & 0x02:
                print("  Short to ground")
            if raw & 0x04:
                print("  Short to VCC")

        else:
            temp_c = (raw >> 18) & 0x3FFF

            if temp_c & 0x2000:
                temp_c -= 0x4000

            temp_c *= 0.25
            temp_f = temp_c * 9 / 5 + 32

            print(f"Temperature: {temp_f:.2f} F | {temp_c:.2f} C")

        time.sleep(2)

except KeyboardInterrupt:
    print("\nTest stopped.")

finally:
    spi.close()
