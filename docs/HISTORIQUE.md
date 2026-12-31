# Historique et preuves — point d'entrée

La documentation courante décrit la progression A1–A8 publiée initialement en v0.1.0 puis avec accueil intégré en v0.2.0. Les preuves, protocoles et documents d'ingénierie anciens sont conservés ; ils ne définissent pas automatiquement le produit actuel. Les instantanés ci-dessous sont des liens **au commit exact** de la première release.

| Sujet | Référence conservée |
| --- | --- |
| Chronologie complète des décisions, ancienne vision | [PRODUCT_VISION.md à 4733e346](https://github.com/djibian/webeeblocks/blob/4733e346de4da05b680ffd7633df06bbdca13d32/docs/PRODUCT_VISION.md) |
| Ancien graphe détaillé, preuves W1/W2, matériel et X3 | [ROADMAP.md à 4733e346](https://github.com/djibian/webeeblocks/blob/4733e346de4da05b680ffd7633df06bbdca13d32/docs/ROADMAP.md) |
| Ancien README et carte technique | [README](https://github.com/djibian/webeeblocks/blob/4733e346de4da05b680ffd7633df06bbdca13d32/README.md), [architecture](https://github.com/djibian/webeeblocks/blob/4733e346de4da05b680ffd7633df06bbdca13d32/docs/ARCHITECTURE.md) |
| Ancien catalogue / prototype U / paquets | [scènes](ACTIVITY_SCENES.md), [prototype U](GRAND_PRIX_U_PROTOTYPE.md), [ancien projet Windows](GRAND_PRIX_WINDOWS_PROJECT.md), [protocole Linux historique](GRAND_PRIX_LINUX.md), [ancien déploiement](WINDOWS_DEPLOYMENT.md) |
| Règles du Grand Prix et témoins natifs | [contrat de route](GRAND_PRIX_ROUTE_CONTRACT.md), [contrat simulation](GRAND_PRIX_SIMULATION_CONTRACT.md), [matrice originale](https://github.com/djibian/webeeblocks/blob/4733e346de4da05b680ffd7633df06bbdca13d32/docs/GRAND_PRIX_PEDAGOGICAL_PROGRESSION_1-8.md) ; les dimensions plus anciennes y restent historiques face à la matrice courante. |
| Performance | [#914](https://github.com/djibian/webeeblocks/issues/914) ; #970 intégré ; #910/#911/#913, #922/#923/#946, #966, #938, #967/#912 et #968 historiques/abandonnés selon les décisions. Ne pas relancer ces architectures. |
| Campagnes humaines | [#1114 FAIL](https://github.com/djibian/webeeblocks/issues/1114#issuecomment-7223603624), [#1132 NOT_NEEDED](https://github.com/djibian/webeeblocks/issues/1132#issuecomment-7245759591), [protocole A1–A8 inchangé](GRAND_PRIX_A1_A8_WINDOWS_ACCEPTANCE.md). Son avertissement « non publiable » correspond à la règle normale de préparation, pas à une annulation de l'exception de publication déjà donnée. Les anciens checkpoints W1/W2, #481, #619, #632, #635 et #800 restent attachés à leurs sujets. |
| Recherche et matériel | [preuves](evidence/), [méthode d'archivage](TEST_EVIDENCE.md), [#554](PHYSICAL_FAIL_554_AUDIT.md), [X3 #561](X3_FAIL_561_ANALYSIS.md), [#572](evidence/checkpoint-572/README.md), [décision #70](C_PHYSICAL_FEASIBILITY_DECISION_2026-10-10.md) |

Les autres fichiers techniques sous `docs/` restent disponibles comme contrats spécialisés ou témoins datés. Lorsqu'une ancienne description de parcours, de dimensions, de catalogue, de FPS ou de phase contredit la décision propriétaire plus récente, utiliser la [vision](PRODUCT_VISION.md), la [matrice](GRAND_PRIX_PEDAGOGICAL_PROGRESSION_1-8.md) et les issues d'autorité. Ne pas effacer une observation rouge, déduire une acceptation nouvelle d'un ancien PASS ou transférer une preuve d'un paquet à un autre. Aucun changement de gouvernance.

## Arbitrages produit et clôtures du 30 décembre 2026

- [#70](https://github.com/djibian/webeeblocks/issues/70) : abandon de l'objectif de maintien de l'altitude monde au-dessus d'une discontinuité de sol. Le [verdict scientifique](C_PHYSICAL_FEASIBILITY_DECISION_2026-10-10.md) reste INDÉTERMINÉ ; conserver les preuves S3/X3. La [décision de scope du 9 octobre](DECISION_FINAL_FLIGHT_ALTITUDE_2026-10-09.md) conserve les limites physiques sur sol uniforme, mais son ancien scénario d'activité finale unique est supplanté par [#72](https://github.com/djibian/webeeblocks/issues/72) et [#157](https://github.com/djibian/webeeblocks/issues/157), vol réel transversal A1–A8. [Vision antérieure exacte](https://github.com/djibian/webeeblocks/blob/f1e74d8038e5d594771a5cba7d40b54ce077cf5a/docs/PRODUCT_VISION.md) et [roadmap antérieure](https://github.com/djibian/webeeblocks/blob/f1e74d8038e5d594771a5cba7d40b54ce077cf5a/docs/ROADMAP.md).
- [#587](https://github.com/djibian/webeeblocks/issues/587) : réalisation de la progression terminée, sans acceptation scolaire intégrale. [#1053](https://github.com/djibian/webeeblocks/issues/1053) conserve cette dernière.
- Diagnostics archivés sans requalification historique : [#637 RESET](https://github.com/djibian/webeeblocks/issues/637), [#951 LAND](https://github.com/djibian/webeeblocks/issues/951), [#965 acquisition](https://github.com/djibian/webeeblocks/issues/965), [#1065 MOVE](https://github.com/djibian/webeeblocks/issues/1065). Les dispositions finales des issues référencent les témoins, archives et limites ; aucune obligation actuelle supprimée. Les familles natives #665 et documentaires #1342 gardent leur suivi distinct.
- [#1176](https://github.com/djibian/webeeblocks/issues/1176) et [#1266](https://github.com/djibian/webeeblocks/issues/1266) : fin des chantiers autonomes permanents ; #1217, C1–C8 et AGENTS.md restent applicables transversalement. Les archives, refutations et hypothèses non démontrées ne sont pas effacées ou converties en obligations. [Décision de publication v0.2.0](https://github.com/djibian/webeeblocks/issues/1266#issuecomment-8225002374) conservée, [#1341](https://github.com/djibian/webeeblocks/issues/1341) vérifie la provenance du ZIP effectivement publié.

## Qualification historique Pioneer

Les trois campagnes natives `encoders-historical`, `gyro-gps-historical` et `light-sensor-historical` relèvent du robot terrestre Pioneer et de Blockly 2020 → Python, hors du produit Grand Prix actuel. Elles restent exécutées dans la suite Webots hors pull request (maintenance planifiée ou manuelle, checkpoints humains), avec leurs stimuli, sources, délais, oracles et artefacts inchangés. Leurs jobs ne sont plus exigés dans la qualification des PR ; un changement de ces bancs peut toujours être testé par lancement manuel de la suite sur sa branche. Les tests de l'ancien Blockly, sensor-probing, robot-window-roundtrip et webots-smoke restent dans la qualification Ready ; les ressources historiques encore utilisées par le produit, notamment les sprites de Blockly, sont conservées. Voir [audit #1176](https://github.com/djibian/webeeblocks/issues/1176), [preuve Ready antérieure](https://github.com/djibian/webeeblocks/actions/runs/47432095627) et [définitions historiques exactes](https://github.com/djibian/webeeblocks/blob/5ba3016bfbebaf977735d206dbf6d1eabc55fbc5/.github/workflows/ci-webots.yml). Cette séparation ne constitue ni une suppression des composants ni un PASS scolaire ou physique.

## Exécutables précompilés du superviseur historique

Le produit A1–A8 ne distribue ni le superviseur Blockly 2020 ni son serveur WebSocket. Les qualifications Linux qui utilisent encore le sidecar le reconstruisent depuis les sources avant exécution : `tools/ci/build_historical_blockly_sidecar.sh` (suppression du binaire puis `make`, et `make clean && make` pour le superviseur) et le premier scénario `webots-smoke`. Les programmes Pioneer préchargés conservent leurs qualifications. Les sources, Makefiles, ressources et oracles historiques restent en place à ce stade. Les deux archives MinGW suffixées du sidecar sont également archivées au même instantané Windows : le Makefile actuel refuse explicitement ce build historique au lieu de tenter une liaison avec des bibliothèques absentes. Le build Linux/macOS reste inchangé. Cela ne concerne pas le produit Windows A1–A8.

Les cinq anciennes sorties précompilées sont conservées dans l'[ancêtre exact f5a6432f](https://github.com/djibian/webeeblocks/tree/f5a6432fc38e7b62d4a29cf33cf6e05be86a1b85/controllers/supervisor), pas dans le checkout courant. L'ouverture manuelle des anciens mondes avec ces binaires (notamment Windows, dont le Makefile historique n'est pas requalifié) doit utiliser un worktree de cet instantané :

```bash
git worktree add --detach ../webeeblocks-legacy f5a6432fc38e7b62d4a29cf33cf6e05be86a1b85
```

| Chemin relatif à `controllers/supervisor/` | Blob Git historique | Octets |
| --- | --- | ---: |
| `blocklyServer/blocklyServer` | `2b302a6e9626ffeef103fe83d916f8e6040baf3e` | 2379216 |
| `blocklyServer/blocklyServer.exe` | `195b6048ec2918149487e0662eef939921a11df7` | 5653350 |
| `build/release/supervisor` | `754bb70dd7039a662fdcd3fc5e5a234799917c07` | 18736 |
| `supervisor` | `754bb70dd7039a662fdcd3fc5e5a234799917c07` | 18736 |
| `supervisor.exe` | `d7a8e0c50b618f4bf7cb307cd2345bdb407060d4` | 19456 |

Archives de liaison Windows du sidecar, conservées au même SHA :

| Chemin relatif à `controllers/supervisor/` | Blob Git historique | Octets |
| --- | --- | ---: |
| `blocklyServer/libboost_date_time-mgw9-mt-s-x64-1_74.a` | `89d0687dbcadbf3c6955953aee8d11cae9468e35` | 936 |
| `blocklyServer/libboost_filesystem-mgw9-mt-s-x64-1_74.a` | `847037dac133d7f9d5e47f1a7e004d4f96843300` | 581626 |

Ce retrait de sorties de compilation n'est ni une suppression des qualifications, ni une qualification de l'ouverture manuelle des anciens mondes depuis main, ni un changement du paquet A1–A8. Les checkpoints déjà liés à un SHA restent attachés à leur sujet d'origine.

## Distribution amont Blockly 2020 : sources de développement archivées

Le navigateur historique réellement exercé par les qualifications utilise `blockly.html`, le bootstrap non compressé et Closure, le noyau Blockly, les définitions de blocs, les générateurs Python, `msg/js/en.js` et les médias. La génération du Python exact des six fixtures et les essais natifs historiques restent requis ; Blockly moderne 13.2.1 utilise son propre paquet npm et sa propre préparation. Les traductions historiques autres que l'anglais, leurs sources JSON, les générateurs Dart/JavaScript/Lua/PHP et l'outillage amont de construction/lint/packaging ne sont pas dans cette fermeture d'exécution. Ils sont conservés dans l'[instantané Git exact c354d692](https://github.com/djibian/webeeblocks/tree/c354d692629c2e712075e82719f1485e3801efcf/plugins/robot_windows/blockly/google-blockly-31ee4ea), et ne constituent plus une distribution amont à reconstruire depuis le checkout courant.

```bash
git worktree add --detach ../webeeblocks-blockly2020 c354d692629c2e712075e82719f1485e3801efcf
```

254 fichiers d'outillage, de traductions et de générateurs non Python (6 017 315 octets) sont concernés ; les licences, la documentation fournisseur, les entrées réellement chargées, les médias et les preuves restent disponibles. Ce retrait ne modifie ni les blocs Python historiques, ni les oracles, ni la prise en charge du français du produit moderne. L'ancien processus de construction amont reste historique, sans promesse de qualification actuelle de ses dépendances.

## Qualification Pioneer XML/WebSocket : ARCHIVE_ONLY

La [décision propriétaire du 8 décembre 2026](https://github.com/djibian/webeeblocks/issues/1176#issuecomment-7516280841) archive exclusivement les obligations de l'ancien produit Pioneer XML/Python/WebSocket : reproduction des six XML et des digests Python par Blockly 2020, ancienne interface Save/Submit/Restore/RESTORE_LAST, protocole LIST_SAVES/SAVE/RESTORE_SAVE/SEND_CODE et démarrage du superviseur/sidecar. Ces obligations ne font plus partie de la qualification des nouveaux sujets; les anciens sujets exacts restent évalués selon leurs obligations d'origine. Le statut ARCHIVE_ONLY signifie **non exécuté**, pas PASS.

[Instantané exact avant disposition](https://github.com/djibian/webeeblocks/tree/5c8cbde3aa0573e35414369437c8b0b7afb35f83) : source de reproduction complète, avec workflow `ci-webots.yml`, oracles, sidecar, sources, six XML et digests, action Boost et monde historique. Les preuves exactes sont [CI canonique 48047594138](https://github.com/djibian/webeeblocks/actions/runs/48047594138) et [maintenance 48050416476](https://github.com/djibian/webeeblocks/actions/runs/48050416476), source PR a2f8f4493c33bece2f728bfd5e631fe1fa826f36, arbre identique à l'instantané. Voir aussi les [journaux et références #1176](https://github.com/djibian/webeeblocks/issues/1176#issuecomment-7515798357). Pour reproduire les sources, utiliser `git worktree add --detach ../webeeblocks-pioneer-archive 5c8cbde3aa0573e35414369437c8b0b7afb35f83`; exécuter les étapes historiques de ce SHA (Webots R2025a, Chrome, archive Boost épinglée, réseau de préparation), sans supposer la disponibilité perpétuelle des services externes ni transférer un PASS au produit actuel.

La première tranche ne retire pas les fichiers du sidecar ni l'infrastructure de cache encore référencée. Les cinq stimuli Python vérifiés et leurs observations natives, le redémarrage, la WWI moderne, les quatre bancs Crazyflie V1 et tous les contrats A1–A8 restent actifs. Les anciens sprites et le checkpoint #1179 ne sont pas modifiés.

## Sources Pioneer XML/WebSocket retirées du checkout courant

Après l'intégration de #1210, les 17 fichiers ci-dessous (86219 octets logiques) sont externalisés dans le [snapshot exact 5c8cbde3](https://github.com/djibian/webeeblocks/tree/5c8cbde3aa0573e35414369437c8b0b7afb35f83), parent de l'[archive de preuves](https://github.com/djibian/webeeblocks/tree/9e33c0645c6420a24f3a78d053a5b63a0f3be4f1). Ils étaient encore consommés par les anciennes obligations désormais ARCHIVE_ONLY, et ne sont pas déclarés inutilisés pour leur ancien sujet. Les cinq stimuli natifs ont leurs sources Python exactes et leurs pins indépendants; les noms XML dans l'exportateur sont des identifiants historiques, pas des lectures de fichiers XML. Les cinq XML Crazyflie V1 et la fenêtre Blockly 2020 restent présents. Le workflow courant conserve les branches historiques pour les anciens targets exacts; celles-ci chargent leurs propres sources au SHA de la cible. La préparation Boost pour ces targets reste maintenue. Aucun PASS historique transféré.

| Chemin | Blob Git du snapshot | Octets |
| --- | --- | ---: |
| `controllers/supervisor/Makefile` | `973b1f943fe21c7a9ff2a72b3bc57403b029ff26` | 2891 |
| `controllers/supervisor/blocklyServer/Makefile` | `07c3c78f3914bd78cf6e61d21765204d7dbb7999` | 508 |
| `controllers/supervisor/blocklyServer/blocklyServer.cpp` | `d3416a8ae32ef1290b74ae8f4dee5d0865d075f5` | 5630 |
| `controllers/supervisor/blocklyServer/execution_smoke.py` | `c8ad44287592c69882a32ce1c790671fbab64fe3` | 2456 |
| `controllers/supervisor/blocklyServer/protocol_smoke.py` | `04aa51e31e3f327c93ec079c6408691392794477` | 2823 |
| `controllers/supervisor/supervisor.cpp` | `a76d7b3aa67427a9578bcfd73e34e64cd76d21ee` | 2632 |
| `controllers/Blockly_Programs/.tmp.txt` | `c97626f999a0287cbbbd1ab472801c2431160b4a` | 6 |
| `controllers/Blockly_Programs/BoxWithDistSensor.xml` | `790a65387c1694e9751873da4b093ed1fa89808a` | 4702 |
| `controllers/Blockly_Programs/BoxWithEncoders.xml` | `c1a7275701cd9cecb6f3e4364b45ece87c13e0cd` | 4598 |
| `controllers/Blockly_Programs/BoxWithGyroGPS.xml` | `0e4cc6d9a09c957cab88f927d289e66c07ebf8b4` | 11110 |
| `controllers/Blockly_Programs/BoxWithLightSensor.xml` | `da68a043b7f18883a8e02748e531a0e1ce1d2b73` | 6041 |
| `controllers/Blockly_Programs/myFile.xml` | `cd87c89464700deba7b900aee0baf615881730d5` | 61 |
| `controllers/Blockly_Programs/sensorProbing.xml` | `e836921a2d81e7726375e2cedd98e9cf4a0b1816` | 8189 |
| `tools/ci/check_historical_blockly_programs.py` | `50d3361f2385caa1bece8fe18d0ed92aab056768` | 8243 |
| `tools/ci/run_historical_blockly_oracle.py` | `812c09710eedec59519dd1f2d3299f3152bc64a6` | 7883 |
| `tools/ci/run_blockly_ui_sidecar_diagnostic.py` | `6b35f15b15eaad3f594e2c04635de1c67b62daa8` | 2550 |
| `tools/ci/run_blockly_ui_sidecar_test.py` | `e66c3b42b3fae28396dea8ff9ccb024c31a7b6a2` | 15896 |

## Générateurs Python Blockly 2020 archivés

Après la déconnexion WWI qualifiée par [#1212](https://github.com/djibian/webeeblocks/pull/1212), la fenêtre Crazyflie V1 ne charge plus aucun des quinze fichiers du générateur Python (84037 octets). Les 17 scripts HTML encore chargés et les 184 déclarations Closure ne les référencent pas. Ils restent identiques et récupérables dans le [snapshot exact 5c8cbde3](https://github.com/djibian/webeeblocks/tree/5c8cbde3aa0573e35414369437c8b0b7afb35f83/plugins/robot_windows/blockly/google-blockly-31ee4ea/generators). Le test de conservation vérifie leur absence du checkout et leurs identités Git historiques. Les blocs, le moteur Closure, les médias, les cinq XML Crazyflie, les quatre bancs V1 et les cinq stimuli Python natifs attestés restent inchangés. La génération XML/Python et son oracle sont ARCHIVE_ONLY selon [la décision propriétaire](https://github.com/djibian/webeeblocks/issues/1176#issuecomment-7516280841), pas déclarés réussis sur le sujet courant. Les anciens sujets exacts conservent leur propre workflow et leurs entrées au SHA d'origine.

## Retrait complet du fournisseur Blockly 2020

La [migration #1215](https://github.com/djibian/webeeblocks/pull/1215) a été intégrée sur `a16ded49c352d42df55361f6f6d77f1147456970` après qualification native exacte du HEAD bd3e6e0313d29fcf5057a7321afd6fc826797644 ([CI 48117195664](https://github.com/djibian/webeeblocks/actions/runs/48117195664), [GO indépendant 6246155669](https://github.com/djibian/webeeblocks/pull/1215#pullrequestreview-6246155669)). Les quatre bancs V1 et le produit courant utilisent désormais le même fournisseur 13.2.1/Zelos. Les cinq XML et le pont WWI V1 restent inchangés. Le pont est déplacé vers `plugins/robot_windows/blockly/crazyflie_v1.js` (blob `8b81bfce700cf06f76a4fed2547a9405e7b9b637`). Les 238 feuilles de l'ancien fournisseur (2279153 octets logiques, dont 5126 déplacés à l'identique) correspondent exactement à l'arbre Git `3838adae31d397e0537ec205df86cbad3645e9d8` du [snapshot historique](https://github.com/djibian/webeeblocks/tree/5c8cbde3aa0573e35414369437c8b0b7afb35f83/plugins/robot_windows/blockly/google-blockly-31ee4ea). Les 15 générateurs Python déjà proposés dans #1214 sont inclus dans ce retrait, sans double comptage. Le couple de sprites et la licence modernes restent identiques aux blobs archivés. Les anciennes copies des sprites ne sont plus lues par aucun préparateur ; leurs chemins restent dans les formules de clé historique pour les anciens sujets. Leur absence déclenche volontairement la qualification de support physique existante et impose une préparation vérifiée de la nouvelle clé sur Draft/maintenance avant Ready. Aucun changement de sélecteur, de verrou généré, de lanceur, de déploiement, de signature ou du checkpoint #1179. Les anciens sujets exacts conservent leurs fichiers et procédures. Le support Boost des anciens sujets n'est pas retiré ici.
