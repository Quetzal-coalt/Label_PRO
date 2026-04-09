"""
LabelPro - Gestionnaire de service Windows
Utilise sc.exe natif (dispo sur tous les Windows) ou NSSM si present.
"""

import subprocess
import os
import sys
import time

BASE_DIR        = os.path.dirname(os.path.abspath(__file__))
SERVICE_NAME    = "LabelProSvc"
SERVICE_DISPLAY = "LabelPro SAP Print Service"
SERVICE_DESC    = "Surveillance dossier SAP, generation PDF et impression etiquettes."


def get_python():
    """Trouve le bon executable Python (py.exe en priorite)."""
    for exe in ["py", "python", sys.executable]:
        try:
            r = subprocess.run([exe, "--version"], capture_output=True, timeout=5)
            if r.returncode == 0:
                # Resoudre le chemin complet
                which = subprocess.run(
                    ["where", exe] if os.name == "nt" else ["which", exe],
                    capture_output=True, text=True
                )
                paths = [l.strip() for l in which.stdout.splitlines() if l.strip()]
                # Ignorer wapt et autres Python embarques
                for p in paths:
                    if "wapt" not in p.lower() and os.path.exists(p):
                        return p
        except Exception:
            pass
    return sys.executable


def find_nssm():
    """Cherche NSSM dans le repertoire courant ou dans PATH."""
    candidates = [
        os.path.join(BASE_DIR, "nssm.exe"),
        os.path.join(BASE_DIR, "tools", "nssm.exe"),
        "nssm",
    ]
    for c in candidates:
        try:
            r = subprocess.run([c, "version"], capture_output=True, timeout=5)
            if r.returncode == 0:
                return c
        except Exception:
            pass
    return None


def service_status():
    """Retourne 'RUNNING', 'STOPPED', 'NOT_INSTALLED' ou 'UNKNOWN'."""
    r = subprocess.run(
        ["sc", "query", SERVICE_NAME],
        capture_output=True, text=True
    )
    if "1060" in r.stderr or "does not exist" in r.stdout.lower():
        return "NOT_INSTALLED"
    if "RUNNING" in r.stdout:
        return "RUNNING"
    if "STOPPED" in r.stdout:
        return "STOPPED"
    if r.returncode != 0:
        return "NOT_INSTALLED"
    return "UNKNOWN"


def install_with_nssm(nssm):
    python_exe = get_python()
    core_script = os.path.join(BASE_DIR, "service_core.py")

    cmds = [
        [nssm, "install",    SERVICE_NAME, python_exe, f'"{core_script}"'],
        [nssm, "set",        SERVICE_NAME, "DisplayName",  SERVICE_DISPLAY],
        [nssm, "set",        SERVICE_NAME, "Description",  SERVICE_DESC],
        [nssm, "set",        SERVICE_NAME, "AppDirectory", BASE_DIR],
        [nssm, "set",        SERVICE_NAME, "Start",        "SERVICE_AUTO_START"],
        [nssm, "set",        SERVICE_NAME, "AppStdout",    os.path.join(BASE_DIR, "labelpro.log")],
        [nssm, "set",        SERVICE_NAME, "AppStderr",    os.path.join(BASE_DIR, "labelpro.log")],
        [nssm, "set",        SERVICE_NAME, "AppRestartDelay", "3000"],
    ]
    for cmd in cmds:
        r = subprocess.run(cmd, capture_output=True, text=True)
        if r.returncode not in (0, 1):  # 1 = deja defini, OK
            print(f"  Warn: {' '.join(cmd)} -> {r.stderr.strip()}")

    print(f"Service installe via NSSM : {SERVICE_DISPLAY}")
    return True


def install_with_sc():
    """Installation via sc.exe natif Windows."""
    python_exe = get_python()
    core_script = os.path.join(BASE_DIR, "service_core.py")
    binpath = f'"{python_exe}" "{core_script}"'

    # Supprimer si existant
    subprocess.run(["sc", "stop",   SERVICE_NAME], capture_output=True)
    time.sleep(1)
    subprocess.run(["sc", "delete", SERVICE_NAME], capture_output=True)
    time.sleep(1)

    r = subprocess.run(
        ["sc", "create", SERVICE_NAME,
         f"binPath={binpath}",
         f"DisplayName={SERVICE_DISPLAY}",
         "start=auto",
         "type=own"],
        capture_output=True, text=True
    )

    if r.returncode == 0:
        # Ajouter la description
        subprocess.run(["sc", "description", SERVICE_NAME, SERVICE_DESC], capture_output=True)
        # Configurer le repertoire de travail via le registre
        _set_registry_appdir()
        print(f"Service installe via sc.exe : {SERVICE_DISPLAY}")
        return True
    else:
        print(f"Echec sc.exe : {r.stderr.strip()}")
        return False


def _set_registry_appdir():
    """Configure le repertoire de travail du service dans le registre."""
    try:
        import winreg
        key_path = rf"SYSTEM\CurrentControlSet\Services\{SERVICE_NAME}"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key_path, 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, "AppDirectory", 0, winreg.REG_SZ, BASE_DIR)
    except Exception:
        pass  # Non critique


def cmd_install():
    nssm = find_nssm()
    if nssm:
        print(f"NSSM trouve : {nssm}")
        return install_with_nssm(nssm)
    else:
        print("NSSM non trouve, installation via sc.exe...")
        print("(Pour un service plus robuste, copiez nssm.exe dans le dossier LabelPro)")
        return install_with_sc()


def cmd_start():
    r = subprocess.run(["sc", "start", SERVICE_NAME], capture_output=True, text=True)
    if r.returncode == 0 or "1056" in r.stderr:  # 1056 = deja demarre
        print("Service demarre.")
        return True
    print(f"Erreur demarrage : {r.stderr.strip() or r.stdout.strip()}")
    return False


def cmd_stop():
    r = subprocess.run(["sc", "stop", SERVICE_NAME], capture_output=True, text=True)
    print(r.stdout.strip() or r.stderr.strip())
    return r.returncode == 0


def cmd_remove():
    subprocess.run(["sc", "stop",   SERVICE_NAME], capture_output=True)
    time.sleep(2)
    r = subprocess.run(["sc", "delete", SERVICE_NAME], capture_output=True, text=True)
    if r.returncode == 0:
        print("Service desinstalle.")
        return True
    print(f"Erreur : {r.stderr.strip()}")
    return False


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(f"Usage: python {os.path.basename(__file__)} [install|start|stop|remove|status]")
        sys.exit(0)

    cmd = sys.argv[1].lower()
    if   cmd == "install": cmd_install()
    elif cmd == "start":   cmd_start()
    elif cmd == "stop":    cmd_stop()
    elif cmd == "remove":  cmd_remove()
    elif cmd == "status":  print(f"Status : {service_status()}")
    else: print(f"Commande inconnue : {cmd}")
