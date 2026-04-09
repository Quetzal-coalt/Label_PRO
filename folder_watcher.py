"""
Surveillance du dossier partagé Windows.
Détecte les nouveaux fichiers .txt SAP et déclenche le traitement.
"""

import os
import time
import logging
import threading
from pathlib import Path
from typing import Callable

try:
    from watchdog.observers import Observer
    from watchdog.events import FileSystemEventHandler, FileCreatedEvent, FileMovedEvent
    HAS_WATCHDOG = True
except ImportError:
    HAS_WATCHDOG = False

logger = logging.getLogger(__name__)


class LabelFileHandler(FileSystemEventHandler):
    """Handler watchdog : déclenché à chaque nouveau fichier .txt."""

    def __init__(self, callback: Callable[[str], None], stable_delay: float = 1.0):
        """
        callback : fonction appelée avec le chemin du fichier quand il est stable
        stable_delay : attente en secondes pour s'assurer que SAP a fini d'écrire
        """
        super().__init__()
        self.callback = callback
        self.stable_delay = stable_delay
        self._pending = {}
        self._lock = threading.Lock()

    def on_created(self, event):
        if not event.is_directory and event.src_path.lower().endswith(".txt"):
            self._schedule(event.src_path)

    def on_moved(self, event):
        # Certains systèmes écrivent dans un .tmp puis renomment en .txt
        if not event.is_directory and event.dest_path.lower().endswith(".txt"):
            self._schedule(event.dest_path)

    def _schedule(self, path: str):
        """Attend que le fichier soit stable avant de le traiter."""
        def _wait_and_fire():
            time.sleep(self.stable_delay)
            try:
                size1 = os.path.getsize(path)
                time.sleep(0.5)
                size2 = os.path.getsize(path)
                if size1 == size2 and size2 > 0:
                    logger.info(f"Nouveau fichier détecté : {path}")
                    self.callback(path)
            except Exception as e:
                logger.error(f"Erreur lors de la vérification du fichier {path} : {e}")

        t = threading.Thread(target=_wait_and_fire, daemon=True)
        t.start()


class FolderWatcher:
    """
    Surveille un dossier et appelle un callback pour chaque nouveau fichier .txt.
    Utilise watchdog si disponible, sinon polling basique.
    """

    def __init__(self, watch_dir: str, callback: Callable[[str], None]):
        self.watch_dir = watch_dir
        self.callback = callback
        self._observer = None
        self._polling_thread = None
        self._stop_event = threading.Event()
        self._known_files = set()

    def start(self):
        if not os.path.isdir(self.watch_dir):
            raise ValueError(f"Dossier introuvable : {self.watch_dir}")

        if HAS_WATCHDOG:
            handler = LabelFileHandler(self.callback)
            self._observer = Observer()
            self._observer.schedule(handler, self.watch_dir, recursive=False)
            self._observer.start()
            logger.info(f"Surveillance watchdog démarrée : {self.watch_dir}")
        else:
            # Fallback polling
            self._known_files = self._scan()
            self._polling_thread = threading.Thread(
                target=self._poll_loop, daemon=True
            )
            self._polling_thread.start()
            logger.info(f"Surveillance polling démarrée : {self.watch_dir}")

    def stop(self):
        self._stop_event.set()
        if self._observer:
            self._observer.stop()
            self._observer.join()
        logger.info("Surveillance arrêtée.")

    def _scan(self) -> set:
        return {
            f for f in os.listdir(self.watch_dir)
            if f.lower().endswith(".txt")
        }

    def _poll_loop(self, interval: float = 2.0):
        while not self._stop_event.is_set():
            time.sleep(interval)
            try:
                current = self._scan()
                new_files = current - self._known_files
                for fname in new_files:
                    path = os.path.join(self.watch_dir, fname)
                    logger.info(f"Nouveau fichier détecté (polling) : {path}")
                    self.callback(path)
                self._known_files = current
            except Exception as e:
                logger.error(f"Erreur polling : {e}")
