"""Lecture et ecriture du format CSV des equipements (separateur ; compatible Excel)."""
import csv
import io

COLUMNS = (
    "hostname", "ip_address", "device_type", "site",
    "device_role", "vendor", "model", "os_version", "description",
)
REQUIRED = ("hostname", "ip_address", "device_type", "site")
MAX_ROWS = 5000
# un tableur executerait une cellule commencant par ces caracteres comme une formule
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _protect(value):
    # une valeur qui commence deja par une apostrophe en recoit une aussi : l'aller-retour est exact
    text = "" if value is None else str(value)
    return f"'{text}" if text.startswith((*_FORMULA_PREFIXES, "'")) else text


def _unprotect(value):
    if len(value) > 1 and value[0] == "'" and value[1:].startswith((*_FORMULA_PREFIXES, "'")):
        return value[1:]
    return value


def dump(devices):
    output = io.StringIO()
    output.write("﻿")  # indique l'UTF-8 a Excel
    writer = csv.writer(output, delimiter=";", lineterminator="\r\n")
    writer.writerow(COLUMNS)
    for device in devices:
        values = {key: getattr(device, key, None) for key in COLUMNS if key != "site"}
        values["site"] = device.site.site_name
        writer.writerow(_protect(values[key]) for key in COLUMNS)
    return output.getvalue()


def _decode(raw):
    for encoding in ("utf-8-sig", "cp1252"):  # cp1252 : "CSV" enregistre par Excel en francais
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return None


def parse(raw):
    """Renvoie (lignes, erreurs) ; une ligne est (numero, {colonne: valeur})."""
    text = _decode(raw)
    if text is None:
        return [], ["Encodage non reconnu : enregistrez le fichier en UTF-8."]
    if "\x00" in text:
        return [], ["Le fichier contient des caractères non autorisés."]
    # les lignes vides en tete sont ignorees : l'en-tete est la premiere ligne non vide
    lines = text.splitlines(keepends=True)
    skipped = next((i for i, line in enumerate(lines) if line.strip()), len(lines))
    if skipped == len(lines):
        return [], ["Le fichier est vide."]
    header = lines[skipped]

    delimiter = ";" if header.count(";") >= header.count(",") else ","
    reader = csv.DictReader(io.StringIO("".join(lines[skipped:]), newline=""), delimiter=delimiter, restval="")
    rows = []
    try:
        reader.fieldnames = [(name or "").strip().lower() for name in reader.fieldnames or []]
        missing = [name for name in REQUIRED if name not in reader.fieldnames]
        if missing:
            return [], [f"Colonnes obligatoires absentes : {', '.join(missing)}."]
        for record in reader:
            values = {key: _unprotect((record.get(key) or "").strip()) for key in COLUMNS}
            if any(values.values()):
                rows.append((reader.line_num + skipped, values))
            if len(rows) > MAX_ROWS:
                return [], [f"Le fichier dépasse la limite de {MAX_ROWS} lignes."]
    except csv.Error as exc:
        return [], [f"Fichier CSV illisible : {exc}."]
    if not rows:
        return [], ["Le fichier ne contient aucun équipement."]
    return rows, []
