# R2025a browser preparation for CI

`inputs.json` binds the official amd64 Webots engine, the Ubuntu package
closure and the Google Chrome package to the Git subject. The [producer
recipe](https://github.com/djibian/webeeblocks/tree/6ba0ee1a1afe74bccaf933942490647900694358)
used one authenticated APT acquisition on the official base. The signed
Google index selected Chrome and APT verified the downloaded packages.
[Run 48360148699](https://github.com/djibian/webeeblocks/actions/runs/48360148699)
records the plans, package hashes, binary identity and replay in fresh
network-disabled containers. It refused a missing package before installation.
The OCI image contains shared Ubuntu inputs, separate profile manifests,
APT index data and provenance. Chrome is retrieved from the publisher using the
signed index's path, size and digest fixed in the subject.

`python3 tools/ci/prepare_webots_browser.py chrome` returns the ID of a local
prepared image. `chrome-websocket` and `chrome-qt` add only their own profile
requirements. The build verifies the base package database and the exact
profile bytes. Installation runs with networking disabled. To reproduce it
from already acquired inputs, load both pinned images and pass the exact
publisher package with `--offline --chrome-deb PATH`.

The native job still supplies its own fixtures, Webots options, network,
controllers, assertions and time limits. Neither the acquisition result nor
a browser smoke check substitutes for its native qualification. Binding a new
package set requires a new authenticated production record and an exact
candidate qualification. A cache miss or unavailable pinned package fails
closed in the affected qualification.
