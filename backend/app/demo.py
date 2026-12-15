"""Donnees de demonstration : remplit une base vide pour decouvrir le portail (flask demo-data).

Les equipements fictifs utilisent les plages reservees a la documentation (RFC 5737) :
ils ne repondent pas et apparaissent hors ligne. Deux equipements repondent vraiment :
le serveur du portail lui-meme (localhost) et le resolveur DNS public de Cloudflare.
Aucun compte n'est cree : l'administrateur cree le sien avec flask create-admin.
"""
import ipaddress

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .extensions import db
from .models import Device, DeviceVlan, Site, User, Vlan

FICTIVE = "Donnée de démonstration : adresse fictive (plage de documentation RFC 5737), ne répond pas."

# nom, adresse, description, debut des adresses du site
SITES = [
    ("Paris", "Siège, 75011 Paris", "Site principal et salle serveurs", "192.0.2"),
    ("Lyon", "Agence, 69003 Lyon", "Agence régionale", "198.51.100"),
    ("Marseille", "Agence, 13002 Marseille", "Agence régionale", "203.0.113"),
]
# numero, nom, debut du sous-reseau /26 dans la plage du site
VLANS = [(10, "Administration", 0), (20, "Utilisateurs", 64), (30, "Serveurs", 128)]
# nom, fin d'IP, type, role, constructeur, modele, OS, site, VLAN
# (le VLAN d'administration est celui dont le sous-reseau contient l'adresse de l'equipement)
FICTIVE_DEVICES = [
    ("par-rt-01", 1, "router", "Routeur WAN", "Cisco", "ISR 4331", "IOS XE 17.9", "Paris", [10]),
    ("par-fw-01", 2, "firewall", "Pare-feu principal", "Fortinet", "FortiGate 100F", "FortiOS 7.4", "Paris", [10]),
    ("par-sw-01", 3, "switch", "Cœur de réseau", "Cisco", "Catalyst 9300", "IOS XE 17.9", "Paris", [10, 20, 30]),
    ("par-sw-02", 4, "switch", "Accès étage 1", "Aruba", "2930F", "16.11", "Paris", [10, 20]),
    ("par-srv-01", 130, "server", "Annuaire et DNS", "Dell", "PowerEdge R650", "Debian 12", "Paris", [30]),
    ("lyo-rt-01", 1, "router", "Routeur WAN", "Cisco", "ISR 1100", "IOS XE 17.6", "Lyon", [10]),
    ("lyo-sw-01", 3, "switch", "Accès", "Aruba", "2530", "16.10", "Lyon", [10, 20]),
    ("lyo-srv-01", 130, "server", "Fichiers", "HPE", "ProLiant DL360", "Ubuntu 24.04", "Lyon", [30]),
    ("mrs-fw-01", 2, "firewall", "Pare-feu agence", "Fortinet", "FortiGate 60F", "FortiOS 7.2", "Marseille", [10]),
    ("mrs-sw-01", 3, "switch", "Accès", "Cisco", "Catalyst 2960X", "IOS 15.2", "Marseille", [10, 20]),
]
# equipements qui repondent au ping et au controle DNS (nom resolu vers la meme adresse)
REACHABLE_DEVICES = [
    ("localhost", "127.0.0.1", "Serveur du portail",
     "Donnée de démonstration : le serveur du portail lui-même, répond toujours."),
    ("one.one.one.one", "1.1.1.1", "Résolveur DNS public (Cloudflare)",
     "Donnée de démonstration : répond si le serveur a accès à Internet."),
]


class DemoDataError(Exception):
    """La base n'est pas vide : les donnees de demonstration ne sont pas ajoutees."""


def load_demo_data():
    """Ajoute sites, VLAN et equipements dans une base sans site. Renvoie les quantites ajoutees."""
    if db.session.scalar(select(Site.id).limit(1)) is not None:
        raise DemoDataError(
            "La base contient déjà des sites : les données de démonstration sont prévues pour une base vide."
        )
    admin_id = db.session.scalar(select(User.id).where(User.role == "admin").order_by(User.id).limit(1))

    sites, vlans, prefixes = {}, {}, {}
    for name, location, description, prefix in SITES:
        site = Site(site_name=name, location=location, description=description)
        db.session.add(site)
        sites[name], prefixes[name] = site, prefix
        for number, label, start in VLANS:
            vlans[(name, number)] = Vlan(vlan_number=number, vlan_name=label, subnet=f"{prefix}.{start}/26", site=site)
            db.session.add(vlans[(name, number)])

    for hostname, end, device_type, role, vendor, model, os_version, site_name, numbers in FICTIVE_DEVICES:
        ip = f"{prefixes[site_name]}.{end}"
        device = Device(
            hostname=hostname, ip_address=ip, device_type=device_type,
            device_role=role, vendor=vendor, model=model, os_version=os_version, description=FICTIVE,
            site=sites[site_name], created_by_id=admin_id,
        )
        db.session.add(device)
        for number in numbers:
            vlan = vlans[(site_name, number)]
            db.session.add(DeviceVlan(
                device=device, vlan=vlan, interface_name=f"Gi0/{number}",
                is_management=ipaddress.ip_address(ip) in ipaddress.ip_network(vlan.subnet),
            ))

    for hostname, ip, role, description in REACHABLE_DEVICES:
        db.session.add(Device(
            hostname=hostname, ip_address=ip, device_type="server", device_role=role,
            description=description, site=sites["Paris"], created_by_id=admin_id,
        ))

    try:
        db.session.commit()
    except IntegrityError as exc:  # la meme commande lancee en parallele a deja rempli la base
        db.session.rollback()
        raise DemoDataError("La base vient d'être remplie par une autre commande : rien n'a été ajouté.") from exc
    return {"sites": len(SITES), "vlans": len(SITES) * len(VLANS),
            "devices": len(FICTIVE_DEVICES) + len(REACHABLE_DEVICES)}
