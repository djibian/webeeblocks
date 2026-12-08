# WebeeBlocks — preuves natives R4 du 8 décembre 2026

Trois ZIP GitHub Actions originaux, octet pour octet. Ce commit racine est destiné au tag annoté `archive/r4-native-evidence-2026-12-08` dans `djibian/webeeblocks`. Il reste hors de `main` et séparé des releases produit.

`MANIFEST.json` associe chaque ZIP à son run, son job, son HEAD, son arbre source et sa portée. Les trois SHA-256 concordent avec les digests Actions. Les 117 CRC et les 96 empreintes des deux manifestes internes ont été vérifiés. Les empreintes avant/après du binaire V1 sont identiques dans le troisième ZIP.

## Consulter les preuves

Depuis un checkout détaché du tag, exécuter `sha256sum -c SHA256SUMS`. Pour retrouver les sources, utiliser les HEAD exacts du manifeste. À la préparation, le HEAD rouge est un ancêtre du HEAD final de #1209 et les références de PR #1216 et #1217 contiennent les deux autres HEADs. L'arbre de #1217 est également celui du squash aaef690b9bbc71b2bb2a45e2b465d3699f677966 sur main.

| ZIP | Procédure source à relire sur le HEAD exact |
| --- | --- |
| 16158203564 | `.github/workflows/ci-runtime.yml`, job `runtime-v2-progression`, shard 6. Le membre `progression-autonomous-mission/incident-provenance.json` contient la commande exécutée, l'image Docker épinglée et le checkout natif. Lire `native-host.log`, `webots.log` et `reset-post-teleport.json` dans le même dossier. |
| 16211400701 | `.github/workflows/ci-runtime.yml`, job `grand-prix-v2-native-matrix` sur #1216. Dans `route-h-native`, le `native.json` du parcours 05 contient `blind_edge` et `post_witnesses`. Les échantillons de rayon et de contact correspondent à des poses et des temps différents. |
| 16214593022 | `.github/workflows/ci-webots.yml`, job `strategy-timing`, et les entrées `controllers/Blockly_Programs/CrazyflieL.xml` et `CrazyflieShortcut85.xml`. Lire les deux séquences WWI, logs et résultats, `summary.json` et les empreintes du contrôleur avant/après. Le Chrome téléchargé par la procédure d'origine peut évoluer. |

La conservation des résultats ne rejoue aucune campagne et ne qualifie aucun autre HEAD. Voir le [dossier R4](https://github.com/djibian/webeeblocks/issues/1176#issuecomment-7531935620) et les [contrastes archivés précédemment](https://github.com/djibian/webeeblocks/tree/4c8263245ed288a34a14f752ab269e5d8aaa741b).
