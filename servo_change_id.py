
import serial
import time

# Configuration
PORT = "COM6"
BAUDRATE = 1_000_000

# ST3215 register addresses
REG_ID = 5
REG_LOCK = 55


def packet(servo_id, instruction, params=()):
    body = [servo_id, len(params) + 2, instruction, *params]
    checksum = (~sum(body)) & 0xFF
    return bytes([0xFF, 0xFF, *body, checksum])


class ServoBus:
    def __init__(self):
        self.ser = serial.Serial(
            PORT,
            BAUDRATE,
            timeout=0.03
        )
        print(f"Connected to {PORT} at {BAUDRATE} baud.\n")

    def close(self):
        self.ser.close()

    def send(self, servo_id, instruction, params=()):
        self.ser.reset_input_buffer()
        self.ser.write(packet(servo_id, instruction, params))
        self.ser.flush()

    def receive(self, expected_id):
        deadline = time.monotonic() + 0.04
        buf = bytearray()

        while time.monotonic() < deadline:
            data = self.ser.read(1)
            if not data:
                continue

            buf.extend(data)

            while len(buf) >= 2 and buf[:2] != b'\xff\xff':
                del buf[0]

            if len(buf) >= 4:
                length = buf[3]

                if length < 2 or length > 32:
                    del buf[0]
                    continue

                total = length + 4

                if len(buf) >= total:
                    response = bytes(buf[:total])

                    if (
                        response[2] == expected_id
                        and ((sum(response[2:]) & 0xFF) == 0xFF)
                    ):
                        return response

                    del buf[0]

        return None

    def ping(self, servo_id):
        self.send(servo_id, 0x01)
        return self.receive(servo_id) is not None

    def write_register(self, servo_id, address, value):
        self.send(servo_id, 0x03, [address, value])
        time.sleep(0.05)

    def scan(self):
        found = []

        print("\nScanning servo IDs 0-253...")
        start = time.monotonic()

        for servo_id in range(54):
            if self.ping(servo_id):
                print(f"  Found servo: ID {servo_id}")
                found.append(servo_id)

        elapsed = time.monotonic() - start

        print(f"\nScan completed in {elapsed:.1f}s")

        if found:
            print(f"Found {len(found)} servo(s): {found}")
        else:
            print("No servos found.")

        return found

    def change_id(self, old_id, new_id):
        if not (0 <= old_id <= 253 and 0 <= new_id <= 253):
            print("IDs must be between 0 and 253.")
            return False

        if old_id == new_id:
            print("Old and new IDs are identical.")
            return False

        if not self.ping(old_id):
            print(f"Servo {old_id} is not responding.")
            return False

        if self.ping(new_id):
            print(f"ID {new_id} is already in use. Aborting.")
            return False

        print(f"\nChanging servo ID {old_id} -> {new_id}")

        # Unlock EEPROM
        self.write_register(old_id, REG_LOCK, 0)

        # Change ID
        self.write_register(old_id, REG_ID, new_id)

        # Lock EEPROM with new ID
        self.write_register(new_id, REG_LOCK, 1)

        time.sleep(0.1)

        if self.ping(new_id):
            print(f"\nSUCCESS: Servo now responds as ID {new_id}")
            print("Power-cycle the servo to verify persistence.")
            return True

        print("\nVerification failed. Rescan to find the servo.")
        return False


def main():
    print("=" * 45)
    print("       ST3215 SERVO ID MANAGER")
    print("=" * 45)

    try:
        bus = ServoBus()
    except serial.SerialException as e:
        print(f"\nCould not connect to {PORT}: {e}")
        return

    try:
        # Initial scan
        found = bus.scan()

        while True:
            print("\n" + "=" * 45)
            print("OPTIONS")
            print("  1. Change servo ID")
            print("  2. Rescan servos")
            print("  3. Exit")
            print("=" * 45)

            choice = input("\nSelect option (1/2/3): ").strip()

            if choice == "1":
                if not found:
                    print("No servos detected. Try rescanning.")
                    continue

                print(f"\nDetected servo IDs: {found}")

                try:
                    old_id = int(input("Enter current servo ID: "))
                    new_id = int(input("Enter new servo ID: "))
                except ValueError:
                    print("Please enter valid integer IDs.")
                    continue

                if old_id not in found:
                    print(f"Servo ID {old_id} was not detected.")
                    continue

                confirm = input(
                    f"Change servo {old_id} to {new_id}? (y/n): "
                ).strip().lower()

                if confirm == "y":
                    bus.change_id(old_id, new_id)
                    found = bus.scan()
                else:
                    print("Cancelled.")

            elif choice == "2":
                found = bus.scan()

            elif choice == "3":
                print("\nExiting...")
                break

            else:
                print("Invalid option. Enter 1, 2 or 3.")

    except KeyboardInterrupt:
        print("\nInterrupted by user.")

    except serial.SerialException as e:
        print(f"\nSerial communication error: {e}")

    finally:
        bus.close()
        print("Serial connection closed.")


if __name__ == "__main__":
    main()
