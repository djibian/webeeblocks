# Two A5 production-qualification observations

These are raw, unchanged Actions ZIP files from the native A5 job, with exact source HEADs retained as commit parents. Verify with sha256sum and unzip -t. No whole-Gate or integration claim, no PASS across subjects.

|PR|HEAD|run / job|file|SHA256|
|---|---|---|---|---|
|1281|1d246ad5e8410af70d3f3cf09a95b10c10a5fcf6|49099380347 / 151033861507|16669534384.zip|e328658d062525808990d6cf5a28ccb529731f2fad4c8d59702e652b237f8fde|
|1282|7a2458781917e1fda62b2f7b82ae17c7eade567d|49100774817 / 151038273063|16670881326.zip|d8ec0302c7b3c38e281096d0fa35ea4e74a6cdd431bd304093ae21fccd387ec2|

All five native missions sealed in each. For every variant inspect route-a5-vN-native/webots.log after the last reserved response and compare wwi.log and pupil-project.wbb against the corresponding common project. In #1281 V2 pilot and evaluator and V5 pilot have ambiguous controller-crashed warnings after both Terminating lines. No such warnings in this #1282 sample. The warning is distinct from the webots-bin SIGSEGV and exit 139 in the two failed V2 trials in the parent directory. Different runners, saved project IDs and trajectories preclude treating this comparison as a cause or reliability estimate. See also ../arms for same-project V2 contrasts.
