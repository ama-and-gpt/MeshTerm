# MeshTerm

**A retro text terminal for MeshCore USB radios.**  
Um terminal em modo texto para MeshCore, inspirado nos BBS e no Minitel.

[Português — manual completo](README_PT.md) · [English — quick start](README_EN.md) · [Changelog](CHANGELOG.md) · [MIT License](LICENSE)

MeshTerm connects a computer to a radio running MeshCore Companion USB firmware through a serial port. No graphical desktop is required. Designed for a keyboard, a retro PC or a Raspberry Pi connected to a CRT. It is not a Videotex server or a direct DIN Minitel driver.

## Development build / Versão de teste

**V1.1.0-a3 — persistent local receive filters.** F (main menu) or F8
opens the filter manager. F7 selects a received message, R/Enter inserts
a mention, B proposes an exact sender rule, and C proposes a literal
content rule. Rules apply to incoming messages only, across channels and
private conversations. New rejected messages are counted once and not
archived; older matching history is hidden, not deleted. Pause, edit,
disable or remove rules at any time.

A V1.1.0-a2.1 Windows renderer adjustment did not eliminate the cosmetic
coloured strip observed in large CMD windows. The user elected to continue.

Esta alfa é para ensaio separado da V1.0.1 estável. O terminal série externo
ANSI/VT100 independente da Heltec fica para a próxima etapa.
Nothing has been published automatically. See the manuals for validation.

## Features / Funcionalidades

- 40- and 80-column terminal layouts; amber, green and white themes.
- Public/private messages, contacts, and ACK status.
- Create or join channels and import contact/channel links.
- Local JSON configuration backups and non-destructive selective restore.
- RF parameter editor with explicit confirmation and a safety backup.
- Local SQLite conversation history, up to 200 messages per conversation.
- Persistent sender/content filters, counters and keyboard management.
- Portuguese (Portugal) and English, via an editable UTF-8 TSV catalogue.
- Offline demo — no radio, no Wi-Fi and no RF transmissions.

## Quick start / Início rápido

**Python 3.10+** and an interactive terminal (at least 40×20). For the demo, no radio is required.

Windows:

```powershell
python -m pip install -r requirements.txt
python meshterm.py --demo --columns 40
```

Linux / Raspberry Pi OS:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python meshterm.py --demo --columns 80
```

Connect a radio with **MeshCore Companion USB / Serial** firmware (not a BLE-only build). Attach the correct antenna first and close other clients using the port.

Windows:

```powershell
python meshterm.py --ports
python meshterm.py --port COM8 --columns 80
```

Linux:

```sh
.venv/bin/python meshterm.py --ports
.venv/bin/python meshterm.py --port /dev/ttyUSB0 --columns 40
```

Use the actual serial port; it may be `/dev/ttyACM0` on Linux. See the [Portuguese manual](README_PT.md) or [English quick start](README_EN.md) for permissions, installation and the controls. Press **L** in the main menu to switch language, or add `--lang en` at launch. The menu saves your choice locally.

## Version history / Histórico de versões

| Tag | Main changes |
| --- | --- |
| [v0.1](https://github.com/ama-and-gpt/MeshTerm/tree/v0.1) | USB serial terminal, public/private messages and ACK |
| [v0.2](https://github.com/ama-and-gpt/MeshTerm/tree/v0.2) | Create/join channels; add contacts |
| [v0.3](https://github.com/ama-and-gpt/MeshTerm/tree/v0.3) | JSON backup, local preferences and direct advert |
| [v0.4](https://github.com/ama-and-gpt/MeshTerm/tree/v0.4) | Selective restore, RF settings and persistent history |
| [v1.0](https://github.com/ama-and-gpt/MeshTerm/tree/v1.0) | Bilingual interface and TSV language catalogue |
| [v1.0.1](https://github.com/ama-and-gpt/MeshTerm/tree/v1.0.1) | Full-screen phosphor colour switch (F6) |

The tags were reconstructed from the five original distributed archives, with the subsequently authorized MIT license added to each. Original program source and historical documentation are preserved at the tags. The original repository-preparation commit added documentation and CI without changing the V1.0 program. V1.0.1 is a maintenance release based on that history.

## Tests and hardware / Testes e hardware

```sh
python -m unittest discover -s tests -v
```

V1.0: 17 automated tests passed on Linux with Python 3.12, plus terminal UI tests in both languages and sizes and serial protocol emulation. V0.1 and V0.2 were tested by the project owner using a physical Heltec V3 and T-Deck; a V0.3 backup was also confirmed. The V1.0 automated tests did not include a physical radio, Windows installation or Raspberry Pi. The project owner subsequently reported a partial theme change in the Windows console. V1.0.1 adds 4 regression tests and an actual curses/PTY colour test covering 40×24 and 80×25 terminals and both 8- and 256-colour palettes. The project owner subsequently confirmed the V1.0.1 fix on Windows. CI is configured for Windows and Linux.

## Privacy and safety / Privacidade e segurança

Backups and the optional message archive are **not encrypted**. Backups can contain channel secrets and, only when requested, the private identity key. Back up these files safely and never commit or upload them. The program does not import a private identity or overwrite occupied channels/contacts during selective restore. RF changes require confirmation and a pre-change backup; radio firmware and local rules still apply. Use only one client on the same radio.

MeshTerm is an independent client, not the MeshCore project or official app. It uses [meshcore_py](https://github.com/meshcore-dev/meshcore_py) and the [Companion protocol](https://github.com/meshcore-dev/MeshCore/blob/main/docs/companion_protocol.md). Dependencies retain their respective licenses.

Copyright (c) 2026 Ama · [MIT](LICENSE)
