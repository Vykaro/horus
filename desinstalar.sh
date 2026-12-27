#!/bin/bash
# Remove o vigia por completo (um comando, sem sudo).
systemctl --user disable --now vigia-pc.service 2>/dev/null || true
rm -f ~/.config/systemd/user/vigia-pc.service ~/.local/bin/vigia_pc.py
rm -rf ~/.local/state/vigia-pc ~/.config/vigia-pc
systemctl --user daemon-reload
echo "Vigia removido."
