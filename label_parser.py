"""
Parser pour les fichiers TXT SAP d'étiquettes palette.
Chaque bloc est séparé par la répétition de LABELNAME.
"""

import re
from dataclasses import dataclass, field
from typing import List


@dataclass
class LabelRecord:
    label_name: str = ""
    code_article: str = ""
    country: str = ""
    libelle: str = ""
    name: str = ""
    name1: str = ""
    name2: str = ""
    name3: str = ""
    nb_palette: str = ""
    num_cmd: str = ""
    num_lot: str = ""
    num_palette: str = ""
    peremption: str = ""
    unit: str = ""
    city: str = ""
    code_dph: str = ""
    post_code: str = ""
    quantite: str = ""
    street: str = ""
    printer: str = ""
    label_quantity: str = ""

    def address_line(self) -> str:
        parts = [self.name1]
        if self.name2:
            parts.append(self.name2)
        if self.name3:
            parts.append(self.name3)
        return parts

    def full_address(self) -> str:
        return f"{self.street}\n{self.post_code} {self.city}"

    def palette_fraction(self) -> str:
        return f"{self.num_palette}/ {self.nb_palette}"


FIELD_MAP = {
    "LABELNAME": "label_name",
    "CodeArticle": "code_article",
    "Country": "country",
    "Libelle": "libelle",
    "Name": "name",
    "Name1": "name1",
    "Name2": "name2",
    "Name3": "name3",
    "NbPalette": "nb_palette",
    "NumCmd": "num_cmd",
    "NumLot": "num_lot",
    "NumPalette": "num_palette",
    "Peremption": "peremption",
    "Unit": "unit",
    "city": "city",
    "codeDPH": "code_dph",
    "post_code": "post_code",
    "quantite": "quantite",
    "street": "street",
    "PRINTER": "printer",
    "LABELQUANTITY": "label_quantity",
}


def parse_file(filepath: str) -> List[LabelRecord]:
    """Parse un fichier TXT SAP et retourne une liste de LabelRecord."""
    records = []
    current = {}

    with open(filepath, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue

            # Format : KEY = "VALUE"
            m = re.match(r'^(\w+)\s*=\s*"(.*)"$', line)
            if not m:
                continue

            key, value = m.group(1), m.group(2)

            # Nouveau bloc quand on retombe sur LABELNAME et qu'on a déjà du contenu
            if key == "LABELNAME" and current:
                records.append(_build_record(current))
                current = {}

            if key in FIELD_MAP:
                current[FIELD_MAP[key]] = value

    # Dernier bloc
    if current:
        records.append(_build_record(current))

    return records


def _build_record(data: dict) -> LabelRecord:
    r = LabelRecord()
    for attr, value in data.items():
        setattr(r, attr, value)
    return r
