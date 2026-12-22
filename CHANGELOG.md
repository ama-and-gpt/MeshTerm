# Changelog / Histórico de versões

## v1.1.0-a3 (development build — not published)
- Local, persistent exact sender and literal content filters in channels
  and private conversations; Unicode-normalized case-insensitive matching.
- F/F8 manager: add, edit, toggle, delete, pause/resume; F7 + B/C prefills
  a rule from a received message with explicit confirmation.
- Count each new rejected reception once; don't add it to history or unread.
  Older matching history is hidden reversibly. Preserve outgoing messages,
  ACKs, drafts, radio protocol, backups and existing database schema.
- Atomic local JSON rule/counter persistence with separate demo file.
- The cosmetic strip on large Windows CMD windows remains a known issue.
  External serial terminal remains planned.

## v1.1.0-a2.1 (development build — not published)
- Candidate fix for the coloured strip reported below the Windows CMD footer:
  separate normal/inverted colour pairs, reset the normal attributes after
  draws, and keep the last physical row blank on consoles taller than 20 rows.
- Preserve the 40×20 minimum, Linux layout, menu navigation, all F7 controls,
  full-screen themes, radio and storage behavior.
- Add unit and simulated Windows rendering tests; actual PDCurses/CMD
  retest by the user is pending.

## v1.1.0-a2 (development build — not published)
- F7 selects received messages in both channel and private conversations.
  Up/Down (PgUp/PgDn jump five) changes the highlighted message; Enter/R
  inserts `@[sender]` in the draft; Esc/F7 cancels without losing text.
- Selection tracks message identity even when new packets arrive; if the
  target is evicted, Enter does not send anything. Outgoing messages are skipped.
- Preserve existing draft text, UTF-8 names and the 140-byte limit. Do not
  automatically send a mention. Reject unknown or unrepresentable names.
- New PT/EN UI strings, help and mention regression tests.
- No changes to RF, serial protocol, backups, history schema or dependencies.
  Filters and the external serial terminal remain planned.

## v1.1.0-a1 (development build — not published)
- Unified Up/Down and Enter navigation in main, backup/tools, channel creation,
  new chat and language menus. All existing direct shortcuts remain.
- Reverse-video focus and scrolling menu viewport for small CRTs (down to 40×20).
- Confirmations offer No/Yes via arrows and Enter, defaulting to No.
  S/Y, N and Escape retain their roles.
- Selective restore: arrows focus sections, Space toggles them; numeric toggles
  and Enter-to-continue are unchanged. Existing chat and RF editor controls remain.
- No changes to RF or serial protocol, backups, history or dependencies.
  Filters, mentions and external serial terminal are not implemented in this alpha.

## v1.0.1
- Fix F6 / main-menu option 6: the phosphor theme applies to the entire screen, including fixed headings, dividers, status and footer, not just menus and messages.
- Use independent colour pairs, explicit text/background attributes and a full redraw after a theme change. Preserve emphasis and selection highlights.
- Add colour regression tests in 40- and 80-column layouts, including limited-colour fallback.
- No changes to serial communication, RF, backups, history, preferences or dependencies.

## v1.0
- Portuguese (Portugal) and English, selectable live through the menu or CLI.
- UTF-8 `languages.tsv`, with Portuguese fallback for invalid/missing translations.
- Persistent language preference; rendering of legacy history status in the selected language.
- Bilingual documentation; Linux protocol and UI regression tests.

## v0.4
- Selective restore of RF settings, node name/location, channels and contacts.
- Non-destructive merge, safety backup before writes and readback verification.
- RF editor; local SQLite conversation history and ACK status.

## v0.3
- MeshCore-compatible JSON export with optional private identity.
- Local backup inspection, preferences and manual direct advert.
- Metadata sidecar for additional radio information.

## v0.2
- Create/join hashtag and private channels; MeshCore invite links.
- Start private conversations and add Companion contacts by public key/link.
- Readback of newly written slots and contacts.

## v0.1
- Initial keyboard-operated BBS/Minitel-style client.
- USB serial connection, public/private messaging, radio state and delivery ACK.
- 40/80 columns, three screen themes and an offline demo.

All five snapshots are imported from the corresponding distributed ZIP archives.
MIT licensing was added for publication; the historical code was not rewritten.
The main branch adds GitHub documentation and test configuration.
