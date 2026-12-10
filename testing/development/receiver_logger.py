"""Capture robot serial output; not a packet counter unless firmware prints every packet."""

import argparse
import csv
import time
from datetime import datetime, timezone
from pathlib import Path


def main():
    import serial

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port", required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with serial.Serial(args.port, 115200, timeout=0.2) as ser, args.output.open(
        "x", newline="", encoding="utf-8"
    ) as f:
        w = csv.writer(f)
        w.writerow(["utc", "host_monotonic_ns", "receiver_line"])
        print("Recording receiver output. Ctrl+C to stop.")
        buf = bytearray()
        try:
            while True:
                buf.extend(ser.read(ser.in_waiting or 1))
                while b"\n" in buf:
                    line, _, rest = buf.partition(b"\n")
                    buf[:] = rest
                    w.writerow(
                        [
                            datetime.now(timezone.utc).isoformat(),
                            time.monotonic_ns(),
                            line.decode(errors="replace").strip(),
                        ]
                    )
                    f.flush()
                if len(buf) > 65536:
                    buf.clear()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
