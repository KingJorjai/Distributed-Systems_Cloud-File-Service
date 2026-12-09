# Protocol

The service uses a line-based TCP protocol **over TLS**. Every command ends with
`CRLF` (`\r\n`) and every response to a command starts with `OK` or `ER`.
Manifest lines, notifications and raw download bytes are not command responses.
Plaintext connections are rejected: there is no insecure fallback.

## TLS

The server requires `TLS_CERT_FILE` and `TLS_KEY_FILE`. The client verifies the
server certificate against the system CA store, or against `CLIENT_TLS_CA_FILE`
for a private/development CA. Hostname verification is always enabled.

## Commands

| Command | Purpose |
| --- | --- |
| `USERname` | Select a user. |
| `PASSpassword` | Authenticate the user. |
| `REGIusername?password` | Register a new account. The password is URL-encoded. |
| `CHPWold?new` | Change the current user's password. Both values are URL-encoded. |
| `USRS` | List enabled users that can be selected as share grantees. |
| `PRIM` | Return `OK<host>:<port>` for the current primary (a standalone node returns itself), or `ER13`. |
| `SHAR<path>?<grantee>?<access>` | Share an owned file/directory (`ro` or `rw`). |
| `UNSH<path>?<grantee>` | Revoke a share. |
| `SHRS` | List shares where the current user is owner or grantee. |
| `SUBS<client_id>` | Subscribe this connection to change notifications. |
| `SYNC` | Return the current manifest of owned and shared files. |
| `STATpath` | Return `rev`, hash, and size for one owned or shared path. |
| `DOWNfilename` | Prepare a file download. |
| `DOW2` | Request the prepared file bytes. |
| `UPLOfilename?<size>` | Prepare an upload (legacy form: size as a bare number). |
| `UPLOfilename?size=<n>&rev=<n>&hash=<hex>&client=<id>` | Prepare an upload with revision metadata. |
| `UPL2` | Send the upload bytes after the server accepts them. |
| `MKDRdirname` | Create a directory. |
| `RMDRdirname` | Delete a directory and its contents. |
| `DELEfilename?rev=<n>&client=<id>` | Delete a file with revision metadata. |
| `EXIT` | Close the session. |

## Authentication and roles

- `PRIM` works before authentication and without a known leader returns `ER13`.
- `REGI` is accepted only in the identification state, before `USER`.
- `USER`/`PASS` authenticate; `CHPW` requires the primary.
- Mutations (`UPLO`, `MKDR`, `RMDR`, `DELE`, `CHPW`, `SHAR`, `UNSH`, `SUBS`)
  require the primary; secondaries answer `ER13`.
- Reads (`DOWN`, `STAT`, `SYNC`, `SHRS`, `USRS`) and `PRIM` are served by any
  node. `UPL2`/`DOW2` carry the prepared payload.

Responses: `OK`, `OK<size>`, `OK<rev>`, `OK<rev>\t<conflict path>`,
`OK<count>` + lines + `END`, `OKhost:port`, `OK` (for `MKDR`/`RMDR`/`EXIT`).

Commands use the four-character prefixes defined in `szasar.Command`. The
protocol does not add spaces between a command prefix and its arguments. There
is no `LIST` command.

Paths are encoded with `urllib.parse.quote(path, safe="/")`; clients decode
them with `urllib.parse.unquote`. This keeps tabs, newlines, and question marks
out of the line framing.

A path prefixed with `@owner/` addresses a shared file. Owned paths never start
with a raw `@` because the client encodes it as `%40`.

## Manifest

`SYNC` returns:

```text
OK<count>\r\n
<owner>\t<encoded path>\t<rev>\t<hash>\t<size>\t<deleted>\t<access>\r\n
...
END\r\n
```

- `access` is `rw` or `ro`.
- `deleted=1` is a tombstone.
- `count` is the number of following entries.

`STATpath` returns `OK<rev>\t<hash>\t<size>` or `ER5`.

## Upload flow

```text
Client                              Server
  | UPLOfilename?size=5&rev=0&hash=...&client=... |
  |------------------------------------------------>|
  |                       OK                       |
  |<------------------------------------------------|
  | UPL2 + CRLF + file bytes                        |
  |------------------------------------------------>|
  | OK<rev> or OK<rev>\t<encoded conflict path>     |
  |<------------------------------------------------|
```

The server validates authentication, ACL, size, free space, and the target
path before accepting the bytes. Uploads are written to a temporary file and
moved into place atomically.

When the base revision is stale, the server keeps the current version as a
conflict copy and accepts the incoming upload as the official version. The
response includes the conflict path after a tab. `DELE` follows the same
pattern: a stale delete preserves the current server version as a conflict copy
and tombstones the official path.

Conflict copies are named:

```text
<stem> (conflict <client id> <UTC YYYYmmdd-HHMMSS>)<suffix>
```

A numeric suffix is added if the name already exists.

## Reconciliation

