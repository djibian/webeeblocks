#!/usr/bin/env python3
"""Reject extra world queries and relocation of the private contact input."""
import unittest
from runtime_v2_supervisor_scope import SOURCE, _project, project_generated, validate


class SupervisorScopeTests(unittest.TestCase):
    def test_current_shared_source(self):
        validate(SOURCE.read_text())

    def test_generated_profile_prefix_is_exact(self):
        source = SOURCE.read_text()
        u = "#define WEBEEBLOCKS_GP_U_COMPOSITION 1\n"
        route = "#define WEBEEBLOCKS_GP_ROUTE_COMPOSITION 1\n"
        self.assertEqual(project_generated(u + source, route=False), _project(source, True))
        self.assertEqual(project_generated(route + u + source, route=True), _project(source, True, True))
        for raw, profile in (
            (source, False), (u + source, True), (route + source, True),
            (u + route + source, True), (route + u + source, False),
            (route + u + route + source, True), (u + u + source, False),
            (u.replace(" 1", " 0") + source, False),
            (u + "#undef WEBEEBLOCKS_GP_U_COMPOSITION\n" + source, False),
            (route + u + "#ifdef UNKNOWN_ROUTE\n#endif\n" + source, True),
        ):
            with self.subTest(prefix=raw[:90], route=profile), self.assertRaises(ValueError):
                project_generated(raw, route=profile)

    def test_flat_route_u_legacy_chain(self):
        route = "#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION"
        u = "#ifdef WEBEEBLOCKS_GP_U_COMPOSITION"
        middle = "#elif defined(WEBEEBLOCKS_GP_U_COMPOSITION)"
        chain = "\n".join((route, "route", middle, "u", "#else", "legacy", "#endif"))
        for profile, expected in (((False, False), "legacy"), ((True, False), "u"),
                                  ((True, True), "route")):
            self.assertEqual(_project(chain, *profile), expected)
        for changed in (
            chain.replace(route, u, 1),
            chain.replace(middle, "#elif defined(UNKNOWN)"),
            chain.replace(middle, middle + "\n" + middle),
            chain.replace(middle, "#else\n" + middle),
            chain.replace(middle, "#elif 1"),
            chain.replace(route, route + "\n" + u + "\n#endif"),
            chain + "\n" + middle,
        ):
            self.assertNotEqual(changed, chain)
            for profile in ((False, False), (True, False), (True, True)):
                with self.subTest(profile=profile, changed=changed), self.assertRaises(ValueError):
                    _project(changed, *profile)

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
        scope = "#ifdef WEBEEBLOCKS_GP_U_COMPOSITION\n    /* After genuine touchdown"
        self.assertEqual(source.count(query), 1)
        self.assertEqual(source.count(scope), 1)
        self.assertIn(query, source[source.index(scope):source.index('#endif', source.index(scope))])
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


    def test_route_composition_cannot_hide_world_queries(self):
        source = SOURCE.read_text()
        route_guard = "#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION"
        gp_guard = "#ifdef WEBEEBLOCKS_GP_U_COMPOSITION"
        query = "wb_supervisor_node_get_contact_points(self_node, true, &gp_contact_count)"
        scope = gp_guard + "\n    /* After genuine touchdown"
        self.assertIn(route_guard, source)
        self.assertEqual(source.count(scope), 1)
        self.assertIn(query, source[source.index(scope):source.index('#endif', source.index(scope))])
        for profile in ((False, False), (True, False)):
            self.assertNotIn("gp_route_move_completed", _project(source, *profile))
        self.assertIn("gp_route_move_completed", _project(source, True, True))
        with self.assertRaises(ValueError):
            _project(source, False, True)
        mutations = (
            source.replace(route_guard, "#ifdef UNKNOWN_ROUTE", 1),
            "#define WEBEEBLOCKS_GP_ROUTE_COMPOSITION 1\n" + source,
            "#undef WEBEEBLOCKS_GP_ROUTE_COMPOSITION\n" + source,
            source.replace(route_guard, route_guard + "\n" + gp_guard + "\n#endif", 1),
            source + "\n" + route_guard + "\nvoid extra(void) { " + query + "; }\n#endif\n",
            source.replace(query, "0") + "\n" + route_guard +
            "\nvoid extra(void) { " + query + "; }\n#endif\n",
            source.replace(scope, scope.replace(gp_guard, route_guard)),
            source.replace(route_guard, route_guard + "\n#else\n#else", 1),
        )
        for index, mutation in enumerate(mutations):
            self.assertNotEqual(source, mutation, f"route mutation {index} did not apply")
            with self.subTest(index=index), self.assertRaises(ValueError):
                validate(mutation)


    def test_route_land_contact_cache_is_private_and_precedes_requests(self):
        source = SOURCE.read_text()
        sample = "const int gp_land_contact_sampled = command == CMD_LAND;"
        before = "gp_land_contact_sampled && land_has_ground_contact(z, origin_z)"
        fallback = "gp_land_contact_sampled ? gp_land_contact_before_requests : land_has_ground_contact(z, origin_z)"
        cutoff = "      land_touchdown = 1;\n      stop_motors(m1, m2, m3, m4);"
        opening = "#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION\n    " + sample
        self.assertEqual(source.count(opening), 1)
        self.assertEqual(source.count(before), 1)
        self.assertEqual(source.count(fallback), 1)
        end = source.index("#endif\n", source.index(opening)) + len("#endif\n")
        block = source[source.index(opening):end]
        late = "      const int gp_contact_now = " + fallback + ";\n"
        self.assertEqual(source.count(late), 1)
        self.assertEqual(source.count("    const char *message;"), 1)
        mutations = (
            source.replace(sample, sample.replace("command == CMD_LAND", "1"), 1),
            source.replace(before, before.replace("&&", "||"), 1),
            source.replace(before, before.replace("origin_z", "target_z"), 1),
            source.replace(fallback, "land_has_ground_contact(z, origin_z)", 1),
            source.replace(fallback, fallback.replace("gp_land_contact_before_requests", "gp_land_contact_sampled"), 1),
            source + "\nvoid extra(void) { land_has_ground_contact(z, origin_z); }\n",
            source.replace(sample, sample + "\n    gp_land_contact_sampled = 0;", 1),
            source.replace(sample, sample + "\n    escape(&gp_land_contact_sampled);", 1),
            source.replace(block, "", 1).replace("    const char *message;",
                                                    block + "    const char *message;", 1),
            source.replace(block, block.replace(cutoff, "      land_touchdown = 1;"), 1),
            source.replace(late, "", 1).replace(block, block.replace(
                "#endif\n", late + "#endif\n"), 1),
            source.replace(opening, opening.replace("GP_ROUTE_COMPOSITION", "GP_U_COMPOSITION"), 1),
        )
        self.assertEqual(block.count(cutoff), 1)
        for index, mutation in enumerate(mutations):
            self.assertNotEqual(source, mutation, f"cache mutation {index} did not apply")
            with self.subTest(index=index), self.assertRaises(ValueError):
                validate(mutation)


if __name__ == "__main__":
    unittest.main()
