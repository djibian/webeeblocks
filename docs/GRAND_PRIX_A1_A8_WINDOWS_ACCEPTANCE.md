# Acceptation Windows réelle — progression Grand Prix A1–A8

**Statut : NON TESTÉ / NON PUBLIABLE.** Ce guide concerne uniquement l'archive unifiée de 35 mondes et huit starters, issue du SHA exact intégré et qualifié. Webots officiel R2025a, pas physique 8 ms, rendu natif, limite 210 s simulées, oracles et LAND indépendants. Les preuves automatiques, la préparation native et le smoke headless ne constituent pas le PASS enseignant.

## 1 — Identifier et vérifier le paquet

Sur le PC personnel Windows, consigner le système/build, CPU/GPU/RAM, navigateur et profil, version Webots, SHA Git exact, ID du run, de l'artefact et SHA-256 annoncé. Ne pas utiliser un ZIP historique, un ZIP A8 seul ni un autre HEAD. Dans une invite de commandes autorisée, vérifier le ZIP :

```cmd
certutil -hashfile "WebeeBlocks-Progression-A1-A8-Windows-R2025a.zip" SHA256
```

Comparer le digest au SHA-256 publié ; en cas d'absence ou de différence, BLOQUÉ. Extraire le même ZIP dans un répertoire local neuf autorisé (mode portable), ou faire déployer par l'administrateur dans une racine protégée (mode administré). L'utilisation quotidienne et les essais se font avec un compte standard, sans élévation. Les autorisations d'exécution des binaires et de leurs composants restent décidées par l'administrateur. Aucun changement de politique ni contournement. Ouvrir SOURCE_SHA avec un lecteur de texte et comparer au SHA exact annoncé. Webots R2025a officiel est obligatoire. Sur un compte neuf, si Webots affiche son écran de bienvenue (thème et télémétrie), l’utilisateur choisit lui-même ses préférences. WebeeBlocks ne les modifie pas. Si nécessaire, terminer ce premier démarrage officiel, fermer Webots puis relancer WebeeBlocks ; ne modifier aucune politique. Le lanceur vérifie lui-même le manifeste intégral, le profil et l'inventaire ; conserver les fichiers personnels .wbb hors du paquet.

**Premier essai discriminant, avant la campagne longue :** double-cliquer sur `Lancer-Progression.exe` dans le contexte scolaire initialement en échec (#1173), sans changer la politique Restricted. Sélectionner A1/V1 et un navigateur autorisé ; observer le démarrage effectif, la scène et PRÊT. En cas de refus, relever le message exact, le journal éventuel, la politique et le chemin concernés ; ne pas poursuivre les 35 vols. Ne pas modifier les politiques pour obtenir un succès. Ce premier essai ne qualifie ni l'autre navigateur, ni les ACL, ni les autres missions.

Après ce premier résultat favorable, lancer les 35 préflights sans vol depuis une invite de commandes autorisée. Exemple A1/V1 :

```cmd
Lancer-Progression.exe -Activite 1 -Variante 1 -ValidateOnly
```

Répéter pour les huit activités, respectivement 1, 1, 1, 3, 5, 5, 7 et 12 variantes. Vérifier également le refus A1/V2, A8/V13 et l'association activité/indice incohérente (`--index`), ainsi que FPS 0 et 61. Aucun préflight n'est une mission réussie. Les preuves de CI restent distinctes de cet essai réel.

## 2 — Interface, fichiers et sécurité

Pour le déploiement administré, consigner le refus d'une écriture de test dans la racine installée (fichier neuf, sans altérer un fichier du produit), les deux chemins de processus réellement exécutés (contrôleur C et Python embarqué dans l'installation permanente), l'intégrité de l'inventaire avant/après et les dossiers de session distincts sous LOCALAPPDATA. Vérifier deux comptes standard sans élévation et sans réutilisation de leur session. Un test ACL de CI sur un dossier jetable n'est pas cette preuve.

