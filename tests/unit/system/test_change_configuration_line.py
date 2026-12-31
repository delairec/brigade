import unittest

from brigade.errors import BrigadeError
from brigade.system.change_configuration_line import ConfigurationLine, change_configuration_line

COMMENTED = (
    "# the machine of ada\n"
    'client = "claude-code"  # the client\n'
    "\n"
    "[tools]\n"
    "# installed by nvm\n"
    "node = '/opt/node-22/bin/node'  # for bun test\n"
    'npm = "/opt/node-22/bin/npm"\n'
    "\n"
    "# the roles\n"
    "[slots]\n"
    'node = "ada"\n'
)


def set_tool(name: str, path: str | None) -> ConfigurationLine:
    return ConfigurationLine(table="tools", key=name, value=path)


class ChangeConfigurationLineTest(unittest.TestCase):
    def test_should_change_the_value_of_the_line_of_the_key_alone_its_comment_kept(self):
        # Act
        changed = change_configuration_line(COMMENTED, set_tool("node", "/opt/node-24/bin/node"))

        # Assert
        self.assertEqual(
            changed,
            "# the machine of ada\n"
            'client = "claude-code"  # the client\n'
            "\n"
            "[tools]\n"
            "# installed by nvm\n"
            'node = "/opt/node-24/bin/node"  # for bun test\n'
            'npm = "/opt/node-22/bin/npm"\n'
            "\n"
            "# the roles\n"
            "[slots]\n"
            'node = "ada"\n',
        )

    def test_should_remove_the_line_of_the_key_alone(self):
        # Act
        changed = change_configuration_line(COMMENTED, set_tool("node", None))

        # Assert
        self.assertEqual(
            changed,
            "# the machine of ada\n"
            'client = "claude-code"  # the client\n'
            "\n"
            "[tools]\n"
            "# installed by nvm\n"
            'npm = "/opt/node-22/bin/npm"\n'
            "\n"
            "# the roles\n"
            "[slots]\n"
            'node = "ada"\n',
        )

    def test_should_add_the_line_of_a_key_the_file_holds_nowhere(self):
        # Arrange
        rows = [
            (
                "after the header of its table",
                '[tools] # mine\nnpm = "/opt/npm"\n[slots]\nbuild = "ada"\n',
                '[tools] # mine\nnode = "/opt/node"\nnpm = "/opt/npm"\n[slots]\nbuild = "ada"\n',
            ),
            (
                "with its table",
                '# [tools]\nclient = "claude-code"\n',
                '# [tools]\nclient = "claude-code"\n\n[tools]\nnode = "/opt/node"\n',
            ),
            (
                "after a last line that ends on nothing",
                'client = "claude-code"',
                'client = "claude-code"\n\n[tools]\nnode = "/opt/node"\n',
            ),
            ("after a header that ends on nothing", "[tools]", '[tools]\nnode = "/opt/node"\n'),
            (
                "with the line ends of the file",
                '[tools]\r\nnpm = "/opt/npm"\r\n',
                '[tools]\r\nnode = "/opt/node"\r\nnpm = "/opt/npm"\r\n',
            ),
        ]
        for case, content, expected_content in rows:
            with self.subTest(case=case):
                # Act
                changed = change_configuration_line(content, set_tool("node", "/opt/node"))

                # Assert
                self.assertEqual(changed, expected_content)

    def test_should_quote_a_key_and_a_value_toml_reads_only_quoted(self):
        # Act
        changed = change_configuration_line("[tools]\n", set_tool("python3.11", '/opt/my "py"/python'))

        # Assert
        self.assertEqual(changed, '[tools]\n"python3.11" = "/opt/my \\"py\\"/python"\n')

    def test_should_change_the_line_of_a_quoted_key(self):
        # Act
        changed = change_configuration_line('[tools]\n"python3.11" = "/a"\n', set_tool("python3.11", "/b"))

        # Assert
        self.assertEqual(changed, '[tools]\n"python3.11" = "/b"\n')

    def test_should_leave_as_it_is_a_file_that_holds_no_line_of_the_key_removed(self):
        # Act
        changed = change_configuration_line('[tools]\nnpm = "/opt/npm"\n', set_tool("node", None))

        # Assert
        self.assertEqual(changed, '[tools]\nnpm = "/opt/npm"\n')

    def test_should_refuse_to_remove_a_key_that_stands_on_no_line_of_its_own(self):
        # Act
        with self.assertRaises(BrigadeError) as raised:
            change_configuration_line('tools.node = "/opt/node-22"\n', set_tool("node", None))

        # Assert
        self.assertEqual(str(raised.exception), "tools.node cannot be changed on a line of its own: change it by hand")

    def test_should_refuse_a_file_where_the_key_stands_on_no_line_of_its_own(self):
        # Arrange
        rows = [
            'tools = {node = "/opt/node-22"}\n',
            'tools.node = "/opt/node-22"\n',
            '[tools]\nnode = """\n/opt/node-22"""\n',
        ]
        for content in rows:
            with self.subTest(content=content):
                # Act
                with self.assertRaises(BrigadeError) as raised:
                    change_configuration_line(content, set_tool("node", "/opt/node-24"))

                # Assert
                self.assertEqual(
                    str(raised.exception), "tools.node cannot be changed on a line of its own: change it by hand"
                )
