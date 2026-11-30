#!/usr/bin/env python3
"""Reject extra world queries and relocation of the private contact input."""
import unittest
from runtime_v2_supervisor_scope import SOURCE, validate


class SupervisorScopeTests(unittest.TestCase):
    def test_current_shared_source(self):
        validate(SOURCE.read_text())

    def test_forbidden_or_relocated_queries(self):
        source = SOURCE.read_text()
        mutations = (
            source + '\nvoid extra(void) { wb_supervisor_node_get_from_def("GOAL"); }\n',
            source + '\nvoid extra(void) { wb_supervisor_node_get_contact_points(0, true, 0); }\n',
            source.replace('wb_supervisor_node_get_self(), true, &count',
                           'wb_supervisor_node_get_field(0, "target"), true, &count'),
            source.replace('wb_supervisor_node_get_self(), true, &count',
                           'another_body, true, &count'),
            source.replace('wb_supervisor_node_get_self(), true, &count',
                           'wb_supervisor_node_get_self(), false, &count'),
            source.replace('land_has_ground_contact(z, origin_z)', 'another_contact_input(z, origin_z)'),
            source + '\nvoid extra(void) { land_has_ground_contact(0, 0); }\n',
        )
        for index, mutation in enumerate(mutations):
            with self.subTest(index=index), self.assertRaises(ValueError):
                validate(mutation)

    def test_gp_diagnostic_cannot_escape_its_native_scope(self):
        source = SOURCE.read_text()
        query = "wb_supervisor_node_get_contact_points(self_node, true, &gp_contact_count)"
        scope = "#ifdef WEBEEBLOCKS_GP_U_COMPOSITION\n    /* IDLE/airborne=0"
        self.assertEqual(source.count(query), 1)
        self.assertEqual(source.count(scope), 1)
        mutations = (
            source.replace(query, query.replace("self_node", "another_body")),
            source.replace(query, query.replace("true", "false")),
            source.replace(query, query.replace("&gp_contact_count", "&count")),
            source.replace("if (command == CMD_LAND && land_touchdown) {",
                           "if (command == CMD_LAND) {", 1),
            source.replace("if (gp_land_diag_at < 0.0 || now - gp_land_diag_at >= 0.5) {",
                           "if (true) {"),
            source.replace(scope, scope.replace("#ifdef WEBEEBLOCKS_GP_U_COMPOSITION", "#if 1")),
            source.replace(scope, scope.replace("#ifdef WEBEEBLOCKS_GP_U_COMPOSITION",
                                               "#ifdef WEBEEBLOCKS_GP_U_COMPOSITION\n#else")),
            "#define WEBEEBLOCKS_GP_U_COMPOSITION 1\n" + source,
            source.replace("WbNodeRef self_node = wb_supervisor_node_get_self();",
                           "WbNodeRef self_node = wb_supervisor_node_get_self();\n  self_node = 0;"),
            source.replace(query, "0") + "\nvoid extra(void) { " + query + "; }\n",
            source.replace(query, "0") + "\n#ifdef WEBEEBLOCKS_GP_U_COMPOSITION\n"
            "void extra(void) { " + query + "; }\n#endif\n",
        )
        for index, mutation in enumerate(mutations):
            self.assertNotEqual(source, mutation, f"mutation {index} did not apply")
            with self.subTest(index=index), self.assertRaises(ValueError):
                validate(mutation)


if __name__ == "__main__":
    unittest.main()
