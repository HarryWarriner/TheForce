import hashlib
import re

HISTORICAL = {
    "controlled_python": [
        "data/raw/coordinate_alignment/20261205T140017_826042Z",
        "data/raw/gyro_calibration/20261205T135025_145518Z",
        "data/raw/gyro_calibration/20261205T135154_029853Z",
        "data/raw/relative_orientation/20261205T140746_961349Z",
        "data/raw/sensor_fusion/20261205T141514_999147Z",
        "data/raw/stationary/20261205T130216_712428Z",
        "data/raw/stationary/20261205T130333_908916Z",
        "data/raw/threshold_validation/20261205T142318_980217Z",
    ],
    "corrected_directional": [
        "data/standalone/control_accuracy/20261206_013500_466662",
        "data/standalone/control_accuracy/20261206_013627_550875",
    ],
    "initial_directional": [
        "data/historical/control_accuracy/20261205_203120_669018",
        "data/historical/control_accuracy/20261205_204514_708520",
    ],
    "original_threshold_validation": [
        "data/raw/daily_recordings/20261204T225422_804748Z",
        "data/raw/daily_recordings/20261204T230339_992561Z",
        "data/raw/daily_recordings/20261204T231020_158241Z",
    ],
    "embedded_reference": [
        "data/standalone/communication/20261205_210710_569190",
        "data/standalone/efficiency/20261205_214028_431596",
        "data/standalone/failsafe/20261205_213329_310642",
        "data/standalone/failsafe/20261205_213352_016527",
        "data/standalone/failsafe/20261205_213605_738692",
        "data/standalone/radio_probe/20261205_220258_281731",
        "data/standalone/radio_probe/20261205_220413_239165",
        "data/standalone/radio_probe/20261205_220803_063787",
        "data/standalone/radio_probe/20261205_221250_817244",
        "data/standalone/radio_probe/20261205_221402_242363",
        "data/standalone/radio_probe/20261205_221625_440239",
        "data/standalone/radio_probe/20261205_221750_354958",
        "data/standalone/radio_probe/20261205_222228_252344",
        "data/standalone/radio_probe/20261205_222408_095836",
        "data/standalone/radio_probe/20261205_222617_451390",
        "data/standalone/radio_probe/20261205_222818_118982",
    ],
}


def select(root):
    groups = {k: [root / s for s in v] for k, v in HISTORICAL.items()}
    for folders in groups.values():
        for folder in folders:
            if not folder.is_dir():
                raise FileNotFoundError(folder)
    seen = set()
    notes = []
    for cohort, base in [("public_python", "raw"), ("public_embedded", "standalone")]:
        groups[cohort] = []
        for folder in sorted((root / "data" / base).glob("*/*")):
            if not folder.is_dir() or not re.fullmatch(
                r"\d{8}(?:T\d{6}_\d+Z|_\d{6}_\d+)", folder.name
            ):
                continue
            if folder.parent.name == "radio_probe":
                if folder in groups["embedded_reference"]:
                    groups[cohort].append(folder)
                continue
            raw = folder / "imu_data.csv"
            if not raw.is_file():
                notes.append(f"Missing IMU file: {folder}")
                continue
            h = hashlib.sha256(raw.read_bytes()).hexdigest()
            if h in seen:
                notes.append(f"Duplicate: {folder}")
                continue
            seen.add(h)
            groups[cohort].append(folder)
    return groups, notes
