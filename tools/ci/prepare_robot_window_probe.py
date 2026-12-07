#!/usr/bin/env python3
"""Instrument the actual modern Blockly page, only in the native CI checkout."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BLOCKLY = ROOT / "plugins" / "robot_windows" / "blockly_v2"
MAIN_JS = BLOCKLY / "main.js"
WORLD = ROOT / "worlds" / "ci_robot_window_probe.wbt"

needle = "    robotWindow.receive = receiveMessage;\n"
injection = """    robotWindow.receive = function(value) {
      receiveMessage(value);
      if (value === "WEBEEBLOCKS_CI_CONTROLLER_TO_WINDOW") {
        console.log("WEBEEBLOCKS_CI_CONTROLLER_TO_WINDOW_OK");
        robotWindow.send("WEBEEBLOCKS_CI_WINDOW_ACK");
      }
    };
    if (Blockly.VERSION !== '13.2.1' || !workspace)
      throw new Error('Modern Blockly workspace not established');
    robotWindow.send("WEBEEBLOCKS_CI_WINDOW_READY");
"""

if '  window "blockly_v2"' not in WORLD.read_text(encoding="utf-8").splitlines():
    raise SystemExit("Native probe must open the actual modern Blockly Robot Window")
if (BLOCKLY / "vendor" / "VERSION").read_text(encoding="utf-8").strip() != "13.2.1":
    raise SystemExit("Modern Blockly vendor not prepared")
source = MAIN_JS.read_text(encoding="utf-8")
if source.count(needle) != 1:
    raise SystemExit("Expected exactly one Robot Window receive assignment; refusing ambiguous CI instrumentation")
MAIN_JS.write_text(source.replace(needle, injection, 1), encoding="utf-8")
print("Instrumented actual Blockly 13.2.1 Robot Window for bidirectional WWI probe")
