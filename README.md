# Robot de veille écologie

Toutes les heures de 8 h à 20 h, il lit la presse, YouTube, Bluesky et Instagram, regroupe les contenus par sujet et réveille Claude seulement quand un sujet franchit le seuil. La collecte et la détection n'utilisent aucune IA.

## Modifier

| Fichier | Contenu |
|---|---|
| `config/comptes.toml` | comptes surveillés |
| `config/presse.toml` | flux et recherches de presse |
| `config/reglages.toml` | seuils, horaires, nombre d'alertes |
| `config/themes.toml` | mots rattachés à chaque thème |
| `config/calendrier.toml` | dates à venir |

## Secrets du dépôt (Settings > Secrets and variables > Actions)

| Nom | Rôle |
|---|---|
| `CLAUDE_URL`, `CLAUDE_JETON` | adresse et jeton de la tâche Claude qui reçoit les alertes |
| `IG_ID`, `IG_JETON` | compte Instagram professionnel et jeton Meta |

Sans ces secrets, le robot tourne et affiche son rapport dans l'onglet Actions, sans rien envoyer.

## Essayer

Onglet Actions > Veille > Run workflow, en laissant « Essai » coché. Sur un ordinateur : `python -m veille --essai` et `python -m unittest`.

La mémoire du robot (7 jours de contenus) est gardée dans le cache de GitHub Actions, hors du code.
LinkedIn et X ne sont pas surveillés.
