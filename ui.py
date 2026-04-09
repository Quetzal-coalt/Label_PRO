"""
LabelPro — Interface graphique
Se connecte au service via socket local. Fonctionne session verrouillée ou non.
"""

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, scrolledtext
import threading
import socket
import json
import logging
import os
import time
from datetime import datetime

from service_core import SERVICE_HOST, SERVICE_PORT, CONFIG_FILE, DEFAULT_CONFIG

# ── Palette ───────────────────────────────────────────────────────────────────
C = {
    "bg0": "#0d0f14", "bg1": "#13161e", "bg2": "#1a1e28",
    "bg3": "#222738", "bg4": "#2a3045", "border": "#2e3550",
    "amber": "#f59e0b", "amber2": "#fbbf24", "amber_dim": "#78510a",
    "cyan": "#22d3ee", "green": "#10b981", "red": "#f43f5e",
    "text": "#e2e8f0", "text2": "#94a3b8", "text3": "#475569", "white": "#ffffff",
}
FM = "Consolas"


def sbtn(parent, text, cmd, color=None, small=False, **kw):
    fg = color or C["amber"]
    sz = 8 if small else 9
    b  = tk.Button(parent, text=text, command=cmd,
                   bg=C["bg3"], fg=fg, activebackground=C["bg4"], activeforeground=fg,
                   relief="flat", cursor="hand2", font=(FM, sz, "bold"),
                   padx=kw.pop("padx", 10), pady=kw.pop("pady", 5), bd=0, **kw)
    b.bind("<Enter>", lambda e: b.config(bg=C["bg4"]))
    b.bind("<Leave>", lambda e: b.config(bg=C["bg3"]))
    return b


def stitle(parent, text, color=None):
    f = tk.Frame(parent, bg=parent.cget("bg"))
    f.pack(fill="x", pady=(14, 4))
    tk.Label(f, text="  " + text.upper(), font=(FM, 7, "bold"),
             fg=color or C["amber"], bg=f.cget("bg")).pack(side="left", padx=8)
    tk.Frame(f, bg=C["border"], height=1).pack(side="left", fill="x", expand=True, padx=(4, 14))


def sep(parent):
    tk.Frame(parent, bg=C["border"], height=1).pack(fill="x")


# ═══════════════════════════════════════════════════════════════════════════════
#  CLIENT SOCKET
# ═══════════════════════════════════════════════════════════════════════════════

class ServiceClient:
    """
    Client qui se connecte au service, reçoit les events et envoie des commandes.
    Se reconnecte automatiquement si la connexion est perdue.
    """

    def __init__(self, on_event, on_connect, on_disconnect):
        self.on_event      = on_event
        self.on_connect    = on_connect
        self.on_disconnect = on_disconnect
        self._sock         = None
        self._connected    = False
        self._stop         = False
        self._thread       = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def send(self, msg: dict):
        if self._sock and self._connected:
            try:
                self._sock.sendall((json.dumps(msg) + "\n").encode("utf-8"))
                return True
            except Exception:
                return False
        return False

    def stop(self):
        self._stop = True
        if self._sock:
            try:
                self._sock.close()
            except Exception:
                pass

    def _loop(self):
        while not self._stop:
            try:
                self._sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                self._sock.settimeout(3)
                self._sock.connect((SERVICE_HOST, SERVICE_PORT))
                self._sock.settimeout(None)
                self._connected = True
                self.on_connect()
                buf = ""
                while not self._stop:
                    data = self._sock.recv(8192)
                    if not data:
                        break
                    buf += data.decode("utf-8", errors="replace")
                    while "\n" in buf:
                        line, buf = buf.split("\n", 1)
                        line = line.strip()
                        if line:
                            try:
                                self.on_event(json.loads(line))
                            except Exception:
                                pass
            except Exception:
                pass
            finally:
                self._connected = False
                try:
                    self._sock.close()
                except Exception:
                    pass
                if not self._stop:
                    self.on_disconnect()
                    time.sleep(2)   # attendre avant reconnexion


# ═══════════════════════════════════════════════════════════════════════════════
#  APPLICATION UI
# ═══════════════════════════════════════════════════════════════════════════════

