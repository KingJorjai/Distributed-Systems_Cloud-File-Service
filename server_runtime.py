"""Multithreaded TLS server runtime and client session state machine."""

import hashlib
import logging
import shutil
import socket
import ssl
import threading
from pathlib import Path
from urllib.parse import parse_qs

import szasar
from admin_service import AdminService
from auth import validate_password, validate_username
from election import ClusterNode
from file_store import (
    AccessDeniedError,
    ConflictError,
    FileStore,
    InvalidPasswordError,
    InvalidPathError,
    NotFoundError,
    SelfShareError,
    StoreError,
    UserDisabledError,
    UserExistsError,
    UserNotFoundError,
)
from notification_hub import NotificationHub
from replication import (
    NoQuorumError,
    ReplicationLog,
    ReplicationServer,
    Replicator,
    parse_peers,
)
from server_admin import AdminServer
from tls import server_context


class NotPrimaryError(Exception):
    """Raised when a mutation is sent to a secondary."""


logger = logging.getLogger(__name__)


class State:
    """States used by one client session."""

    Identification, Authentication, Main, Downloading, Uploading = range(5)


def sendOK(s, params=""):
    """Send a successful protocol response with optional parameters."""
    s.sendall(("OK{}\r\n".format(params)).encode("ascii"))


def sendER(s, code=1):
    """Send a protocol error response with an error code."""
    s.sendall(("ER{}\r\n".format(code)).encode("ascii"))


def _split_target(user, payload):
    """Resolve a raw payload into ``(owner, path)``.

    A leading ``@`` marks a shared-file address. Ordinary paths that begin with
    ``@`` are encoded by the client, so they never reach this function raw.
    """
    if payload.startswith("@"):
        owner, separator, encoded_path = payload[1:].partition("/")
        if not separator or not owner or not encoded_path:
            raise InvalidPathError("Invalid shared path.")
        return owner, szasar.decode_path(encoded_path)
    return user, szasar.decode_path(payload)


def _parse_upload(payload):
    encoded_target, separator, query = payload.partition("?")
    if not separator:
        raise ValueError("Missing upload parameters.")
    parameters = parse_qs(query, keep_blank_values=True)
    if "size" in parameters:
        filesize = int(parameters["size"][0])
    elif query.isdigit():
        filesize = int(query)
    else:
        raise ValueError("Missing upload size.")
    revision = int(parameters["rev"][0]) if "rev" in parameters else None
    digest = parameters.get("hash", [None])[0]
    client_id = parameters.get("client", [None])[0]
    return encoded_target, filesize, revision, digest, client_id


def _parse_delete(payload):
    encoded_target, separator, query = payload.partition("?")
    parameters = parse_qs(query, keep_blank_values=True) if separator else {}
    revision = int(parameters["rev"][0]) if "rev" in parameters else None
    client_id = parameters.get("client", [None])[0]
    return encoded_target, revision, client_id


