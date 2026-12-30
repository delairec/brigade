import unittest

from brigade.corpus.read_entities import Entity, EntityField
from brigade.errors import BrigadeError
from brigade.registry.rewrite_project_entity import ProjectRewrite, rewrite_project_entity

REGISTRY = (
    'PROJECT lib\n\tPATH "/srv/lib"\n\tSTATUS active\n'
    "\n"
    "// the shop of the example\n"
    "PROJECT shop\n"
    '\tPATH "/srv/elsewhere"\n'
    '\tREMOTE "acme/shop"\n'
    '\tMAIN "master"\n'
    '\tFORGE "github"\n'
    "\t// the machine is small\n"
    "\tSLOTS 2\n"
    '\tPUBLIC "alice"\n'
    "\tSTATUS paused\n"
    '\tDESC "the shop of the example, whose description runs over the length"\n'
    '\t\t+ "of a line"\n'
    '\tPUBLIC "bob"\n'
    "\n"
    'PROJECT tidepool\n\tPATH "/srv/tidepool"\n\tSTATUS active\n'
)
SHOP = Entity(
    name="shop",
    fields=(
        EntityField(name="PATH", value="/srv/elsewhere"),
        EntityField(name="REMOTE", value="acme/shop"),
        EntityField(name="MAIN", value="master"),
        EntityField(name="FORGE", value="github"),
        EntityField(name="SLOTS", value="2"),
        EntityField(name="PUBLIC", value="alice"),
        EntityField(name="STATUS", value="paused"),
        EntityField(name="DESC", value="the shop of the example, whose description runs over the length of a line"),
        EntityField(name="PUBLIC", value="bob"),
    ),
)
DISCOVERED = Entity(
    name="store",
    fields=(
        EntityField(name="PATH", value="/srv/shop"),
        EntityField(name="MAIN", value="main"),
        EntityField(name="FORGE", value="none"),
    ),
)
NOTHING_REMOVED = ()


class RewriteProjectEntityTest(unittest.TestCase):
    def test_should_rewrite_the_discovered_fields_in_place_and_keep_the_text_of_the_others_in_their_order(self):
        # Act
        rewritten = rewrite_project_entity(REGISTRY, ProjectRewrite(SHOP, DISCOVERED, NOTHING_REMOVED))

        # Assert
        self.assertEqual(
            rewritten.text,
            'PROJECT lib\n\tPATH "/srv/lib"\n\tSTATUS active\n'
            "\n"
            "// the shop of the example\n"
            "PROJECT store\n"
            '\tPATH "/srv/shop"\n'
            '\tMAIN "main"\n'
            '\tFORGE "none"\n'
            "\t// the machine is small\n"
            "\tSLOTS 2\n"
            '\tPUBLIC "alice"\n'
            "\tSTATUS paused\n"
            '\tDESC "the shop of the example, whose description runs over the length"\n'
            '\t\t+ "of a line"\n'
            '\tPUBLIC "bob"\n'
            "\n"
            'PROJECT tidepool\n\tPATH "/srv/tidepool"\n\tSTATUS active\n',
        )

    def test_should_describe_the_project_as_written(self):
        # Act
        rewritten = rewrite_project_entity(REGISTRY, ProjectRewrite(SHOP, DISCOVERED, NOTHING_REMOVED))

        # Assert
        self.assertEqual(
            rewritten.project,
            Entity(
                name="store",
                fields=(
                    EntityField(name="PATH", value="/srv/shop"),
                    EntityField(name="MAIN", value="main"),
                    EntityField(name="FORGE", value="none"),
                    EntityField(name="SLOTS", value="2"),
                    EntityField(name="PUBLIC", value="alice"),
                    EntityField(name="STATUS", value="paused"),
                    EntityField(
                        name="DESC", value="the shop of the example, whose description runs over the length of a line"
                    ),
                    EntityField(name="PUBLIC", value="bob"),
                ),
            ),
        )

    def test_should_leave_out_the_removed_settings(self):
        # Arrange
        registry = 'PROJECT shop\n\tPATH "/srv/shop"\n\tSLOTS 2\n\tPUBLIC "alice"\n\tPUBLIC "alice"\n\tSTATUS active\n'
        slots = EntityField(name="SLOTS", value="2")
        alice = EntityField(name="PUBLIC", value="alice")
        path = EntityField(name="PATH", value="/srv/shop")
        status = EntityField(name="STATUS", value="active")
        shop = Entity(name="shop", fields=(path, slots, alice, alice, status))
        one_of_the_two_alice = (slots, alice)

        # Act
        rewritten = rewrite_project_entity(
            registry, ProjectRewrite(shop, Entity(name="shop", fields=(path,)), one_of_the_two_alice)
        )

        # Assert
        self.assertEqual(rewritten.text, 'PROJECT shop\n\tPATH "/srv/shop"\n\tPUBLIC "alice"\n\tSTATUS active\n')

    def test_should_keep_the_last_field_of_a_registry_ending_without_a_newline(self):
        # Arrange
        registry = 'PROJECT shop\n\tPATH "/srv/shop"\n\n\tSTATUS paused'
        path = EntityField(name="PATH", value="/srv/shop")
        shop = Entity(name="shop", fields=(path, EntityField(name="STATUS", value="paused")))

        # Act
        rewritten = rewrite_project_entity(
            registry, ProjectRewrite(shop, Entity(name="shop", fields=(path,)), NOTHING_REMOVED)
        )

        # Assert
        self.assertEqual(rewritten.text, 'PROJECT shop\n\tPATH "/srv/shop"\n\tSTATUS paused\n')

    def test_should_refuse_a_project_the_registry_file_does_not_write(self):
        # Arrange
        ghost = Entity(name="ghost", fields=())

        # Act
        with self.assertRaises(BrigadeError) as refusal:
            rewrite_project_entity(REGISTRY, ProjectRewrite(ghost, DISCOVERED, NOTHING_REMOVED))

        # Assert
        self.assertEqual(str(refusal.exception), "@PROJECT.ghost is not written in projects.awawa")
