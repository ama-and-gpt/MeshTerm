# Changelog / Histórico de versões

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
