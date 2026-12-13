# A5/V2 retirement evidence, 13 December 2026

Original Actions ZIPs, not re-packed. Source commits are parents of this archive. See #665 comment 7670571934. The parent archive preserves the separate native V5 arms (including single engine TERM and native close). No integration authority or transferable PASS.

|PR|source|run / job|file|SHA256|entries|
|---|---|---|---|---|---|
|1265|d9d28d639bb34aa7493776e916be527676084fd7|49089629863 / 151003471711|16666475031.zip|bad539a604d8f29f4f6bd97da5f05599efdd9f66530c0fb41e988a75d7e94ac8|22|
|1278|1060fbe14eccc89527fe124a4206f0ca3681f82d|49038512655 / 150839291868|16643528397.zip|9abe1aac001769eace9dc2107da53c218899ff29d3089e5480511ad83ad1bf5e|22|
|1280|a81e5a960e814640f2954e6edaa94569c72ebae3|49089410622 / 151002414317|16665624234.zip|efc4101e6bf8918814f6779aab3220fe73e80e1834408ed206e4ea4610aedb90|34|

Check with sha256sum and unzip -t per archive. Same world SHA256 f7bc21c4fa69e04158599950152f2496f1130fe6606bcac06d74ece671e6e400 for variant 2. Different saved projects. First two runs end after the final reserved LAND response with engine segmentation fault and status 139. No V2 seal, V3–5 absent. The third is a successful contrast on its own subject. Signal chronology and crash cause are unknown in the ZIPs.

## Linux sender discriminator, synthetic only

In a disposable empty directory copy ab.py and bin/webots-bin here, chmod +x bin/webots-bin. Use the exact unedited cyberbotics/webots file src/webots/launcher/webots-linux.sh from c6793d8f7230a311c4bc2a3101d9f1a8bc0aa01b as ./webots (git hash-object must be daf4a652f3ed083fd7743ba4008a781738d727ec), chmod +x webots. Run python3 ab.py on Linux without primusrun. The test substitutes a signal receiver for Qt and an additional process for a controller. It sends TERM after readiness and deliberately tests fatal exit (core disabled) and stalled retirement in each new process group. Its timeouts and process model are not production policies.

Observed both harness and launcher senders to the engine in 12/12 normal group trials, launcher alone in 12/12 launcher-only trials and harness alone in 12/12 engine-only trials. All normal wrappers exited 0. Fault controls returned 139 and stalled controls were killed in all three treatments. Sender delivery may coalesce and child scheduling varies. This proves an avoidable duplicate signal path, not two deliveries on every run, Qt safety or a link to a particular SIGSEGV.