def session(sock, runtime):
    """Serve one authenticated client session until it disconnects."""
    try:
        peer = sock.getpeername()
    except OSError:
        peer = "unknown"
    logger.info("client connection from %s", peer)
    reader = szasar.SocketReader(sock)
    config = runtime.config
    store = runtime.store
    state = State.Identification
    user = ""
    owner = ""
    filename = ""
    filesize = 0
    revision = None
    expected_digest = None
    client_id = None
    download_data = b""
    subscription = None

    while True:
        try:
            raw_message = reader.readline()
        except (EOFError, OSError, ssl.SSLError):
            if subscription is not None:
                runtime.notification_hub.unsubscribe(subscription)
            try:
                sock.close()
            except OSError:
                pass
            return
        except szasar.LineTooLong:
            try:
                sendER(sock, 19)
            except OSError:
                pass
            if subscription is not None:
                runtime.notification_hub.unsubscribe(subscription)
            try:
                sock.close()
            except OSError:
                pass
            return

        if raw_message == b"":
            if subscription is not None:
                runtime.notification_hub.unsubscribe(subscription)
            sock.close()
            return
        try:
            message = raw_message.decode("ascii")
        except UnicodeDecodeError:
            sendER(sock, 1)
            continue

        if state == State.Main and user and user != "anonimous":
            record = store.get_user(user)
            if record is None or record.disabled:
                sendER(sock, 17)
                sock.close()
                return

        if message.startswith(szasar.Command.User):
            if state != State.Identification:
                sendER(sock)
                continue
            candidate = message[4:]
            if not candidate:
                sendER(sock, 2)
                continue
            if candidate == "anonimous":
                user = candidate
                sendOK(sock)
                state = State.Authentication
                continue
            record = store.get_user(candidate)
            if record is None:
                sendER(sock, 2)
            elif record.disabled:
                sendER(sock, 17)
            else:
                user = candidate
                sendOK(sock)
                state = State.Authentication

        elif message.startswith(szasar.Command.Register):
            if state != State.Identification:
                sendER(sock)
                continue
            if not runtime.is_primary():
                sendER(sock, 13)
                continue
            if not store.registration_enabled(config.registration_enabled):
                sendER(sock, 15)
                continue
            username, separator, encoded_password = message[4:].partition("?")
            if not separator:
                sendER(sock, 16)
                continue
            password = szasar.decode_path(encoded_password)
            if not validate_username(username) or not validate_password(password):
                sendER(sock, 16)
                continue
            try:
                operation = store.plan_user_create(username, password)
                runtime.commit_operation({"operations": [operation]})
            except UserExistsError:
                sendER(sock, 18)
            except NoQuorumError:
                sendER(sock, 12)
            except NotPrimaryError:
                sendER(sock, 13)
            except Exception:
                sendER(sock, 16)
            else:
                sendOK(sock)

        elif message.startswith(szasar.Command.Prim):
            cluster = getattr(runtime, "cluster", None)
            if cluster is not None:
                endpoint = cluster.client_endpoint()
            elif config.client_addresses:
                peers = parse_peers(config.client_addresses)
                chosen = [p for p in peers if p.server_id == config.server_id] or list(peers)
                endpoint = (chosen[0].host, chosen[0].port) if chosen else None
            else:
                host = config.host
                if not host or host in ("0.0.0.0", "::"):
                    host = "localhost"
                endpoint = (host, config.port)
            if endpoint is None:
                sendER(sock, 13)
            else:
                sendOK(sock, "{}:{}".format(endpoint[0], endpoint[1]))

        elif message.startswith(szasar.Command.Password):
            if state != State.Authentication:
                sendER(sock)
                continue
            password = message[4:]
            try:
                if user == "anonimous":
                    if password:
                        raise InvalidPasswordError(user)
                else:
                    store.authenticate(user, password)
            except UserDisabledError:
                sendER(sock, 17)
                state = State.Identification
            except (UserNotFoundError, InvalidPasswordError):
                sendER(sock, 3)
                state = State.Identification
            else:
                logger.info("login user=%s from=%s", user, peer)
                sendOK(sock)
                state = State.Main

        elif message.startswith(szasar.Command.Sync):
            if state != State.Main:
                sendER(sock)
                continue
            entries = store.manifest(user)
            sendOK(sock, len(entries))
            for entry in entries:
                line = "{}\t{}\t{}\t{}\t{}\t{}\t{}\r\n".format(
                    entry.owner,
                    szasar.encode_path(entry.path),
                    entry.rev,
                    entry.digest,
                    entry.size,
                    int(entry.deleted),
                    entry.access,
                )
                sock.sendall(line.encode("ascii"))
            sock.sendall(b"END\r\n")

        elif message.startswith(szasar.Command.Stat):
            if state != State.Main:
                sendER(sock)
                continue
            try:
                target_owner, target_path = _split_target(user, message[4:])
                store.access_for(user, target_owner, target_path)
                record = store.stat(target_owner, target_path)
                if record is None or record.deleted:
                    raise NotFoundError(target_path)
            except (InvalidPathError, AccessDeniedError, NotFoundError):
                sendER(sock, 5)
            else:
                sendOK(
                    sock,
                    "{}\t{}\t{}".format(record.rev, record.digest, record.size),
                )

        elif message.startswith(szasar.Command.Users):
            if state != State.Main:
                sendER(sock)
                continue
            users = [
                record.username
                for record in store.list_users()
                if not record.disabled and record.username != "anonimous"
            ]
            sendOK(sock, len(users))
            for username in users:
                sock.sendall((username + "\r\n").encode("ascii"))
            sock.sendall(b"END\r\n")

        elif message.startswith(szasar.Command.Share):
            if state != State.Main:
                sendER(sock)
                continue
            if not runtime.is_primary():
                sendER(sock, 13)
                continue
            if user == "anonimous":
                sendER(sock, 7)
                continue
            encoded_path, separator, rest = message[4:].partition("?")
            grantee, separator2, access = rest.partition("?")
            if not separator or not separator2 or not grantee or not access:
                sendER(sock, 16)
                continue
            try:
                operation = store.plan_share_create(
                    user, szasar.decode_path(encoded_path), grantee, access
                )
                runtime.commit_operation({"operations": [operation]})
            except SelfShareError:
                sendER(sock, 14)
            except NoQuorumError:
                sendER(sock, 12)
            except NotPrimaryError:
                sendER(sock, 13)
            except (StoreError, InvalidPathError):
                sendER(sock, 16)
            else:
                sendOK(sock)

        elif message.startswith(szasar.Command.Unshare):
            if state != State.Main:
                sendER(sock)
                continue
            if not runtime.is_primary():
                sendER(sock, 13)
                continue
            if user == "anonimous":
                sendER(sock, 7)
                continue
            encoded_path, separator, grantee = message[4:].partition("?")
            if not separator or not grantee:
                sendER(sock, 16)
                continue
            try:
                operation = store.plan_share_revoke(
                    user, szasar.decode_path(encoded_path), grantee
                )
                runtime.commit_operation({"operations": [operation]})
            except NoQuorumError:
                sendER(sock, 12)
            except NotPrimaryError:
                sendER(sock, 13)
            except (StoreError, InvalidPathError):
                sendER(sock, 16)
            else:
                sendOK(sock)

        elif message.startswith(szasar.Command.Shares):
            if state != State.Main:
                sendER(sock)
                continue
            shares = [
                share
                for share in store.list_shares()
                if share.owner == user or share.grantee == user
            ]
            sendOK(sock, len(shares))
            for share in shares:
                sock.sendall(
                    "{}\t{}\t{}\t{}\r\n".format(
                        share.owner,
                        szasar.encode_path(share.path),
                        share.grantee,
                        share.access,
                    ).encode("ascii")
                )
            sock.sendall(b"END\r\n")

        elif message.startswith(szasar.Command.Subscribe):
            if state != State.Main:
                sendER(sock)
                continue
            if not runtime.is_primary():
                sendER(sock, 13)
                continue
            if user == "anonimous":
                sendER(sock, 7)
                continue
            if subscription is not None:
                runtime.notification_hub.unsubscribe(subscription)
            subscription = runtime.notification_hub.subscribe(
                user, message[4:], sock
            )
            sendOK(sock)

        elif message.startswith(szasar.Command.ChangePassword):
            if state != State.Main:
                sendER(sock)
                continue
            if not runtime.is_primary():
                sendER(sock, 13)
                continue
            if user == "anonimous":
                sendER(sock, 7)
                continue
            old_encoded, separator, new_encoded = message[4:].partition("?")
            if not separator:
                sendER(sock, 16)
                continue
            old_password = szasar.decode_path(old_encoded)
            new_password = szasar.decode_path(new_encoded)
            if not validate_password(new_password):
                sendER(sock, 16)
                continue
            try:
                store.authenticate(user, old_password)
                operation = store.plan_user_password(user, new_password)
                runtime.commit_operation({"operations": [operation]})
            except (UserNotFoundError, UserDisabledError):
                sendER(sock, 17)
            except NoQuorumError:
                sendER(sock, 12)
            except NotPrimaryError:
                sendER(sock, 13)
            except Exception:
                sendER(sock, 3)
            else:
                sendOK(sock)

        elif message.startswith(szasar.Command.Upload):
            if state != State.Main:
                sendER(sock)
                continue
            if not runtime.is_primary():
                sendER(sock, 13)
                continue
            if user == "anonimous":
                sendER(sock, 7)
                continue
            try:
                (
                    encoded_target,
                    filesize,
                    revision,
                    expected_digest,
                    client_id,
                ) = _parse_upload(message[4:])
                owner, filename = _split_target(user, encoded_target)
                store.access_for(user, owner, filename, write=True)
            except (InvalidPathError, AccessDeniedError, ValueError, IndexError):
                sendER(sock, 10)
                continue
            if filesize < 0 or filesize > config.max_file_size:
                sendER(sock, 8)
                continue
            try:
                free = shutil.disk_usage(store.root).free
            except OSError:
                sendER(sock, 9)
                continue
            if filesize + config.space_margin > free:
                sendER(sock, 9)
                continue
            sendOK(sock)
            state = State.Uploading

        elif message.startswith(szasar.Command.Upload2):
            if state != State.Uploading:
                sendER(sock)
                continue
            state = State.Main
            if not runtime.is_primary():
                sendER(sock, 13)
                continue
            try:
                data = reader.read_exact(filesize)
                if expected_digest is not None:
                    actual = hashlib.sha256(data).hexdigest()
                    if actual != expected_digest:
                        raise ValueError("Hash mismatch.")
                operations, record, conflict = store.plan_put_with_conflict(
                    owner,
                    filename,
                    data,
                    expected_rev=revision,
                    client_id=client_id,
                )
                runtime.commit_operation({"operations": operations}, origin_client_id=client_id)
            except ConflictError:
                sendER(sock, 20)
            except NoQuorumError:
                sendER(sock, 12)
            except NotPrimaryError:
                sendER(sock, 13)
            except (OSError, EOFError, ValueError, AccessDeniedError):
                sendER(sock, 10)
            else:
                logger.info(
                    "upload owner=%s path=%s size=%s rev=%s",
                    owner,
                    filename,
                    len(data),
                    record.rev,
                )
                response = str(record.rev)
                if conflict is not None:
                    response += "\t" + szasar.encode_path(conflict.path)
                sendOK(sock, response)

        elif message.startswith(szasar.Command.Download):
            if state != State.Main:
                sendER(sock)
                continue
            try:
                owner, filename = _split_target(user, message[4:])
                store.access_for(user, owner, filename)
                data, record = store.get(owner, filename)
            except (InvalidPathError, AccessDeniedError, NotFoundError, ValueError):
                sendER(sock, 5)
                continue
            logger.info("download owner=%s path=%s size=%s", owner, filename, len(data))
            download_data = data
            sendOK(sock, len(download_data))
            state = State.Downloading

        elif message.startswith(szasar.Command.Download2):
            if state != State.Downloading:
                sendER(sock)
                continue
            state = State.Main
            sendOK(sock)
            sock.sendall(download_data)

        elif message.startswith(szasar.Command.MakeDir):
            if state != State.Main:
                sendER(sock)
                continue
            if not runtime.is_primary():
                sendER(sock, 13)
                continue
            if user == "anonimous":
                sendER(sock, 7)
                continue
            try:
                owner, filename = _split_target(user, message[4:])
                store.access_for(user, owner, filename, write=True)
                operations = store.plan_mkdir(owner, filename)
                runtime.commit_operation({"operations": operations})
            except (InvalidPathError, AccessDeniedError, OSError):
                sendER(sock, 11)
            except NoQuorumError:
                sendER(sock, 12)
            except NotPrimaryError:
                sendER(sock, 13)
            else:
                sendOK(sock)

        elif message.startswith(szasar.Command.RemoveDir):
            if state != State.Main:
                sendER(sock)
                continue
            if not runtime.is_primary():
                sendER(sock, 13)
                continue
            if user == "anonimous":
                sendER(sock, 7)
                continue
            try:
                owner, filename = _split_target(user, message[4:])
                store.access_for(user, owner, filename, write=True)
                operations = store.plan_rmdir(owner, filename)
                runtime.commit_operation({"operations": operations})
            except (InvalidPathError, AccessDeniedError, OSError):
                sendER(sock, 11)
            except NoQuorumError:
                sendER(sock, 12)
            except NotPrimaryError:
                sendER(sock, 13)
            else:
                sendOK(sock)

        elif message.startswith(szasar.Command.Delete):
            if state != State.Main:
                sendER(sock)
                continue
            if not runtime.is_primary():
                sendER(sock, 13)
                continue
            if user == "anonimous":
                sendER(sock, 7)
                continue
            try:
                encoded_target, revision, client_id = _parse_delete(message[4:])
                owner, filename = _split_target(user, encoded_target)
                store.access_for(user, owner, filename, write=True)
                operations, record, conflict = store.plan_delete_with_conflict(
                    owner,
                    filename,
                    expected_rev=revision,
                    client_id=client_id,
                )
                runtime.commit_operation({"operations": operations}, origin_client_id=client_id)
            except (InvalidPathError, AccessDeniedError, OSError, ValueError):
                sendER(sock, 11)
            except NoQuorumError:
                sendER(sock, 12)
            except NotPrimaryError:
                sendER(sock, 13)
            else:
                response = str(record.rev)
                if conflict is not None:
                    response += "\t" + szasar.encode_path(conflict.path)
                sendOK(sock, response)

        elif message.startswith(szasar.Command.Exit):
            if subscription is not None:
                runtime.notification_hub.unsubscribe(subscription)
            sendOK(sock)
            sock.close()
            return

        else:
            sendER(sock)


