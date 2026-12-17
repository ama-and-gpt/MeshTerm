# MeshTerm V1.0.1 — English quick start

A keyboard-driven BBS/Minitel-inspired text terminal for MeshCore Companion USB
radios. Same Python source for Windows and Linux; no desktop GUI is required.
Portuguese (Portugal) is the default language; press **L** on the main menu
or select **9 > 8**, then **2** for English. The choice is saved locally.

**V1.0.1:** F6 (or main-menu option 6) now recolours the entire screen,
including unchanged headers, dividers, status and footer.
Radio communication and stored data are unchanged.

## Before connecting a radio

- Use the MeshCore Companion USB/Serial firmware; the BLE-only firmware is
  not assumed to implement the USB serial interface.
- Connect the proper antenna and use a USB data cable.
- Close any other client using the same radio. Back up your identity and
  configuration before changing firmware or settings.
- Python 3.10 or later and a terminal at least 40 columns wide and 20 rows high.

## Linux / Raspberry Pi OS

```sh
sudo apt install python3 python3-venv
cd MeshTerm_V1.0.1
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python meshterm.py --ports
.venv/bin/python meshterm.py --port /dev/ttyUSB0 --lang en --columns 80
```

Replace the serial port as appropriate (e.g. /dev/ttyACM0). On Debian-based
systems with denied serial access, membership of the dialout group is usually
required: `sudo usermod -aG dialout "$USER"`, then log out and back in.
Do not run the client as root. The default baud rate is 115200.

## Windows

```powershell
python -m pip install -r requirements.txt
python meshterm.py --ports
python meshterm.py --port COM8 --lang en --columns 80
```

Replace COM8 with the actual USB serial port. A virtual environment is also
supported. If Python cannot be found, install Python and add it to PATH.
The conditional windows-curses dependency is installed only on Windows.

## Demo

```sh
python3 meshterm.py --demo --lang en
```

On Windows use `python` instead. Demo does not use a radio, send RF packets
or require meshcore. Demo settings and backup files are kept separately
from radio settings. Use `--columns 40` for a 40-column terminal.

## Keys

| Key | Action |
| --- | --- |
| 1 / F1 | Channels |
| 2 / F2 | Contacts and private conversations |
| 3 / F3 | Terminal status |
| 4 / F4 | Help |
| 5 / F5 | Refresh or connect |
| 6 / F6 | Amber, green or white theme |
| 7 | Create or join channel |
| 8 | New chat or add contact |
| 9 | Backup and tools |
| L | Language selector |
| N | New channel/contact in lists |
| K | View channel key in channel list |
| Enter | Open chat / send / continue |
| PgUp/PgDn | Scroll conversation |
| Ctrl-U | Clear input field |
| Esc | Back |
| 0 / F10 | Exit, confirm Y/N |

Y and S both confirm in the confirmation screens; N cancels. Channel
acceptance does not confirm delivery. Private ACKs indicate receipt.
No automatic retransmission. Message size is limited to 140 UTF-8 bytes.

## Settings and privacy

Menu 9 includes backup, backup inspection, local preferences, direct advert,
selective restore, RF configuration and language. Backups are local JSON
files, **unencrypted**, including channel secrets and optionally the private
identity key. The selective restore merges new contacts and channels and
does not overwrite occupied slots, existing contacts or private identities.
RF configuration/restores require confirmation and save a safety backup
before writes. A failed operation may be partially applied; refresh with F5.
Only use RF parameters compatible with your network, radio and local rules.

By default, the last 200 messages per conversation are kept in a local,
**unencrypted** SQLite history file, distinct from MeshCore configuration
backups. Use `--no-history` to avoid loading or saving messages,
or `--history-file /path/to/meshterm_history.sqlite3` to choose another file.
The format remains compatible with V0.4. Old statuses display in the new
language without rewriting received content.

The UTF-8 file **languages.tsv** uses literal TAB-separated columns, Portuguese
source strings on the left and English translations on the right. Keep the
Portuguese lookup keys, tabs and positional placeholders (e.g. {0}) unchanged
when editing English. Restart after editing. Missing translations fall back
to Portuguese. OS/dependency errors may be in their original language.

## Validation

17 automated tests passed on Linux with Python 3.12, including a serial
pseudo-terminal integration test using meshcore 2.3.25; the UI was exercised
at 40×24 and 80×25 in both languages. V1.0 was not tested on a physical radio,
a new Windows installation, or Raspberry Pi hardware. The V0.1 physical
Heltec V3 and T-Deck test was successful according to the user.
V1.0.1 adds four unit regression tests and full-screen theme tests in 40- and
80-column terminal emulation. Confirmation in the original Windows console
is still pending. See README.md for more details and previous releases.
