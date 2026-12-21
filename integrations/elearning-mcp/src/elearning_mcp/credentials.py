"""Explicit Secret Service access, without collection creation or fallback stores."""

from contextlib import closing, contextmanager

from .policy import ElearningError, ORIGIN, token_value


ATTRIBUTES = {"application": "elearning-mcp", "service": ORIGIN, "account": "local-user"}


class SecretStore:
    @contextmanager
    def _collection(self):
        try:
            import secretstorage
            from jeepney.bus_messages import message_bus
            from jeepney.io.blocking import Proxy

            with closing(secretstorage.dbus_init()) as connection:
                # ReadAlias can activate a daemon; first require an existing owner.
                if not Proxy(message_bus, connection).NameHasOwner("org.freedesktop.secrets")[0]:
                    raise ElearningError("The approved Secret Service is not running. No service was activated.")
                collection = secretstorage.get_collection_by_alias(connection, "default")
                if collection.collection_path == "/org/freedesktop/secrets/collection/session":
                    raise ElearningError("The session-only collection is not an approved durable credential store.")
                if collection.is_locked():
                    raise ElearningError("The approved keyring is locked. Unlock it privately, then retry.")
                yield collection
        except ElearningError:
            raise
        except Exception:
            raise ElearningError("The existing Secret Service/default collection is unavailable. No fallback was used.") from None

    def status(self):
        with self._collection():
            return {"backend": "SecretService", "available": True, "unlocked": True}

    def load(self):
        with self._collection() as collection:
            items = list(collection.search_items(dict(ATTRIBUTES)))
            if not items:
                raise ElearningError("No local API token. Run elearning-auth privately; never share credentials in chat.")
            if len(items) != 1 or items[0].is_locked():
                raise ElearningError("The application credential is ambiguous or locked. No secret was returned.")
            try:
                return token_value(items[0].get_secret().decode("ascii"))
            except UnicodeError:
                raise ElearningError("The application credential is malformed.") from None

    def save(self, token, *, confirmed=False):
        token_value(token)
        if confirmed is not True:
            raise ElearningError("Explicit local consent is required before credential storage.")
        with self._collection() as collection:
            items = list(collection.search_items(dict(ATTRIBUTES)))
            if len(items) > 1 or any(item.is_locked() for item in items):
                raise ElearningError("The existing application credential is ambiguous or locked; it was not replaced.")
            collection.create_item("AUTh e-learning MCP API token", dict(ATTRIBUTES), token.encode("ascii"),
                                   replace=True, content_type="text/plain")
