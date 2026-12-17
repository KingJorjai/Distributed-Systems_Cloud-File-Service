import unittest

from serv_fich_multithread import _wrong_node_warning


class WrongNodeWarningTests(unittest.TestCase):
    def test_matching_address_is_silent(self):
        self.assertIsNone(
            _wrong_node_warning(
                "server1", "10.0.0.1", {"10.0.0.1", "127.0.0.1"}
            )
        )

    def test_foreign_address_warns(self):
        message = _wrong_node_warning(
            "server2", "10.0.0.2", {"10.0.0.1", "127.0.0.1"}
        )

        self.assertIsNotNone(message)
        self.assertIn("server2", message)
        self.assertIn("10.0.0.2", message)

    def test_empty_address_is_silent(self):
        self.assertIsNone(_wrong_node_warning("server1", "", {"127.0.0.1"}))


if __name__ == "__main__":
    unittest.main()
