# Historical native Python stimuli (not product code)

These six files are the exact UTF-8 bytes emitted by the real Blockly 2020
browser oracle on PR #1209, HEAD
`0cd7a1a93578d6607a6d04e2a25995a50fe70d61`,
canonical run [48042280006](https://github.com/djibian/webeeblocks/actions/runs/48042280006),
successful Webots smoke job 147394650802, archive
[16160470963](https://github.com/djibian/webeeblocks/actions/runs/48042280006/artifacts/16160470963).
Archive SHA-256:
`d9bb773184a53f3d16da4f484625cd2b6b6426d4756f5b542a9a3f23e76e32e1`.
The ZIP CRC and all six SHA-256 digests were independently verified against
the pre-existing pins at main f6553f38e9746864f8dbb4bc9ec6bff50311628d
before these exact Git blobs were created. The global run was red because
the unrelated historical 32-ms autonomous witness failed (#1196); this is
source provenance, not a transferred CI PASS.

Native tests consume these inputs only after verifying the original SHA-256
pins (historical_python_fixtures.py), then apply the same observer and world.
The separate live browser oracle continues to regenerate and check all six
XML programs against those pre-existing pins, including five compilations.
Neither the legacy UI/SEND_CODE nor any native test is retired by this change.
Do not hand-edit or normalize these bytes, update the pins to fit altered
fixtures, or treat the fixture as a cached verdict. The empty myFile.py is
intentional.
