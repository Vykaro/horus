#!/usr/bin/env python3
"""Testes do vigia com relógio e sensores falsos (rodam na VM da Teto)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from vigia_pc import (AntiSpam, SteamWatcher, Sustained, parse_acf,
                      proc_pcts, real_mounts)

fails = []


def check(name, cond):
    print(("OK  " if cond else "FAIL"), name)
    if not cond:
        fails.append(name)


# CPU: >85 por 2 min, amostras a cada 30s
w = Sustained(120, 65)
check("cpu nao dispara aos 90s",
      not any(w.update(True, t) for t in (0, 30, 60, 90)))
check("cpu dispara aos 120s", w.update(True, 120))
w = Sustained(120, 65)
w.update(True, 0); w.update(True, 30); w.update(False, 60)
check("cpu reseta quando esfria",
      not any(w.update(True, t) for t in (90, 120, 150, 180)))
check("cpu dispara 120s apos voltar", w.update(True, 210))
w = Sustained(120, 65)
w.update(True, 0)
check("buraco na amostragem nao prova duracao", not w.update(True, 500))

# Disco: >90% por 1 min, amostras a cada 20s
w = Sustained(60, 45)
check("disco dispara aos 60s",
      [w.update(True, t) for t in (0, 20, 40, 60)] == [False] * 3 + [True])

# Anti-spam 20 min por tipo
import tempfile
with tempfile.TemporaryDirectory() as d:
    a = AntiSpam(1200, Path(d) / "s.json")
    check("antispam libera o primeiro", a.allowed("cpu-temp", 0))
    a.mark("cpu-temp", 0)
    check("antispam segura por 20min", not a.allowed("cpu-temp", 1199))
    check("antispam libera depois", a.allowed("cpu-temp", 1200))
    check("antispam e por tipo", a.allowed("gpu-temp", 60))
    b = AntiSpam(1200, Path(d) / "s.json")
    check("antispam sobrevive a restart", not b.allowed("cpu-temp", 600))

# Mounts reais: fora tmpfs/snap/duplicado
mounts = """/dev/nvme0n1p2 / ext4 rw 0 0
/dev/nvme0n1p2 /var ext4 rw 0 0
tmpfs /run tmpfs rw 0 0
/dev/sda1 /mnt/dados ext4 rw 0 0
/dev/loop0 /snap/core squashfs ro 0 0
/dev/sdb1 /media/usuario/Jogos\\040Steam ext4 rw 0 0
"""
got = real_mounts(mounts)
check("mounts reais sem duplicar",
      got == [("/dev/nvme0n1p2", "/"), ("/dev/sda1", "/mnt/dados"),
              ("/dev/sdb1", "/media/usuario/Jogos Steam")])

# % de CPU de processo: 240 ticks em 2s com CLK_TCK=100 -> 120%
import vigia_pc
vigia_pc.CLK_TCK = 100
pcts = proc_pcts({1: ("brave", 1000)}, {1: ("brave", 1240)}, 2.0)
check("proc pct 120% de um nucleo", abs(pcts[1][1] - 120.0) < 0.01)

# Steam: parse + transicao baixando -> instalado estavel
acf = parse_acf('"AppState"\n{\n"appid"\t\t"620"\n"name"\t\t"Portal 2"\n'
                '"StateFlags"\t\t"4"\n"SizeOnDisk"\t\t"1000"\n}')
check("parse acf", acf["name"] == "Portal 2" and acf["StateFlags"] == "4")

sw = SteamWatcher()
down = {"620": {"name": "Portal 2", "flags": 1026, "size": 500,
                "downloading": True, "installed": False}}
done = {"620": {"name": "Portal 2", "flags": 4, "size": 1000,
                "downloading": False, "installed": True}}
check("baseline nao alerta", sw.update(done) == [])
sw = SteamWatcher()
sw.update(down)
check("instalado 1a leitura aguarda confirmar", sw.update(done) == [])
check("tamanho estavel confirma fim", sw.update(done) == ["Portal 2"])
sw = SteamWatcher()
sw.update(down); sw.update(done)
check("voltou a baixar cancela", sw.update(down) == []
      and sw.update(done) == [])
sw = SteamWatcher()
check("ja instalado na abertura nao alerta", sw.update(done) == [])

print("\n%d falhas" % len(fails))
sys.exit(1 if fails else 0)
