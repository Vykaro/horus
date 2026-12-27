#!/bin/bash
# Instala o vigia como serviço de usuário (sem sudo). Rodar no PC do Victor.
set -e
cd "$(dirname "$0")"
mkdir -p ~/.local/bin ~/.config/systemd/user ~/Teto/vigia
install -m 755 vigia_pc.py ~/.local/bin/vigia_pc.py
install -m 644 vigia-pc.service ~/.config/systemd/user/vigia-pc.service
systemctl --user daemon-reload
systemctl --user enable --now vigia-pc.service
systemctl --user --no-pager status vigia-pc.service | head -n 5
echo "Vigia instalado e rodando. Remover: ./desinstalar.sh"
