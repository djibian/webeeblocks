#!/usr/bin/env python3
"""Independent transcript oracle for the real Runtime v2 protocol probes."""
import json
import sys
from pathlib import Path

PREFIX = "WEBEEBLOCKS_RUNTIME_V2"
CASES = (
    (2000000001, "SPIN", "INVALID_REQUEST"),
    (2000000002, "TAKEOFF not-a-number", "INVALID_REQUEST"),
    (2000000003, "MOVE forward 0.3 extra", "INVALID_REQUEST"),
    (2000000004, "LAND extra", "INVALID_REQUEST"),
    (2000000005, "SPEED 0.10", "BUSY"),
)


def verify(events, native):
    def require(ok, message):
        if not ok:
            raise ValueError(message)

    def one(name, predicate=lambda detail: True):
        matches = [(i, e.get("detail")) for i, e in enumerate(events)
                   if e.get("event") == name and predicate(e.get("detail"))]
        require(len(matches) == 1, "missing or duplicate " + name)
        return matches[0]

    lines = native.splitlines()
    def native_one(line):
        matches = [i for i, value in enumerate(lines) if value == line]
        require(len(matches) == 1, "missing or duplicate native " + line)
        return matches[0]

    ready, _ = one("READY")
    idle, detail = one("NATIVE_PROTOCOL_IDLE_OK")
    require(detail["backendReady"] is True and detail["backendPending"] == 0
            and detail["backendNextId"] == 1 and detail["astEvents"] == 0
            and detail["wwiTxCount"] == 0 and detail["state"] == "PRÊT",
            "malformed probes consumed product state")
    takeoff, _ = one("WWI_TX", lambda d: isinstance(d, str) and
                      d.startswith(PREFIX + " REQUEST 2 TAKEOFF "))
    complete, _ = one("WWI_RX", lambda d: d == PREFIX + " RESPONSE 2 OK")
    busy, _ = one("NATIVE_PROTOCOL_BUSY_OK")
    done, _ = one("DONE")
    require(ready < idle < takeoff < complete < busy < done,
            "product execution did not bracket native BUSY")
    require(sum(e.get("event") == "NATIVE_PROTOCOL_TX" for e in events) == 5
            and sum(e.get("event") == "NATIVE_PROTOCOL_RX" for e in events) == 5,
            "unexpected probe traffic")
    native_takeoff = native_one(PREFIX + " RESPONSE 2 OK")
    prior = -1
    for id_, command, code in CASES:
        request = f"{PREFIX} REQUEST {id_} {command}"
        reply = f"{PREFIX} RESPONSE {id_} ERR {code}"
        tx, detail = one("NATIVE_PROTOCOL_TX", lambda d: isinstance(d, dict)
                         and d.get("id") == id_)
        require(detail == {"raw": request, "id": id_}, "wrong stimulus")
        rx, detail = one("NATIVE_PROTOCOL_RX", lambda d: isinstance(d, dict)
                         and d.get("id") == id_)
        raw, _ = one("WWI_RX", lambda d: d == reply)
        active = code == "BUSY"
        require(detail == {"raw": reply, "id": id_, "pendingProbe": False,
                           "pendingTakeoff": active, "running": active},
                "wrong native refusal or active product state")
        require(tx < raw < rx, "browser response lacks causal send")
        require((takeoff < tx < rx < complete) if active else
                (ready < tx < rx < idle), "wrong probe phase")
        native_index = native_one(reply)
        require(prior < native_index < native_takeoff, "native refusal ordering")
        prior = native_index
        require(sum(value.startswith(f"{PREFIX} RESPONSE {id_} ")
                    for value in lines) == 1, "contradictory native probe response")


def verify_retirement(events, native, exit_code):
    """The full native mission must retire cleanly, not reach the timeout."""
    def require(ok, message):
        if not ok:
            raise ValueError(message)

    def one(name, detail=None):
        matches = [i for i, e in enumerate(events)
                   if e.get("event") == name and
                   (detail is None or e.get("detail") == detail)]
        require(len(matches) == 1, "missing or duplicate " + name)
        return matches[0]

    require(exit_code == 0, "native retirement was not successful")
    require([e.get("seq") for e in events] == list(range(len(events))),
            "incomplete browser event sequence")
    require(not any(e.get("event") in ("ERROR", "WINDOW_ERROR", "UNHANDLED_REJECTION")
                    for e in events), "browser error during mission/retirement")
    raw = "WEBEEBLOCKS_CI_RUNTIME_V2 QUIT "
    phases = [("early", raw + "41"), ("malformed", raw + "40"), ("final", raw + "41")]
    require(sum(e.get("event") == "CI_QUIT_TX" for e in events) == len(phases),
            "unexpected quit request inventory")
    early, malformed, final = [one("CI_QUIT_TX", {"phase": phase, "raw": message})
                               for phase, message in phases]
    land = one("WWI_TX", PREFIX + " REQUEST 41 LAND")
    ack = one("WWI_RX", PREFIX + " RESPONSE 41 OK")
    require(one("READY") < early < land < ack < one("DONE") < malformed < final,
            "invalid browser retirement ordering")
    require(not any(e.get("event") == "WWI_TX" for e in events[land + 1:]),
            "product traffic after final LAND")

    lines = native.splitlines()
    def native_one(line):
        matches = [i for i, value in enumerate(lines) if value == line]
        require(len(matches) == 1, "missing or duplicate native " + line)
        return matches[0]

    markers = [PREFIX + " CI QUIT_REJECT not_terminal",
               PREFIX + " CI QUIT_REJECT malformed", PREFIX + " CI QUIT_ACCEPT id=41"]
    require([line for line in lines if line.startswith(PREFIX + " CI QUIT_")] == markers,
            "unexpected native retirement markers")
    land_ack = native_one(PREFIX + " RESPONSE 41 OK")
    lands = [i for i, line in enumerate(lines) if line == PREFIX + " TRACE LAND stop=1"]
    require(lands and native_one(markers[0]) < native_one(PREFIX + " RESPONSE 2 OK")
            < lands[-1] < land_ack < native_one(markers[1]) < native_one(markers[2]),
            "native retirement did not follow final stopped LAND")
    lowered = native.lower()
    require(not any(marker in lowered for marker in (
        "controller crashed", "process crashed", "segmentation fault", "core dumped",
        "double free", "corrupted size", "fatal", "error:", "x connection to"
    )), "native error during mission/retirement")


def main():
    directory = Path(sys.argv[1])
    events = [json.loads(line) for line in
              (directory / "browser-events.jsonl").read_text().splitlines() if line.strip()]
    native = (directory / "webots.log").read_text(errors="replace")
    verify(events, native)
    verify_retirement(events, native, int((directory / "exit-code.txt").read_text()))
    print("PASS native retirement: final stopped LAND, ordered quit and exit zero")
    print("PASS native protocol: four malformed requests and BUSY preserve exact product execution")


if __name__ == "__main__":
    main()