class LabelProUI:

    NAV = [
        ("monitor",  "  MONITOR"),
        ("history",  "  HISTORIQUE"),
        ("template", "  GABARITS"),
        ("config",   "  CONFIG"),
    ]

    def __init__(self, root):
        self.root         = root
        self.config       = self._load_local_config()
        self._connected   = False
        self._running_svc = False
        self._bins_data   = []
        self._bin_id_var  = tk.StringVar()
        self._stats       = {"processed": 0, "labels": 0, "errors": 0}
        self._active_page = "monitor"

        self._setup_window()
        self._build_ui()
        self._switch_page("monitor")

        # Connexion au service
        self.client = ServiceClient(
            on_event      = self._on_event,
            on_connect    = self._on_connect,
            on_disconnect = self._on_disconnect,
        )

        # Ping uptime
        self._tick_uptime()

    def _load_local_config(self):
        base = os.path.dirname(os.path.abspath(__file__))
        cfg_path = os.path.join(base, CONFIG_FILE)
        if os.path.exists(cfg_path):
            try:
                with open(cfg_path, encoding="utf-8") as f:
                    data = json.load(f)
                merged = DEFAULT_CONFIG.copy()
                merged.update(data)
                if "template" in DEFAULT_CONFIG:
                    merged["template"] = {**DEFAULT_CONFIG["template"], **data.get("template", {})}
                return merged
            except Exception:
                pass
        return DEFAULT_CONFIG.copy()

    def _setup_window(self):
        self.root.title("LabelPro — SAP Print System")
        self.root.geometry("1140x740")
        self.root.minsize(960, 620)
        self.root.configure(bg=C["bg0"])

    # ── UI ────────────────────────────────────────────────────────────────────

    def _build_ui(self):
        self.sidebar = tk.Frame(self.root, bg=C["bg1"], width=200)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self._build_sidebar()
        self.content = tk.Frame(self.root, bg=C["bg0"])
        self.content.pack(side="left", fill="both", expand=True)
        self.pages = {}
        self._build_monitor()
        self._build_history()
        self._build_template()
        self._build_config()

    def _build_sidebar(self):
        tk.Frame(self.sidebar, bg=C["amber"], height=3).pack(fill="x")
        logo = tk.Frame(self.sidebar, bg=C["bg1"], pady=20)
        logo.pack(fill="x")
        tk.Label(logo, text="LABEL", font=(FM, 20, "bold"), fg=C["amber"], bg=C["bg1"]).pack()
        tk.Label(logo, text="PRO",   font=(FM, 20, "bold"), fg=C["white"], bg=C["bg1"]).pack()
        tk.Label(logo, text="SAP PRINT SYSTEM", font=(FM, 7), fg=C["text3"], bg=C["bg1"]).pack(pady=(2,0))
        tk.Frame(self.sidebar, bg=C["border"], height=1).pack(fill="x")

        self._nav_btns = {}
        nav = tk.Frame(self.sidebar, bg=C["bg1"])
        nav.pack(fill="x", pady=12)
        for key, label in self.NAV:
            btn = tk.Button(nav, text=label, anchor="w",
                            font=(FM, 9, "bold"), bg=C["bg1"], fg=C["text2"],
                            activebackground=C["bg2"], activeforeground=C["amber"],
                            relief="flat", cursor="hand2", padx=20, pady=11, bd=0,
                            command=lambda k=key: self._switch_page(k))
            btn.pack(fill="x")
            self._nav_btns[key] = btn

        # Statut service
        tk.Frame(self.sidebar, bg=C["border"], height=1).pack(fill="x", side="bottom")
        sf = tk.Frame(self.sidebar, bg=C["bg1"], pady=14)
        sf.pack(fill="x", side="bottom")

        # Connexion UI ↔ service
        conn_row = tk.Frame(sf, bg=C["bg1"])
        conn_row.pack(padx=14, fill="x", pady=(0, 6))
        self._conn_dot = tk.Label(conn_row, text="●", font=("Arial", 10),
                                   fg=C["red"], bg=C["bg1"])
        self._conn_dot.pack(side="left")
        self._conn_lbl = tk.Label(conn_row, text="  Service deconnecte",
                                   font=(FM, 7), fg=C["text3"], bg=C["bg1"])
        self._conn_lbl.pack(side="left")

        # Surveillance active
        svc_row = tk.Frame(sf, bg=C["bg1"])
        svc_row.pack(padx=14, fill="x")
        self._svc_dot = tk.Label(svc_row, text="●", font=("Arial", 10),
                                  fg=C["text3"], bg=C["bg1"])
        self._svc_dot.pack(side="left")
        self._svc_lbl = tk.Label(svc_row, text="  Surveillance inactive",
                                  font=(FM, 7), fg=C["text3"], bg=C["bg1"])
        self._svc_lbl.pack(side="left")

        self._uptime_lbl = tk.Label(sf, text="",
                                     font=(FM, 7), fg=C["text3"], bg=C["bg1"])
        self._uptime_lbl.pack(padx=14, anchor="w", pady=(4, 0))

    def _switch_page(self, key):
        self._active_page = key
        for k, btn in self._nav_btns.items():
            btn.config(bg=C["bg2"] if k == key else C["bg1"],
                       fg=C["amber"] if k == key else C["text2"],
                       padx=16 if k == key else 20)
        for k, f in self.pages.items():
            f.pack(fill="both", expand=True) if k == key else f.pack_forget()

    # ── PAGE MONITOR ──────────────────────────────────────────────────────────

    def _build_monitor(self):
        page = tk.Frame(self.content, bg=C["bg0"])
        self.pages["monitor"] = page

        hdr = tk.Frame(page, bg=C["bg0"])
        hdr.pack(fill="x", padx=18, pady=(16, 10))
        tk.Label(hdr, text="TABLEAU DE BORD", font=(FM, 13, "bold"),
                 fg=C["text"], bg=C["bg0"]).pack(side="left")
        self._watch_badge = tk.Label(hdr,
            text=f"  {self.config.get('watch_dir','—')}  ",
            font=(FM, 8), fg=C["text3"], bg=C["bg2"], padx=8, pady=3)
        self._watch_badge.pack(side="right")
        sep(page)

        body = tk.Frame(page, bg=C["bg0"])
        body.pack(fill="both", expand=True, padx=16, pady=10)
        left  = tk.Frame(body, bg=C["bg0"])
        right = tk.Frame(body, bg=C["bg0"])
        left.pack(side="left", fill="both", expand=True, padx=(0, 8))
        right.pack(side="left", fill="both", expand=True, padx=(8, 0))

        # Stats
        stitle(left, "Session")
        cards = tk.Frame(left, bg=C["bg0"])
        cards.pack(fill="x", padx=14, pady=(0, 10))
        self._stat_w = {}
        for i, (key, lbl, col) in enumerate([
            ("processed", "FICHIERS",   C["cyan"]),
            ("labels",    "ETIQUETTES", C["amber"]),
            ("errors",    "ERREURS",    C["red"]),
        ]):
            card = tk.Frame(cards, bg=C["bg2"], padx=14, pady=12)
            card.grid(row=0, column=i, padx=(0, 8) if i < 2 else 0, sticky="ew")
            cards.columnconfigure(i, weight=1)
            n = tk.Label(card, text="0", font=(FM, 24, "bold"), fg=col, bg=C["bg2"])
            n.pack(anchor="w")
            tk.Label(card, text=lbl, font=(FM, 7), fg=C["text3"], bg=C["bg2"]).pack(anchor="w")
            self._stat_w[key] = n

        # Contrôles
        stitle(left, "Controle service")
        ctl = tk.Frame(left, bg=C["bg1"], padx=14, pady=14)
        ctl.pack(fill="x", padx=14, pady=(0, 8))

        # Statut connexion résumé
        self._svc_status_card = tk.Frame(ctl, bg=C["bg3"], padx=10, pady=8)
        self._svc_status_card.pack(fill="x", pady=(0, 10))
        self._svc_status_icon = tk.Label(self._svc_status_card, text="●",
                                          font=("Arial", 14), fg=C["red"], bg=C["bg3"])
        self._svc_status_icon.pack(side="left")
        status_txt = tk.Frame(self._svc_status_card, bg=C["bg3"])
        status_txt.pack(side="left", padx=(8, 0))
        self._svc_status_title = tk.Label(status_txt, text="Service non connecte",
                                           font=(FM, 9, "bold"), fg=C["text"], bg=C["bg3"])
        self._svc_status_title.pack(anchor="w")
        self._svc_status_sub = tk.Label(status_txt,
            text="L'interface cherche a se connecter au service...",
            font=(FM, 7), fg=C["text3"], bg=C["bg3"])
        self._svc_status_sub.pack(anchor="w")

        br = tk.Frame(ctl, bg=C["bg1"])
        br.pack(fill="x", pady=(0, 6))
        self.btn_start = sbtn(br, "  DEMARRER", self._cmd_start,
                               color=C["green"], padx=14, pady=8)
        self.btn_start.pack(side="left", padx=(0, 6))
        self.btn_stop = sbtn(br, "  ARRETER", self._cmd_stop,
                              color=C["red"], padx=14, pady=8)
        self.btn_stop.pack(side="left", padx=(0, 6))
        self.btn_stop.config(state="disabled", fg=C["text3"])
        sbtn(br, "  TEST FICHIER", self._cmd_test,
              color=C["amber"], padx=12, pady=8).pack(side="left")

        # Jobs
        stitle(right, "Travaux recents")
        tf = tk.Frame(right, bg=C["bg1"])
        tf.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        self._setup_tree_style()
        cols = ("heure","fichier","nb","lots","statut")
        self.tree = ttk.Treeview(tf, columns=cols, show="headings",
                                  height=9, style="Pro.Treeview")
        for col, head, w in [("heure","HEURE",70),("fichier","FICHIER",160),
                              ("nb","ETQ",50),("lots","LOTS",140),("statut","STATUT",100)]:
            self.tree.heading(col, text=head)
            self.tree.column(col, width=w, anchor="center")
        self.tree.tag_configure("ok",  foreground=C["green"])
        self.tree.tag_configure("err", foreground=C["red"])
        sb2 = ttk.Scrollbar(tf, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb2.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb2.pack(side="right", fill="y")

        # Logs
        stitle(right, "Journal temps reel")
        lf = tk.Frame(right, bg=C["bg0"])
        lf.pack(fill="both", expand=True, padx=14, pady=(0, 8))
        self.log_area = scrolledtext.ScrolledText(lf, state="disabled", height=9,
            bg=C["bg1"], fg=C["text"], font=(FM, 8),
            insertbackground=C["text"], relief="flat", wrap="word", padx=10, pady=8)
        self.log_area.pack(fill="both", expand=True)
        for tag, fg in [("ts",C["text3"]),("INFO",C["text2"]),("WARN",C["amber"]),
                        ("ERROR",C["red"]),("DEBUG",C["text3"])]:
            self.log_area.tag_config(tag, foreground=fg)
        sbtn(lf, "Effacer", self._clear_logs,
              color=C["text3"], small=True).pack(anchor="e", pady=(4,0))

    def _setup_tree_style(self):
        s = ttk.Style()
        s.theme_use("clam")
        s.configure("Pro.Treeview", background=C["bg2"], foreground=C["text"],
                    rowheight=26, fieldbackground=C["bg2"], font=(FM, 8), borderwidth=0)
        s.configure("Pro.Treeview.Heading", background=C["bg3"], foreground=C["amber"],
                    font=(FM, 7, "bold"), relief="flat")
        s.map("Pro.Treeview", background=[("selected", C["bg4"])],
              foreground=[("selected", C["amber"])])

    # ── PAGE HISTORIQUE ───────────────────────────────────────────────────────

    def _build_history(self):
        page = tk.Frame(self.content, bg=C["bg0"])
        self.pages["history"] = page
        hdr = tk.Frame(page, bg=C["bg0"])
        hdr.pack(fill="x", padx=18, pady=(16, 10))
        tk.Label(hdr, text="HISTORIQUE DES IMPRESSIONS",
                 font=(FM, 13, "bold"), fg=C["text"], bg=C["bg0"]).pack(side="left")
        sbtn(hdr, "Actualiser", self._refresh_history, color=C["amber"], small=True).pack(side="right")
        sep(page)
        frame = tk.Frame(page, bg=C["bg0"])
        frame.pack(fill="both", expand=True, padx=16, pady=12)
        cols = ("date","heure","fichier","palettes","lots","quantite","statut")
        self.hist_tree = ttk.Treeview(frame, columns=cols, show="headings",
                                       style="Pro.Treeview")
        for col, head, w in [("date","DATE",90),("heure","HEURE",70),
                              ("fichier","FICHIER",180),("palettes","PALETTES",80),
                              ("lots","LOTS",180),("quantite","QUANTITE",90),
                              ("statut","STATUT",100)]:
            self.hist_tree.heading(col, text=head)
            self.hist_tree.column(col, width=w, anchor="center")
        self.hist_tree.tag_configure("ok",  foreground=C["green"])
        self.hist_tree.tag_configure("err", foreground=C["red"])
        sb3 = ttk.Scrollbar(frame, orient="vertical", command=self.hist_tree.yview)
        self.hist_tree.configure(yscrollcommand=sb3.set)
        self.hist_tree.pack(side="left", fill="both", expand=True)
        sb3.pack(side="right", fill="y")

    def _refresh_history(self):
        self.client.send({"action": "get_state"})

    def _populate_history(self, history):
        self.hist_tree.delete(*self.hist_tree.get_children())
        for e in reversed(history[-300:]):
            tag = "ok" if e.get("ok") else "err"
            self.hist_tree.insert("", tk.END, values=(
                e.get("date",""), e.get("heure",""), e.get("fichier",""),
                e.get("palettes",""), e.get("lots",""), e.get("quantite",""),
                "OK" if e.get("ok") else "Erreur",
            ), tags=(tag,))

    # ── PAGE GABARITS ─────────────────────────────────────────────────────────

    def _build_template(self):
        page = tk.Frame(self.content, bg=C["bg0"])
        self.pages["template"] = page
        hdr = tk.Frame(page, bg=C["bg0"])
        hdr.pack(fill="x", padx=18, pady=(16, 10))
        tk.Label(hdr, text="CONFIGURATION DU GABARIT",
                 font=(FM, 13, "bold"), fg=C["text"], bg=C["bg0"]).pack(side="left")
        sep(page)
        body = tk.Frame(page, bg=C["bg0"])
        body.pack(fill="both", expand=True, padx=16, pady=12)
        left  = tk.Frame(body, bg=C["bg0"])
        right = tk.Frame(body, bg=C["bg0"])
        left.pack(side="left", fill="both", expand=True, padx=(0, 12))
        right.pack(side="left", fill="both", expand=True)
        tpl = self.config.get("template", DEFAULT_CONFIG["template"])

        stitle(left, "Dimensions & Typographie")
        dc = tk.Frame(left, bg=C["bg1"], padx=14, pady=14)
        dc.pack(fill="x", padx=14, pady=(0, 8))
        self._tpl_vars = {}
        for key, lbl, val in [
            ("label_width_mm",  "Largeur (mm)",     str(tpl.get("label_width_mm",200))),
            ("label_height_mm", "Hauteur (mm)",      str(tpl.get("label_height_mm",300))),
            ("font_size_title", "Taille titre (pt)", str(tpl.get("font_size_title",12))),
            ("font_size_body",  "Taille corps (pt)", str(tpl.get("font_size_body",11))),
        ]:
            var = tk.StringVar(value=val)
            self._tpl_vars[key] = var
            row = tk.Frame(dc, bg=C["bg1"])
            row.pack(fill="x", pady=4)
            tk.Label(row, text=lbl, font=(FM, 8), fg=C["text2"],
                     bg=C["bg1"], width=22, anchor="w").pack(side="left")
            tk.Entry(row, textvariable=var, bg=C["bg3"], fg=C["text"],
                     insertbackground=C["text"], relief="flat",
                     font=(FM, 9), width=8).pack(side="left", padx=(8, 0))

        stitle(left, "Elements")
        cc = tk.Frame(left, bg=C["bg1"], padx=14, pady=12)
        cc.pack(fill="x", padx=14, pady=(0, 8))
        self._tpl_chk = {}
        for key, lbl in [("show_arrows","Fleches HAUT"),("show_fragile","Mentions basses")]:
            var = tk.BooleanVar(value=tpl.get(key, True))
            self._tpl_chk[key] = var
            tk.Checkbutton(cc, text=lbl, variable=var,
                           bg=C["bg1"], fg=C["text2"], selectcolor=C["bg3"],
                           activebackground=C["bg1"], font=(FM, 9), cursor="hand2").pack(anchor="w", pady=3)

        stitle(left, "Mentions (une par ligne)")
        mc = tk.Frame(left, bg=C["bg1"], padx=14, pady=12)
        mc.pack(fill="x", padx=14, pady=(0, 8))
        self._mentions_txt = tk.Text(mc, height=4, bg=C["bg3"], fg=C["text"],
                                      font=(FM, 9), relief="flat", insertbackground=C["text"])
        self._mentions_txt.insert("1.0", tpl.get("mentions","FRAGILE\nNE PAS GERBER\nNE PAS COUCHER"))
        self._mentions_txt.pack(fill="x")

        stitle(right, "Ordre des champs")
        fc = tk.Frame(right, bg=C["bg1"], padx=14, pady=14)
        fc.pack(fill="x", padx=14, pady=(0, 8))
        fstr = tpl.get("fields_order","Code|N Lot|Per|Quantite|N de Palette")
        self._fields_list = tk.Listbox(fc, bg=C["bg3"], fg=C["text"],
                                        selectbackground=C["bg4"], selectforeground=C["amber"],
                                        font=(FM, 9), relief="flat", height=6, activestyle="none")
        for fld in fstr.split("|"):
            self._fields_list.insert(tk.END, f"  {fld.strip()}")
        self._fields_list.pack(fill="x")
        br2 = tk.Frame(fc, bg=C["bg1"])
        br2.pack(fill="x", pady=(8, 0))
        sbtn(br2, "Monter",    self._field_up,   color=C["amber"], small=True).pack(side="left", padx=(0,6))
        sbtn(br2, "Descendre", self._field_down, color=C["amber"], small=True).pack(side="left")

        stitle(right, "")
        sbtn(right, "  SAUVEGARDER LE GABARIT", self._save_template,
              color=C["green"], padx=16, pady=10).pack(padx=14, fill="x")

    def _field_up(self):
        lb = self._fields_list
        sel = lb.curselection()
        if not sel or sel[0] == 0: return
        i = sel[0]; v = lb.get(i); lb.delete(i); lb.insert(i-1, v); lb.selection_set(i-1)

    def _field_down(self):
        lb = self._fields_list
        sel = lb.curselection()
        if not sel or sel[0] >= lb.size()-1: return
        i = sel[0]; v = lb.get(i); lb.delete(i); lb.insert(i+1, v); lb.selection_set(i+1)

    def _save_template(self):
        tpl = {}
        for key, var in self._tpl_vars.items():
            try: tpl[key] = int(var.get())
            except ValueError: pass
        for key, var in self._tpl_chk.items():
            tpl[key] = var.get()
        tpl["mentions"]     = self._mentions_txt.get("1.0", tk.END).strip()
        tpl["fields_order"] = "|".join(self._fields_list.get(i).strip()
                                        for i in range(self._fields_list.size()))
        self.client.send({"action": "save_config", "config": {"template": tpl}})
        messagebox.showinfo("LabelPro", "Gabarit envoye au service !")

    # ── PAGE CONFIG ───────────────────────────────────────────────────────────

    def _build_config(self):
        page = tk.Frame(self.content, bg=C["bg0"])
        self.pages["config"] = page
        hdr = tk.Frame(page, bg=C["bg0"])
        hdr.pack(fill="x", padx=18, pady=(16, 10))
        tk.Label(hdr, text="CONFIGURATION SYSTEME",
                 font=(FM, 13, "bold"), fg=C["text"], bg=C["bg0"]).pack(side="left")
        sep(page)

        canvas_s = tk.Canvas(page, bg=C["bg0"], highlightthickness=0)
        scrollbar = ttk.Scrollbar(page, orient="vertical", command=canvas_s.yview)
        sf = tk.Frame(canvas_s, bg=C["bg0"])
        sf.bind("<Configure>", lambda e: canvas_s.configure(scrollregion=canvas_s.bbox("all")))
        canvas_s.create_window((0,0), window=sf, anchor="nw")
        canvas_s.configure(yscrollcommand=scrollbar.set)
        canvas_s.bind("<MouseWheel>", lambda e: canvas_s.yview_scroll(int(-1*(e.delta/120)), "units"))
        scrollbar.pack(side="right", fill="y")
        canvas_s.pack(side="left", fill="both", expand=True)

        cols = tk.Frame(sf, bg=C["bg0"])
        cols.pack(fill="both", expand=True, padx=16, pady=12)
        left  = tk.Frame(cols, bg=C["bg0"])
        right = tk.Frame(cols, bg=C["bg0"])
        left.pack(side="left", fill="both", expand=True, padx=(0, 12))
        right.pack(side="left", fill="both", expand=True)

        self._cfg_vars  = {}
        self._bool_vars = {}

        stitle(left, "Chemins")
        pc = tk.Frame(left, bg=C["bg1"], padx=14, pady=14)
        pc.pack(fill="x", padx=14, pady=(0, 8))
        for key, lbl in [("watch_dir","Dossier surveille"),
                          ("output_dir","Dossier PDF temp"),
                          ("archive_dir","Dossier archive")]:
            var = tk.StringVar(value=self.config.get(key, ""))
            self._cfg_vars[key] = var
            row = tk.Frame(pc, bg=C["bg1"])
            row.pack(fill="x", pady=4)
            tk.Label(row, text=lbl, font=(FM, 8), fg=C["text2"],
                     bg=C["bg1"], width=18, anchor="w").pack(side="left")
            tk.Entry(row, textvariable=var, bg=C["bg3"], fg=C["text"],
                     insertbackground=C["text"], relief="flat", font=(FM, 8)).pack(side="left", fill="x", expand=True)
            sbtn(row, "...", lambda v=var: self._browse(v),
                  color=C["amber"], small=True, padx=6, pady=3).pack(side="left", padx=(4,0))

        stitle(left, "Options")
        oc = tk.Frame(left, bg=C["bg1"], padx=14, pady=12)
        oc.pack(fill="x", padx=14, pady=(0, 8))
        for key, lbl in [("auto_print","Impression automatique"),
                          ("archive_processed","Archiver les .txt traites")]:
            var = tk.BooleanVar(value=self.config.get(key, False))
            self._bool_vars[key] = var
            tk.Checkbutton(oc, text=lbl, variable=var,
                           bg=C["bg1"], fg=C["text2"], selectcolor=C["bg3"],
                           activebackground=C["bg1"], font=(FM, 9), cursor="hand2").pack(anchor="w", pady=4)

        self._build_printer_panel(right)

        # ── PANNEAU SERVICE WINDOWS ──────────────────────────────────────
        self._build_service_panel(sf)

        save_row = tk.Frame(sf, bg=C["bg0"])
        save_row.pack(fill="x", padx=30, pady=(8, 16))
        sbtn(save_row, "  SAUVEGARDER ET APPLIQUER AU SERVICE",
              self._save_config, color=C["green"], padx=20, pady=12).pack(fill="x")

    def _build_printer_panel(self, parent):
        stitle(parent, "Imprimante & Bac")
        panel = tk.Frame(parent, bg=C["bg1"])
        panel.pack(fill="x", padx=14, pady=(0, 8))

        # Récap
        recap = tk.Frame(panel, bg=C["bg2"], padx=14, pady=10)
        recap.pack(fill="x")
        rl = tk.Frame(recap, bg=C["bg2"])
        rl.pack(side="left", fill="x", expand=True)
        tk.Label(rl, text="Configuration active", font=(FM, 7, "bold"),
                 fg=C["text3"], bg=C["bg2"]).pack(anchor="w")
        self._recap_printer = tk.Label(rl,
            text=self.config.get("printer_override") or "— Imprimante par defaut SAP —",
            font=(FM, 9, "bold"), fg=C["amber"], bg=C["bg2"])
        self._recap_printer.pack(anchor="w", pady=(2,0))
        self._recap_bin = tk.Label(rl,
            text=f"  Bac : {self.config.get('paper_source') or '— Bac par defaut —'}",
            font=(FM, 8), fg=C["text2"], bg=C["bg2"])
        self._recap_bin.pack(anchor="w")
        self._recap_dot = tk.Label(recap, text="●", font=("Arial", 18),
                                    fg=C["amber"], bg=C["bg2"])
        self._recap_dot.pack(side="right", padx=10)

        tk.Frame(panel, bg=C["border"], height=1).pack(fill="x")

        # Étape 1
        s1 = tk.Frame(panel, bg=C["bg1"], padx=14, pady=12)
        s1.pack(fill="x")
        h1 = tk.Frame(s1, bg=C["bg1"])
        h1.pack(fill="x", pady=(0, 8))
        tk.Label(h1, text="1", font=(FM, 9, "bold"), fg=C["bg1"], bg=C["amber"],
                 width=2, pady=1).pack(side="left")
        tk.Label(h1, text="  Choisir l'imprimante", font=(FM, 9, "bold"),
                 fg=C["text"], bg=C["bg1"]).pack(side="left")
        sbtn(h1, "↻ Detecter", self._detect_printers,
              color=C["cyan"], small=True, padx=10, pady=4).pack(side="right")

        pr_var = tk.StringVar(value=self.config.get("printer_override",""))
        self._cfg_vars["printer_override"] = pr_var
        self._printer_combo = ttk.Combobox(s1, textvariable=pr_var,
                                            font=(FM, 9), state="readonly", width=38)
        self._printer_combo.pack(fill="x")
        self._printer_combo.bind("<<ComboboxSelected>>", self._on_printer_selected)
        self._p_hint = tk.Label(s1, text="Cliquez Detecter pour lister les imprimantes.",
                                 font=(FM, 7), fg=C["text3"], bg=C["bg1"])
        self._p_hint.pack(anchor="w", pady=(4,0))

        tk.Frame(panel, bg=C["border"], height=1).pack(fill="x")

        # Étape 2
        s2 = tk.Frame(panel, bg=C["bg1"], padx=14, pady=12)
        s2.pack(fill="x")
        h2 = tk.Frame(s2, bg=C["bg1"])
        h2.pack(fill="x", pady=(0, 8))
        tk.Label(h2, text="2", font=(FM, 9, "bold"), fg=C["bg1"], bg=C["amber"],
                 width=2, pady=1).pack(side="left")
        tk.Label(h2, text="  Choisir le bac d'alimentation", font=(FM, 9, "bold"),
                 fg=C["text"], bg=C["bg1"]).pack(side="left")
        sbtn(h2, "↻ Charger bacs", self._detect_bins,
              color=C["amber"], small=True, padx=10, pady=4).pack(side="right")

        bin_var = tk.StringVar(value=self.config.get("paper_source",""))
        self._cfg_vars["paper_source"] = bin_var
        self._bin_combo = ttk.Combobox(s2, textvariable=bin_var,
                                        font=(FM, 9), state="readonly", width=38)
        self._bin_combo.pack(fill="x")
        self._bin_combo.bind("<<ComboboxSelected>>", self._on_bin_selected)
        self._b_hint = tk.Label(s2, text="Selectionnez d'abord une imprimante.",
                                 font=(FM, 7), fg=C["text3"], bg=C["bg1"])
        self._b_hint.pack(anchor="w", pady=(4,0))

        # Zone ID interne + override manuel
        id_frame = tk.Frame(s2, bg=C["bg2"], padx=10, pady=8)
        id_frame.pack(fill="x", pady=(8, 0))

        id_row1 = tk.Frame(id_frame, bg=C["bg2"])
        id_row1.pack(fill="x", pady=(0, 4))
        tk.Label(id_row1, text="ID pilote detecte :",
                 font=(FM, 7, "bold"), fg=C["text3"], bg=C["bg2"], width=18, anchor="w").pack(side="left")
        tk.Label(id_row1, textvariable=self._bin_id_var,
                 font=(FM, 8, "bold"), fg=C["cyan"], bg=C["bg2"]).pack(side="left")

        id_row2 = tk.Frame(id_frame, bg=C["bg2"])
        id_row2.pack(fill="x")
        tk.Label(id_row2, text="Override manuel :",
                 font=(FM, 7), fg=C["text3"], bg=C["bg2"], width=18, anchor="w").pack(side="left")
        self._bin_manual = tk.Entry(id_row2, bg=C["bg3"], fg=C["amber"],
                                     insertbackground=C["amber"], relief="flat",
                                     font=(FM, 8), width=20)
        self._bin_manual.pack(side="left")
        tk.Label(id_row2, text="  (si l'ID detecte ne fonctionne pas)",
                 font=(FM, 7), fg=C["text3"], bg=C["bg2"]).pack(side="left")

        diag_row = tk.Frame(s2, bg=C["bg1"])
        diag_row.pack(fill="x", pady=(6, 0))
        sbtn(diag_row, "⊕ Tester ce bac", self._test_bin_now,
              color=C["green"], small=True, padx=10, pady=4).pack(side="left", padx=(0, 6))
        sbtn(diag_row, "⚙ Diagnostic complet", self._run_diagnosis,
              color=C["text2"], small=True, padx=10, pady=4).pack(side="left")

        tk.Frame(panel, bg=C["border"], height=1).pack(fill="x")

        # Étape 3
        s3 = tk.Frame(panel, bg=C["bg1"], padx=14, pady=12)
        s3.pack(fill="x")
        h3 = tk.Frame(s3, bg=C["bg1"])
        h3.pack(fill="x", pady=(0, 8))
        tk.Label(h3, text="3", font=(FM, 9, "bold"), fg=C["bg1"], bg=C["amber"],
                 width=2, pady=1).pack(side="left")
        tk.Label(h3, text="  Valider et tester", font=(FM, 9, "bold"),
                 fg=C["text"], bg=C["bg1"]).pack(side="left")
        br3 = tk.Frame(s3, bg=C["bg1"])
        br3.pack(fill="x")
        sbtn(br3, "✓ Appliquer", self._apply_printer_config,
              color=C["green"], padx=14, pady=7).pack(side="left", padx=(0,8))
        sbtn(br3, "⊕ Page test", self._print_test_page,
              color=C["text2"], padx=14, pady=7).pack(side="left")

        if self.config.get("printer_override"):
            self._printer_combo["values"] = [self.config["printer_override"]]
            self._printer_combo.set(self.config["printer_override"])
        if self.config.get("paper_source"):
            self._bin_combo["values"] = [self.config["paper_source"]]
            self._bin_combo.set(self.config["paper_source"])
            self._b_hint.config(text=f"Bac memorise : {self.config['paper_source']}", fg=C["green"])

    def _detect_printers(self):
        from label_printer import list_printers, get_default_printer
        self._p_hint.config(text="Detection en cours...", fg=C["amber"])
        def _do():
            printers = list_printers()
            default  = get_default_printer()
            def _ui():
                if printers:
                    self._printer_combo.config(state="readonly")
                    self._printer_combo["values"] = printers
                    cur = self.config.get("printer_override","")
                    if cur and cur in printers:    self._printer_combo.set(cur)
                    elif default and default in printers: self._printer_combo.set(default)
                    else: self._printer_combo.set(printers[0])
                    self._p_hint.config(text=f"{len(printers)} imprimante(s). Selectionnez-en une.", fg=C["green"])
                    self._detect_bins()
                else:
                    self._p_hint.config(text="Aucune imprimante detectee.", fg=C["red"])
            self.root.after(0, _ui)
        threading.Thread(target=_do, daemon=True).start()

    def _on_printer_selected(self, event=None):
        self._bin_combo.set(""); self._bin_combo["values"] = []
        self._b_hint.config(text="Chargement des bacs...", fg=C["amber"])
        self._detect_bins()

    def _detect_bins(self):
        from label_printer import list_paper_sources
        printer = self._printer_combo.get().strip()
        if not printer:
            self._b_hint.config(text="Selectionnez d'abord une imprimante.", fg=C["text3"])
            return
        self._b_hint.config(text=f"Interrogation du pilote Toshiba...", fg=C["amber"])
        def _do():
            bins = list_paper_sources(printer)
            def _ui():
                if bins:
                    # bins est une liste de dicts {"id":..., "display":...}
                    self._bins_data = bins
                    display_names = [b["display"] for b in bins]
                    self._bin_combo.config(state="readonly")
                    self._bin_combo["values"] = display_names
                    # Pre-selectionner le bac sauvegarde
                    saved_id = self.config.get("paper_source", "")
                    selected = 0
                    for i, b in enumerate(bins):
                        if b["id"] == saved_id or b["name"] == saved_id:
                            selected = i
                            break
                    self._bin_combo.current(selected)
                    self._bin_id_var.set(bins[selected]["id"])
                    self._b_hint.config(
                        text=f"{len(bins)} bac(s) detecte(s). ID interne : {bins[selected]['id']}",
                        fg=C["green"])
                else:
                    self._b_hint.config(text="Aucun bac detecte.", fg=C["text3"])
            self.root.after(0, _ui)
        threading.Thread(target=_do, daemon=True).start()

    def _on_bin_selected(self, event=None):
        idx = self._bin_combo.current()
        if hasattr(self, "_bins_data") and self._bins_data and idx >= 0:
            bin_id = self._bins_data[idx]["id"]
            self._bin_id_var.set(bin_id)
            self._b_hint.config(
                text=f"ID interne envoye au pilote : '{bin_id}'",
                fg=C["cyan"])
        self._recap_printer.config(text=self._printer_combo.get() or "—")
        self._recap_bin.config(text=f"  Bac : {self._bin_id_var.get() or '—'}")

    def _get_effective_bin_id(self):
        """Retourne l'ID de bac effectif : override manuel > ID detecte."""
        manual = self._bin_manual.get().strip() if hasattr(self, "_bin_manual") else ""
        if manual:
            return manual
        return self._bin_id_var.get().strip()

    def _apply_printer_config(self):
        printer = self._printer_combo.get().strip()
        bin_id  = self._get_effective_bin_id()
        if not printer:
            messagebox.showwarning("LabelPro", "Selectionnez une imprimante.")
            return
        cfg_update = {"printer_override": printer, "paper_source": bin_id}
        self.config.update(cfg_update)
        self.client.send({"action": "save_config", "config": cfg_update})
        self._recap_printer.config(text=printer)
        self._recap_bin.config(text=f"  Bac : {bin_id or 'par defaut'}")
        self._recap_dot.config(fg=C["green"])
        self._b_hint.config(text=f"Bac memorise : ID='{bin_id or 'defaut'}'", fg=C["green"])
        messagebox.showinfo("LabelPro",
            f"Configuration sauvegardee !\n\nImprimante : {printer}\nID bac envoye au pilote : '{bin_id or 'defaut'}'")

    def _test_bin_now(self):
        """Imprime une page test avec le bac actuellement selectionne."""
        printer = self._printer_combo.get().strip()
        bin_id  = self._get_effective_bin_id()
        if not printer:
            messagebox.showwarning("LabelPro", "Selectionnez une imprimante.")
            return
        self._b_hint.config(text=f"Test en cours avec ID='{bin_id}'...", fg=C["amber"])
        from label_printer import print_pdf
        from label_generator import generate_labels_pdf
        from label_parser import LabelRecord
        r = LabelRecord()
        r.name = "TEST BAC"; r.name1 = f"ID pilote : {bin_id or 'defaut'}"
        r.street = f"Imprimante : {printer}"
        r.post_code = ""; r.city = ""
        r.libelle = f"TEST BAC — {bin_id or 'DEFAUT'}"
        r.num_cmd = "TEST"; r.code_article = "TEST"
        r.num_lot = "TEST"; r.num_palette = "1"; r.nb_palette = "1"
        r.peremption = "12/2099"; r.quantite = "1"; r.unit = "EA"; r.printer = printer
        import tempfile, os
        pdf = os.path.join(tempfile.gettempdir(), "labelpro_bintest.pdf")
        generate_labels_pdf([r], pdf)
        def _do():
            ok = print_pdf(pdf, printer_name=printer, paper_source=bin_id or None)
            def _ui():
                if ok:
                    self._b_hint.config(
                        text=f"Test envoye ! Verifiez que l'impression est sortie du bon bac.",
                        fg=C["green"])
                else:
                    self._b_hint.config(text="Echec impression — verifiez les logs.", fg=C["red"])
                try: os.remove(pdf)
                except: pass
            self.root.after(0, _ui)
        threading.Thread(target=_do, daemon=True).start()

    def _run_diagnosis(self):
        """Affiche un rapport complet sur les bacs disponibles."""
        from label_printer import diagnose_printer
        printer = self._printer_combo.get().strip()
        if not printer:
            messagebox.showwarning("LabelPro", "Selectionnez une imprimante.")
            return
        def _do():
            report = diagnose_printer(printer)
            def _ui():
                # Afficher dans une fenetre dédiée
                win = tk.Toplevel(self.root)
                win.title(f"Diagnostic — {printer}")
                win.geometry("680x480")
                win.configure(bg=C["bg0"])
                tk.Label(win, text=f"DIAGNOSTIC : {printer}",
                         font=(FM, 11, "bold"), fg=C["cyan"], bg=C["bg0"]).pack(pady=(12, 6))
                txt = scrolledtext.ScrolledText(win, bg=C["bg1"], fg=C["text"],
                                                 font=(FM, 8), relief="flat", padx=12, pady=8)
                txt.pack(fill="both", expand=True, padx=12, pady=(0, 8))
                txt.insert(tk.END, report)
                txt.insert(tk.END, "\n\n--- COMMENT UTILISER ---\n")
                txt.insert(tk.END, "1. Notez les IDs detectes dans [1], [2] ou [3]\n")
                txt.insert(tk.END, "2. Collez l'ID dans Override manuel dans l'interface\n")
                txt.insert(tk.END, "3. Cliquez Tester ce bac pour verifier\n")
                txt.insert(tk.END, "4. Une fois le bon bac trouve, cliquez Appliquer\n")
                txt.configure(state="disabled")
                tk.Button(win, text="Copier le rapport",
                          command=lambda: [win.clipboard_clear(),
                                           win.clipboard_append(report)],
                          bg=C["bg3"], fg=C["amber"], relief="flat",
                          font=(FM, 8), cursor="hand2", padx=10, pady=5).pack(pady=(0, 12))
            self.root.after(0, _ui)
        threading.Thread(target=_do, daemon=True).start()

    def _print_test_page(self):
        from label_printer import print_pdf
        from label_generator import generate_labels_pdf
        from label_parser import LabelRecord
        printer = self._printer_combo.get().strip()
        bac     = self._bin_combo.get().strip()
        if not printer:
            messagebox.showwarning("LabelPro", "Selectionnez une imprimante d'abord.")
            return
        r = LabelRecord()
        r.name = "TEST LABELPRO"; r.name1 = "Page de test impression"
        r.street = f"Bac teste : {bac or 'defaut'}"; r.post_code = "00000"; r.city = "TEST"
        r.libelle = "ETIQUETTE DE TEST — NE PAS EXPEDIER"
        r.num_cmd = "TEST-001"; r.code_article = "0000000"; r.num_lot = "TEST"
        r.num_palette = "1"; r.nb_palette = "1"; r.peremption = "12/2099"
        r.quantite = "1"; r.unit = "EA"; r.printer = printer
        import tempfile, os
        pdf = os.path.join(tempfile.gettempdir(), "labelpro_test.pdf")
        generate_labels_pdf([r], pdf)
        def _do():
            ok = print_pdf(pdf, printer_name=printer, paper_source=bac or None)
            def _ui():
                if ok: messagebox.showinfo("LabelPro", "Page test envoyee !")
                else:  messagebox.showerror("LabelPro", "Echec — verifiez les logs.")
                try: os.remove(pdf)
                except: pass
            self.root.after(0, _ui)
        threading.Thread(target=_do, daemon=True).start()

    def _browse(self, var):
        d = filedialog.askdirectory(initialdir=var.get() or "/")
        if d: var.set(d)

    def _save_config(self):
        cfg = {}
        for key, var in self._cfg_vars.items():
            cfg[key] = var.get()
        for key, var in self._bool_vars.items():
            cfg[key] = var.get()
        self.config.update(cfg)
        self.client.send({"action": "save_config", "config": cfg})
        self._watch_badge.config(text=f"  {cfg.get('watch_dir','—')}  ")
        messagebox.showinfo("LabelPro", "Configuration envoyee au service !")

    # ── Commandes vers le service ─────────────────────────────────────────────

    def _cmd_start(self):
        self.client.send({"action": "start"})

    def _cmd_stop(self):
        self.client.send({"action": "stop"})

    def _cmd_test(self):
        path = filedialog.askopenfilename(title="Fichier SAP",
                                           filetypes=[("Texte","*.txt"),("Tous","*.*")])
        if path:
            self.client.send({"action": "test_file", "path": path})

    # ── Events reçus du service ───────────────────────────────────────────────

    def _on_event(self, msg: dict):
        self.root.after(0, lambda: self._handle_event(msg))

    def _handle_event(self, msg: dict):
        t = msg.get("type")

        if t == "state":
            self._running_svc = msg.get("running", False)
            self._stats       = msg.get("stats", self._stats)
            self._update_svc_ui()
            self._refresh_stats_ui()
            if "history" in msg:
                self._populate_history(msg["history"])
            if msg.get("watch_dir"):
                self._watch_badge.config(text=f"  {msg['watch_dir']}  ")

        elif t == "status":
            self._running_svc = msg.get("running", False)
            self._update_svc_ui()
            if "stats" in msg:
                self._stats = msg["stats"]
                self._refresh_stats_ui()

        elif t == "log":
            self._append_log(msg.get("level","INFO"), msg.get("msg",""))

        elif t == "job":
            entry = msg.get("entry", {})
            ok    = entry.get("ok", True)
            tag   = "ok" if ok else "err"
            self.tree.insert("", 0, values=(
                entry.get("heure",""), entry.get("fichier",""),
                entry.get("palettes",""), entry.get("lots",""),
                "OK" if ok else "Erreur",
            ), tags=(tag,))
            ch = self.tree.get_children()
            if len(ch) > 100: self.tree.delete(ch[-1])
            if "stats" in msg:
                self._stats = msg["stats"]
                self._refresh_stats_ui()

        elif t == "pong":
            self._running_svc = msg.get("running", False)
            self._stats       = msg.get("stats", self._stats)
            uptime = msg.get("uptime","")
            self._uptime_lbl.config(text=f"  Uptime {uptime}" if uptime else "")
            self._update_svc_ui()

    def _on_connect(self):
        self._connected = True
        self.root.after(0, self._update_conn_ui)

    def _on_disconnect(self):
        self._connected    = False
        self._running_svc  = False
        self.root.after(0, self._update_conn_ui)

    # ── Mise à jour UI ────────────────────────────────────────────────────────

    def _update_conn_ui(self):
        if self._connected:
            self._conn_dot.config(fg=C["green"])
            self._conn_lbl.config(text="  Service connecte", fg=C["green"])
        else:
            self._conn_dot.config(fg=C["red"])
            self._conn_lbl.config(text="  Reconnexion...", fg=C["amber"])
            self._svc_dot.config(fg=C["text3"])
            self._svc_lbl.config(text="  Surveillance inactive", fg=C["text3"])
        self._update_svc_ui()

    def _update_svc_ui(self):
        if not self._connected:
            self._svc_status_icon.config(fg=C["red"])
            self._svc_status_title.config(text="Service non connecte", fg=C["text3"])
            self._svc_status_sub.config(text="Verifiez que le service est demarre.")
            self.btn_start.config(state="disabled", fg=C["text3"])
            self.btn_stop.config(state="disabled",  fg=C["text3"])
            return
        if self._running_svc:
            self._svc_dot.config(fg=C["green"])
            self._svc_lbl.config(text="  Surveillance active", fg=C["green"])
            self._svc_status_icon.config(fg=C["green"])
            self._svc_status_title.config(text="Service actif — surveillance en cours", fg=C["green"])
            self._svc_status_sub.config(text=f"Dossier : {self.config.get('watch_dir','—')}")
            self.btn_start.config(state="disabled", fg=C["text3"])
            self.btn_stop.config(state="normal",    fg=C["red"])
        else:
            self._svc_dot.config(fg=C["amber"])
            self._svc_lbl.config(text="  Service pret", fg=C["amber"])
            self._svc_status_icon.config(fg=C["amber"])
            self._svc_status_title.config(text="Service pret — surveillance inactive", fg=C["amber"])
            self._svc_status_sub.config(text="Cliquez DEMARRER pour lancer la surveillance.")
            self.btn_start.config(state="normal",    fg=C["green"])
            self.btn_stop.config(state="disabled",   fg=C["text3"])

    def _refresh_stats_ui(self):
        self._stat_w["processed"].config(text=str(self._stats.get("processed",0)))
        self._stat_w["labels"].config(text=str(self._stats.get("labels",0)))
        e = self._stats.get("errors",0)
        self._stat_w["errors"].config(text=str(e), fg=C["red"] if e else C["text3"])

    def _append_log(self, level: str, msg: str):
        ts  = datetime.now().strftime("%H:%M:%S")
        tag = level if level in ("INFO","WARN","ERROR","DEBUG") else "INFO"
        self.log_area.configure(state="normal")
        self.log_area.insert(tk.END, f" {ts} ", "ts")
        self.log_area.insert(tk.END, f"{level:<8}", tag)
        self.log_area.insert(tk.END, f"{msg}\n", tag)
        self.log_area.configure(state="disabled")
        self.log_area.see(tk.END)

    def _clear_logs(self):
        self.log_area.configure(state="normal")
        self.log_area.delete("1.0", tk.END)
        self.log_area.configure(state="disabled")

    def _tick_uptime(self):
        if self._connected:
            self.client.send({"action": "ping"})
        self.root.after(5000, self._tick_uptime)

    def _build_service_panel(self, parent):
        """Panneau de gestion du service Windows integre dans la config."""
        import platform
        stitle(parent, "Service Windows", color=C["cyan"])

        panel = tk.Frame(parent, bg=C["bg1"], padx=0, pady=0)
        panel.pack(fill="x", padx=30, pady=(0, 8))

        # Barre top coloree
        tk.Frame(panel, bg=C["cyan"], height=2).pack(fill="x")

        inner = tk.Frame(panel, bg=C["bg1"], padx=16, pady=14)
        inner.pack(fill="x")

        # Status row
        status_row = tk.Frame(inner, bg=C["bg1"])
        status_row.pack(fill="x", pady=(0, 12))

        self._svc_mgr_dot = tk.Label(status_row, text="●",
            font=("Arial", 14), fg=C["text3"], bg=C["bg1"])
        self._svc_mgr_dot.pack(side="left")

        svc_txt = tk.Frame(status_row, bg=C["bg1"])
        svc_txt.pack(side="left", padx=(8, 0))
        self._svc_mgr_title = tk.Label(svc_txt, text="Verification en cours...",
            font=(FM, 9, "bold"), fg=C["text"], bg=C["bg1"])
        self._svc_mgr_title.pack(anchor="w")
        self._svc_mgr_sub = tk.Label(svc_txt,
            text="Le service tourne en arriere-plan meme session verrouillee.",
            font=(FM, 7), fg=C["text3"], bg=C["bg1"])
        self._svc_mgr_sub.pack(anchor="w")

        sbtn(status_row, "↻", self._refresh_service_status,
              color=C["cyan"], small=True, padx=8, pady=4).pack(side="right")

        tk.Frame(inner, bg=C["border"], height=1).pack(fill="x", pady=(0, 10))

        # Boutons d'action
        btn_row = tk.Frame(inner, bg=C["bg1"])
        btn_row.pack(fill="x", pady=(0, 6))

        self._btn_svc_install = sbtn(btn_row, "Installer service",
            self._svc_install, color=C["cyan"], padx=12, pady=7)
        self._btn_svc_install.pack(side="left", padx=(0, 6))

        self._btn_svc_start = sbtn(btn_row, "Demarrer",
            self._svc_start, color=C["green"], padx=12, pady=7)
        self._btn_svc_start.pack(side="left", padx=(0, 6))

        self._btn_svc_stop = sbtn(btn_row, "Arreter",
            self._svc_stop, color=C["red"], padx=12, pady=7)
        self._btn_svc_stop.pack(side="left", padx=(0, 6))

        self._btn_svc_remove = sbtn(btn_row, "Desinstaller",
            self._svc_remove, color=C["text3"], padx=12, pady=7, small=True)
        self._btn_svc_remove.pack(side="left")

        # Info
        info = tk.Label(inner,
            text="Necessite d'etre execute en tant qu'Administrateur pour installer/desinstaller.",
            font=(FM, 7), fg=C["amber_dim"], bg=C["bg1"])
        info.pack(anchor="w", pady=(6, 0))

        # Log service
        self._svc_log = tk.Text(inner, height=3, bg=C["bg3"], fg=C["text2"],
                                 font=(FM, 7), relief="flat", state="disabled",
                                 insertbackground=C["text"])
        self._svc_log.pack(fill="x", pady=(8, 0))

        # Charger le statut au demarrage
        self.root.after(500, self._refresh_service_status)

    def _svc_log_append(self, msg, color=None):
        self._svc_log.configure(state="normal")
        self._svc_log.insert(tk.END, msg + "\n")
        self._svc_log.configure(state="disabled")
        self._svc_log.see(tk.END)

    def _refresh_service_status(self):
        from windows_service import service_status
        def _do():
            status = service_status()
            def _ui():
                colors = {
                    "RUNNING":       (C["green"],  "En cours d'execution",
                                      "Le service tourne H24. Session verrouillee = OK."),
                    "STOPPED":       (C["amber"],  "Installe mais arrete",
                                      "Cliquez Demarrer pour lancer la surveillance."),
                    "NOT_INSTALLED": (C["text3"],  "Non installe",
                                      "Cliquez Installer pour creer le service Windows."),
                    "UNKNOWN":       (C["text3"],  "Etat inconnu", ""),
                }
                col, title, sub = colors.get(status, colors["UNKNOWN"])
                self._svc_mgr_dot.config(fg=col)
                self._svc_mgr_title.config(text=title, fg=col)
                self._svc_mgr_sub.config(text=sub)

                installed = status in ("RUNNING", "STOPPED")
                running   = status == "RUNNING"
                self._btn_svc_install.config(state="disabled" if installed else "normal",
                                              fg=C["text3"] if installed else C["cyan"])
                self._btn_svc_start.config(  state="disabled" if running  else ("normal" if installed else "disabled"),
                                              fg=C["text3"] if (running or not installed) else C["green"])
                self._btn_svc_stop.config(   state="normal"   if running  else "disabled",
                                              fg=C["red"]   if running    else C["text3"])
                self._btn_svc_remove.config( state="normal" if installed else "disabled",
                                              fg=C["text3"])
            self.root.after(0, _ui)
        threading.Thread(target=_do, daemon=True).start()

    def _svc_install(self):
        from windows_service import cmd_install
        self._svc_log_append("Installation en cours...")
        def _do():
            try:
                ok = cmd_install()
                msg = "Service installe !" if ok else "Echec installation — lancez en admin."
            except Exception as e:
                msg = f"Erreur : {e}"
                ok  = False
            def _ui():
                self._svc_log_append(msg, C["green"] if ok else C["red"])
                self._refresh_service_status()
            self.root.after(0, _ui)
        threading.Thread(target=_do, daemon=True).start()

    def _svc_start(self):
        from windows_service import cmd_start
        self._svc_log_append("Demarrage du service...")
        def _do():
            ok  = cmd_start()
            msg = "Service demarre !" if ok else "Echec demarrage."
            def _ui():
                self._svc_log_append(msg)
                self.root.after(1500, self._refresh_service_status)
            self.root.after(0, _ui)
        threading.Thread(target=_do, daemon=True).start()

    def _svc_stop(self):
        from windows_service import cmd_stop
        self._svc_log_append("Arret du service...")
        def _do():
            ok  = cmd_stop()
            msg = "Service arrete." if ok else "Echec arret."
            def _ui():
                self._svc_log_append(msg)
                self.root.after(1500, self._refresh_service_status)
            self.root.after(0, _ui)
        threading.Thread(target=_do, daemon=True).start()

    def _svc_remove(self):
        if not messagebox.askyesno("LabelPro", "Desinstaller le service Windows ?"):
            return
        from windows_service import cmd_remove
        self._svc_log_append("Desinstallation...")
        def _do():
            ok  = cmd_remove()
            msg = "Service desinstalle." if ok else "Echec desinstallation."
            def _ui():
                self._svc_log_append(msg)
                self._refresh_service_status()
            self.root.after(0, _ui)
        threading.Thread(target=_do, daemon=True).start()

    def on_close(self):
        self.client.stop()
        self.root.destroy()


# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    root = tk.Tk()
    app  = LabelProUI(root)
    root.protocol("WM_DELETE_WINDOW", app.on_close)
    root.mainloop()
