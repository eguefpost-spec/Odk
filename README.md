# ODK — Automatisation de recherche d'emploi LinkedIn

Outil Python pour automatiser la veille d'offres LinkedIn, le suivi des candidatures et l'envoi de candidatures Easy Apply.

## Installation

```bash
pip install -r requirements.txt
playwright install chromium
```

## Configuration

Copiez `config.yaml.example` vers `config.local.yaml` (ignoré par git) et remplissez-le.
Placez votre CV (`cv_original.docx`) et une lettre exemple (`lm_exemple.docx`) dans le dossier.

## Utilisation

```bash
python main.py scan       # chercher les offres
python main.py generate   # CV adapté + lettre dans data/applications/<ID>/
python main.py apply      # remplir les formulaires, confirmation avant chaque envoi
```

### Consulter les offres

```bash
python main.py list-jobs                    # toutes les offres
python main.py list-jobs --status new       # nouvelles offres
python main.py list-jobs --status applied   # candidatures envoyées
```

### Mettre à jour un statut

```bash
python main.py update <JOB_ID> interview --notes "Entretien RH prévu lundi"
python main.py update <JOB_ID> rejected
python main.py update <JOB_ID> offer --notes "Offre reçue, à décider avant vendredi"
```

Statuts disponibles : `new`, `applied`, `rejected`, `interview`, `offer`, `ignored`

### Statistiques

```bash
python main.py stats
```

## Automatisation planifiée (cron)

Scanner chaque matin à 8h :

```
0 8 * * 1-5 cd /chemin/vers/Odk && python main.py scan --headless
```

## Notes importantes

- **Sécurité** : Ne commitez jamais `config.local.yaml` avec vos identifiants. Utilisez `.gitignore`.
- **Easy Apply** : Fonctionne uniquement pour les offres avec le bouton Easy Apply simple. Les formulaires complexes nécessitent une intervention manuelle.
- **Limite** : LinkedIn peut détecter l'automatisation. Utilisez des délais raisonnables et ne dépassez pas ~20 candidatures/jour.
- **Gmail** : Pour les notifications email, générez un [App Password](https://myaccount.google.com/apppasswords) au lieu d'utiliser votre mot de passe principal.
