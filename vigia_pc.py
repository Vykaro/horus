#!/usr/bin/env python3
"""Hórus — vigia local do PC do Victor — serviço de usuário, só leitura, sem sudo.

Limites aprovados por ele em 25/12/2026:
  CPU > 85°C por 2 min | GPU > 83°C por 2 min
  qualquer disco > 90% por 1 min (mesmo limite p/ todos os 5)
  processo > 120% de um núcleo por 10 min (fora de jogo)
  anti-spam: 1 alerta por tipo a cada 20 min; silêncio se normal.

Alertas viram arquivos JSON em ~/Teto/vigia/ (pasta compartilhada com a
Teto), que avisa no chat + notificação no desktop. Nada aqui mata
processo, altera configuração ou apaga arquivo do usuário.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
ALERT_DIR = HOME / "Teto" / "vigia"
STATE_DIR = HOME / ".local" / "state" / "vigia-pc"
CONFIG_FILE = HOME / ".config" / "vigia-pc" / "config.json"
LOG_FILE = STATE_DIR / "vigia.log"
LOG_MAX_BYTES = 256 * 1024

DEFAULTS = {
    "cpu_temp_max": 85.0, "cpu_temp_secs": 120,
    "gpu_temp_max": 83.0, "gpu_temp_secs": 120,
    "disk_pct_max": 90.0, "disk_secs": 60,
    "proc_pct_max": 120.0, "proc_secs": 600,
    "antispam_secs": 20 * 60,
    "temp_interval": 30, "disk_interval": 20,
    "proc_interval": 60,
}
CLK_TCK = os.sysconf("SC_CLK_TCK")


def load_config():
    cfg = dict(DEFAULTS)
    try:
        cfg.update(json.loads(CONFIG_FILE.read_text()))
    except (OSError, ValueError):
        pass
    return cfg


def log(msg):
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    try:
        if LOG_FILE.exists() and LOG_FILE.stat().st_size > LOG_MAX_BYTES:
            LOG_FILE.replace(LOG_FILE.with_suffix(".log.1"))
    except OSError:
        pass
    with LOG_FILE.open("a") as f:
        f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")


class Sustained:
    """True só quando a condição fica verdadeira sem interrupção pelo
    tempo exigido. Amostras mais espaçadas que `max_gap` reiniciam a
    contagem (não dá pra provar duração com buraco na amostragem)."""

    def __init__(self, duration, max_gap):
        self.duration = duration
        self.max_gap = max_gap
        self.since = None
        self.last = None

    def update(self, active, now):
        if not active:
            self.since = None
            self.last = now
            return False
        if self.since is None or (self.last is not None
                                  and now - self.last > self.max_gap):
            self.since = now
        self.last = now
        return now - self.since >= self.duration

    def reset(self):
        self.since = None


class AntiSpam:
    def __init__(self, window, state_file):
        self.window = window
        self.state_file = state_file
        try:
            self.sent = json.loads(state_file.read_text())
        except (OSError, ValueError):
            self.sent = {}

    def allowed(self, key, now):
        return now - self.sent.get(key, -10**9) >= self.window

    def mark(self, key, now):
        self.sent[key] = now
        self.state_file.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.state_file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.sent))
        tmp.replace(self.state_file)


def emit(alert_type, key, title, detail, antispam, now):
    if not antispam.allowed(key, now):
        return False
    ALERT_DIR.mkdir(parents=True, exist_ok=True)
    payload = {"type": alert_type, "title": f"Hórus — {title}", "detail": detail,
               "epoch": now,
               "when": time.strftime("%Y-%m-%d %H:%M:%S",
                                     time.localtime(now))}
    name = f"alerta-{int(now)}-{alert_type}.json"
    tmp = ALERT_DIR / (name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False))
    tmp.replace(ALERT_DIR / name)
    antispam.mark(key, now)
    log(f"ALERTA {alert_type}: {title} — {detail}")
    return True


# ---------- sensores ----------

def cpu_temp():
    """Tctl do Ryzen (k10temp) ou Package id 0 (coretemp), em °C."""
    for hwmon in sorted(Path("/sys/class/hwmon").glob("hwmon*")):
        try:
            name = (hwmon / "name").read_text().strip()
        except OSError:
            continue
        if name not in ("k10temp", "coretemp", "zenpower"):
            continue
        for label_file in sorted(hwmon.glob("temp*_label")):
            label = label_file.read_text().strip()
            if label in ("Tctl", "Package id 0"):
                raw = label_file.with_name(
                    label_file.name.replace("_label", "_input"))
                return int(raw.read_text()) / 1000.0
        first = hwmon / "temp1_input"
        if first.exists():
            return int(first.read_text()) / 1000.0
    return None


def gpu_temp():
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=temperature.gpu",
             "--format=csv,noheader"],
            capture_output=True, text=True, timeout=10)
        return float(out.stdout.strip().splitlines()[0])
    except (OSError, ValueError, IndexError,
            subprocess.TimeoutExpired):
        return None


PSEUDO_FS = {"tmpfs", "devtmpfs", "squashfs", "overlay", "proc", "sysfs",
             "cgroup", "cgroup2", "devpts", "mqueue", "debugfs",
             "tracefs", "securityfs", "pstore", "bpf", "configfs",
             "fusectl", "hugetlbfs", "autofs", "binfmt_misc", "efivarfs",
             "ramfs", "nsfs", "fuse.gvfsd-fuse", "fuse.portal"}


def real_mounts(mounts_text=None):
    """Pontos de montagem reais, um por dispositivo (sem tmpfs/snap)."""
    if mounts_text is None:
        mounts_text = Path("/proc/mounts").read_text()
    seen_dev, result = set(), []
    for line in mounts_text.splitlines():
        parts = line.split()
        if len(parts) < 3:
            continue
        dev, mount, fstype = parts[0], parts[1], parts[2]
        mount = mount.replace("\\040", " ")
        if fstype in PSEUDO_FS or dev in seen_dev:
            continue
        if mount.startswith(("/snap", "/var/snap")):
            continue
        seen_dev.add(dev)
        result.append((dev, mount))
    return result


def disk_pct(mount):
    st = os.statvfs(mount)
    total = st.f_blocks * st.f_frsize
    avail = st.f_bavail * st.f_frsize
    if total == 0:
        return None
    return 100.0 * (total - avail) / total


def proc_snapshot():
    """{pid: (nome, ticks_cpu)} de /proc."""
    snap = {}
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text()
            name = stat[stat.index("(") + 1:stat.rindex(")")]
            fields = stat[stat.rindex(")") + 2:].split()
            ticks = int(fields[11]) + int(fields[12])  # utime + stime
            snap[int(entry.name)] = (name, ticks)
        except (OSError, ValueError, IndexError):
            continue
    return snap


def proc_pcts(prev, cur, elapsed):
    """% de um núcleo por processo no intervalo (100% = 1 núcleo cheio)."""
    out = {}
    if elapsed <= 0:
        return out
    for pid, (name, ticks) in cur.items():
        if pid in prev and prev[pid][0] == name:
            delta = ticks - prev[pid][1]
            out[pid] = (name, 100.0 * (delta / CLK_TCK) / elapsed)
    return out


def steam_game_running():
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            cmd = (entry / "cmdline").read_bytes()
        except OSError:
            continue
        if b"SteamLaunch AppId=" in cmd or b"reaper SteamLaunch" in cmd:
            return True
    return False


# ---------- loop principal ----------

def main():
    cfg = load_config()
    antispam = AntiSpam(cfg["antispam_secs"],
                        STATE_DIR / "antispam.json")
    cpu_watch = Sustained(cfg["cpu_temp_secs"],
                          cfg["temp_interval"] * 2 + 5)
    gpu_watch = Sustained(cfg["gpu_temp_secs"],
                          cfg["temp_interval"] * 2 + 5)
    disk_watches = {}
    proc_watches = {}
    prev_procs, prev_proc_time = None, None
    next_temp = next_disk = next_proc = 0.0
    log("Hórus iniciado: " + json.dumps(cfg))

    while True:
        now = time.time()
        if now >= next_temp:
            next_temp = now + cfg["temp_interval"]
            ct, gt = cpu_temp(), gpu_temp()
            if ct is not None and cpu_watch.update(
                    ct > cfg["cpu_temp_max"], now):
                emit("cpu-temp", "cpu-temp", "CPU quente",
                     f"CPU a {ct:.0f}°C por mais de "
                     f"{cfg['cpu_temp_secs'] // 60} min "
                     f"(limite {cfg['cpu_temp_max']:.0f}°C)",
                     antispam, now)
                cpu_watch.reset()
            if gt is not None and gpu_watch.update(
                    gt > cfg["gpu_temp_max"], now):
                emit("gpu-temp", "gpu-temp", "GPU quente",
                     f"GPU a {gt:.0f}°C por mais de "
                     f"{cfg['gpu_temp_secs'] // 60} min "
                     f"(limite {cfg['gpu_temp_max']:.0f}°C)",
                     antispam, now)
                gpu_watch.reset()
        if now >= next_disk:
            next_disk = now + cfg["disk_interval"]
            for dev, mount in real_mounts():
                try:
                    pct = disk_pct(mount)
                except OSError:
                    continue
                if pct is None:
                    continue
                watch = disk_watches.setdefault(
                    mount, Sustained(cfg["disk_secs"],
                                     cfg["disk_interval"] * 2 + 5))
                if watch.update(pct > cfg["disk_pct_max"], now):
                    emit("disco", f"disco:{mount}", "Disco enchendo",
                         f"{mount} ({dev}) a {pct:.1f}% de uso por "
                         f"{cfg['disk_secs']}s "
                         f"(limite {cfg['disk_pct_max']:.0f}%)",
                         antispam, now)
                    watch.reset()
        if now >= next_proc:
            next_proc = now + cfg["proc_interval"]
            cur = proc_snapshot()
            if prev_procs is not None and not steam_game_running():
                pcts = proc_pcts(prev_procs, cur, now - prev_proc_time)
                heavy = {name for name, pct in pcts.values()
                         if pct > cfg["proc_pct_max"]}
                for name in list(proc_watches):
                    if name not in heavy:
                        proc_watches[name].update(False, now)
                for name in heavy:
                    watch = proc_watches.setdefault(
                        name, Sustained(cfg["proc_secs"],
                                        cfg["proc_interval"] * 2 + 5))
                    pct = max(p for n, p in pcts.values() if n == name)
                    if watch.update(True, now):
                        emit("processo", f"processo:{name}",
                             "Processo pesado",
                             f"{name} acima de "
                             f"{cfg['proc_pct_max']:.0f}% de um núcleo "
                             f"por {cfg['proc_secs'] // 60} min "
                             f"(agora {pct:.0f}%)",
                             antispam, now)
                        watch.reset()
            prev_procs, prev_proc_time = cur, now
        time.sleep(2)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        sys.exit(0)
