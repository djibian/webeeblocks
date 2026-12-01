"""G2 route-only 32-ms horizontal/yaw reference knots, 8-ms feedback."""

def compose(source):
    edits = (
        ('  gp_multirate_t gp_xy = {0};',
         '  gp_multirate_t gp_xy = {0};\n  gp_reference_cache_t gp_ref = {0};'),
        ('        memset(&gp_xy, 0, sizeof(gp_xy));',
         '        memset(&gp_xy, 0, sizeof(gp_xy));\n'
         '        memset(&gp_ref, 0, sizeof(gp_ref));'),
        ('      gp_motion_reference(active_value, move_speed_limit, now - action_start,',
         '      gp_reference_cached(&gp_ref, command, active_id, action_start, now,\n'
         '                          active_value, move_speed_limit,'),
        ('      gp_motion_reference(fabs(angle), YAW_RATE_MAX, now - action_start,',
         '      gp_reference_cached(&gp_ref, command, active_id, action_start, now,\n'
         '                          fabs(angle), YAW_RATE_MAX,'),
        ('               gp_xy.ticks, gp_xy.updates);',
         '               gp_xy.ticks, gp_xy.updates);\n'
         '        printf("GP_ROUTE_REFERENCE calls=%llu knots=%llu period_ms=32\\n",\n'
         '               gp_ref.calls, gp_ref.knots);'),
    )
    for old, new in edits:
        if source.count(old) != 1:
            raise RuntimeError('route reference cache anchor drift')
        source = source.replace(old, new, 1)
    return source
