"""Journal d'audit : qui a fait quoi (l'appelant fait le commit)."""
from flask_login import current_user

from .extensions import db
from .models import AuditLog


def log_action(action, table, target_id, details=None):
    user_id = current_user.id if current_user.is_authenticated else None
    db.session.add(
        AuditLog(user_id=user_id, action=action, target_table=table, target_id=target_id, details=details)
    )


def _as_text(value):
    return None if value is None else str(value)


def apply_changes(obj, data, keys):
    """Copie data[key] dans obj pour chaque champ modifie.

    Renvoie les changements pour le journal : {champ: {"avant": ..., "apres": ...}}.
    Les valeurs sont comparees sous forme de texte (une adresse INET et sa chaine sont egales).
    """
    changes = {}
    for key in keys:
        old, new = _as_text(getattr(obj, key)), _as_text(data[key])
        if old != new:
            changes[key] = {"avant": old, "apres": new}
            setattr(obj, key, data[key])
    return changes
