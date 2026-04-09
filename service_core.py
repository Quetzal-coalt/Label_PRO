"""
LabelPro — Coeur du service H24
Tourne comme service Windows, sans interface graphique.
Communique avec l'UI via socket TCP local (127.0.0.1:47832).
"""

import os
import sys
import json
import socket
import threading
import logging
import shutil
import tempfile
import time
from datetime import datetime
from pathlib import Path

from label_parser import parse_file
from label_generator import generate_labels_pdf
from label_printer import print_pdf, extract_printer_name
from folder_watcher import FolderWatcher

# ── Constantes ────────────────────────────────────────────────────────────────
SERVICE_HOST    = "127.0.0.1"
SERVICE_PORT    = 47832
CONFIG_FILE     = "config.json"
HISTORY_FILE    = "history.json"
LOG_FILE        = "labelpro.log"

DEFAULT_CONFIG = {
    "watch_dir":         r"C:\Etiquettes\incoming",
    "output_dir":        tempfile.gettempdir(),
    "auto_print":        True,
    "printer_override":  "",
    "paper_source":      "",
    "archive_processed": True,
    "archive_dir":       r"C:\Etiquettes\archive",
    "template": {
        "label_width_mm":  200,
        "label_height_mm": 300,
        "font_size_title": 12,
        "font_size_body":  11,
        "show_fragile":    True,
        "show_arrows":     True,
        "mentions":        "FRAGILE\nNE PAS GERBER\nNE PAS COUCHER",
        "fields_order":    "Code|N Lot|Per|Quantite|N de Palette",
    }
}

logger = logging.getLogger("labelpro.service")


# ═══════════════════════════════════════════════════════════════════════════════
#  COEUR MÉTIER
# ═══════════════════════════════════════════════════════════════════════════════