Tester Chrome et Firefox selon les politiques réelles : profil effectivement utilisé (Chrome : chrome://version et chrome://policy), fichiers .wbb ouverts et enregistrés sur un dossier local puis un lecteur réseau autorisé, hors Internet. Sans politique UserDataDir détectée, Chrome reçoit le profil dédié local ; en présence d’une politique UserDataDir, Chrome résout lui-même le profil administré, sans argument --user-data-dir ni manipulation de ce profil par WebeeBlocks. Vérifier également l'ouverture dans un Chrome administré déjà actif et la disponibilité du profil réseau. Une politique ou un profil qui empêche réellement l'ouverture reste un échec, pas un PASS. Ne modifier ni les politiques ni les protections pour obtenir un PASS. Noter séparément l'absence de contrôleur, un échec READY et une erreur de fichiers.

Consulter le journal JSON de démarrage indiqué par le lanceur dans `%LOCALAPPDATA%\WebeeBlocks\Startup-R2025a` (SHA, index, FPS, observations natives et catégories de processus). Un message natif de refus, une sortie, un crash ou une absence de processus observé sont des faits différents. Un marqueur READY natif ne prouve pas sa réception dans le navigateur. Les trois mesures de l'horloge native, au plus, distinguent une progression effectivement observée d'une mesure initiale sans autre échantillon de progression. Une mesure absente ou contradictoire reste indéterminée ; elle ne démontre ni une règle de sécurité particulière ni un temps simulé resté à zéro. Noter le temps réellement affiché par Webots en cas de non-progression apparente. Le journal conserve le détail natif borné (512 caractères au maximum par contrôleur et observation) d’un message « failed to start: » associé à ce contrôleur, ainsi que ses avertissements immédiatement suivants concernant le même contrôleur. Il privilégie ces explications lorsqu’une commande avec chemin entre guillemets précède celles-ci ; elles ne prouvent pas à elles seules la cause du refus. Le détail peut encore contenir un chemin local, à contrôler avant transmission. Les sorties natives brutes restent temporaires dans le dossier de session et ne font pas partie du journal JSON transmis ; si le lanceur échoue alors que Webots est encore actif, fermer Webots avant de nettoyer le dossier conservé.

Ouvrir `Lancer-Progression.exe`, choisir explicitement une activité et une variante, obtenir la vraie scène et PRÊT. Tester Démarrer une activité : starter vierge, sans cible de sauvegarde. Construire un programme, provoquer une erreur intelligible puis corriger. Tester Enregistrer sous, Enregistrer, fermeture et réouverture du même fichier, dialogues natifs Windows et annulation sans mutation. Tester les deux navigateurs autorisés et le transport réellement utilisé ; noter cache, droits et profil réseau. Une incompatibilité de politique est un refus explicite, non un PASS de ce navigateur. Un simple chargement n'est pas un PASS.

**Portabilité** : ouvrir un programme A7/A8 depuis A1 : conserver les blocs, les valeurs (notamment 0,25 m/s), les variables et la scène A1, refuser les blocs non admis au lancement avant tout décollage. Sauvegarder et rouvrir sans perte ; si le profil courant ne valide pas le programme, conserver le profil source seulement s'il reste valide. Un import invalide ne doit changer ni fichier cible ni workspace. Puis ouvrir un programme simple compatible dans une activité ultérieure et vérifier la réutilisation. Ne jamais confondre ouverture et sélection de scène.

**Récupération** : A2 collision réelle, LAND indépendant, STOP/RESET et nouvelle admission sans état périmé. A7 : variable non initialisée avant vol, puis distance calculée négative après TAKEOFF, aucun MOVE invalide, STOP unique, attendre ACK avant RESET ; réinitialiser sans perte de programme et relancer. STOP manuel pendant une action, verrou si résultat STOP inconnu (ne pas provoquer artificiellement une panne non contrôlée sur le poste). Rebond A7 et recul conditionnel restent des preuves natives séparées. Ne jamais assimiler un statut affiché à une pose ou un RESET réussi.

## 3 — Campagne pédagogique et physique (35 variantes)

| Activité | Parcours | Observation nominale | Contre-épreuve |
| --- | --- | --- | --- |
| A1 | V1 | 1,4/1,8/1,6 m, virages G/D | Limite rouge, collision H fermé |
| A2 | V1 | H ouvert à 0,8 m, descente puis montée | Altitude constante, collision, RESET |
| A3 | V1 | Trois côtés de 2,50 m jusqu'au centre du damier, trois H ouverts | H manqué, altitude, mauvais virage |
| A4 | V1–V3 | Capteur frontal moins marge, pose à gauche | Valeur fixe, pose erronée |
| A5 | V1–V5 | Mémoire du sens, choix opposé | Mauvais damier autorise la descente mais refuse la mission |
| A6 | V1–V5 | Trois H ouverts/deux sans H, V2/V4 et V3/V5 indiscernables de face initialement | Capteur unique, collision, LAND indépendant |
| A7 | V1–V7 | 0/1 H sur un segment ou l'autre, procédures/boucles possibles | Erreur de calcul, STOP/RESET, 210 s |
| A8 | V1–V12 | Trois segments, deux virages, 1–3 H et cible selon le nombre | Mauvais damier, vol bas interdit, collision, STOP/RESET, 210 s |

Contrôler les centres de damiers à 0,30 m du H fermé (A1–A5) ou 0,50 m (A6–A8). A3 : H fermé à 2,80 m sur la troisième ligne. Bandes jaunes ±0,45 m autour des H ouverts ; rayon conservateur de 9 cm pour la sécurité du franchissement. Descente terminale seulement au-dessus d'un support vert de 28 cm ; cible correcte et centre à ±7 cm par axe, vrai contact Floor et 500 ms de stabilité dans la fenêtre native de 1500 ms. La descente sur un autre support n'est pas un succès. Aucun élargissement de bande ou déplacement du H pour réussir.

Pour chaque activité, construire un fichier de référence, en noter le SHA-256, puis ouvrir **le même fichier, sans modification**, sur toutes ses variantes. Vérifier après chaque vol son empreinte, verdict natif, temps simulé, pose, LAND. Toute erreur exige un résultat négatif explicite ; ne pas compter une mission interrompue comme réussite. Conserver les huit fichiers, captures, journaux, temps, mesures de fluidité/temps réel et les difficultés d'usage. Un plafond FPS n'est pas une mesure de performance graphique.

## 4 — Verdict

Rapporter pour chaque (A,V) : SHA source, SHA ZIP, SHA .wbb, Webots, PRÊT, verdict et cause, temps simulé, contact/stabilité, STOP/RESET/LAND, contre-épreuve, capture et observations pédagogiques. Statuts : PASS_ENSEIGNANT, FAIL, NON_TESTÉ, BLOQUÉ. Les 35 variantes, huit fichiers et négatifs doivent être conformes pour une acceptation globale. Seul le propriétaire donne le PASS enseignant sur le candidat essayé. Aucun vol réel Crazyflie, publication ou distribution n'est autorisé par ce protocole. Demander TEST_REQUIRED uniquement via le mécanisme V5 existant après intégration et qualification du SHA exact et préparation vérifiable du paquet.
