# WebeeBlocks — Roadmap produit

La [vision](PRODUCT_VISION.md) fixe le cap, la [matrice A1–A8](GRAND_PRIX_PEDAGOGICAL_PROGRESSION_1-8.md) le contrat des activités. Les issues, PR, checks et preuves GitHub font foi pour l'état d'exécution. Cette roadmap exprime les résultats attendus, pas une file de tâches ni un état de Controllers.

## Référence actuelle : v0.1.1 — 18 décembre 2026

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

## Priorité : fiabilité et usage scolaire

| Résultat attendu | Critère de sortie |
| --- | --- |
| Boucle erreur → STOP → RESET → reprise (#587, #1053) | Distinguer erreur de programme, échec de mission et incident technique ; conserver le projet ; refus avant décollage si nécessaire ; arrêt et LAND indépendants, acquittement et tentative fraîche avant reprise. Vérifier les négatifs, pertes d'autorité, rebond, recul conditionnel et absence de reprises dangereuses. |
| Robustesse native et diagnostic (#637, #665, #1065) | Réévaluer les incidents anciens sur le Grand Prix livré ; isoler la cause lorsque possible, préserver les traces et refus. Ne terminer que les diagnostics susceptibles de changer une décision ou réparer un comportement ; abandonner les autres avec preuves conservées. Un run vert ne réfute pas seul un défaut intermittent. |
| Parcours scolaire A1–A8 (#587, #1053) | Exécution, pas à pas, mesures, modification, Save/Open même fichier, changements de parcours et projets incomplets sur des postes représentatifs ; un .wbb par activité sur toutes ses variantes, vrais oracles et négatifs ; observation de l'autonomie de construction et de correction, sans corrigé imposé. A1 et A2 réussies en classe ; poursuivre l'acceptation A3–A8 et consigner les observations dans #1053. Ne pas confondre l'acceptation pédagogique et la publication. |
| Accueil unique et sélection intégrée ([#1312](https://github.com/djibian/webeeblocks/issues/1312)) | Un seul point d'entrée sans terminal ni dialogue de lancement supplémentaire ; démarrage en Vol libre, sélection intégrée des 36 contextes, changement interdit pendant l'exécution et les transitions, conservation du programme et de sa cible pour tout changement. Récupération sécurisée après rechargement, sans affaiblir l'exclusivité. Qualification de la fluidité et de la libération des ressources après transitions répétées. Garanties natives et CLI de qualification inchangées. Intégré le 27 décembre par [#1333](https://github.com/djibian/webeeblocks/pull/1333), GO indépendant et Gate exact ; distribution et acceptation scolaire du nouvel accueil encore à réaliser. |

La réautorisation documentaire sous Chrome reste à fiabiliser : [le RED intégré](https://github.com/djibian/webeeblocks/pull/1334#issuecomment-8117461909) est conservé, [ARCH-S02](https://github.com/djibian/webeeblocks/issues/1266#issuecomment-8143767483) établit une inversion d'IPC navigateur sur un témoin isolé mais pas la cause de tous les échecs intégrés. Exploiter les observations natives de [#1335](https://github.com/djibian/webeeblocks/pull/1335#issuecomment-8144582481) sans affaiblir les garanties ni déduire une réparation d'un succès CI.

Le déploiement et la performance acceptés sur le parc scolaire restent des acquis à préserver : paquet unique, usage standard, diagnostics explicites, politiques locales respectées, rendu natif pleine résolution à 20 FPS par défaut avec sélecteur et physique à 8 ms. Les limites des preuves ne constituent pas une certification universelle ; rouvrir seulement sur un problème ou besoin concret.

Le Grand Prix A1–A8 est la référence de livraison : les anciennes activités, les essais U, les autres paquets Windows et les PASS W1/W2/#481/#619/#632 ne valent que pour leur sujet. Ne pas recréer de prérequis de démarrage séquentiel A1/A8 → A2–A7. L'interface native Webots + Robot Window et Blockly/Zelos sont retenus. #476 est clos dans le périmètre hors ligne scolaire redéfini ; #800 est un FAIL historique du paquet privé M2, non une dépendance de la release actuelle.

## Acquis historiques à conserver

Sur le poste Windows 11 / Chrome / Webots R2025a de référence (#81, Dell OptiPlex 3050) :

- **W1 — coherence: PASS** : démarrage hors Internet, PRÊT, exécution normale et pas à pas, correction de programme, sauvegarde et réouverture.
- **W2 — 30-minute stability: PASS** : répétition de ces opérations pendant 30 minutes, sans dégradation observée de la réactivité ou de la connexion.

Les trois constats W2 ont été corrigés depuis (findings subsequently closed) : missing-`atterrir` — préflight intelligible (#129) ; voluntary interruption — arrêt volontaire neutre USER_STOPPED (#150) ; purely visual Blockly moves — déplacement visuel sans faux avertissement de modification (#144). Ne pas refaire ces travaux sans preuve contradictoire. Ces acquis concernent leur version et leur environnement, pas une acceptation de v0.1.0.

## Ensuite : matériel réel indépendant

**#157 — première exécution limitée et sûre d'un même .wbb en simulation et sur le Crazyflie.** Le vocabulaire simulé et le sous-ensemble logiciel à hôte de confiance sont établis pour les besoins actuellement justifiés. Pas de nouvelle couverture spéculative. Exiger d'abord la réussite Webots du témoin simple, puis une preuve réelle représentative, externe et explicitement autorisée du même .wbb sur sol uniforme, avec capacité/decks, fraîcheur, autorité enseignant, session/effets/watchdog, refus et récupération, firmware/configuration vérifiables, marges et énergie mesurées. Les preuves déterministes ne qualifient pas le matériel ; n'étendre les capacités qu'après cette première acceptation, une à une avec leurs propres preuves. Statut physique UNPROVEN, flight_authorized=false.

Les échecs #554/#566 et les observations stationnaires #572 restent scoped ; le FAIL procédural #572 ne supprime pas ses 200 mesures archivées et n'établit pas la disponibilité sous poussée. Avant une nouvelle demande motorisée, vérifier les réparations causales, la préparation et les preuves réellement indispensables ; aucune répétition identique par défaut. Voir [audit #554](PHYSICAL_FAIL_554_AUDIT.md), [archive #572](evidence/checkpoint-572/README.md), [baseline physique](../tools/physical/PHYSICAL_FLIGHT_BASELINE.md) et [diagnostic front](../tools/physical/FRONT_RANGE_DIAGNOSTIC.md). Préserver la séparation époque radio/session alimentée ; toute ambiguïté du watchdog exige la récupération de confiance hors vol puis une nouvelle observation et autorisation. Le disarm stock ne constitue pas un verrou durable.

**[#72](https://github.com/djibian/webeeblocks/issues/72) — activité finale physique.** [Périmètre propriétaire du 9 octobre](DECISION_FINAL_FLIGHT_ALTITUDE_2026-10-09.md) : corridor à sol uniforme qualifié, sans franchissement de surface surélevée. Tout élargissement exige une nouvelle décision propriétaire. Dépend d'une progression exploitable et de la qualification [#157](https://github.com/djibian/webeeblocks/issues/157) du domaine exact, pas de #70. Le même programme enregistré et validé en simulation s'exécute sans modification avec autorisation enseignant ; aucun vol de routine, demande ou file logicielle. Ne pas détailler le circuit avant ces preuves.

**[#70](https://github.com/djibian/webeeblocks/issues/70) — Lab ouvert et dormant, SUSPENDED / INDÉTERMINÉ.** C seul (altitude monde IMU/baromètre, profondeur Flow locale) ; ni fallback A/B, ni référence plafond, ni positionnement ajouté. Conserver preuves et réfutations S3/X3. Aucun nouvel estimateur, réglage, simulation, acquisition ou essai tant que les preuves restent inchangées. Reprise uniquement si des preuves indépendantes bornent conjointement l'enveloppe verticale calibration→récupération (rotors compris), Flow/XY aux deux bords et marges de suivi/freinage/récupération, ou si une acquisition précisément justifiée présente une réelle valeur décisionnelle malgré ses limites. Aucun vol déduit du props-off ; indépendant de #157/#72 sur sol uniforme. Voir [décision scientifique](C_PHYSICAL_FEASIBILITY_DECISION_2026-10-10.md) et [historique](HISTORIQUE.md).

## Règles de progression

Respecter [AGENTS.md](../AGENTS.md) : résultat utile borné, PR isolée, exact HEAD, CI Gate, revue indépendante et intégration conditionnelle. Les défauts non résolus sont évalués selon leur applicabilité et leur interférence, pas par un veto global ni par oubli. Le mécanisme de checkpoint existant est le seul chemin vers TEST_REQUIRED ; une demande humaine seulement si indispensable ou requise pour l'acceptation de l'artefact exact, un seul test ouvert. Aucune autorisation de vol réel ou de publication future implicite.

Les décisions, preuves et anciens détails du graphe restent accessibles via [HISTORIQUE.md](HISTORIQUE.md). Ne pas dupliquer ici l'état GitHub ou les contrats techniques.