class LabelProCore:
    """
    Moteur principal : surveille un dossier, traite les fichiers SAP, imprime.
    Indépendant de toute interface graphique.
    """

    def __init__(self, base_dir: str):
        self.base_dir    = base_dir
        self.config      = self._load_json(CONFIG_FILE, DEFAULT_CONFIG)
        self.history     = self._load_json(HISTORY_FILE, [])
        self.watcher     = None
        self.running     = False
        self.start_time  = None
        self.stats       = {"processed": 0, "labels": 0, "errors": 0}
        self._clients    = []          # sockets UI connectés
        self._clients_lock = threading.Lock()
        self._log_buffer = []          # derniers logs pour les nouveaux clients
        self._buf_lock   = threading.Lock()

    # ── Config & persistance ──────────────────────────────────────────────────

    def _load_json(self, fname, default):
        path = os.path.join(self.base_dir, fname)
        if os.path.exists(path):
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(default, dict):
                    merged = default.copy()
                    merged.update(data)
                    if "template" in default:
                        merged["template"] = {**default["template"], **data.get("template", {})}
                    return merged
                return data
            except Exception:
                pass
        return default.copy() if isinstance(default, dict) else list(default)

    def save_json(self, fname, data):
        path = os.path.join(self.base_dir, fname)
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)

    def reload_config(self):
        self.config = self._load_json(CONFIG_FILE, DEFAULT_CONFIG)
        self._apply_template()
        logger.info("Config rechargee.")

    # ── Démarrage / arrêt ─────────────────────────────────────────────────────

    def start(self):
        if self.running:
            return False, "Deja en cours"
        wd = self.config["watch_dir"]
        if not os.path.isdir(wd):
            return False, f"Dossier introuvable : {wd}"
        self._apply_template()
        self.watcher    = FolderWatcher(wd, self._on_new_file)
        self.watcher.start()
        self.running    = True
        self.start_time = datetime.now()
        logger.info(f"Service demarre — surveillance : {wd}")
        self._broadcast({"type": "status", "running": True,
                         "watch_dir": wd, "stats": self.stats})
        return True, "OK"

    def stop(self):
        if self.watcher:
            self.watcher.stop()
            self.watcher = None
        self.running    = False
        self.start_time = None
        logger.info("Service arrete.")
        self._broadcast({"type": "status", "running": False, "stats": self.stats})
        return True, "OK"

    # ── Traitement fichier ────────────────────────────────────────────────────

    def _on_new_file(self, filepath: str):
        fname = os.path.basename(filepath)
        logger.info(f"Traitement : {fname}")
        self._broadcast({"type": "log", "level": "INFO",
                         "msg": f"Fichier detecte : {fname}"})
        try:
            records = parse_file(filepath)
            if not records:
                logger.warning(f"Aucun enregistrement dans {fname}")
                self._broadcast({"type": "log", "level": "WARN",
                                  "msg": f"Aucun enregistrement dans {fname}"})
                return

            logger.info(f"  {len(records)} etiquette(s)")
            out_dir = self.config["output_dir"]
            os.makedirs(out_dir, exist_ok=True)
            ts  = datetime.now().strftime("%Y%m%d_%H%M%S")
            pdf = os.path.join(out_dir, f"{Path(filepath).stem}_{ts}.pdf")
            generate_labels_pdf(records, pdf)

            lots    = list(dict.fromkeys(r.num_lot for r in records))
            lots_s  = ", ".join(lots[:4]) + ("..." if len(lots) > 4 else "")
            tot_qty = sum(int(r.quantite) for r in records if r.quantite.isdigit())
            ok      = True

            if self.config.get("auto_print"):
                printer  = (self.config.get("printer_override") or
                             extract_printer_name(records[0].printer))
                paper    = self.config.get("paper_source") or None
                ok = print_pdf(pdf, printer_name=printer or None, paper_source=paper)
                if ok:
                    logger.info(f"  Impression OK : {printer or 'defaut'} | bac : {paper or 'defaut'}")
                    self.stats["labels"] += len(records)
                    try:
                        time.sleep(2)
                        os.remove(pdf)
                    except Exception:
                        pass
                else:
                    logger.error(f"  Echec impression")

            self.stats["processed"] += 1
            if not ok:
                self.stats["errors"] += 1

            entry = {
                "date":     datetime.now().strftime("%d/%m/%Y"),
                "heure":    datetime.now().strftime("%H:%M:%S"),
                "fichier":  fname,
                "palettes": len(records),
                "lots":     lots_s,
                "quantite": str(tot_qty),
                "ok":       ok,
            }
            self.history.append(entry)
            if len(self.history) > 5000:
                self.history = self.history[-5000:]
            self.save_json(HISTORY_FILE, self.history)

            if self.config.get("archive_processed"):
                arch = self.config.get("archive_dir", "")
                if arch:
                    os.makedirs(arch, exist_ok=True)
                    shutil.move(filepath, os.path.join(arch, fname))

            self._broadcast({
                "type":  "job",
                "entry": entry,
                "stats": self.stats,
            })

        except Exception as e:
            logger.error(f"Erreur {fname} : {e}")
            self.stats["errors"] += 1
            self._broadcast({"type": "log", "level": "ERROR",
                              "msg": f"Erreur {fname} : {e}"})

    def _apply_template(self):
        try:
            import label_generator as lg
            from reportlab.lib.units import mm
            tpl = self.config["template"]
            lg.LABEL_WIDTH  = tpl.get("label_width_mm",  200) * mm
            lg.LABEL_HEIGHT = tpl.get("label_height_mm", 300) * mm
            lg.FONT_TITLE   = tpl.get("font_size_title", 12)
            lg.FONT_BODY    = tpl.get("font_size_body",  11)
            lg.SHOW_ARROWS  = tpl.get("show_arrows",  True)
            lg.SHOW_FRAGILE = tpl.get("show_fragile", True)
            lg.MENTIONS     = tpl.get("mentions", "FRAGILE\nNE PAS GERBER\nNE PAS COUCHER").split("\n")
            lg.FIELDS_ORDER = tpl.get("fields_order", "Code|N Lot|Per|Quantite|N de Palette").split("|")
        except Exception as e:
            logger.warning(f"_apply_template : {e}")

    # ── Uptime ────────────────────────────────────────────────────────────────

    def get_uptime(self) -> str:
        if not self.start_time:
            return "00:00:00"
        d = datetime.now() - self.start_time
        h, r = divmod(int(d.total_seconds()), 3600)
        m, s = divmod(r, 60)
        return f"{h:02d}:{m:02d}:{s:02d}"

    def get_state(self) -> dict:
        return {
            "type":      "state",
            "running":   self.running,
            "watch_dir": self.config.get("watch_dir", ""),
            "printer":   self.config.get("printer_override", ""),
            "paper":     self.config.get("paper_source", ""),
            "uptime":    self.get_uptime(),
            "stats":     self.stats,
            "history":   self.history[-100:],
        }

    # ── Broadcast aux UIs connectées ──────────────────────────────────────────

    def _broadcast(self, msg: dict):
        """Envoie un message JSON à tous les clients UI connectés."""
        data = (json.dumps(msg) + "\n").encode("utf-8")
        with self._buf_lock:
            self._log_buffer.append(data)
            if len(self._log_buffer) > 500:
                self._log_buffer = self._log_buffer[-500:]
        dead = []
        with self._clients_lock:
            for sock in self._clients:
                try:
                    sock.sendall(data)
                except Exception:
                    dead.append(sock)
            for s in dead:
                self._clients.remove(s)

    def add_client(self, sock):
        with self._clients_lock:
            self._clients.append(sock)

    def remove_client(self, sock):
        with self._clients_lock:
            if sock in self._clients:
                self._clients.remove(sock)


