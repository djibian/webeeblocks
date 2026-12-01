"""Route-only synchronous 8-ms feedback; G1 decimation retired after #1114."""

def compose(source):
    edits = (
        ('  gains_pid_t gains;\n',
         '  gp_multirate_t gp_xy = {0};\n  gains_pid_t gains;\n'),
        ('        init_pid_attitude_fixed_height_controller();',
         '        init_pid_attitude_fixed_height_controller();\n'
         '        memset(&gp_xy, 0, sizeof(gp_xy));'),
        ('      pid_velocity_fixed_height_controller(actual, &desired, gains, dt, &power);',
         '      gp_multirate_pid(&gp_xy, actual, &desired, gains, dt, &power);\n'
         '      if (gp_xy.ticks % 125 == 0) {\n'
         '        printf("GP_ROUTE_MULTIRATE ticks=%llu xy_updates=%llu\\n",\n'
         '               gp_xy.ticks, gp_xy.updates);\n'
         '        fflush(stdout);\n'
         '      }'),
    )
    for old, new in edits:
        if source.count(old) != 1:
            raise RuntimeError('route multirate composition anchor drift')
        source = source.replace(old, new, 1)
    return source
