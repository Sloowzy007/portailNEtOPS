import time

import click
from sqlalchemy import or_, select

from .checks import CheckToolError, purge_old_checks, run_scheduled_checks
from .demo import DemoDataError, load_demo_data
from .extensions import db
from .models import User
from .validators import is_valid_email, is_valid_login, password_errors

PURGE_EVERY_SECONDS = 24 * 3600


def scheduler_round(app):
    """Une passe de controles ; une erreur est journalisee et n'arrete pas le planificateur."""
    try:
        return run_scheduled_checks()
    except CheckToolError as exc:
        app.logger.error("Passe de controles annulee : %s", exc)
        return None
    except Exception:  # noqa: BLE001
        app.logger.exception("Echec de la passe de controles automatiques")
        db.session.rollback()
        return None
    finally:
        db.session.remove()


def purge_round(app):
    """Purge de l'historique ; une erreur est journalisee et n'arrete pas le planificateur."""
    try:
        return purge_old_checks(app.config["CHECK_RETENTION_DAYS"])
    except Exception:  # noqa: BLE001
        app.logger.exception("Echec de la purge de l'historique")
        db.session.rollback()
        return None
    finally:
        db.session.remove()


def _summary_text(summary):
    text = f"{summary['success']} en ligne, {summary['failure']} hors ligne"
    if summary["errors"]:
        text += f", {summary['errors']} non traité(s)"
    if summary["skipped"]:
        text += f", {summary['skipped']} ignoré(s) car déjà plus récent(s)"
    return text


def register_cli(app):
    @app.cli.command("create-admin")
    @click.option("--login", prompt=True)
    @click.option("--email", prompt=True)
    @click.password_option()
    def create_admin(login, email, password):
        """Cree un compte administrateur (memes regles que la page Utilisateurs)."""
        login, email = login.strip(), email.strip()
        errors = []
        if not is_valid_login(login):
            errors.append("Identifiant invalide : lettres, chiffres, point, tiret ou tiret bas (50 maximum).")
        if not is_valid_email(email):
            errors.append("Adresse e-mail invalide.")
        errors += password_errors(password, password)
        if not errors and db.session.scalar(select(User.id).where(or_(User.login == login, User.email == email))):
            errors.append("Cet identifiant ou cet e-mail est déjà utilisé.")
        if errors:
            raise click.ClickException(" ".join(errors))
        user = User(login=login, email=email, role="admin")
        user.set_password(password)
        db.session.add(user)
        db.session.commit()
        click.echo(f"Administrateur « {login} » créé.")

    @app.cli.command("run-checks")
    def run_checks():
        """Lance une fois le ping de tous les equipements."""
        try:
            click.echo(_summary_text(run_scheduled_checks()))
        except CheckToolError as exc:
            raise click.ClickException(str(exc)) from exc

    @app.cli.command("demo-data")
    def demo_data():
        """Remplit une base vide avec des sites, VLAN et equipements d'exemple, puis les ping une fois."""
        try:
            added = load_demo_data()
        except DemoDataError as exc:
            raise click.ClickException(str(exc)) from exc
        click.echo(
            f"Données de démonstration ajoutées : {added['sites']} sites, {added['vlans']} VLAN, "
            f"{added['devices']} équipements."
        )
        try:
            click.echo("Premier ping : " + _summary_text(run_scheduled_checks()))
        except CheckToolError as exc:  # les donnees restent : le planificateur reessaiera
            click.echo(f"Premier ping impossible : {exc}")
            return
        click.echo(
            "Les équipements aux adresses fictives restent hors ligne : le planificateur ouvrira leurs alertes "
            f"après {app.config['ALERT_AFTER_FAILURES']} échecs consécutifs (ce premier ping compte)."
        )

    @app.cli.command("purge-checks")
    def purge_checks():
        """Supprime l'historique des controles plus ancien que CHECK_RETENTION_DAYS."""
        click.echo(f"{purge_old_checks(app.config['CHECK_RETENTION_DAYS'])} contrôle(s) supprimé(s).")

    @app.cli.command("scheduler")
    @click.option("--interval", type=click.IntRange(min=10), help="Secondes entre deux passes.")
    def scheduler(interval):
        """Lance les controles automatiques en continu et purge l'historique une fois par jour."""
        interval = interval or max(10, app.config["CHECK_INTERVAL_SECONDS"])
        app.config["CHECK_INTERVAL_SECONDS"] = interval  # sert aussi a juger si des echecs sont consecutifs
        click.echo(f"Contrôles automatiques toutes les {interval} secondes.")
        last_purge = None
        while True:
            started = time.monotonic()
            summary = scheduler_round(app)
            if summary is not None:
                click.echo(_summary_text(summary))
            if last_purge is None or started - last_purge >= PURGE_EVERY_SECONDS:
                deleted = purge_round(app)
                if deleted:
                    click.echo(f"Historique purgé : {deleted} contrôle(s) supprimé(s).")
                last_purge = started
            time.sleep(max(1, interval - (time.monotonic() - started)))
