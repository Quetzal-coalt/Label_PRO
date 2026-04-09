"""
LabelPro - Module impression Windows
Solution definitive pour Toshiba e-STUDIO sur imprimante reseau.

Approche : Set-PrinterProperty avec les vraies cles du pilote Toshiba,
puis impression via SumatraPDF ou ShellExecute.
"""

import subprocess
import os
import logging
import tempfile

logger = logging.getLogger(__name__)

# Nom court de l'imprimante (sans le serveur) pour Set-PrinterProperty
# Ex: "\\FR-GAISPRIP001\FR-GAIPM20009" -> ComputerName="FR-GAISPRIP001", PrinterName="FR-GAIPM20009"

# Mapping bacs affiches -> valeur cle pilote Toshiba
# Source: Get-PrinterProperty sur FR-GAIPM20009
# Bacs installes : Tray1 (=Bac 1), MPFeeder (=Disp. alim. polyvalent), Manual, ManualEnv
TOSHIBA_TRAY_VALUES = {
    # Nom affiche (minuscules)         : valeur Set-PrinterProperty
    "bac 1":                            "Tray1",
    "tray1":                            "Tray1",
    "sélection automatique":            "AutoSelect",
    "selection automatique":            "AutoSelect",
    "utiliser param. imprim.":          "AutoSelect",
    "utiliser param imprim":            "AutoSelect",
    "autoselect":                       "AutoSelect",
    "auto":                             "AutoSelect",
    "disp. alim. polyvalent":           "MPFeeder",
    "disp alim polyvalent":             "MPFeeder",
    "mpfeeder":                         "MPFeeder",
    "bypass":                           "MPFeeder",
    "multipur":                         "MPFeeder",
    "papier manuel":                    "Manual",
    "manual":                           "Manual",
    "manuel enveloppe":                 "ManualEnv",
    "manualenv":                        "ManualEnv",
}

# Cle pilote Toshiba pour le bac d'alimentation
# Decouverte via Get-PrinterProperty — le pilote Toshiba utilise "InputSlot"
TOSHIBA_INPUTSLOT_KEY = "InputSlot"


def print_pdf(pdf_path, printer_name=None, paper_source=None):
    """
    Imprime un PDF sur la Toshiba e-STUDIO.
    Strategie :
      1. Set-PrinterProperty pour fixer le bac via le pilote
      2. SumatraPDF pour imprimer silencieusement
      3. Fallback ShellExecute si SumatraPDF echoue
    """
    if not os.path.exists(pdf_path):
        logger.error(f"PDF introuvable : {pdf_path}")
        return False

    # Resoudre l'ID interne du bac
    tray_value = _resolve_tray(paper_source) if paper_source else None
    logger.info(
        f"Impression -> printer='{printer_name or 'defaut'}' "
        f"bac='{paper_source}' -> valeur_pilote='{tray_value or 'defaut'}'"
    )

    # Etape 1 : Configurer le bac via Set-PrinterProperty (methode la plus fiable)
    if printer_name and tray_value:
        _set_tray_via_property(printer_name, tray_value)

    # Etape 2 : Imprimer
    sumatra = _find_sumatra()
    if sumatra:
        # SumatraPDF sans specifier le bac (deja configure via Set-PrinterProperty)
        ok = _sumatra_print(sumatra, pdf_path, printer_name)
        if ok:
            return True
        logger.warning("SumatraPDF echoue, fallback ShellExecute")

    return _shellexec_print(pdf_path, printer_name)


def _resolve_tray(paper_source):
    """Convertit le nom affiche en valeur pilote Toshiba."""
    if not paper_source:
        return None
    normalized = paper_source.lower().strip()
    # Cherche dans le mapping
    for key, val in TOSHIBA_TRAY_VALUES.items():
        if key == normalized or key in normalized or normalized in key:
            logger.debug(f"Bac resolu : '{paper_source}' -> '{val}'")
            return val
    # Si deja une valeur pilote valide, retourner tel quel
    valid_values = set(TOSHIBA_TRAY_VALUES.values())
    if paper_source in valid_values:
        return paper_source
    logger.debug(f"Bac non resolu : '{paper_source}', utilise tel quel")
    return paper_source


