# WebeeBlocks — Roadmap produit

La [vision](PRODUCT_VISION.md) fixe le cap, la [matrice A1–A8](GRAND_PRIX_PEDAGOGICAL_PROGRESSION_1-8.md) le contrat des activités. Les issues, PR, checks et preuves GitHub font foi pour l'état d'exécution. Cette roadmap exprime les résultats attendus, pas une file de tâches ni un état de Controllers.

## Publication actuelle : v0.2.0 — 30 décembre 2026

La [release v0.2.0](https://github.com/djibian/webeeblocks/releases/tag/v0.2.0) est publiée, tag exact `f1e74d8038e5d594771a5cba7d40b54ce077cf5a`, après [autorisation propriétaire](https://github.com/djibian/webeeblocks/issues/1266#issuecomment-8225002374) et [maintenance réussie 52734792911](https://github.com/djibian/webeeblocks/actions/runs/52734792911). Accueil intégré : Vol libre et 35 parcours dans une même application. Retour Linux positif qualitatif, sans SHA d'essai ni acceptation scolaire Windows de cette version.

**Provenance du paquet Windows à résoudre : [#1341](https://github.com/djibian/webeeblocks/issues/1341).** La métadonnée digest du ZIP publié diffère de celle du ZIP exact retenu ; aucune identité d'octets ou qualification transférée. Vérifier les octets et le sidecar avant de recommander le nouveau ZIP pour le déploiement ; ne pas corriger les assets ni republier sans décision humaine distincte.

## Référence scolaire précédente : v0.1.1 — 18 décembre 2026

La [release v0.1.1](https://github.com/djibian/webeeblocks/releases/tag/v0.1.1), source `3d9073af4c8a2b2533a091ce09dab12a5b971046`, est publiée avec ZIP Windows et SHA-256 ; la [qualification automatisée](https://github.com/djibian/webeeblocks/actions/runs/50106284560) est réussie. Elle intègre la prise en compte du profil Chrome administré et le diagnostic de démarrage amélioré.

**Retour propriétaire du 20 décembre sur la séance du 18 décembre 2026 :**

- [Déploiement scolaire Windows réalisé et effectif](https://github.com/djibian/webeeblocks/issues/1165#issuecomment-7893333654) (#1165 clos).
- [A1 et A2 réussies par les élèves sans problème rapporté](https://github.com/djibian/webeeblocks/issues/1053#issuecomment-7893333261) ; A3–A8 en cours d'acceptation pédagogique (#1053 reste ouvert). Le SHA exact de la séance et les mesures détaillées ne sont pas communiqués ; aucun PASS formel des 35 parcours ni transfert de qualification.
- [Performance et fluidité validées en classe](https://github.com/djibian/webeeblocks/issues/914#issuecomment-7893333447) (#914 clos) ; pas de nouvelle campagne de mesures sans nécessité démontrée, pas de valeurs chiffrées inventées.
- [Signature numérique non retenue](https://github.com/djibian/webeeblocks/issues/1166#issuecomment-7893332861) (#1166 clos non planifié) ; autorisation ciblée par empreinte de l'exécutable vérifié sous l'autorité de l'administrateur réseau, conformément à la politique de l'établissement.
- [Ancienne demande #1179 devenue NOT_NEEDED](https://github.com/djibian/webeeblocks/issues/1179#issuecomment-7893343940) pour son artefact exact : aucun PASS rétroactif.
- [Préalable fonctionnel #1312 levé](https://github.com/djibian/webeeblocks/issues/1312#issuecomment-7893333050) : l'accueil intégré peut être développé, sans attendre la fin d'A3–A8.

## Référence historique : v0.1.0 — 28 novembre 2026

La [première release](https://github.com/djibian/webeeblocks/releases/tag/v0.1.0) distribue le Grand Prix unifié : 8 activités, 35 mondes, 8 amorces .wbb, lanceur Windows, Webots officiel R2025a externe, physique 8 ms et rendu par défaut 20 FPS.

- Source exacte `4733e346de4da05b680ffd7633df06bbdca13d32` ; [qualification de confiance 46187586250](https://github.com/djibian/webeeblocks/actions/runs/46187586250) : 54 jobs réussis, 3 hors profil, 35 préflights, 4 essais natifs Windows, 267 fichiers vérifiés. Ces preuves restent limitées à leurs oracles et à leur sujet.
- [#1114](https://github.com/djibian/webeeblocks/issues/1114#issuecomment-7223603624) : FAIL enseignant sur `b004a32af852641196dd2559dc50e31f8ef31de2`, dont 34/35 parcours nominaux réussis. Les corrections D1–D4 sont intégrées ; aucun transfert de PASS.
- [#1132](https://github.com/djibian/webeeblocks/issues/1132#issuecomment-7245759591) : NOT_NEEDED pour cette demande précise, exception propriétaire de première publication ; le nouveau test enseignant était alors non effectué (UNPROVEN). Ni acceptation scolaire complète ni qualification réelle à cette date. Le ZIP et ses documents d'origine restent inchangés.

## Préserver la fiabilité et l'usage scolaire

| Résultat attendu | Critère de sortie |
| --- | --- |
| Boucle erreur → STOP → RESET → reprise (#1053) | Distinguer erreur de programme, échec de mission et incident technique ; conserver le projet ; refus avant décollage si nécessaire ; arrêt et LAND indépendants, acquittement et tentative fraîche avant reprise. Vérifier les négatifs, pertes d'autorité, rebond, recul conditionnel et absence de reprises dangereuses. |
| Robustesse native et diagnostic (#665) | Réévaluer les incidents anciens sur le Grand Prix livré ; isoler la cause lorsque possible, préserver les traces et refus. Ne terminer que les diagnostics susceptibles de changer une décision ou réparer un comportement ; abandonner les autres avec preuves conservées. Un run vert ne réfute pas seul un défaut intermittent. |
| Parcours scolaire A1–A8 (#1053) | Exécution, pas à pas, mesures, modification, Save/Open même fichier, changements de parcours et projets incomplets sur des postes représentatifs ; un .wbb par activité sur toutes ses variantes, vrais oracles et négatifs ; observation de l'autonomie de construction et de correction, sans corrigé imposé. A1 et A2 réussies en classe ; poursuivre l'acceptation A3–A8 et consigner les observations dans #1053. Ne pas confondre l'acceptation pédagogique et la publication. |
| Accueil unique et sélection intégrée ([#1312](https://github.com/djibian/webeeblocks/issues/1312)) | Un seul point d'entrée sans terminal ni dialogue de lancement supplémentaire ; démarrage en Vol libre, sélection intégrée des 36 contextes, changement interdit pendant l'exécution et les transitions, conservation du programme et de sa cible pour tout changement. Récupération sécurisée après rechargement, sans affaiblir l'exclusivité. Qualification de la fluidité et de la libération des ressources après transitions répétées. Garanties natives et CLI de qualification inchangées. Intégré le 27 décembre par [#1333](https://github.com/djibian/webeeblocks/pull/1333), GO indépendant et Gate exact ; publication v0.2.0 observée (#1341 pour la provenance), acceptation scolaire du nouvel accueil encore à réaliser. |

La réautorisation documentaire sous Chrome reste à fiabiliser ([#1342](https://github.com/djibian/webeeblocks/issues/1342)) : [le RED intégré](https://github.com/djibian/webeeblocks/pull/1334#issuecomment-8117461909) est conservé, [ARCH-S02](https://github.com/djibian/webeeblocks/issues/1266#issuecomment-8143767483) établit une inversion d'IPC navigateur sur un témoin isolé mais pas la cause de tous les échecs intégrés. Exploiter les observations natives de [#1335](https://github.com/djibian/webeeblocks/pull/1335#issuecomment-8144582481) sans affaiblir les garanties ni déduire une réparation d'un succès CI.

La réalisation du Grand Prix #587 est close ; la qualification géométrie/capteurs #825 ne conserve qu'un résidu de négatifs natifs à valeur discriminante. Les diagnostics historiques #637/#951/#965/#1065 sont archivés sans PASS rétroactif ; les garanties actuelles et les RED applicables demeurent. Le mandat de rationalisation #1217/#1266 est transversal, non un chantier autonome permanent ; les archives restent accessibles. Voir [historique](HISTORIQUE.md).

Le déploiement et la performance acceptés sur le parc scolaire restent des acquis à préserver : paquet unique, usage standard, diagnostics explicites, politiques locales respectées, rendu natif pleine résolution à 20 FPS par défaut avec sélecteur et physique à 8 ms. Les limites des preuves ne constituent pas une certification universelle ; rouvrir seulement sur un problème ou besoin concret.

Le Grand Prix A1–A8 est la référence de livraison : les anciennes activités, les essais U, les autres paquets Windows et les PASS W1/W2/#481/#619/#632 ne valent que pour leur sujet. Ne pas recréer de prérequis de démarrage séquentiel A1/A8 → A2–A7. L'interface native Webots + Robot Window et Blockly/Zelos sont retenus. #476 est clos dans le périmètre hors ligne scolaire redéfini ; #800 est un FAIL historique du paquet privé M2, non une dépendance de la release actuelle.

## Acquis historiques à conserver

Sur le poste Windows 11 / Chrome / Webots R2025a de référence (#81, Dell OptiPlex 3050) :

- **W1 — coherence: PASS** : démarrage hors Internet, PRÊT, exécution normale et pas à pas, correction de programme, sauvegarde et réouverture.
- **W2 — 30-minute stability: PASS** : répétition de ces opérations pendant 30 minutes, sans dégradation observée de la réactivité ou de la connexion.

Les trois constats W2 ont été corrigés depuis (findings subsequently closed) : missing-`atterrir` — préflight intelligible (#129) ; voluntary interruption — arrêt volontaire neutre USER_STOPPED (#150) ; purely visual Blockly moves — déplacement visuel sans faux avertissement de modification (#144). Ne pas refaire ces travaux sans preuve contradictoire. Ces acquis concernent leur version et leur environnement, pas une acceptation de v0.1.0.

## Prochain chantier produit prioritaire : simulation → vol réel A1–A8

**[#72](https://github.com/djibian/webeeblocks/issues/72) — expérience produit.** Un seul programme .wbb, une seule interface et choix explicite de l'environnement d'exécution. Usage réel de chacune des huit activités sur des parcours physiques représentatifs à sol uniforme, sans reproduire exhaustivement les 35 mondes. Pas de rôle, demande de vol, file d'attente ni validation pédagogique logicielle ; départ volontaire de l'opérateur, préflight et sécurité indépendants, pas de départ automatique, pas de pas à pas ni édition en vol. Préserver la simulation sans matériel, les garanties de #1312, le fichier et sa cible, la distribution Windows et l'usage Linux. L'acceptation scolaire simulée #1053 reste indépendante.

**[#157](https://github.com/djibian/webeeblocks/issues/157) — qualification du backend physique commun.** Le premier témoin simple inchangé simulation/réel reste un jalon recommandé ; la cible est désormais la couverture des besoins A1–A8, avec preuves progressives des primitives, expressions calculées (A4), conditions/mémoire (A5–A6), boucles/procédures (A7), synthèse et temps écoulé (A8). Réutiliser l'interpréteur partagé, préserver l'autorité exclusive de l'hôte, la provenance exacte, préflight, firmware/decks, fraîcheur, watchdog, effets/ACK/complétion, indépendance de la récupération et refus en cas d'incertitude. Rechercher la solution minimale ; ne transposer ni les bornes numériques ni les délais simulés sans preuves physiques. [Matrice existante](REFERENCE_CAPABILITY_MATRIX.md), analyse exacte de #157. Les résultats déterministes et la préparation matérielle utile peuvent progresser indépendamment ; les vols ne sont admissibles que dans le domaine qualifié et selon les décisions humaines distinctes. Statut physique UNPROVEN, flight_authorized=false.

Les échecs #554/#566 et les observations stationnaires #572 restent bornés ; le FAIL procédural #572 ne supprime pas ses 200 mesures archivées et n'établit pas la disponibilité sous poussée. Avant une nouvelle demande motorisée, vérifier les réparations causales, la préparation et les preuves indispensables : firmware/configuration, capteurs, excursions et confinement, marges et énergie, arrêt/récupération et conséquences des échecs. Aucune répétition identique par défaut. Voir [audit #554](PHYSICAL_FAIL_554_AUDIT.md), [archive #572](evidence/checkpoint-572/README.md), [baseline physique](../tools/physical/PHYSICAL_FLIGHT_BASELINE.md) et [diagnostic front](../tools/physical/FRONT_RANGE_DIAGNOSTIC.md). Préserver la séparation époque radio/session alimentée ; toute ambiguïté du watchdog exige la récupération de confiance hors vol puis une nouvelle observation et autorisation. Le disarm stock ne constitue pas un verrou durable.

**[#70](https://github.com/djibian/webeeblocks/issues/70) — objectif abandonné.** Maintien de l'altitude monde au-dessus d'une discontinuité de sol : aucun nouvel investissement, ni dépendance #72/#157. Le verdict scientifique C reste INDÉTERMINÉ et les preuves/refus X3/S3 restent conservés ([décision scientifique](C_PHYSICAL_FEASIBILITY_DECISION_2026-10-10.md)). Le passage sous un H ouvert avec mouvements verticaux programmés est toujours une exigence de la progression.

Les incidents actuels (#665, #1342) font l'objet de travaux bornés selon leur applicabilité ; #1341 concerne la provenance du paquet publié, pas une dépendance générale du backend réel. Priorité produit n'implique pas séquençage rigide ou blocage indépendant.

## Règles de progression

Respecter [AGENTS.md](../AGENTS.md) : résultat utile borné, PR isolée, exact HEAD, CI Gate, revue indépendante et intégration conditionnelle. Les défauts non résolus sont évalués selon leur applicabilité et leur interférence, pas par un veto global ni par oubli. Le mécanisme de checkpoint existant est le seul chemin vers TEST_REQUIRED ; une demande humaine seulement si indispensable ou requise pour l'acceptation de l'artefact exact, un seul test ouvert. Aucune autorisation de vol réel ou de publication future implicite.

Les décisions, preuves et anciens détails du graphe restent accessibles via [HISTORIQUE.md](HISTORIQUE.md). Ne pas dupliquer ici l'état GitHub ou les contrats techniques.
