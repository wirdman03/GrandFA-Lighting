"""Optional offline provisioning for one private, time-limited editing group."""
from __future__ import annotations

import argparse
import ipaddress
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import tempfile

PRIVATE = tuple(map(ipaddress.IPv4Network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
HEADER = """[req]
prompt=no
distinguished_name=dn
[dn]
CN=Lanterne
[root]
basicConstraints=critical,CA:TRUE,pathlen:0
keyUsage=critical,keyCertSign,cRLSign
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid:always
"""
PROFILE = """[identity]
basicConstraints=critical,CA:FALSE
keyUsage=critical,digitalSignature
extendedKeyUsage={purpose}
subjectKeyIdentifier=hash
authorityKeyIdentifier=keyid:always
subjectAltName={san}
"""


def create(directory, host, stations, days=7):
    """Write a new directory only. The signing key dies with its temporary directory."""
    root = Path(directory).absolute()
    ip = ipaddress.IPv4Address(host)
    if str(ip) != "127.0.0.1" and not any(
            ip in network and ip not in (network.network_address, network.broadcast_address) for network in PRIVATE):
        raise ValueError("Une IPv4 privée ou 127.0.0.1 est requise.")
    if (not 1 <= days <= 30 or not 1 <= len(stations) <= 16 or len(set(stations)) != len(stations)
            or any(type(x) is not int or not 1 <= x <= 65535 for x in stations)):
        raise ValueError("Choisir de 1 à 16 postes distincts et de 1 à 30 jours.")
    openssl = shutil.which("openssl")
    if not openssl:
        raise RuntimeError("OpenSSL est requis pour créer les certificats.")
    root.mkdir(mode=0o700, exist_ok=False)
    permission = {} if os.name == "nt" else {"umask": 0o077}
    with tempfile.TemporaryDirectory(dir=root, prefix=".autorite-") as temp:
        tmp = Path(temp)

        def run(*flags):
            subprocess.run([openssl, *flags], check=True, timeout=20, cwd=tmp,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, **permission)

        def private(name):
            run("ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", name)

        (tmp/"request.cnf").write_text(HEADER, encoding="ascii")
        private("root.key")
        run("req", "-new", "-x509", "-sha256", "-config", "request.cnf", "-extensions", "root",
            "-key", "root.key", "-subj", "/CN=Lanterne local", "-days", str(days), "-out", "ca.pem")
        for number in [None, *stations]:
            guest = number is not None
            name = f"poste-{number}" if guest else "maitre"
            folder = tmp/name
            folder.mkdir(mode=0o700)
            shutil.copyfile(tmp/"ca.pem", folder/"ca.pem")
            (tmp/"request.cnf").write_text(HEADER.replace("CN=Lanterne", "CN="+name), encoding="ascii")
            private(folder/"identite.key")
            run("req", "-new", "-sha256", "-config", "request.cnf", "-subj", "/CN="+name,
                "-key", folder/"identite.key", "-out", "request.pem")
            purpose = "clientAuth" if guest else "serverAuth"
            san = f"DNS:poste-{number}.lanterne.invalid" if guest else "IP:"+str(ip)
            (tmp/"profile.cnf").write_text(PROFILE.format(purpose=purpose, san=san), encoding="ascii")
            run("x509", "-req", "-in", "request.pem", "-CA", "ca.pem", "-CAkey", "root.key",
                "-CAcreateserial", "-days", str(days), "-sha256", "-extensions", "identity",
                "-extfile", "profile.cnf", "-out", folder/"identite.crt")
            run("verify", "-purpose", "sslclient" if guest else "sslserver", "-CAfile", "ca.pem",
                folder/"identite.crt")
            # Check that the local TLS runtime accepts the issued pair.
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT if guest else ssl.PROTOCOL_TLS_SERVER)
            ctx.load_cert_chain(folder/"identite.crt", folder/"identite.key", password=lambda: b"")
            if guest:
                shutil.copyfile(folder/"identite.crt", tmp/"maitre"/(name+".crt"))
        for name in ["maitre", *(f"poste-{n}" for n in stations)]:
            (tmp/name).rename(root/name)
    return root


def main():
    parser = argparse.ArgumentParser(description="Créer hors ligne un groupe temporaire de postes Lanterne.")
    parser.add_argument("directory", type=Path, help="Nouveau dossier privé sur un support protégé")
    parser.add_argument("--adresse", dest="host", required=True, help="Adresse IPv4 du maître")
    parser.add_argument("--postes", nargs="+", type=int, required=True, dest="stations")
    parser.add_argument("--jours", type=int, default=7, dest="days")
    args = parser.parse_args()
    try:
        create(**vars(args))
    except FileExistsError:
        parser.error("Choisir un dossier qui n’existe pas encore.")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        parser.error("Création interrompue. Vérifier OpenSSL, les paramètres et les droits du dossier.")
    print("Certificats créés. Garder le dossier maitre privé et remettre chaque dossier poste à son titulaire.")


if __name__ == "__main__":
    main()
