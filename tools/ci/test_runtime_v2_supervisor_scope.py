#!/usr/bin/env python3
"""Reject extra world queries and relocation of the private contact input."""
import unittest
from runtime_v2_supervisor_scope import (SOURCE, API, ALLOWED, _project,
                                         project_generated, validate)


class SupervisorScopeTests(unittest.TestCase):
    def test_current_shared_source(self):
        validate(SOURCE.read_text())

    def test_common_restore_exact_profile_and_lifecycle(self):
        source = SOURCE.read_text()
        self.assertEqual(set(API.findall(source)), ALLOWED)
        for profile in ((False, False), (True, False), (True, True)):
            self.assertEqual(set(API.findall(_project(source, *profile))), ALLOWED)
        save = '  wb_supervisor_node_save_state(self_node, "webeeblocks-reset-origin");\n'
        load = '        wb_supervisor_node_load_state(self_node, "webeeblocks-reset-origin");\n'
        guard = "#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION\n"
        self.assertEqual(source.count(save), 1)
        self.assertEqual(source.count(load), 1)
        motor = "        wb_motor_set_position(m4, INFINITY);\n"
        self.assertEqual(source.count(motor), 1)
        save_block = save
        self.assertEqual(source.count(save_block), 1)
        stop = motor + "        stop_motors(m1, m2, m3, m4);\n"
        self.assertEqual(source.count(stop), 1)
        mutations = (
            source.replace(save, save.replace("self_node", "another_body"), 1),
            source.replace(load, load.replace("self_node", "another_body"), 1),
            source.replace(load, load.replace("webeeblocks-reset-origin", "other-state"), 1),
            source.replace(save, save + save, 1),
            source.replace(load, load + load, 1),
            source.replace(save_block, "", 1).replace("  const double *position = wb_gps_get_values(gps);",
                                                        save_block + "  const double *position = wb_gps_get_values(gps);", 1),
            source.replace(save_block, guard + save + "#endif\n", 1),
            source.replace(load, "", 1).replace("    const char *message;", guard + load + "#endif\n    const char *message;", 1),
            source.replace(motor, "", 1),
            source.replace(stop, motor, 1),
            source.replace(load, load + "        wb_robot_step(step);\n", 1),
            source.replace(load, load + "        wb_supervisor_node_reset_physics(self_node);\n", 1),
            source.replace(load, load.replace("self_node", "wb_supervisor_node_get_self()"), 1),
            source.replace("WbNodeRef self_node = wb_supervisor_node_get_self();",
                           "WbNodeRef self_node = wb_supervisor_node_get_self();\n  escape(&self_node);", 1),
            source + "\n" + guard + "#else\nvoid extra(void) {" + load + "}\n#endif\n",
            source + "\n" + guard + "void extra(void) { escape(wb_supervisor_node_load_state); }\n#endif\n",
            source.replace("if (command != CMD_IDLE) {\n        response_error(request.id, \"BUSY\");",
                           "if (0) {\n        response_error(request.id, \"BUSY\");", 1),
            source.replace("        simulation_clock_revoke(&program_clock);\n        stop_motors(m1, m2, m3, m4);\n" +
                           "        // The local load resets native motor modes.",
                           "        stop_motors(m1, m2, m3, m4);\n" +
                           "        // The local load resets native motor modes.", 1),
            source.replace(load, guard + load + "#endif\n", 1),
            source.replace("WbNodeRef self_node = wb_supervisor_node_get_self();",
                           "WbNodeRef self_node = another_body;", 1),
            source.replace(save, save.replace("webeeblocks-reset-origin", "other-state"), 1),
            source.replace(load, load + '        wb_supervisor_field_set_sf_vec3f(translation_field, initial_translation);\n', 1),
        )
        self.assertEqual(len(set(mutations)), len(mutations))
        for index, mutation in enumerate(mutations):
            self.assertNotEqual(source, mutation, f"restore mutation {index} did not apply")
            with self.subTest(index=index), self.assertRaises(ValueError):
                validate(mutation)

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


    def test_route_product_trace_is_read_only_and_cycle_local(self):
        source = SOURCE.read_text()
        marker = '    if (getenv("WBB_GP_PRODUCT_TRACE") &&'
        guard = "#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION\n"
        self.assertEqual(source.count(marker), 1)
        begin = source.index(guard + marker)
        end = source.index("#endif\n", begin) + len("#endif\n")
        block = source[begin:end]
        for profile in ((False, False), (True, False)):
            self.assertNotIn("GP_PRODUCT_SAMPLE", _project(source, *profile))
        self.assertEqual(_project(source, True, True).count("GP_PRODUCT_SAMPLE"), 1)
        mutations = (
            source.replace(block, "", 1),
            source.replace(block, block + block, 1),
            source.replace(block, block.replace(guard, "#ifdef WEBEEBLOCKS_GP_U_COMPOSITION\n"), 1),
            source.replace(block, "", 1).replace("    const char *message;", block + "    const char *message;", 1),
            source.replace(block, "", 1).replace("    previous_time = now;", "    previous_time = now;\n" + block, 1),
            source.replace(block, block.replace("wb_supervisor_node_get_self()", "another_body"), 1),
            source.replace(block, block.replace("gp_vehicle, true, &gp_n", "gp_vehicle, false, &gp_n"), 1),
            source.replace(block, block.replace("gp_vehicle, true, &gp_n", "gp_vehicle, true, &other"), 1),
            source.replace(block, block.replace("<= origin_z", "<= target_z"), 1),
            source.replace(block, block.replace("gp_contact = 1; break;", "gp_contact = 1; land_touchdown = 0; break;"), 1),
            source.replace(block, block.replace("      int gp_contact = -1;", "      int gp_contact = -1;\n      *(&command) = CMD_IDLE;"), 1),
            source.replace(block, block.replace("      int gp_contact = -1;", "      int gp_contact = -1;\n      escape(&land_touchdown);"), 1),
            source.replace(block, block.replace("      int gp_contact = -1;", "      int gp_contact = -1;\n      target_z = origin_z;"), 1),
            source.replace(block, block.replace("      int gp_contact = -1;", "      int gp_contact = -1;\n      int command = CMD_IDLE;"), 1),
            source.replace(block, block.replace("      fflush(stdout);", "      stop_motors(m1, m2, m3, m4);"), 1),
            source.replace(block, block.replace("GP_PRODUCT_SAMPLE t=", "GP_PRODUCT_OTHER t="), 1),
            source + "\nvoid extra(void) { int gp_contact = 0; }\n",
            source + "\nGP_PRODUCT_SAMPLE t=\n",
            source.replace(block, block.replace(guard, guard + "#else\n"), 1),
        )
        self.assertEqual(len(set(mutations)), 19)
        for index, mutation in enumerate(mutations):
            self.assertNotEqual(source, mutation, f"trace mutation {index} did not apply")
            with self.subTest(index=index), self.assertRaises(ValueError):
                validate(mutation)


if __name__ == "__main__":
    unittest.main()