On startup the client requests `SYNC`, compares the manifest with its local
state and filesystem, and then:

- uploads only new or locally modified files;
- downloads new or remotely modified files;
- propagates local deletes only for paths previously synchronized;
- deletes local files when the manifest contains a tombstone;
- preserves both versions when local and remote content changed.

## Authentication and registration

`USERname` only selects the account; `PASSpassword` verifies it. `anonimous`
has no password and is read-only. Registration is controlled by
the replicated setting, initialized from `ALLOW_REGISTRATION`; passwords are stored as PBKDF2-HMAC-SHA256 hashes.

`REGI` is accepted only in the identification state, before `USER`; `CHPW`
requires the primary. `CHPW` requires an authenticated
session.

## Responses

- `OK` means the command was accepted.
- `OK<size>` announces the size of a file prepared for download.
- `ER<code>` reports a protocol or filesystem error.

| Code | Meaning |
| ---: | --- |
| 1 | Unknown or unexpected command |
| 2 | Unknown user |
| 3 | Incorrect password |
| 4 | (unused) |
| 5 | File/directory not found or access denied |
| 6 | (unused) |
| 7 | Anonymous user lacks permission |
| 8 | File too large |
| 9 | Insufficient free space |
| 10 | Upload preparation/receive error |
| 11 | Delete/directory error |
| 12 | No quorum |
| 13 | This server is not the primary |
| 14 | Cannot share with yourself |
| 15 | Registration disabled |
| 16 | Invalid registration data or share validation |
| 17 | User disabled |
| 18 | User already exists |
| 19 | Protocol line too long |
| 20 | Revision conflict (not currently raised by `UPLO`) |

Lines are limited to `DEFAULT_MAX_LINE = 8192` bytes; `SocketReader` rejects
longer lines with `ER19`.

## Shares and notifications

`SHAR` and `UNSH` are mutations and are replicated through the operation log.
Only the owner can share or revoke; self-shares and `anonimous` grantees are
rejected. The server does not check that the path exists or that the grantee is
an enabled user. `SHRS` returns `OK<count>` + `<owner>\t<encoded path>\t<grantee>\t<access>` lines
and `END`.

`SUBS<client_id>` keeps the connection open for notifications. After the `OK`,
the server may send:

```text
UPDT<owner>\t<encoded path>\t<rev>\t<hash>\t<size>\t<op>\t<access>\t<client_id>
```

`op` is `U` (upload/modify), `D` (delete), `S` (share created), or `R` (share
revoked). Notifications are sent after commit to the owner and matching grantees,
excluding the originating `client_id`. Share notifications (`S`/`R`) are sent
only to the grantee.

## Server-to-server replication

Replication uses a separate TLS/mTLS listener and one JSON object per CRLF line.
The primary connects to each peer and sends `HELLO`; the peer replies
`HELLO_OK`. Mutations are sent as `RB` with `term`, `index`, and `op`.
Each secondary stores the proposal and replies `ACK`. Once a majority has
acknowledged, the primary commits, applies locally, and sends `COMMIT`.
Secondaries apply committed entries in order and reply `COMMITTED`. If quorum is
not reached, the primary sends `ABORT` so secondaries discard the proposal.

```text
HELLO     {type:"HELLO", id, role, term, last_term, last_index, commit_index, token}
HELLO_OK  {type:"HELLO_OK", id, role, term, last_term, last_index, commit_index}
HELLO_ERR {type:"HELLO_ERROR", reason:"cluster_token_mismatch" | "unexpected_message"}
HB        {type:"HB", term, leader, client_host, client_port, last_index, commit_index}
HB_OK     {type:"HB_OK", term, id, last_index, commit_index}
HB_ERR    {type:"HB_ERROR", ...}
VOTE      {type:"VOTE", term, candidate, last_term, last_index}
VOTE_OK   {type:"VOTE_OK", term, id, granted}
COORD     {type:"COORD", term, leader, client_host, client_port}
COORD_OK  {type:"COORD_OK", term}
RB        {type:"RB", term, index, leader, op}
ACK       {type:"ACK", term, index, id, status}
COMMIT    {type:"COMMIT", term, index, leader}
COMMITTED {type:"COMMITTED", term, index}
ABORT     {type:"ABORT", term, index}
ABORTED   {type:"ABORTED", term, index}
SNAP      {type:"SNAP", term, index, leader, snapshot}
SNAP_OK   {type:"SNAP_OK", term, index}
ERROR     {type:"ERROR", ...}
PONG      {type:"PONG", ...}
```

`SNAP` replaces the local state during replica recovery. The leader sends it
automatically when a peer's `last_index` lags behind the leader's
`commit_index`. `PRIM` lets a client ask
any server for the current primary's client endpoint; a server without a known
leader returns `ER13`.

## Client state

The client stores the last known remote metadata and a durable outbox in
SQLite. The outbox covers retries while the process is running; after a
restart the client rebuilds its state through reconciliation instead of
replaying the outbox.