# ═══════════════════════════════════════════════════════════════════════════════
#  SERVEUR DE SOCKET
# ═══════════════════════════════════════════════════════════════════════════════

class SocketServer:
    """
    Petit serveur TCP local.
    Chaque client UI se connecte ici pour recevoir les events et envoyer des commandes.
    Protocole : JSON lignes (une commande / event par ligne).
    """

    def __init__(self, core: LabelProCore):
        self.core    = core
        self._server = None
        self._thread = None

    def start(self):
        self._server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self._server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._server.bind((SERVICE_HOST, SERVICE_PORT))
        self._server.listen(10)
        self._thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._thread.start()
        logger.info(f"Socket serveur ecoute sur {SERVICE_HOST}:{SERVICE_PORT}")

    def stop(self):
        if self._server:
            try:
                self._server.close()
            except Exception:
                pass

    def _accept_loop(self):
        while True:
            try:
                conn, addr = self._server.accept()
                threading.Thread(
                    target=self._handle_client,
                    args=(conn,), daemon=True
                ).start()
            except Exception:
                break

    def _handle_client(self, conn: socket.socket):
        self.core.add_client(conn)
        # Envoyer l'état complet au nouveau client
        try:
            state = json.dumps(self.core.get_state()) + "\n"
            conn.sendall(state.encode("utf-8"))
            # Envoyer les derniers logs bufferisés
            with self.core._buf_lock:
                for line in self.core._log_buffer[-50:]:
                    conn.sendall(line)
        except Exception:
            pass

        buf = ""
        try:
            while True:
                data = conn.recv(4096)
                if not data:
                    break
                buf += data.decode("utf-8", errors="replace")
                while "\n" in buf:
                    line, buf = buf.split("\n", 1)
                    line = line.strip()
                    if line:
                        self._dispatch(conn, line)
        except Exception:
            pass
        finally:
            self.core.remove_client(conn)
            try:
                conn.close()
            except Exception:
                pass

    def _dispatch(self, conn: socket.socket, raw: str):
        """Traite une commande JSON envoyée par l'UI."""
        try:
            cmd = json.loads(raw)
        except Exception:
            return

        action = cmd.get("action")

        if action == "start":
            ok, msg = self.core.start()
            self._reply(conn, {"type": "ack", "action": "start", "ok": ok, "msg": msg})

        elif action == "stop":
            ok, msg = self.core.stop()
            self._reply(conn, {"type": "ack", "action": "stop", "ok": ok, "msg": msg})

        elif action == "reload_config":
            self.core.reload_config()
            self._reply(conn, {"type": "ack", "action": "reload_config", "ok": True})

        elif action == "save_config":
            new_cfg = cmd.get("config", {})
            self.core.config.update(new_cfg)
            if "template" in new_cfg:
                self.core.config["template"].update(new_cfg["template"])
            self.core.save_json(CONFIG_FILE, self.core.config)
            self.core.reload_config()
            self._reply(conn, {"type": "ack", "action": "save_config", "ok": True})

        elif action == "get_state":
            self._reply(conn, self.core.get_state())

        elif action == "test_file":
            path = cmd.get("path", "")
            if path and os.path.exists(path):
                threading.Thread(
                    target=self.core._on_new_file, args=(path,), daemon=True
                ).start()
                self._reply(conn, {"type": "ack", "action": "test_file", "ok": True})
            else:
                self._reply(conn, {"type": "ack", "action": "test_file",
                                    "ok": False, "msg": "Fichier introuvable"})

        elif action == "ping":
            self._reply(conn, {"type": "pong", "uptime": self.core.get_uptime(),
                                "running": self.core.running, "stats": self.core.stats})

    def _reply(self, conn: socket.socket, msg: dict):
        try:
            conn.sendall((json.dumps(msg) + "\n").encode("utf-8"))
        except Exception:
            pass


