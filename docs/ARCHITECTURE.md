# WebeeBlocks — architecture maintenue

Cette carte aide à **localiser une responsabilité, suivre ses dépendances et
identifier ses tests**. Elle décrit le code maintenu, sans remplacer la
[vision produit](PRODUCT_VISION.md), la [roadmap](ROADMAP.md), le
[contrat V5](../AGENTS.md) ou les oracles. Les décisions en cours restent sur GitHub.

**Référence de livraison :** [Grand Prix A1–A8 v0.1.0](https://github.com/djibian/webeeblocks/releases/tag/v0.1.0). Les anciens catalogues restent des chemins techniques et de régression, pas la progression distribuée.

## Chemin d'exécution d'un projet élève

```text
activité / profil → éditeur Blockly (.wbb) → AST neutre v1
                                  ↓
                     préflight du profil / AST
                                  ↓
                      interpréteur partagé JS
                          ↙             ↘
           backend WWI/Webots        hôte Python + Node
                    ↓                       ↓
          Runtime C / scènes       sûreté / autorité propre
                    ↓                       ↓
         évaluateurs du monde       Crazyflie réel (non qualifié)
```

L'activité définit **le problème**, pas l'algorithme solution. L'AST, le
préflight et l'interpréteur séparent la sémantique des plateformes. Les
évaluateurs décident sur l'état observable du monde, sans rechercher un
agencement Blockly. Les résultats de simulation ne valent pas autorisation
matérielle.

## Responsabilités et points d'entrée

| Responsabilité | Où lire/modifier |
| --- | --- |
| Fenêtre de programmation et cycle exécuter/arrêter/RESET | [`blockly_v2/`](../plugins/robot_windows/blockly_v2/), principalement `main.js` |
| Catalogues et profils | [`activities.js`](../plugins/robot_windows/blockly/webeeblocks/activities.js) et [`activity_profiles.js`](../plugins/robot_windows/blockly/webeeblocks/activity_profiles.js) |
| Contrat d'activité et préflight | [`activity_contract.js`](../plugins/robot_windows/blockly/webeeblocks/activity_contract.js) |
| Compilation Blockly vers AST | [`semantic_ast.js`](../plugins/robot_windows/blockly/webeeblocks/semantic_ast.js) |
| Sémantique d'exécution partagée | [`interpreter.js`](../plugins/robot_windows/blockly/webeeblocks/interpreter.js) |
| Backend de simulation et protocole WWI | [`wwi_backend.js`](../plugins/robot_windows/blockly/webeeblocks/wwi_backend.js) |
| Runtime natif, scènes et oracles de mission | [`crazyflie_runtime_v2/`](../controllers/crazyflie_runtime_v2/) : `crazyflie_runtime_v2.c`, `activity_scene.cpp`, `progression_*_evaluator.c` |
| Observabilité élève | [`execution_observer.js`](../plugins/robot_windows/blockly/webeeblocks/execution_observer.js), `blockly_v2/led_observability.js` |
| Fichiers et interface Save/Open | [`project_files.js`](../plugins/robot_windows/blockly/webeeblocks/project_files.js), `blockly_v2/project_ui.js` |
| Backend physique et sûreté | [`tools/physical/`](../tools/physical/) : `shared_interpreter_host.py`, `shared_interpreter_worker.js`, `serve_physical_host.py` |
| CI, préparation, sélection et oracles | [`tools/ci/`](../tools/ci/) et [`ci.yml`](../.github/workflows/ci.yml) |

**Attention :** le tableau fournit des entrées, pas des frontières déjà
parfaitement étanches. Un changement doit examiner les consommateurs directs
et indirects, y compris les tests qui vivent dans un autre répertoire.

## Frontières à préserver et limites actuelles

### Activité → scène → évaluateur

Le profil configure les blocs, bornes, capacités, évaluateurs et, depuis
[#723](https://github.com/djibian/webeeblocks/pull/723), la scène native
`runtime.scene` : `sequence-v1` pour l'activité 1, `legacy-v1` pour les
neuf autres. La fenêtre prépare la scène via WWI **avant** de muter le projet.
`wwi_backend.js` refuse les scènes absentes ou inconnues **avant tout envoi
natif**, sans déduire un défaut de l'identifiant pédagogique ; les profils
des mondes dédiés peuvent omettre ce champ lorsqu'ils n'utilisent pas SCENE.
Le Runtime natif conserve sa liste fermée de deux scènes et ses validations.
Il ne s'agit **pas** d'un mécanisme déclaratif d'activités arbitraires.
Voir [ACTIVITY_SCENES.md](ACTIVITY_SCENES.md). Les activités historiques 2–7
restent un acquis technique, pas une acceptation pédagogique.

### Grand Prix : parcours distribué A1–A8

Le [profil de progression](../plugins/robot_windows/blockly/webeeblocks/grand_prix_progression.js), la [Robot Window route](../plugins/robot_windows/grand_prix_route_v2/setup.js) et le [générateur](../tools/grand_prix/progression_courses.py) composent les activités A1–A7 avec le moteur partagé d'A8. Le [paquet Windows unifié](../tools/grand_prix/package_windows_progression.py) construit les 35 mondes et 8 amorces ; le choix d'activité/parcours appartient à l'hôte, pas au fichier .wbb. Le [lanceur Linux](../tools/grand_prix/launch_progression_linux.py) est une [prévisualisation depuis les sources](GRAND_PRIX_A1_A8_LINUX.md).

La scène physique canonique est attestée avant READY et réputée statique durant son incarnation ; les oracles dynamiques, l'identité, les capteurs frais et le LAND indépendant restent actifs. Voir [vision](PRODUCT_VISION.md) et [matrice](GRAND_PRIX_PEDAGOGICAL_PROGRESSION_1-8.md). Les anciens profils de `activities.js`, le prototype U et le paquet isolé restent des supports historiques/de régression. Aucun PASS enseignant ne découle du paquet actuel.

### Projet élève → navigateur / Qt

Le fichier `.wbb` est enregistré **explicitement**, sans autosave.
`project_files.js` maintient le contrat du projet ; l'interface conserve
la cible courante et affiche les erreurs. Chrome utilise File System Access,
Firefox le broker fichiers/dialogues Qt via WWI. Les deux chemins ont des
consommateurs et tests spécifiques. Le correctif
[#708](https://github.com/djibian/webeeblocks/pull/708), intégré et qualifié
par CI, abandonne le flux Chrome après échec de `write()` ou `close()`,
sans refermer un fichier partiellement écrit après l'échec de `write()`.
Ses tests transactionnels vérifient la conservation du contenu précédent
et de l'erreur primaire. Ils ne prouvent pas la durabilité universelle
d'une fermeture déjà engagée en cas de panne du navigateur ou du système
de fichiers. Ne pas confondre une sauvegarde réussie avec un résultat pédagogique.

Depuis [#1255](https://github.com/djibian/webeeblocks/pull/1255), le document
portable moderne A1–A8 peut être ouvert ou enregistré via l'API native du
navigateur avant READY ; le chemin Firefox/Qt et les profils historiques
conservent leurs préconditions de session. Ouvrir un document ne sélectionne
pas un parcours et ne donne aucune autorité de vol. Une initialisation
native échouée révoque la référence du backend moderne ; un READY tardif
ne suffit pas à la rétablir via Save/Open. Les interverrouillages pendant
l'exécution et le diagnostic d'un STOP non confirmé restent obligatoires.

Pour A1–A8, un seul document est admis par incarnation du contrôleur natif.
Le protocole DISCOVER/CHALLENGE/CLAIM lie le premier document admis à
l'incarnation native ; seul son READY HELLO corrélé établit la disponibilité.
Les commandes et réponses WWI portent les deux identités, y compris pendant
PAUSE. Un autre document ne peut ni agir sur cette simulation ni accepter
ses réponses comme les siennes. Le RESET conserve cette liaison ; après
fermeture, une nouvelle simulation est nécessaire, sans reprise implicite.
Cette exclusivité d'usage scolaire n'est pas une authentification contre
des clients malveillants.

Pour A1–A8, une fenêtre déjà chargée reste ouverte si le WebSocket se
ferme. Une fermeture ou un nouveau READY de démarrage après connexion
révoque définitivement la session de cette fenêtre, y compris les attentes
de RESET, de verdict et de fichiers Qt. READY HELLO reste une réponse de
connexion. La perte de session ne confirme ni STOP ni la pose du drone.
Pour reprendre un vol, ouvrir une nouvelle session avec sa propre
attestation et son admission native.

Après interruption de l’interpréteur, l’élève peut encore modifier les
blocs. Avec File System Access, il peut enregistrer explicitement le projet
et le rouvrir dans la nouvelle session. Le module du broker Qt est chargé
depuis la même origine que le script principal, même si Webots sert la page
sur un autre port. Une perte de session rend cet accès indisponible et une
écriture sans réponse reste non confirmée. Si les fichiers deviennent
indisponibles, le document moderne propose une récupération exceptionnelle :
afficher les octets .wbb validés dans une zone en lecture seule, pour que
l'enseignant les copie manuellement dans un fichier. Ce geste n'est pas
Enregistrer : il ne confirme aucune écriture, ne change pas la cible et ne
rétablit pas la liaison. La validation conserve la provenance des imports
portables ; un document non sérialisable reste ouvert sans prétendre être
récupéré. Aucune copie automatique ne protège contre la fermeture ou la
perte du navigateur lui-même.

### Distributions Windows : dépendances et preuves distinctes

Le constructeur unifié A1–A8 (`compose_unified` dans
`package_windows_progression.py`) assemble directement le pilote route compilé,
les ressources Blockly préparées, les PROTO/ressources Webots R2025a et le
runtime Python issu de l'archive CPython officielle verrouillée. La fermeture
de support est vérifiée sur l'arbre extrait : inventaire et octets de l'UI
contre le checkout exact, identité du runtime Python contre le verrou dérivé
de l'archive amont. Le paquet scolaire et le paquet évaluateur U ne sont plus
des entrées matérielles de cet assemblage ; les anciens arguments CLI restent
compatibles avec les invocations de qualification des anciens SHA.
Les recettes historiques restent utilisées par leurs qualifications distinctes
(notamment la construction et le test natif du paquet U dans `ci-runtime.yml`).
La suppression d'une dépendance du produit moderne n'établit pas à elle seule
l'inapplicabilité de ces preuves. Voir `package_windows_route.py` et
`test_grand_prix_progression_windows_package.py` pour les frontières
construction/vérification. Cette architecture décrit les sources maintenues,
pas une reconstruction de la release v0.1.0 déjà publiée.

Le [ZIP A1–A8 publié](GUIDE_UTILISATEUR.md), l'ancien [ZIP scolaire ordinaire](WINDOWS_DEPLOYMENT.md) et le
[ZIP Grand Prix isolé](GRAND_PRIX_WINDOWS_PROJECT.md) requièrent une
installation externe de Webots R2025a. Le candidat privé
[M2](../packaging/webots-r2025a-parent-safe/M2-WINDOWS-DW-ACCEPTANCE.md)
embarque, lui, son Webots R2025a B et impose son chargement depuis le
répertoire privé, sans installation Webots séparée. Les preuves natives M2
(READY, Qt, fermeture normale bornée) ne valent ni parcours interactif D/W
complet ni qualification de déploiement scolaire ; [#800](https://github.com/djibian/webeeblocks/issues/800)
est clos FAIL sur son propre candidat (démarrage scolaire non reproductible). Les PASS Windows historiques des autres archives ne sont pas transférables au ZIP M2 ni à v0.1.0.

### Runtime C / WWI / Qt / Webots

Le pilote Grand Prix route compile directement l'unité partagée
`grand_prix_u_deadline.cpp` ; son Makefile sélectionne CNG uniquement sous
Windows (`WEBEEBLOCKS_GP_ROUTE_WINDOWS_CNG`, `bcrypt`). L'échec de
l'entropie système interdit l'admission.

Depuis [#1264](https://github.com/djibian/webeeblocks/pull/1264), le broker
`file_broker_runtime.cpp` est également compilé directement. La sélection
des profils appartient aux Makefiles : grammaire status-only ordinaire,
filtre Grand Prix U, grammaire route pour le pilote et le publisher, raisons
spécifiques Classroom pour le pilote scolaire. Les deux anciens générateurs
de substitutions C++ ont été supprimés. Les objets sont propres à chaque
contrôleur ; les en-têtes sont suivis par les dépendances natives du SDK.
Le comparateur physique conserve son identité binaire verrouillée ; cela
ne qualifie pas un vol matériel. Le Runtime C partagé est compilé directement dans les trois profils Grand Prix ;
les Makefiles sélectionnent les deux macros de composition, et le header route
est référencé par son chemin canonique depuis la source. Aucun C généré ni header
recopié n'est une entrée de compilation de production. `prepare_u_runtime.py`
prépare les mondes U historiques ; seule une destination explicite produit le C
composé pour les bancs d'ingénierie. Le banc A7 transmet sa source instrumentée
par la variable native `C_SOURCES`, et conserve son archive hashée. Le script de
préparation route reste une précondition de présence des entrées pour les
appelants existants, sans générer de copie. Les preuves Windows U et les
témoins natifs restent distincts des résultats de comparaison binaire.

Depuis [#1261](https://github.com/djibian/webeeblocks/pull/1261), les chaînes
WWI empruntées à Webots sont copiées avant les effets pouvant invalider le
curseur d'acquisition ; les effets et gardes restent évalués message par
message au moment de la distribution. Le traitement natif PAUSE suit
également cette discipline de possession bornée. Cela corrige la
réfutation #1260, pas une garantie générale de livraison ni une cause
commune aux autres incidents natifs.

Le contrôleur natif compose encore contrôle de vol, gestion des scènes,
évaluateurs et gestion des dialogues de fichiers Qt. Le broker, les
interceptions WWI et les dépendances partagées rendent possibles des
interférences entre responsabilités. Ne pas réécrire le contrôleur C sur
la seule base de cette carte : qualifier toute séparation selon ses effets
réels et les réfutations applicables. Les causes des défauts historiques
RESET [#637](https://github.com/djibian/webeeblocks/issues/637), démarrage
natif [#665](https://github.com/djibian/webeeblocks/issues/665) et silence MOVE
[#1065](https://github.com/djibian/webeeblocks/issues/1065) ne sont pas
résolues par ces simplifications ; leur non-interférence doit être
établie pour chaque candidat concerné.

Pour la **preuve native**, le collecteur CI
[`grand_prix_u_log_capture.py`](../tools/ci/grand_prix_u_log_capture.py)
reçoit stdout/stderr dans un pipe et écrit seul `webots.log`.
Le scellement attend la fin des détenteurs du pipe et refuse les crashes
tardifs, après [#715](https://github.com/djibian/webeeblocks/pull/715).
Le retrait des ressources du harnais [#719](https://github.com/djibian/webeeblocks/pull/719)
essaie aussi les autres fermetures après un premier échec, conserve l'erreur
primaire et **refuse de sceller** les traces lorsque le teardown échoue.
Les lanceurs Docker de géométrie U et de campagne A1–A8 utilisent également
`--init` pour que le processus PID 1 récolte les descendants réadoptés :
un zombie non récolté peut maintenir le groupe non vide après la sortie du
moteur. Cela ne remplace ni le contrôle du groupe, ni l'EOF, ni le veto de
crash, et ne constitue pas une réparation des crashes natifs de Webots.
Un manifeste de traces intègres ne prouve jamais qu'une mission a réussi.
Cette garantie ne démontre ni la fin de tous les processus Webots, ni
l'intégrité universelle des autres captures, ni la résolution des
défauts natifs #637/#665.

### Simulation / matériel

Le chemin matériel réutilise le **même interpréteur JavaScript** via un
travailleur Node contrôlé par l'hôte Python, mais l'autorité de commande,
la fraîcheur de session, le watchdog, le préflight et le contrôle enseignant
restent dans la frontière matérielle. Le test
[`test_physical_shared_interpreter.py`](../tools/ci/test_physical_shared_interpreter.py)
exécute maintenant hors matériel l'AST compagnon exact du
`hover_range_comparison.wbb` avec un backend factice ([#712](https://github.com/djibian/webeeblocks/pull/712)).
Il ne prouve pas une exécution Webots de ce même programme. Le vérificateur
de paquet hors ligne [#722](https://github.com/djibian/webeeblocks/pull/722)
refuse les liens symboliques hors manifeste (y compris les liens vers
répertoires ou cibles absentes), sans prouver l'absence de mutation concurrente
lors du contrôle. Les preuves logicielles ne qualifient ni le premier vol réel
[#157](https://github.com/djibian/webeeblocks/issues/157),
ni l'activité physique finale [#72](https://github.com/djibian/webeeblocks/issues/72).
Aucun vol, flash ou TEST_REQUIRED automatique.

### Code fournisseur, validation historique, archive

- **Produit actif :** `blockly_v2/`, modules `blockly/webeeblocks/`,
  `crazyflie_runtime_v2/`, mondes et scènes actuellement sélectionnés,
  et backend physique soumis à son autorité distincte.
- **Fournisseur unique :** Blockly 13.2.1 / Zelos est servi depuis
  `blockly_v2/vendor/`, avec le pont partagé
  `blockly/webeeblocks/crazyflie_v2.js`. Les quatre bancs Crazyflie V1,
  leur interface et leur pont V1 sont ARCHIVE_ONLY ; les sources exactes
  sont disponibles dans [l'ancêtre aaef690b](https://github.com/djibian/webeeblocks/tree/aaef690b9bbc71b2bb2a45e2b465d3699f677966).
  Les modules partagés sous `blockly/webeeblocks/` restent actifs.
  Les sources Blockly 2020, licences et ressources historiques sont
  récupérables dans le [snapshot exact 5c8cbde3](https://github.com/djibian/webeeblocks/tree/5c8cbde3aa0573e35414369437c8b0b7afb35f83/plugins/robot_windows/blockly/google-blockly-31ee4ea)
  et les sorties amont plus anciennes dans
  [l'ancêtre a15bba48](https://github.com/djibian/webeeblocks/tree/a15bba486e0dd76f4640c439e4e59a58321958f4/plugins/robot_windows/blockly/google-blockly-31ee4ea).
  Le couple SVG/PNG moderne et sa licence sont conservés à l'identique
  dans `blockly_v2/sprite-compat/`. Les clés de cache historiques restent
  compatibles avec les anciens sujets exacts ; la suppression des deux
  anciennes copies change l'empreinte des entrées modernes et déclenche
  la qualification physique existante, sans modifier son sélecteur.
  Aucun PASS historique n'est transféré ; voir l'historique pour les preuves.
- **Témoins historiques :** anciens contrôleurs, mondes, oracles et ressources
  Blockly peuvent rester nécessaires à des tests. Leur âge ne démontre pas
  qu'ils sont inutilisés.
- **Sidecar Pioneer XML/WebSocket archivé :** la [décision propriétaire](https://github.com/djibian/webeeblocks/issues/1176#issuecomment-7516280841)
  a séparé cette qualification de celle du produit courant. Les sources du
  superviseur, du serveur, de leurs oracles et les six XML Pioneer (dont
  `.tmp.txt`, ancien état RESTORE_LAST) sont récupérables dans le
  [snapshot exact 5c8cbde3](https://github.com/djibian/webeeblocks/tree/5c8cbde3aa0573e35414369437c8b0b7afb35f83).
  La source de preuve reste cet arbre, pas une réimplémentation du protocole.
  Les cinq bancs Python utilisent les stimuli attestés dans
  `tools/ci/fixtures/historical-python/` ; ils conservent
  `controllers/my_controller/my_controller.py` comme cible de chargement
  et les mêmes oracles natifs. Les XML, la fenêtre et le monde
  `crazyflie_runtime_obstacle.wbt` des bancs V1 sont historiques. Le nom de
  ce monde reste une identité logique de compatibilité des profils anciens,
  pas une instruction d'ouverture de fichier. Les projections Pioneer
  isolées demeurent les témoins natifs maintenus ; l'ouverture manuelle
  des anciens mondes avec leur fenêtre historique exige le snapshot.
  Le provisionnement Boost pour les anciens sujets exacts reste disponible.
- **Recherche/archives :** `experiments/` conserve données et hypothèses ;
  les variantes Grand Prix sont des témoins techniques et non une acceptation
  pédagogique. La pause technique du 27 octobre a été
  [levée le 2 novembre 2026](https://github.com/djibian/webeeblocks/issues/587#issuecomment-6588696664)
  pour la phase 1 en simulation ; la décision du 19 novembre a ensuite autorisé la refonte A1–A7. Ces étapes sont historiques ; la release A1–A8 ne transfère aucun PASS.

## Trouver les validations pertinentes

[`select_ci.py`](../tools/ci/select_ci.py) choisit les suites Runtime/Webots
selon les fichiers modifiés ; [`ci.yml`](../.github/workflows/ci.yml)
oriente vers les workflows spécialisés et le `CI Gate`. Les exceptions
historiques du sélecteur montrent qu'un chemin ne désigne pas à lui seul
**l'oracle propriétaire** ; une cartographie complète composants/tests reste
à consolider. Toute modification inconnue doit rester conservatrice.

Quelques tests d'entrée : [projets .wbb](../tools/ci/test_runtime_v2_project_files.js),
[collecte WWI](../tools/ci/test_runtime_v2_wwi_event_server.py),
[interpréteur physique partagé](../tools/ci/test_physical_shared_interpreter.py).
Ils n'épuisent pas les obligations. Préserver les négatifs, RESET, et LAND
**exactement à 210000 ms** ; exiger toujours la CI canonique exacte et la
contre-revue indépendante V5 avant intégration.

**Entretien :** mettre à jour la section touchée de cette carte avec toute
future modification effective de frontière, sans enregistrer ici l'état des
contrôleurs, PR, CI, checkpoints ou expérimentations.
