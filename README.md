# LabelPro — Version Service H24

## Architecture

```
SERVICE (tourne H24, session verrouillée OK)
  └─ Surveille le dossier SAP
  └─ Parse + génère PDF + imprime
  └─ Expose socket local port 47832

INTERFACE (se connecte au service)
  └─ Affiche stats, logs, historique en live
  └─ Envoie commandes start/stop/config
  └─ Se reconnecte automatiquement
```

## Installation (une seule fois)

**Prérequis** : Python 3.9+ installé avec `py` accessible

1. Clic droit sur `install_service.bat` → **Exécuter en tant qu'administrateur**
2. Le service s'installe et démarre automatiquement avec Windows

## Utilisation quotidienne

- **Ouvrir l'interface** : double-clic sur `lancer_interface.bat`
- L'interface se connecte au service et affiche tout en temps réel
- Vous pouvez **fermer l'interface** : le service continue de tourner
- Vous pouvez **verrouiller la session** : le service continue de tourner

## Commandes service (cmd en admin)

```bat
py windows_service.py start    # Démarrer
py windows_service.py stop     # Arrêter
py windows_service.py status   # État
py windows_service.py remove   # Désinstaller
```

## Mode sans installation (test)

Si vous ne voulez pas installer le service Windows :
1. Lancer `lancer_service_direct.bat` (gardez la fenêtre ouverte)
2. Lancer `lancer_interface.bat` dans une autre fenêtre

## Fichiers

| Fichier | Rôle |
|---------|------|
| `service_core.py` | Moteur H24 (parsing, PDF, impression, socket) |
| `windows_service.py` | Wrapper service Windows |
| `ui.py` | Interface graphique (client socket) |
| `label_parser.py` | Parser fichiers SAP |
| `label_generator.py` | Générateur PDF étiquettes |
| `label_printer.py` | Module impression Windows |
| `folder_watcher.py` | Surveillance dossier |
| `config.json` | Configuration (créé automatiquement) |
| `history.json` | Historique impressions |
| `labelpro.log` | Logs complets |
