import tempfile
import unittest
from pathlib import Path

from brigade.tick.digest_configuration import digest_configuration
from tests.unit.create_test_paths import create_test_paths


class DigestConfigurationTest(unittest.TestCase):
    def setUp(self):
        self.paths = create_test_paths(Path(self.enterContext(tempfile.TemporaryDirectory())))

    def test_should_digest_the_bytes_of_the_file(self):
        # Arrange
        self.paths.configuration_file.parent.mkdir(parents=True)
        self.paths.configuration_file.write_bytes(b"stall_after = 60\n")

        # Act
        digest = digest_configuration(self.paths)

        # Assert
        self.assertEqual(digest, "4a3f489a0aa5ec338393282e42ae580881e25da1415bffb06eaa270edc74503b")

    def test_should_digest_nothing_without_the_file(self):
        # Act
        digest = digest_configuration(self.paths)

        # Assert
        self.assertEqual(digest, None)
