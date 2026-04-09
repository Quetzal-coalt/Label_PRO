"""
LabelPro - Outil de recherche du bon identifiant de bac
Lance : py find_tray.py "\\\\serveur\\imprimante" "Bac 1"
"""
import subprocess, os, sys, tempfile, time

def run_ps(script, env_vars=None, timeout=30):
    env = os.environ.copy()
    if env_vars:
        for k, v in env_vars.items():
            env[k] = v or ""
    f = tempfile.NamedTemporaryFile(suffix=".ps1", mode="w", encoding="utf-8", delete=False)
    try:
        f.write(script)
        f.close()
        return subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive",
             "-ExecutionPolicy", "Bypass", "-File", f.name],
            capture_output=True, text=True, timeout=timeout, env=env
        )
    finally:
        try: os.unlink(f.name)
        except: pass

# Tous les identifiants connus pour les pilotes Toshiba / PCL
TOSHIBA_TRAY_IDS = [
    # Noms SumatraPDF standard
    "AutoSelect",
    "Auto",
    "Upper",
    "Lower",
    "Middle",
    "Manual",
    "Envelope",
    "EnvelopeManual",
    "LargeCapacity",
    "Cassette",
    "FormSource",
    # Noms Toshiba specifiques
    "Tray1",
    "Tray2",
    "Tray3",
    "Tray4",
    "Tray5",
    "Bypass",
    "MultiPurpose",
    "MP",
    "LCT",
    # Codes numeriques DMBIN (standard Windows)
    "1",   # DMBIN_UPPER / DMBIN_AUTO
    "2",   # DMBIN_LOWER
    "3",   # DMBIN_MIDDLE
    "4",   # DMBIN_MANUAL
    "5",   # DMBIN_ENVELOPE
    "6",   # DMBIN_ENVMANUAL
    "7",   # DMBIN_AUTO
    "8",   # DMBIN_TRACTOR
    "9",   # DMBIN_SMALLFMT
    "10",  # DMBIN_LARGEFMT
    "11",  # DMBIN_LARGECAPACITY
    "14",  # DMBIN_CASSETTE
    "15",  # DMBIN_FORMSOURCE
    "257", # Toshiba Tray1
    "258", # Toshiba Tray2
    "259", # Toshiba Tray3
    "260", # Toshiba Tray4
    "261", # Toshiba LCT
    "262", # Toshiba Bypass/MP
]

def get_all_dotnet_bins(printer_name):
    script = r"""
Add-Type -AssemblyName System.Drawing
$pd = New-Object System.Drawing.Printing.PrintDocument
$pd.PrinterSettings.PrinterName = $env:LP_PRINTER
foreach ($src in $pd.PrinterSettings.PaperSources) {
    Write-Output "$($src.Kind)|$($src.SourceName)"
}
"""
    r = run_ps(script, {"LP_PRINTER": printer_name})
    bins = {}
    for line in r.stdout.splitlines():
        line = line.strip()
        if "|" in line:
            kind, name = line.split("|", 1)
            bins[name.strip()] = kind.strip()
    return bins

def test_tray_sumatra(sumatra_exe, pdf_path, printer_name, tray_id):
    cmd = [sumatra_exe, "-silent", "-print-to", printer_name,
           "-print-settings", f"bin={tray_id}", pdf_path]
    r = subprocess.run(cmd, capture_output=True, timeout=30)
    return r.returncode == 0

def find_sumatra():
    for p in [r"C:\Program Files\SumatraPDF\SumatraPDF.exe",
              r"C:\Program Files (x86)\SumatraPDF\SumatraPDF.exe"]:
        if os.path.exists(p): return p
    return None

def create_test_pdf():
    from label_generator import generate_labels_pdf
    from label_parser import LabelRecord
    r = LabelRecord()
    r.name = "TEST BAC"; r.name1 = "LabelPro Tray Finder"
    r.street = "Si cette page est sortie du bon bac, notez l ID"
    r.post_code = ""; r.city = ""
    r.libelle = "TEST IDENTIFICATION BAC"
    r.num_cmd = "FINDTRAY"; r.code_article = "TEST"
    r.num_lot = "TEST"; r.num_palette = "1"; r.nb_palette = "1"
    r.peremption = "12/2099"; r.quantite = "1"; r.unit = "EA"; r.printer = ""
    pdf = os.path.join(tempfile.gettempdir(), "labelpro_findtray.pdf")
    generate_labels_pdf([r], pdf)
    return pdf

def main():
    if len(sys.argv) < 2:
        print("Usage: py find_tray.py \"NOM_IMPRIMANTE\"")
        print("Exemple: py find_tray.py \"\\\\\\\\serveur\\\\imprimante\"")
        sys.exit(1)

    printer = sys.argv[1]
    print(f"\n{'='*60}")
    print(f"RECHERCHE DE BAC — {printer}")
    print(f"{'='*60}\n")

    # 1. Afficher tous les bacs .NET
    print("[1] Bacs detectes par .NET (ce que Windows affiche) :")
    dotnet_bins = get_all_dotnet_bins(printer)
    for name, kind in dotnet_bins.items():
        print(f"    Kind={kind:3}  Nom='{name}'")

    # 2. Tester SumatraPDF si disponible
    sumatra = find_sumatra()
    if not sumatra:
        print("\nSumatraPDF non trouve.")
        print("Installez SumatraPDF puis relancez.")
        sys.exit(1)

    print(f"\n[2] SumatraPDF trouve : {sumatra}")

    # 3. Créer un PDF test
    try:
        pdf = create_test_pdf()
        print(f"    PDF test cree : {pdf}")
    except Exception as e:
        pdf = None
        print(f"    Impossible de creer le PDF test : {e}")
        sys.exit(1)

    # 4. Tester chaque ID
    print(f"\n[3] Test des {len(TOSHIBA_TRAY_IDS)} identifiants connus :")
    print("    Regardez quelle impression sort du bac souhaite.\n")
    
    print("    Appuyez sur ENTREE pour tester chaque ID un par un.")
    print("    Tapez 'skip' pour passer, 'stop' pour arreter.\n")

    working_ids = []

    for tray_id in TOSHIBA_TRAY_IDS:
        user = input(f"    Tester ID='{tray_id}' ? [ENTREE/skip/stop] : ").strip().lower()
        if user == "stop":
            break
        if user == "skip":
            continue
        
        ok = test_tray_sumatra(sumatra, pdf, printer, tray_id)
        if ok:
            print(f"      -> SumatraPDF a accepte l'ID '{tray_id}'")
            confirm = input(f"      -> Est sorti du BON bac ? [o/n] : ").strip().lower()
            if confirm in ("o", "oui", "y", "yes"):
                working_ids.append(tray_id)
                print(f"      ✓ ID CONFIRME : '{tray_id}'")
        else:
            print(f"      -> SumatraPDF a refuse l'ID '{tray_id}' (code non reconnu)")

    # Résumé
    print(f"\n{'='*60}")
    print("RESULTATS")
    print(f"{'='*60}")
    if working_ids:
        print(f"\n IDs qui fonctionnent pour ce bac :")
        for wid in working_ids:
            print(f"    -> '{wid}'")
        print(f"\n Utilisez '{working_ids[0]}' dans LabelPro > CONFIG > Override manuel")
    else:
        print("\n Aucun ID confirme.")
        print(" Essayez de configurer via les preferences d'impression Windows :")
        print(f"    rundll32 printui.dll,PrintUIEntry /e /n \"{printer}\"")

    try: os.remove(pdf)
    except: pass

if __name__ == "__main__":
    main()
