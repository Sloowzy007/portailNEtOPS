"""Regles de format partagees par les formulaires et l'import CSV."""
import ipaddress
import re

MAX_PAGE = 1_000_000  # au-dela, le decalage SQL depasserait la capacite de PostgreSQL
PASSWORD_MIN_LENGTH = 12
PASSWORD_MAX_LENGTH = 128
HOSTNAME_HELP = (
    "Nom invalide : utilisez des lettres sans accent, des chiffres, des tirets, des tirets bas "
    "et des points (exemple : SW_01 ou sw-paris-01)."
)

_LABEL = r"[A-Za-z0-9_](?:[A-Za-z0-9_-]{0,61}[A-Za-z0-9_])?"
_HOSTNAME = re.compile(rf"{_LABEL}(?:\.{_LABEL})*")
_LOGIN = re.compile(r"[A-Za-z0-9._-]{1,50}")
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+\.[^@\s]+")


def _reject_ipv6_zone(value):
    # Python accepte fe80::1%eth0, mais les types INET et CIDR de PostgreSQL le refusent
    if "%" in value:
        raise ValueError("zone IPv6 non acceptee")


def normalize_ip(value):
    """Renvoie l'adresse sous sa forme canonique ; ValueError si elle est invalide."""
    _reject_ipv6_zone(value)
    return str(ipaddress.ip_address(value))


def normalize_network(value):
    """Renvoie le sous-reseau sous sa forme canonique ; ValueError s'il est invalide."""
    _reject_ipv6_zone(value)
    return str(ipaddress.ip_network(value, strict=False))


def safe_page(value):
    return value if value is not None and 1 <= value <= MAX_PAGE else 1


def is_valid_hostname(value):
    return bool(_HOSTNAME.fullmatch(value))


def is_valid_login(value):
    return bool(_LOGIN.fullmatch(value))


def is_valid_email(value):
    return len(value) <= 120 and bool(_EMAIL.fullmatch(value))


def password_errors(password, confirmation):
    errors = []
    if not PASSWORD_MIN_LENGTH <= len(password) <= PASSWORD_MAX_LENGTH:
        errors.append(
            f"Le mot de passe doit contenir de {PASSWORD_MIN_LENGTH} à {PASSWORD_MAX_LENGTH} caractères."
        )
    if password != confirmation:
        errors.append("Les deux mots de passe ne correspondent pas.")
    return errors
