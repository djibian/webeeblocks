# R4 — témoin Crazyflie Runtime WWI V1

ZIP original GitHub Actions 16214657943, 7137 octets, 9 CRC vérifiés. SHA-256 `c45f05ce9a6b1208048b82d2a0816a94159e471e775974a215212fcc66710272`. Expiration de l'objet Actions 2027-03-08T20:49:43Z.

- [Run 48158198495, job 147803539965](https://github.com/djibian/webeeblocks/actions/runs/48158198495/job/147803539965), tentative 1.
- [Source et procédure exactes](https://github.com/djibian/webeeblocks/blob/fe373cb442eee848e747b4334c10eecef9326615/.github/workflows/ci-webots.yml), job `crazyflie-runtime-wwi`. Arbre source `cd0f988d6bf61c4b1e88698e3bd2a04a563679c1`, identique au squash #1217 sur main.
- Se limiter au contrat V1 observé : cinq refus de l'ancien parser, BUSY, drain et réarmement natifs, résultat du L; aucune projection de PASS V2. Les artefacts de comparaison du même run sont 16213128633 (paramétrique), 16214887123 (L AST) et 16214789485 (WWI v2).
- Vérifier les originaux par `sha256sum crazyflie-runtime-wwi-16214657943.zip` puis `unzip -tq crazyflie-runtime-wwi-16214657943.zip`.

Snapshot de preuve hors main. Le dépôt de ces octets ne change aucune obligation ni autorisation de qualification.
