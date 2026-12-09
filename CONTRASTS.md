# R4 — témoins V1 de comparaison

Deux ZIP Actions originaux du run [48158198495](https://github.com/djibian/webeeblocks/actions/runs/48158198495), tentative 1, checkout `fe373cb442eee848e747b4334c10eecef9326615`, arbre `cd0f988d6bf61c4b1e88698e3bd2a04a563679c1`. Rejouer les jobs exacts dans [.github/workflows/ci-webots.yml](https://github.com/djibian/webeeblocks/blob/fe373cb442eee848e747b4334c10eecef9326615/.github/workflows/ci-webots.yml). Expiration Actions 2027-03-08T20:49:43Z. Digests API, longueurs et CRC vérifiés.

| ZIP | Job | Octets | CRC | SHA-256 |
| --- | --- | ---: | ---: | --- |
| 16213128633, paramétrique | `parametric-blockly-obstacle` / 147803539336 | 11469 | 13 | `9b70db3ebf75926e3e4caf1f8137789577c450b596da00e90c4a14189da23108` |
| 16212823758, UX chronométrée | `timed-challenge-ux` / 147803538664 | 17526 | 11 | `4b8adc071933d08f990a95f54e8c6a3b87b2875f92f853a6d1c408b6fdd1f249` |

Le premier oppose un trajet direct en collision et un détour nominal avec le même monde et le même binaire. Le résultat L a les mêmes octets que le contrôle WWI V1 dans README.md. Le second combine collision, réussite et passage manqué sans collision dans la même fenêtre. Ces observations restent bornées aux témoins historiques que les workflows actifs de référence exécutent. Cet ajout archive les octets. Il ne dispose d'aucune obligation active et ne transfère aucun PASS.