# ═══════════════════════════════════════════════════════════════════════════════
#  LOGGER QUI BROADCASE AUSSI AUX CLIENTS UI
# ═══════════════════════════════════════════════════════════════════════════════

class BroadcastLogHandler(logging.Handler):
    def __init__(self, core: LabelProCore):
        super().__init__()
        self.core = core

    def emit(self, record):
        try:
            level = record.levelname
            msg   = self.format(record)
            self.core._broadcast({"type": "log", "level": level, "msg": msg})
        except Exception:
            pass


# ═══════════════════════════════════════════════════════════════════════════════
#  POINT D'ENTRÉE DU SERVICE
# ═══════════════════════════════════════════════════════════════════════════════

def setup_logging(base_dir: str, core: LabelProCore):
    log_path = os.path.join(base_dir, LOG_FILE)
    root = logging.getLogger()
    root.setLevel(logging.DEBUG)
    fh = logging.FileHandler(log_path, encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s %(levelname)-8s %(message)s"))
    root.addHandler(fh)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(logging.Formatter("%(levelname)-8s %(message)s"))
    root.addHandler(sh)
    bh = BroadcastLogHandler(core)
    bh.setFormatter(logging.Formatter("%(message)s"))
    root.addHandler(bh)


def run_service(base_dir: str = None):
    """Lance le service (appelé par le service Windows ou en direct)."""
    if base_dir is None:
        base_dir = os.path.dirname(os.path.abspath(__file__))

    os.chdir(base_dir)

    core   = LabelProCore(base_dir)
    setup_logging(base_dir, core)
    server = SocketServer(core)
    server.start()

    logger.info("=" * 50)
    logger.info("LabelPro Service demarre")
    logger.info(f"Repertoire : {base_dir}")
    logger.info(f"Socket : {SERVICE_HOST}:{SERVICE_PORT}")
    logger.info("=" * 50)

    # Démarrer automatiquement si auto_print activé
    if core.config.get("auto_print") and core.config.get("watch_dir"):
        ok, msg = core.start()
        if ok:
            logger.info("Surveillance automatique activee au demarrage")
        else:
            logger.warning(f"Impossible de demarrer automatiquement : {msg}")

    return core, server


if __name__ == "__main__":
    base = os.path.dirname(os.path.abspath(__file__))
    core, server = run_service(base)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        core.stop()
        server.stop()
        logger.info("Service arrete proprement.")
