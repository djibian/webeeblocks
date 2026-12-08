"""Exact historical generated Python, independently pinned before fixture extraction."""
from pathlib import Path
import hashlib

EXPECTED_PYTHON_SHA256 = {
    "BoxWithDistSensor.xml": "e1624142889a335b5fce174ac2b95253f471252cc486155a1d9aa08cca677345",
    "BoxWithEncoders.xml": "82428f9bbec590dcca8e4b4362c7ddafbb428632578700e9f63273f3766e5a01",
    "BoxWithGyroGPS.xml": "7c7caa50b8e8968bff5b531b98f4223eac73bd82947ca6cea4fbc00455ea40cf",
    "BoxWithLightSensor.xml": "a1951e9d2a530f99475aaa7cc88e1369439431c7c63a847ca9971f94a9fa95e7",
    "myFile.xml": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
    "sensorProbing.xml": "b298bcbae88a2a141159ba17cb2e423ee8a691d440ab68f747d285d04f8a1050",
}

FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "historical-python"


def read_verified_source(program: str) -> str:
    expected = EXPECTED_PYTHON_SHA256[program]
    path = FIXTURE_DIR / Path(program).with_suffix(".py").name
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != expected:
        raise RuntimeError(
            f"generated Python drift for {program}: sha256={digest}, expected={expected}"
        )
    code = data.decode("utf-8")
    compile(code, f"<Blockly:{program}>", "exec")
    return code
