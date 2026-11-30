# Vault format, version 1

The SQLite database holds a single encrypted snapshot in `vault.snapshot`. Each configured sync destination also has a last-common encrypted snapshot in `sync_base`. A `.pmvault` backup contains exactly the bytes from `vault.snapshot`. Moving the backup to another computer preserves its master passphrase and record IDs.

| Field | Bytes | Contents |
| --- | ---: | --- |
| Magic and version | 5 | ASCII `SPMV`, followed by byte `0x01` |
| Salt | 16 | Random salt for scrypt |
| Key-wrapping nonce | 12 | Random AES-GCM nonce |
| Wrapped data key and tag | 48 | A random 32-byte vault key plus a 16-byte authentication tag |
| Payload nonce | 12 | Fresh random AES-GCM nonce for each data write |
| Payload and tag | Variable | Encrypted UTF-8 JSON array of records plus a 16-byte tag |

The wrapping key is the 32-byte scrypt output for the UTF-8 master password and per-vault salt, with `N=131072`, `r=8`, and `p=1`. The authenticated key wrap verifies the passphrase during unlock. The file contains neither the passphrase nor a separate password verifier. The wrapping operation authenticates the magic, version and salt as associated data. Payload encryption authenticates the entire 81-byte header as associated data. Each record contains `id`, `website`, `username`, `password`, and `notes`. Import authenticates the payload and validates the records, including uniqueness of IDs. The maximum portable snapshot size is 16 MiB. See the [scrypt parameter guidance](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html#scrypt) and [AES-GCM API](https://cryptography.io/en/stable/hazmat/primitives/aead/#cryptography.hazmat.primitives.ciphers.aead.AESGCM).

Every edit obtains a SQLite write transaction, reads the latest snapshot, checks the previous value of the edited entry, and commits the new ciphertext. Searching decrypts a personal vault in memory. An unlocked session retains the data key so searches and edits avoid repeating the password derivation. The idle timer releases the session's key reference independently of keyboard input. Python and the operating system can retain temporary copies in memory, swap or crash dumps.

Encryption protects vault contents at rest. Local vault names, file sizes and modification times remain visible. Anyone with a copy can try passphrase guesses offline. A compromised device or browser, or a website receiving an explicitly filled password, can read secrets in use. A valid older snapshot can be replayed. Keep independent backup copies if you need recovery from accidental deletion or a malicious server.

WebDAV sync uses a three-way merge by record ID and conditional writes using the server's strong ETag. A remote-only edit downloads after authentication. A competing edit to the same entry requires a user choice. The service receives ciphertext and sees request metadata and file sizes. See [HTTP conditional requests](https://datatracker.ietf.org/doc/html/rfc9110#section-13.1.1).

The browser communicates with a per-user native host registered for the installed extension ID. It requests logins for the tab's HTTPS origin and asks for a password only when the user chooses **Fill login**. The top-frame fill operation rechecks the origin before writing fields. See [Chromium native messaging](https://developer.chrome.com/docs/extensions/develop/concepts/native-messaging).