def _set_tray_via_property(printer_name, tray_value):
    """
    Configure le bac via Set-PrinterProperty.
    C'est la methode native du pilote Toshiba — 100% fiable.
    Gere les imprimantes reseau (\\serveur\imprimante).
    """
    # Separer serveur et nom d'imprimante pour les imprimantes reseau
    computer_name, short_name = _split_printer_name(printer_name)

    if computer_name:
        # Imprimante reseau : utiliser -ComputerName
        script = r"""
$computerName = $env:LP_COMPUTER
$printerName  = $env:LP_PRINTER_SHORT
$trayValue    = $env:LP_TRAY

try {
    Set-PrinterProperty -ComputerName $computerName -PrinterName $printerName `
        -PropertyName "InputSlot" -Type String -Value $trayValue -ErrorAction Stop
    Write-Output "OK:InputSlot=$trayValue"
} catch {
    # Essai avec la cle alternative
    try {
        Set-PrinterProperty -ComputerName $computerName -PrinterName $printerName `
            -PropertyName "PageInputBin" -Type String -Value $trayValue -ErrorAction Stop
        Write-Output "OK:PageInputBin=$trayValue"
    } catch {
        Write-Output "WARN:$_"
    }
}
"""
        env = {"LP_COMPUTER": computer_name,
               "LP_PRINTER_SHORT": short_name,
               "LP_TRAY": tray_value}
    else:
        # Imprimante locale
        script = r"""
$printerName = $env:LP_PRINTER
$trayValue   = $env:LP_TRAY

try {
    Set-PrinterProperty -PrinterName $printerName `
        -PropertyName "InputSlot" -Type String -Value $trayValue -ErrorAction Stop
    Write-Output "OK:InputSlot=$trayValue"
} catch {
    try {
        Set-PrinterProperty -PrinterName $printerName `
            -PropertyName "PageInputBin" -Type String -Value $trayValue -ErrorAction Stop
        Write-Output "OK:PageInputBin=$trayValue"
    } catch {
        Write-Output "WARN:$_"
    }
}
"""
        env = {"LP_PRINTER": printer_name, "LP_TRAY": tray_value}

    try:
        r = _run_ps(script, env, timeout=15)
        out = r.stdout.strip()
        if out.startswith("OK:"):
            logger.info(f"Bac configure via Set-PrinterProperty : {out}")
        else:
            logger.warning(f"Set-PrinterProperty : {out}")
    except Exception as e:
        logger.warning(f"Set-PrinterProperty exception : {e}")


def _split_printer_name(printer_name):
    """
    Separe '\\serveur\imprimante' en ('serveur', 'imprimante').
    Retourne ('', printer_name) si c'est une imprimante locale.
    """
    if not printer_name:
        return "", ""
    # Nettoyer les backslashes en debut
    cleaned = printer_name.lstrip("\\").lstrip("/")
    if "\\" in cleaned:
        parts = cleaned.split("\\", 1)
        return parts[0], parts[1]
    elif "/" in cleaned:
        parts = cleaned.split("/", 1)
        return parts[0], parts[1]
    return "", printer_name


def _sumatra_print(exe, pdf_path, printer_name=None):
    """Impression via SumatraPDF — sans specifier le bac (deja fait via Set-PrinterProperty)."""
    cmd = [exe, "-silent"]
    if printer_name:
        cmd += ["-print-to", printer_name]
    else:
        cmd += ["-print-to-default"]
    cmd.append(pdf_path)
    try:
        r = subprocess.run(cmd, timeout=60, capture_output=True)
        if r.returncode == 0:
            logger.info("SumatraPDF : impression OK")
            return True
        err = r.stderr.decode(errors="replace").strip()
        logger.warning(f"SumatraPDF echec (code {r.returncode}) : {err}")
        return False
    except Exception as e:
        logger.warning(f"SumatraPDF exception : {e}")
        return False


