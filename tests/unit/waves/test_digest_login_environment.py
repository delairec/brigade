import unittest

from brigade.waves.digest_login_environment import digest_login_environment


class DigestLoginEnvironmentTest(unittest.TestCase):
    def test_should_tell_a_token_by_a_digest_that_holds_nothing_of_it(self):
        # Act
        digest = digest_login_environment({"GH_TOKEN": "token-of-cli"})

        # Assert
        self.assertEqual(digest, "f7892a11f155da2b69da4bde2796fd8e7b2ad11ab03b0e2fd751ea537c876778")

    def test_should_give_one_digest_whatever_the_order_of_the_variables(self):
        # Arrange
        rows = [
            ("the token first", {"GH_TOKEN": "token-of-cli", "GH_HOST": "github.com"}),
            ("the host first", {"GH_HOST": "github.com", "GH_TOKEN": "token-of-cli"}),
        ]
        for name, environment in rows:
            with self.subTest(name):
                # Act
                digest = digest_login_environment(environment)

                # Assert
                self.assertEqual(digest, "2ceebb35b293b20de6b39b7672dfdaa4f6ecf6810b85cea038192a2282fd0ef1")