class ServerRuntime:
    """Accept TLS connections and serve one session thread per client."""

    def __init__(self, config, store, log=None):
        self.config = config
        self.store = store
        self.log = log or ReplicationLog(
            Path(config.files_path) / ".replication.sqlite3",
            term=config.term,
        )
        self._operations_lock = threading.RLock()
        self.cluster = ClusterNode(
            config, store, self.log, snapshot_lock=self._operations_lock
        )
        self.notification_hub = NotificationHub(store)
        self.admin_service = AdminService(self)
        self.admin_server = None
        self._session_lock = threading.Lock()
        self._active_sessions = 0
        self.replicator = None
        self.replication_server = None
        self._replication_thread = None
        self._socket = None
        self._stop = threading.Event()
        self.port = None

    def start(self):
        """Bind the listening socket and start the configured cluster role."""
        logger.info("starting server %s role=%s", self.config.server_id, self.config.role)
        self._tls = server_context(
            self.config.tls_cert_file, self.config.tls_key_file
        )
        self.replication_server = ReplicationServer(
            self.config, self.store, self.log, self.cluster
        )
        self.replication_server.start()
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        listener.bind((self.config.host, self.config.port))
        listener.listen(5)
        listener.settimeout(0.2)
        self._socket = listener
        self.port = listener.getsockname()[1]
        self.cluster.set_local_endpoint(
            self.config.host or "localhost", self.port
        )
        self.cluster.start()
        self.replicator = Replicator(self.config, self.log)
        if self.config.admin_enabled:
            self.admin_server = AdminServer(
                self.config, self.admin_service, self.cluster
            )
            self.admin_server.start()
            logger.info("admin panel enabled on %s:%s", self.config.admin_host, self.config.admin_port)

    def serve_forever(self):
        """Accept connections until `stop` is called."""
        self._replication_thread = threading.Thread(
            target=self.replication_server.serve_forever, daemon=True
        )
        self._replication_thread.start()
        while not self._stop.is_set():
            try:
                connection, _ = self._socket.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            try:
                connection = self._tls.wrap_socket(connection, server_side=True)
            except (OSError, ssl.SSLError):
                connection.close()
                continue
            thread = threading.Thread(
                target=self._handle_client, args=(connection,), daemon=True
            )
            thread.start()

    def _handle_client(self, connection):
        with self._session_lock:
            self._active_sessions += 1
        try:
            session(connection, self)
        finally:
            with self._session_lock:
                self._active_sessions -= 1
            logger.info("client session closed")
            try:
                connection.close()
            except OSError:
                pass

    def is_primary(self):
        return self.cluster.is_leader()

    def active_sessions(self):
        with self._session_lock:
            return self._active_sessions

    def admin_status(self):
        cluster = self.cluster
        leader = cluster.current_leader
        if leader is None and cluster.is_leader():
            leader = self.config.server_id
        status = {
            "server_id": self.config.server_id,
            "role": cluster.role,
            "term": self.log.term(),
            "primary": leader,
            "commit_index": self.log.commit_index(),
            "last_index": self.log.last_index(),
            "peers": [peer.server_id for peer in cluster.peers],
            "active_sessions": self.active_sessions(),
            "users": len(self.store.list_users()),
            "shares": len(self.store.list_shares()),
            "registration_enabled": self.store.registration_enabled(
                self.config.registration_enabled
            ),
            "is_primary": self.is_primary(),
            "admin_url": self.admin_server.base_url()
            if self.admin_server is not None
            else None,
        }
        peer_status = self.peer_status_text()
        if peer_status:
            status["peer_status"] = peer_status
        return status

    def peer_status_text(self):
        """Summarise replication peer reachability for the admin panel."""
        parts = []
        for item in self.cluster.peer_health():
            if item["ok"] is True:
                state = "ok"
            elif item["ok"] is False:
                state = "unreachable ({})".format(item["error"])
            else:
                state = "not checked yet"
            parts.append(
                "{}@{}: {}".format(item["server_id"], item["address"], state)
            )
        return "; ".join(parts)

    def commit_operation(self, operation, origin_client_id=None):
        """Commit a deterministic operation through replication and local apply."""
        with self._operations_lock:
            if not self.is_primary():
                raise NotPrimaryError("This server is not the primary.")
            index = None
            if self.replicator is not None:
                index = self.replicator.replicate(operation)
            self.store.apply_operation(operation)
            if index is not None:
                self.log.set_meta("last_applied", index)
            logger.info(
                "commit ops=%s",
                [item.get("kind") for item in operation.get("operations", [])],
            )
            self.notification_hub.publish_operation(
                operation, origin_client_id=origin_client_id
            )

    def require_primary(self):
        if not self.is_primary():
            raise NotPrimaryError("This server is not the primary.")

    def stop(self):
        """Stop accepting new connections."""
        logger.info("stopping server %s", self.config.server_id)
        self._stop.set()
        self.cluster.stop()
        if self.admin_server is not None:
            self.admin_server.stop()
        self.notification_hub.close()
        if self.replication_server is not None:
            self.replication_server.stop()
        if self._socket is not None:
            try:
                self._socket.close()
            except OSError:
                pass
            self._socket = None
        if self.log is not None:
            self.log.close()


def create_server(config, passwords=None):
    """Build a runtime from an AppConfig or a ServerConfig."""
    server_config = getattr(config, "server", config)
    configured_passwords = passwords or getattr(config, "passwords", {})
    store = FileStore(server_config.files_path)
    if configured_passwords:
        for username in ("sar", "sza"):
            password = configured_passwords.get(username, None)
            if password is None:
                continue
            salt = hashlib.sha256(
                "{}:{}:{}".format(
                    server_config.cluster_token, username, password or "disabled"
                ).encode("utf-8")
            ).digest()[:16]
            store.ensure_bootstrap_user(
                username,
                password,
                "admin",
                salt=salt,
                created_at="1970-01-01T00:00:00+00:00",
            )
    store.backfill()
    log = ReplicationLog(
        Path(server_config.files_path) / ".replication.sqlite3",
        term=server_config.term,
    )
    return ServerRuntime(server_config, store, log)
