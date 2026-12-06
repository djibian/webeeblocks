# Composition directe du paquet Windows A1–A8

Expérience R3 de [#1176](https://github.com/djibian/webeeblocks/issues/1176), fondée sur le [dossier 7459131436](https://github.com/djibian/webeeblocks/issues/1176#issuecomment-7459131436). Base du prototype `6d500f38617fe4fccbceefcec5576a6bd3eebc99`. Les fichiers de ce répertoire seuls appartiennent à l'expérience.

## Construction

Le composeur part des deux intrants vérifiés, le paquet classroom et le support CPython, du pilote PE déjà compilé et des ressources du checkout Webots R2025a épinglé. Il prépare le répertoire final, y écrit les ressources partagées, les 35 mondes et perspectives à leur indice définitif, les huit amorces, le lanceur natif et la provenance, puis produit un seul manifeste et ZIP. Il réutilise les générateurs de monde, la localisation des ressources R2025a, la copie du pilote et de l'évaluateur, le constructeur du lanceur natif et le scellement existants.

Le chemin canonique observé génère 12 mondes dans un arbre A8 de 211 fichiers, vérifie cet arbre, le recopie, détruit sa copie des mondes, recalcule les 12 scènes attendues, puis recopie les 12 scènes A8 et perspectives aux indices 23 à 34. Le composeur direct fait 12 appels au générateur A8 au lieu de 24 pendant la construction. Le vérificateur indépendant continue de recalculer les mondes du ZIP extrait. Les scripts PowerShell/CMD propres à l'ancien chemin, la fiche d'acceptation et le catalogue A8 transitoires disparaissent de la construction unifiée. Les chemins A8 autonome et A1–A7 historique gardent leurs propres constructeurs et contrôles. La campagne Windows U, les tests des intrants classroom et Python, les profils checkpoint et #1179 gardent leurs chemins actuels.

Le placement du composeur hors de `tools/grand_prix` est important. `copy_evaluator` livre actuellement tous les `*.py` de ce répertoire. Une première extraction dans les deux scripts historiques changeait ces deux membres livrés et `MANIFEST.sha256`, à données et binaires identiques. Le prototype évite cette variation et traite le code des assembleurs historiques comme un intrant exact. Quelques instructions d'assemblage sont reprises dans l'expérience. Une extraction commune ultérieure doit tenir compte de cette règle d'inclusion avant de revendiquer la parité littérale.

## Obligations et contre-épreuves

| Obligation | Observation |
| --- | --- |
| Provenance de build, politique statique, fermeture d'inventaire | Ancêtre #970, SHA du support Python, version R2025a, commit des PROTO, manifestes des intrants, SHA du pilote et manifeste final. Quatre refus d'entrée observés sur manifeste classroom corrompu, support Python rescellé d'un autre SHA, version installée incorrecte et checkout PROTO incorrect. |
| Contenus et ZIP distribué | 263 chemins et octets identiques, manifeste compris, entre les deux constructions locales et le ZIP exact produit sous Windows pour `b4aee9e1ecf949cdcac08886390034dd800da5f1`. Le conteneur ZIP a également le même SHA-256 `bf294cc9555ec6edd548a17a87c5a5bc1baf414d3d367a850f2f6f9108840e33`. |
| Fermeture hors ligne et UI | 21 suppressions (5 PROTO, 12 skybox, 4 textures parquet), 4 mutations UI et suppression du marqueur de politique. Chaque corruption échoue avec le manifeste original. Après rescellement, le validateur de manifeste et le vérificateur historique du ZIP final les acceptent. Le vérificateur A8 historique en refuse 25/26 et le vérificateur expérimental final 26/26. |
| Obligations propres au paquet final | Six témoins rescellés refusés pour tag de catalogue manquant, pas physique A8 changé, perspective invalide, amorce A8 invalide, provenance de politique invalide et injection d'un ancien lanceur. Le vérificateur extrait du produit exerce également les 35 sélections et mondes. Le code du lanceur accepte les bornes 1 et 60 FPS et refuse 0 et 61. |
| Obligations Windows natives | L'archive native de référence est associée au même SHA et manifeste. Les empreintes des quatre WBT concordent avec les quatre journaux de lancement. 35 préflights, six refus, deux bornes FPS, deux cas Restricted et quatre smokes R2025a aux indices 0, 15, 22 et 34 sont observés sur cette référence. Ces exécutions restent requises dans le chemin décisionnel. |

La mutation `window.runtimeRunning === true ||` vers `!== true ||` touche uniquement `locked()`. L'ancien prédicat statique accepte le fichier car `update()` conserve la chaîne `window.runtimeRunning === true`. Le test JavaScript canonique, exécuté sur le fichier extrait, passe sur la référence et échoue au déverrouillage après PRÊT et GET avec le fichier muté. Le prédicat expérimental contrôle donc aussi l'emplacement dans `locked()`. Cela précise la portée de la contre-épreuve 7459131436. Aucun affaiblissement de l'UI n'est apporté au produit.

Les contrôles d'ancrage et de fermeture démontrent les refus exercés. Le replay local adapte sur Linux les fins de ligne et l'ordre de parcours Windows. Les deux bras réutilisent exactement les PE pilotes et lanceurs archivés. Le replay n'exécute pas la compilation MinGW, le système de fichiers Windows ou les campagnes Webots. La parité du ZIP ne fournit pas de CI exacte, de revue V5, de PASS enseignant ou de preuve sur le poste réel de #1179.

## Reproduction du replay

Télécharger les quatre enveloppes Actions du [run Windows de référence](https://github.com/djibian/webeeblocks/actions/runs/47699543851) sous les noms suivants. Le programme vérifie leurs SHA-256 et CRC, puis ouvre et vérifie aussi les ZIP internes.

| Fichier | Artefact |
| --- | --- |
| `16008399226.zip` | [Classroom Windows R2025a](https://github.com/djibian/webeeblocks/actions/runs/47699543851/artifacts/16008399226) |
| `16008548855.zip` | [Support Python Windows](https://github.com/djibian/webeeblocks/actions/runs/47699543851/artifacts/16008548855) |
| `16008732497.zip` | [Paquet distribué A1–A8](https://github.com/djibian/webeeblocks/actions/runs/47699543851/artifacts/16008732497) |
| `16008552987.zip` | [Observations natives préflights et smokes](https://github.com/djibian/webeeblocks/actions/runs/47699543851/artifacts/16008552987) |

Depuis la branche expérimentale, avec Python 3.12, Git et Node disponibles, préparer un checkout de référence propre. Son historique doit inclure #970. Faire pointer `--webots-source` vers un checkout propre de `cyberbotics/webots` au commit `c6793d8f7230a311c4bc2a3101d9f1a8bc0aa01b`. Une extraction sparse des 4 PROTO et des 12 textures indiquées par le job Windows suffit.

```bash
git fetch origin b4aee9e1ecf949cdcac08886390034dd800da5f1
git -c core.autocrlf=true worktree add --detach ../r3-windows-reference b4aee9e1ecf949cdcac08886390034dd800da5f1
PYTHONDONTWRITEBYTECODE=1 python3 experiments/packaging-r3/compare_compositions.py \
  --reference ../r3-windows-reference --inputs ../r3-inputs --webots-source ../r3-webots
```

Le replay vérifie l'absence du pilote dans ce checkout avant d'y placer temporairement le pilote archivé. Il le retire à la fin. Les arbres produits, ZIP et mutations restent dans un répertoire temporaire privé. [observed.json](observed.json) contient le résultat obtenu.
