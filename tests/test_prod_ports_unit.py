"""Em produção só o Caddy pode ser alcançado de fora do servidor.

O Docker publica portas passando por cima do firewall do host (ufw), então
a proteção tem de estar na própria config do compose.
"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


# caddy é a borda; jl-site é um site público; zabbix-web (perfil opcional)
# aguarda decisão sobre acesso externo.
PUBLIC = {"caddy", "jl-site", "zabbix-web"}


@pytest.mark.skipif(shutil.which("docker") is None, reason="docker ausente")
def test_internal_services_are_published_only_on_loopback():
    out = subprocess.run(
        ["docker", "compose", "-f", "docker-compose.yml",
         "-f", "docker-compose.prod.yml", "--profile", "*",
         "config", "--format", "json"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8", check=True,
    ).stdout
    exposed = sorted(
        f"{name}:{port['published']}"
        for name, service in json.loads(out)["services"].items()
        if name not in PUBLIC
        for port in service.get("ports", [])
        if port.get("host_ip") != "127.0.0.1"
    )
    assert exposed == []
