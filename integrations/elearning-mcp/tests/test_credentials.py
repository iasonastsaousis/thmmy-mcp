import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from elearning_mcp.credentials import ATTRIBUTES, SecretStore
from elearning_mcp.policy import ElearningError
from tests.test_client import TOKEN


class CredentialTests(unittest.TestCase):
    def setUp(self):
        self.store = SecretStore()
        self.connection = Mock()
        self.collection = Mock()
        self.collection.collection_path = "/org/freedesktop/secrets/collection/login"
        self.collection.is_locked.return_value = False
        self.item = Mock()
        self.item.is_locked.return_value = False
        self.item.get_secret.return_value = TOKEN.encode()
        self.collection.search_items.return_value = [self.item]
        self.provider = SimpleNamespace(dbus_init=Mock(return_value=self.connection),
                                        get_collection_by_alias=Mock(return_value=self.collection))
        self.proxy = Mock()
        self.proxy.NameHasOwner.return_value = (True,)
        bus = SimpleNamespace(message_bus=object())
        blocking = SimpleNamespace(Proxy=Mock(return_value=self.proxy))
        self.enterContext(patch.dict(sys.modules, {"secretstorage": self.provider,
                          "jeepney": ModuleType("jeepney"), "jeepney.io": ModuleType("jeepney.io"),
                          "jeepney.bus_messages": bus, "jeepney.io.blocking": blocking}))

    def test_status_never_reads_or_creates_a_secret(self):
        self.assertTrue(self.store.status()["unlocked"])
        self.collection.search_items.assert_not_called()
        self.collection.create_item.assert_not_called()
        self.connection.close.assert_called_once()

    def test_service_must_already_be_running(self):
        self.proxy.NameHasOwner.return_value = (False,)
        with self.assertRaises(ElearningError):
            self.store.status()
        self.provider.get_collection_by_alias.assert_not_called()

    def test_locked_session_missing_and_ambiguous_stores_fail_closed(self):
        self.collection.is_locked.return_value = True
        with self.assertRaises(ElearningError):
            self.store.load()
        self.collection.search_items.assert_not_called()
        self.collection.is_locked.return_value = False
        self.collection.collection_path = "/org/freedesktop/secrets/collection/session"
        with self.assertRaises(ElearningError):
            self.store.status()
        self.collection.collection_path = "/org/freedesktop/secrets/collection/login"
        for items in ([], [self.item, self.item]):
            self.collection.search_items.return_value = items
            with self.assertRaises(ElearningError):
                self.store.load()
        self.item.get_secret.assert_not_called()

    def test_lookup_is_limited_to_application_attributes(self):
        self.assertEqual(self.store.load(), TOKEN)
        self.collection.search_items.assert_called_once_with(ATTRIBUTES)
        self.collection.get_all_items.assert_not_called()

    def test_storage_needs_local_consent_and_no_fallback(self):
        with self.assertRaises(ElearningError):
            self.store.save(TOKEN)
        self.provider.dbus_init.assert_not_called()
        self.store.save(TOKEN, confirmed=True)
        self.collection.create_item.assert_called_once_with(
            "AUTh e-learning MCP API token", ATTRIBUTES, TOKEN.encode(), replace=True, content_type="text/plain")

    def test_provider_errors_do_not_echo_secret_and_invalid_replacement_does_not_write(self):
        with self.assertRaises(ElearningError):
            self.store.save("invalid", confirmed=True)
        self.collection.create_item.assert_not_called()
        self.item.get_secret.side_effect = RuntimeError(TOKEN)
        with self.assertRaises(ElearningError) as raised:
            self.store.load()
        self.assertNotIn(TOKEN, str(raised.exception))
