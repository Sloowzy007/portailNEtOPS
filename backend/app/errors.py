"""Pages d'erreur et rejet des caracteres que la base ne sait pas stocker."""
from flask import abort, render_template, request

from .extensions import db

ERRORS = {
    400: ("Requête invalide", "Le formulaire a expiré ou contient des caractères non autorisés. "
                              "Revenez en arrière, rechargez la page et réessayez."),
    403: ("Accès refusé", "Cette action est réservée aux administrateurs."),
    404: ("Page introuvable", "Cette page n'existe pas ou l'élément a été supprimé."),
    405: ("Action non autorisée", "Cette action n'est pas possible depuis cette page."),
    413: ("Fichier trop volumineux", "Le fichier envoyé dépasse la taille maximale de 2 Mo."),
    500: ("Erreur interne", "Un problème est survenu sur le serveur. Réessayez dans quelques instants."),
}


def _error_page(code):
    title, message = ERRORS[code]
    return render_template("error.html", code=code, title=title, message=message), code


def _contains_nul(values):
    return any("\x00" in key or "\x00" in value for key, value in values.items(multi=True))


def register_error_handlers(app):
    @app.before_request
    def reject_nul_characters():
        if _contains_nul(request.args) or _contains_nul(request.form):
            abort(400)

    def http_error(error):
        body, code = _error_page(error.code)
        # une reponse 405 doit indiquer les methodes acceptees (en-tete Allow)
        allowed = getattr(error, "valid_methods", None)
        return body, code, {"Allow": ", ".join(allowed)} if allowed else {}

    def internal_error(_error):
        # la page d'erreur ne doit jamais echouer, meme si la base est indisponible
        try:
            db.session.rollback()
            return _error_page(500)
        except Exception:  # noqa: BLE001
            app.logger.exception("Impossible d'afficher la page d'erreur")
            return "Erreur interne du serveur.", 500, {"Content-Type": "text/plain; charset=utf-8"}

    for code in ERRORS:
        if code != 500:
            app.register_error_handler(code, http_error)
    app.register_error_handler(500, internal_error)
