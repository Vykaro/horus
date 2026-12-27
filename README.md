# Hórus — vigia local do PC
<p align="center"><img src="horus.png" alt="Hórus" width="320"></p>

Vigia local do PC feito pela Teto (assistente de IA) e pelo Victor:
amostra CPU/GPU/discos/processos e grava um arquivo JSON de alerta em
`~/Teto/vigia/` quando um limite é ultrapassado por tempo suficiente.

Roda como serviço de usuário do systemd, sem sudo e só leitura:
não mata processos nem altera configuração.

## Limites padrão

- CPU > 85 °C por 2 min
- GPU > 83 °C por 2 min
- Qualquer disco > 90% por 1 min
- Processo > 120% de um núcleo por 10 min fora de jogo
- Anti-spam: no máximo 1 alerta de cada tipo a cada 20 min

## Instalar / remover

```bash
./instalar.sh     # instala e já inicia o serviço
./desinstalar.sh  # remove serviço e script
```

## O que adaptar

- A pasta `~/Teto/` é a pasta compartilhada entre o PC e a Teto; troque
  pelos caminhos que fizerem sentido no seu setup (quem lê os alertas é
  um leitor do outro lado — esse lado não está neste repo).
- Os limites ficam em `~/.config/vigia-pc/config.json` depois da
  instalação; ajuste para o seu hardware.
- Sensores: CPU via `k10temp`/hwmon e GPU via `nvidia-smi`; em outra
  máquina, confira se os sensores existem.

## Segurança

Nada aqui contém dados pessoais, credenciais ou endereços de rede —
só código-fonte genérico. Configuração local nunca deve ser versionada.
