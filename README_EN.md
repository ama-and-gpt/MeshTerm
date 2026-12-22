# MeshTerm V1.1.0-a3 — English quick start (test build)

A keyboard-driven BBS/Minitel-inspired text terminal for MeshCore Companion USB
radios. Same Python source for Windows and Linux; no desktop GUI is required.
Portuguese (Portugal) is the default language; press **L** on the main menu
or select **9 > 8**, then **2** for English. The choice is saved locally.

**V1.1.0-a1 (step 1):** menu navigation with Up/Down and Enter, while
preserving direct shortcuts. Confirmation screens default to No.
Use arrows + Enter to confirm or cancel. In selective restore, Space
or 1–5 toggles the focused section, and Enter proceeds to confirmation.
**V1.1.0-a2.1:** candidate fix for a coloured strip reported below the
footer in the Windows CMD console. The Windows drawing path uses dedicated
inverted colour pairs, resets drawing attributes, and reserves a blank
physical bottom row if more than 20 rows are available. Linux layout is
unchanged. The user confirmed the cosmetic strip still occurs in larger
CMD windows and elected to continue.

**V1.1.0-a2 (step 2):** F7 selects a received message and Enter or R
inserts an `@[sender]` mention into the draft, without sending it.
F7 or Esc cancels.
**V1.1.0-a3 (step 3):** persistent sender/content filters, with per-rule
and total counters and F/F8 management. The external serial terminal remains
planned.
Test in a separate folder from the stable V1.0.1 installation.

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
cd MeshTerm_V1.1.0-a3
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
| Up/Down | Select menu option / scroll chat |
| Enter | Open / confirm selected option / send / continue |
| Space (restore selection) | Toggle the focused section (1–5 also work) |
| PgUp/PgDn | Scroll conversation (jump five messages in F7 selection) |
| F7 | Select received message; Enter/R inserts mention; B/C proposes filter; F7/Esc cancels |
| F8 / F (main menu) | Manage receive filters |
| Ctrl-U | Clear input field |
| Esc | Back |
| 0 / F10 | Exit, confirm Y/N |

Confirmation starts on No. Up/Left selects No, Down/Right selects Yes,
and Enter activates the selection. Y and S both confirm; N cancels. Channel
acceptance does not confirm delivery. Private ACKs indicate receipt.
No automatic retransmission. Message size is limited to 140 UTF-8 bytes.

F7 starts with the newest received message; outgoing messages are skipped.
Use arrows to select a different sender. The selected message does not
change when a new message arrives. If it falls out of the history, select
again. Enter or R prepends the mention to any existing draft, without
duplicating an identical mention at its beginning or truncating the draft.
Then type the reply and press Enter normally to send. Mentions are
ordinary message text, not message IDs or guaranteed notifications.
Unknown channel senders (the fallback name "Canal") and names containing
square brackets cannot be automatically mentioned.

## Local message filters

Open F (main menu) or F8 (main menu/chat). B adds an exact sender name
rule; C adds a literal substring rule for the message body. Matching is
Unicode-normalized and case-insensitive, not accent-insensitive. On private
messages a 12-hex key prefix can also be used as a sender rule. Channel
display names are not authenticated, so names may be changed or impersonated;
the synthetic unknown sender "Canal" is not matched by sender rules.

Use arrows to focus a rule, Space to enable/disable, Enter/E to edit,
D to remove with confirmation, P to pause/resume all, and Esc to return.
In F7 selection, B/C prefills the name/body; edit the field (Ctrl-U clears),
press Enter and confirm explicitly. No draft or outgoing message is changed.

New matches are discarded locally before history/unread updates. The
cumulative total counts each rejected reception once, assigned to the
first matching enabled rule. Old archived matches are hidden without being
deleted; they reappear when disabled, if still in history. New rejected
messages cannot be recovered. Editing a pattern starts that rule's count
again; the total is retained. Unread counts cover the most recent 200
pending received messages per conversation.

Up to 128 rules of 512 characters are stored in the working directory
in `meshterm.filters.json` (demo uses `meshterm.demo.filters.json`),
alongside enabled/paused states and counters. The file is unencrypted
and may contain private names or message excerpts; do not commit it.
Rules are installation-wide, not per radio, and never modify firmware
or prevent RF reception. A malformed/unreadable file is left intact and
filtering fails open. Write failures are reported; live counts are kept
in memory and retried on subsequent hits or exit.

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
80-column terminal emulation. The project owner confirmed the V1.0.1 fix in Windows.
V1.1.0-a1 passes 28 automated tests with Python 3.12 and Linux PTY tests
for navigation (40×20, 40×24, 80×25), messages, backup/restore, language
and full-screen themes. V1.1.0-a2 passes 39 automated tests, including
11 new mention tests, with PTY checks in 40×20, 40×24 and 80×25.
V1.1.0-a2.1 passes 42 automated tests, including Windows drawing logic
tested with ncurses in simulated 120×37 (centred 40-column), 80×25 and
40×20 terminals. The Windows strip persists on larger CMD windows.
V1.1.0-a3 passes 55 automated tests, including 13 new filter tests;
the curses filter flow was exercised at 40×20, 40×24 and 80×25.
Windows, Raspberry Pi and physical-radio validation of a3 remains pending. See README.md for previous releases.