def _shellexec_print(pdf_path, printer_name=None):
    """Fallback : ShellExecute print."""
    try:
        if printer_name:
            script = r"""
$psi = New-Object System.Diagnostics.ProcessStartInfo
$psi.FileName        = $env:LP_PDF
$psi.Verb            = "printto"
$psi.Arguments       = $env:LP_PRINTER
$psi.WindowStyle     = [System.Diagnostics.ProcessWindowStyle]::Hidden
$psi.UseShellExecute = $true
$proc = [System.Diagnostics.Process]::Start($psi)
if ($proc) { Start-Sleep -Seconds 5; try { $proc.CloseMainWindow() } catch {} }
Write-Output "OK"
"""
            r = _run_ps(script, {"LP_PDF": pdf_path, "LP_PRINTER": printer_name}, timeout=20)
            if r and "OK" in r.stdout:
                logger.info("ShellExecute printto : OK")
                return True
        os.startfile(pdf_path, "print")
        logger.info("ShellExecute print : OK")
        return True
    except Exception as e:
        logger.error(f"ShellExecute echec : {e}")
        return False


# ══════════════════════════════════════════════════════════════════════════════
#  LISTING IMPRIMANTES & BACS
# ══════════════════════════════════════════════════════════════════════════════

def list_printers():
    """Liste les imprimantes Windows."""
    script = r"""
$default = ""
try {
    $d = Get-WmiObject Win32_Printer -EA SilentlyContinue |
         Where-Object { $_.Default } | Select-Object -First 1
    if ($d) { $default = $d.Name }
} catch {}
$all = @()
try { $all = Get-Printer -EA SilentlyContinue | Select-Object -ExpandProperty Name } catch {
    try { $all = Get-WmiObject Win32_Printer -EA SilentlyContinue |
                 Select-Object -ExpandProperty Name } catch {}
}
$result = @()
if ($default) { $result += $default }
$all | Where-Object { $_ -and $_ -ne $default } | Sort-Object | ForEach-Object { $result += $_ }
$result | Where-Object { $_ } | ForEach-Object { Write-Output $_ }
"""
    try:
        r = _run_ps(script, timeout=15)
        return [l.strip() for l in r.stdout.splitlines() if l.strip()]
    except Exception as e:
        logger.warning(f"list_printers : {e}")
        return []


def list_paper_sources(printer_name):
    """
    Retourne les bacs disponibles pour la Toshiba.
    Utilise .NET PrinterSettings pour les noms affiches.
    Ajoute la valeur pilote resolue pour chaque bac.
    """
    script = r"""
Add-Type -AssemblyName System.Drawing
$pd = New-Object System.Drawing.Printing.PrintDocument
$pd.PrinterSettings.PrinterName = $env:LP_PRINTER
if (-not $pd.PrinterSettings.IsValid) {
    Write-Output "Auto|AutoSelect"
    exit 0
}
foreach ($src in $pd.PrinterSettings.PaperSources) {
    if ($src.SourceName -and $src.SourceName.Trim() -ne "") {
        Write-Output "$($src.SourceName)|$($src.Kind)"
    }
}
"""
    try:
        r = _run_ps(script, {"LP_PRINTER": printer_name}, timeout=15)
        results = []
        for line in r.stdout.splitlines():
            line = line.strip()
            if not line or line.upper().startswith("WARN"):
                continue
            parts = line.split("|", 1)
            display_name = parts[0].strip()
            tray_val = _resolve_tray(display_name)
            results.append({
                "display": display_name,
                "id":      tray_val or display_name,
                "name":    display_name,
            })
        return results if results else [{"display": "Bac automatique",
                                          "id": "AutoSelect", "name": "Auto"}]
    except Exception as e:
        logger.warning(f"list_paper_sources : {e}")
        return [{"display": "Bac automatique", "id": "AutoSelect", "name": "Auto"}]


def diagnose_printer(printer_name):
    """Rapport de diagnostic complet."""
    computer, short = _split_printer_name(printer_name)
    lines = [f"=== DIAGNOSTIC : {printer_name} ==="]

    lines.append(f"\nServeur  : {computer or '(local)'}")
    lines.append(f"Imprimante : {short or printer_name}")

    # Bacs .NET
    lines.append("\n[1] Bacs via .NET PrinterSettings :")
    sources = list_paper_sources(printer_name)
    for s in sources:
        lines.append(f"    Affiche='{s['display']}' -> Valeur_pilote='{s['id']}'")

    # Proprietes Toshiba
    lines.append("\n[2] Proprietes pilote Toshiba (Get-PrinterProperty) :")
    if computer:
        ps = r"""
$props = Get-PrinterProperty -ComputerName $env:LP_COMPUTER `
         -PrinterName $env:LP_PRINTER_SHORT -EA SilentlyContinue |
         Where-Object { $_.PropertyName -notlike "Config:Output*" }
$props | ForEach-Object { Write-Output "$($_.PropertyName) = $($_.Value)" }
"""
        env = {"LP_COMPUTER": computer, "LP_PRINTER_SHORT": short}
    else:
        ps = r"""
$props = Get-PrinterProperty -PrinterName $env:LP_PRINTER -EA SilentlyContinue
$props | ForEach-Object { Write-Output "$($_.PropertyName) = $($_.Value)" }
"""
        env = {"LP_PRINTER": printer_name}
    try:
        r = _run_ps(ps, env, timeout=15)
        for line in r.stdout.splitlines():
            if line.strip():
                lines.append(f"    {line.strip()}")
    except Exception as e:
        lines.append(f"    Erreur : {e}")

    lines.append("\n[3] Conclusion :")
    lines.append("    La methode utilisee est Set-PrinterProperty 'InputSlot'")
    lines.append("    suivi de SumatraPDF sans argument de bac.")
    lines.append("    Les valeurs valides sont : Tray1, MPFeeder, Manual, ManualEnv, AutoSelect")

    return "\n".join(lines)


def get_default_printer():
    ps = r"""
try {
    $d = Get-WmiObject Win32_Printer -EA SilentlyContinue |
         Where-Object { $_.Default } | Select-Object -First 1 -ExpandProperty Name
    if ($d) { Write-Output $d }
} catch {}
"""
    try:
        r = _run_ps(ps, timeout=10)
        return r.stdout.strip()
    except Exception:
        return ""


def extract_printer_name(printer_field):
    if "," in printer_field:
        return printer_field.split(",")[0].strip()
    return printer_field.strip()


# ══════════════════════════════════════════════════════════════════════════════
#  UTILITAIRES
# ══════════════════════════════════════════════════════════════════════════════

def _run_ps(script, env_vars=None, timeout=30):
    env = os.environ.copy()
    if env_vars:
        for k, v in env_vars.items():
            env[k] = str(v) if v else ""
    ps_file = tempfile.NamedTemporaryFile(
        suffix=".ps1", mode="w", encoding="utf-8", delete=False
    )
    try:
        ps_file.write(script)
        ps_file.close()
        return subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive",
             "-ExecutionPolicy", "Bypass", "-File", ps_file.name],
            capture_output=True, text=True, timeout=timeout, env=env
        )
    finally:
        try:
            os.unlink(ps_file.name)
        except Exception:
            pass


def _find_sumatra():
    for p in [
        r"C:\Program Files\SumatraPDF\SumatraPDF.exe",
        r"C:\Program Files (x86)\SumatraPDF\SumatraPDF.exe",
    ]:
        if os.path.exists(p):
            return p
    return None
