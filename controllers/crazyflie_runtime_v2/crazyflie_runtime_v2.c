#include "simulation_clock.h"
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include <webots/distance_sensor.h>
#include <webots/gps.h>
#include <webots/gyro.h>
#include <webots/inertial_unit.h>
#include <webots/led.h>
#include <webots/motor.h>
#include <webots/plugins/robot_window/default.h>
#include <webots/robot.h>
#include <webots/supervisor.h>

#include "pid_controller.h"
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
#include "../grand_prix_route_flight/gp_route_takeoff_profile.h"
#endif
#include "activity_scene.h"

#define PI 3.14159265358979323846
#define PREFIX "WEBEEBLOCKS_RUNTIME_V2"
#define VX_MAX 0.35
#define POSITION_KP 1.0
#define YAW_KP 1.5
#define YAW_RATE_MAX 0.7
#define POSITION_TOL 0.03
#define YAW_TOL (2.0 * PI / 180.0)
#define SPEED_TOL 0.12
#define YAW_RATE_TOL 0.10
#define VZ_TOL 0.15
#define ALT_TOL 0.05
#define STOP_WINDOW 0.5
#define RESET_WINDOW 0.25
#define RESET_TIMEOUT 5.0
#define ACTION_TIMEOUT 25.0
// Bound the LAND reference slope rather than stepping the height PID to ground.
#define LAND_DESCENT_SPEED 0.15
#define LAND_APPROACH_SPEED 0.40
#define LAND_APPROACH_HEIGHT 0.30

typedef enum {
  CMD_IDLE,
  CMD_TAKEOFF,
  CMD_MOVE,
  CMD_VERTICAL,
  CMD_TURN,
  CMD_WAIT,
  CMD_LAND,
  CMD_RESET
} command_t;

typedef enum {
  REQUEST_INVALID,
  REQUEST_TAKEOFF,
  REQUEST_MOVE,
  REQUEST_VERTICAL,
  REQUEST_TURN,
  REQUEST_WAIT,
  REQUEST_SPEED,
  REQUEST_LIGHT,
  REQUEST_LAND,
  REQUEST_RANGE,
  REQUEST_ELAPSED,
  REQUEST_RESET,
  REQUEST_STOP,
  REQUEST_SCENE
} request_kind_t;

typedef struct {
  int id;
  request_kind_t kind;
  char direction[32];
  char scene_nonce[65];
  double value;
} request_t;

static double clip(double value, double limit) {
  if (value > limit)
    return limit;
  if (value < -limit)
    return -limit;
  return value;
}

static void clip_vector(double *x, double *y, double limit) {
  const double magnitude = hypot(*x, *y);
  if (magnitude > limit && magnitude > 0.0) {
    const double scale = limit / magnitude;
    *x *= scale;
    *y *= scale;
  }
}

// A faster far approach preserves mission timing, while the last 30 cm use
// the independently exercised slow reference slope. This is a setpoint profile,
// not an asserted bound on measured vertical velocity.
static double land_altitude_reference(double start_z, double ground_z, double elapsed) {
  const double approach_distance = fmax(0.0, start_z - ground_z - LAND_APPROACH_HEIGHT);
  const double approach_time = approach_distance / LAND_APPROACH_SPEED;
  if (elapsed <= approach_time)
    return start_z - LAND_APPROACH_SPEED * elapsed;
  return fmax(ground_z, start_z - approach_distance - LAND_DESCENT_SPEED * (elapsed - approach_time));
}

static double motor_power(double value) {
  if (value < 0.0)
    return 0.0;
  if (value > 600.0)
    return 600.0;
  return value;
}

#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
/* Every composed angle path must terminate, including malformed input.
   Do not normalize an invalid IMU observation into a plausible attitude. */
static int gp_valid_attitude(const double *rpy) {
  return rpy && isfinite(rpy[0]) && isfinite(rpy[1]) && isfinite(rpy[2]) &&
    fabs(rpy[0]) <= PI && fabs(rpy[1]) <= PI / 2.0 && fabs(rpy[2]) <= PI;
}
#endif
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
/* The existing PID owns this integral (declared by the #953 diagnostic
 * header in the native prototype); link to it without modifying the PID. */
extern double altitudeIntegrator;
/* Route simulation only: empirical request-admission clearance, not an oracle.
 * Reference: #954 R2025a native run 42878862498 (artifact 13795080041).
 * 32ms controller; 8ms physics; 64ms response budget; assumed >=0.25m/s^2
 * deceleration. The oracle's origin+1.15m ceiling remains unchanged.
 * Positive upward velocity and requested upward travel both add clearance.
 */
static double gp_route_upward_headroom(double measured_vz, double requested_up) {
  if (!isfinite(measured_vz) || !isfinite(requested_up) ||
      requested_up < 0.0) return NAN;
  const double v_up = fmax(0.0, measured_vz);
  const double amplitude_margin = requested_up > 0.0 ?
    0.095 + 0.30 * requested_up : 0.080;
  return amplitude_margin + 0.064 * v_up + v_up * v_up / 0.50;
}

/* Derived from the endpoint constraints of Bitcraze pptraj.c poly7_nojerk,
 * firmware 2026.08, 54f31e243a0b28b67efef5ba20dbb6d9890a5478.
 * Original algorithm: Wolfgang Hoenig and James Alan Preiss (2018), MIT.
 * This normalized, speed-capped piecewise adaptation is not firmware timing.
 */

/* #1114 D2: do not hold roll/pitch across native feedback ticks.
 * Every powered tick uses the same shared velocity/height/attitude PID,
 * with the actual measured dt. Only the analytic reference cache is
 * multi-rate (32-ms knots); range, safety and motor latch are unchanged.
 * Keep the existing counters for comparable native diagnostic logs. */
typedef struct {
  unsigned long long ticks, updates;
} gp_multirate_t;

static void gp_multirate_pid(gp_multirate_t *s, actual_state_t actual,
                            desired_state_t *desired, gains_pid_t gains,
                            double dt, motor_power_t *power) {
  pid_velocity_fixed_height_controller(actual, desired, gains, dt, power);
  ++s->ticks;
  ++s->updates;
}

static double gp_move_ramp_position(double u) {
  return u*u*u*u * (1.0 + u*(0.6 + u*(-2.0 + u*(6.0/7.0))));
}
static double gp_move_ramp_speed(double u) {
  return u*u*u * (4.0 + u*(3.0 + u*(-12.0 + 6.0*u)));
}
static void gp_motion_reference(double distance, double limit, double elapsed,
                              double *fraction, double *speed, double *duration) {
  const double ramp = 1.0 / POSITION_KP;
  const double ratio = 16.0 / 35.0;
  const double travel = distance / limit;
  elapsed = fmax(0.0, elapsed);
  if (travel <= 2.0 * ratio * ramp) {
    /* Preserve the two-ramp time scale even for tiny moves. A speed-only
     * duration collapses as distance tends to zero and excites the velocity
     * loop (native A7 run 45599318202, 4 cm command / >0.50 m/s actual). */
    *duration = fmax(2.0 * ramp, travel / ratio);
    const double u = fmin(1.0, elapsed / *duration);
    const double q = 1.0 - u;
    *fraction = u*u*u*u * (35.0 + u*(-84.0 + u*(70.0 - 20.0*u)));
    *speed = (distance / *duration) * 140.0*u*u*u*q*q*q;
  } else {
    const double cruise = travel - 2.0 * ratio * ramp;
    *duration = 2.0 * ramp + cruise;
    if (elapsed < ramp) {
      const double u = elapsed / ramp;
      *fraction = limit*ramp*gp_move_ramp_position(u) / distance;
      *speed = limit*gp_move_ramp_speed(u);
    } else if (elapsed < ramp + cruise) {
      *fraction = limit*(ratio*ramp + elapsed - ramp) / distance;
      *speed = limit;
    } else {
      const double u = fmax(0.0, (*duration - elapsed) / ramp);
      *fraction = 1.0 - limit*ramp*gp_move_ramp_position(u) / distance;
      *speed = limit*gp_move_ramp_speed(u);
    }
  }
  if (elapsed >= *duration) { *fraction = 1.0; *speed = 0.0; }
}


/* Cache the analytic trajectory, not a measured pose or a safety decision.
 * Each 32-ms segment is interpolated at the native 8-ms pilot tick.
 * A command/epoch transition rebuilds the cache; the exact endpoint and
 * original reference duration remain authoritative for completion. */
typedef struct {
  int valid, mode, request;
  long long segment;
  double start, distance, limit, duration, lo, hi, f0, f1, v0, v1;
  unsigned long long calls, knots;
} gp_reference_cache_t;

static void gp_reference_cached(gp_reference_cache_t *c, int mode, int request,
                                double start, double now, double distance, double limit,
                                double *fraction, double *speed, double *duration) {
  const double elapsed = fmax(0.0, now - start);
  const long long segment = llround(elapsed * 1000.0) / 32;
  const int same = c->valid && c->mode == mode && c->request == request &&
                   c->start == start && c->distance == distance && c->limit == limit;
  ++c->calls;
  if (!same || (segment != c->segment && elapsed < c->duration)) {
    const double lo = segment * 0.032;
    if (same && segment == c->segment + 1 && c->hi == lo) {
      c->f0 = c->f1; c->v0 = c->v1;
    } else {
      gp_motion_reference(distance, limit, lo, &c->f0, &c->v0, &c->duration);
      ++c->knots;
    }
    c->lo = lo;
    c->hi = fmin(c->duration, (segment + 1) * 0.032);
    gp_motion_reference(distance, limit, c->hi, &c->f1, &c->v1, &c->duration);
    ++c->knots;
    c->valid = 1; c->mode = mode; c->request = request; c->segment = segment;
    c->start = start; c->distance = distance; c->limit = limit;
  }
  *duration = c->duration;
  if (elapsed >= c->duration) { *fraction = 1.0; *speed = 0.0; return; }
  const double u = fmin(1.0, fmax(0.0, (elapsed - c->lo) / (c->hi - c->lo)));
  *fraction = fmin(1.0, fmax(0.0, c->f0 + u * (c->f1 - c->f0)));
  *speed = fmin(limit, fmax(0.0, c->v0 + u * (c->v1 - c->v0)));
}

#endif
static double wrap_angle(double angle) {
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
  if (!isfinite(angle)) return NAN;
  angle = fmod(angle, 2.0 * PI);
  if (angle > PI) angle -= 2.0 * PI;
  if (angle <= -PI) angle += 2.0 * PI;
#else
  while (angle > PI)
    angle -= 2.0 * PI;
  while (angle <= -PI)
    angle += 2.0 * PI;
#endif
  return angle;
}

static void stop_motors(WbDeviceTag m1, WbDeviceTag m2, WbDeviceTag m3, WbDeviceTag m4) {
  wb_motor_set_velocity(m1, 0.0);
  wb_motor_set_velocity(m2, 0.0);
  wb_motor_set_velocity(m3, 0.0);
  wb_motor_set_velocity(m4, 0.0);
}

// Contact starts the unpowered settling phase; it does not acknowledge LAND.
// Keep the original height/vertical-speed window and timeout below. Continuing
// an airborne PID through an impact can turn a small rebound into powered slip.
static int land_has_ground_contact(double z, double ground_z) {
  if (!isfinite(z) || !isfinite(ground_z) || fabs(z - ground_z) > ALT_TOL)
    return 0;
  int count = 0;
  const WbContactPoint *points = wb_supervisor_node_get_contact_points(
    wb_supervisor_node_get_self(), true, &count);
  for (int i = 0; points && i < count; ++i) {
    if (isfinite(points[i].point[2]) && points[i].point[2] <= ground_z)
      return 1;
  }
  return 0;
}

static void send_text(const char *text) {
  wb_robot_wwi_send_text(text);
  printf("%s\n", text);
  fflush(stdout);
}

static void response_ok(int id) {
  char message[128];
  snprintf(message, sizeof(message), PREFIX " RESPONSE %d OK", id);
  send_text(message);
}

static void response_value(int id, double value) {
  char message[160];
  snprintf(message, sizeof(message), PREFIX " RESPONSE %d VALUE %.9f", id, value);
  send_text(message);
}

static void response_error(int id, const char *reason) {
  char message[160];
  snprintf(message, sizeof(message), PREFIX " RESPONSE %d ERR %s", id, reason);
  send_text(message);
}

static int extract_id(const char *message) {
  int id = -1;
  if (message)
    sscanf(message, PREFIX " REQUEST %d", &id);
  return id;
}

static request_t parse_request(const char *message) {
  request_t request;
  memset(&request, 0, sizeof(request));
  request.id = -1;
  request.kind = REQUEST_INVALID;

  int id = -1;
  double value = 0.0;
  char direction[32] = {0};
  char command[32] = {0};
  char extra[2] = {0};

  char scene_nonce[65] = {0};
  if (sscanf(message, PREFIX " REQUEST %d SCENE %31s %64s %1s", &id, direction, scene_nonce, extra) == 3 &&
      strlen(scene_nonce) == 64 && strspn(scene_nonce, "0123456789abcdef") == 64) {
    request.id = id;
    request.kind = REQUEST_SCENE;
    strncpy(request.direction, direction, sizeof(request.direction) - 1);
    memcpy(request.scene_nonce, scene_nonce, sizeof(scene_nonce));
    return request;
  }

  if (sscanf(message, PREFIX " REQUEST %d SCENE %31s %1s", &id, direction, extra) == 2) {
    request.id = id;
    request.kind = REQUEST_SCENE;
    strncpy(request.direction, direction, sizeof(request.direction) - 1);
    return request;
  }

  if (sscanf(message, PREFIX " REQUEST %d TAKEOFF %lf %1s", &id, &value, extra) == 2) {
    request.id = id;
    request.kind = REQUEST_TAKEOFF;
    request.value = value;
    return request;
  }
  if (sscanf(message, PREFIX " REQUEST %d MOVE %31s %lf %1s", &id, direction, &value, extra) == 3) {
    request.id = id;
    request.kind = REQUEST_MOVE;
    request.value = value;
    strncpy(request.direction, direction, sizeof(request.direction) - 1);
    return request;
  }
  if (sscanf(message, PREFIX " REQUEST %d VERTICAL %31s %lf %1s", &id, direction, &value, extra) == 3) {
    request.id = id;
    request.kind = REQUEST_VERTICAL;
    request.value = value;
    strncpy(request.direction, direction, sizeof(request.direction) - 1);
    return request;
  }
  if (sscanf(message, PREFIX " REQUEST %d TURN %lf %1s", &id, &value, extra) == 2) {
    request.id = id;
    request.kind = REQUEST_TURN;
    request.value = value;
    return request;
  }
  if (sscanf(message, PREFIX " REQUEST %d WAIT %lf %1s", &id, &value, extra) == 2) {
    request.id = id;
    request.kind = REQUEST_WAIT;
    request.value = value;
    return request;
  }
  if (sscanf(message, PREFIX " REQUEST %d SPEED %lf %1s", &id, &value, extra) == 2) {
    request.id = id;
    request.kind = REQUEST_SPEED;
    request.value = value;
    return request;
  }
  if (sscanf(message, PREFIX " REQUEST %d LIGHT %31s %1s", &id, direction, extra) == 2) {
    request.id = id;
    request.kind = REQUEST_LIGHT;
    strncpy(request.direction, direction, sizeof(request.direction) - 1);
    return request;
  }
  if (sscanf(message, PREFIX " REQUEST %d RANGE %31s %1s", &id, direction, extra) == 2) {
    request.id = id;
    request.kind = REQUEST_RANGE;
    strncpy(request.direction, direction, sizeof(request.direction) - 1);
    return request;
  }
  if (sscanf(message, PREFIX " REQUEST %d %31s %1s", &id, command, extra) == 2) {
    request.id = id;
    if (strcmp(command, "LAND") == 0)
      request.kind = REQUEST_LAND;
    else if (strcmp(command, "ELAPSED") == 0)
      request.kind = REQUEST_ELAPSED;
    else if (strcmp(command, "RESET") == 0)
      request.kind = REQUEST_RESET;
    else if (strcmp(command, "STOP") == 0)
      request.kind = REQUEST_STOP;
    return request;
  }

  request.id = extract_id(message);
  return request;
}

static void trace_range(const char *direction, double value) {
  printf(PREFIX " TRACE RANGE %s value=%.9f\n", direction, value);
  fflush(stdout);
}

static void trace_takeoff(double value) {
  printf(PREFIX " TRACE TAKEOFF height=%.9f stop=1\n", value);
  fflush(stdout);
}

static void trace_move(const char *direction, double value) {
  printf(PREFIX " TRACE MOVE %s distance=%.9f stop=1\n", direction, value);
  fflush(stdout);
}

static void trace_vertical(const char *direction, double value) {
  printf(PREFIX " TRACE VERTICAL %s distance=%.9f stop=1\n", direction, value);
  fflush(stdout);
}

static void trace_turn(double value) {
  printf(PREFIX " TRACE TURN angle_deg=%.9f stop=1\n", value);
  fflush(stdout);
}

static void trace_wait(double seconds, double elapsed) {
  printf(PREFIX " TRACE WAIT seconds=%.9f elapsed=%.9f stop=1\n", seconds, elapsed);
  fflush(stdout);
}

static void trace_speed(double speed_m_s) {
  printf(PREFIX " TRACE SPEED speed_m_s=%.9f\n", speed_m_s);
  fflush(stdout);
}

static int light_value(const char *color, int *value) {
  if (strcmp(color, "off") == 0)
    *value = 0x000000;
  else if (strcmp(color, "red") == 0)
    *value = 0xff0000;
  else if (strcmp(color, "green") == 0)
    *value = 0x00ff00;
  else if (strcmp(color, "blue") == 0)
    *value = 0x0000ff;
  else if (strcmp(color, "yellow") == 0)
    *value = 0xffff00;
  else if (strcmp(color, "white") == 0)
    *value = 0xffffff;
  else
    return 0;
  return 1;
}

static void trace_light(const char *color, int value) {
  printf(PREFIX " TRACE LIGHT color=%s rgb=%06x\n", color, value & 0xffffff);
  fflush(stdout);
}

static void trace_land(void) {
  printf(PREFIX " TRACE LAND stop=1\n");
  fflush(stdout);
}

static void trace_reset(double x, double y, double z, double origin_x, double origin_y, double origin_z) {
  printf(PREFIX " TRACE RESET x=%.9f y=%.9f z=%.9f origin_x=%.9f origin_y=%.9f origin_z=%.9f\n",
         x, y, z, origin_x, origin_y, origin_z);
  fflush(stdout);
}

int main(void) {
  wb_robot_init();
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
  const int step = 8; /* Experimental 125 Hz control. */
  const int range_step = 32; /* Preserve range acquisition. */
#elif defined(WEBEEBLOCKS_GP_U_COMPOSITION)
  const int step = 32; /* Preserve the shared PID/sensor update period. */
#else
  const int step = (int)wb_robot_get_basic_time_step();
#endif

  WbDeviceTag m1 = wb_robot_get_device("m1_motor");
  WbDeviceTag m2 = wb_robot_get_device("m2_motor");
  WbDeviceTag m3 = wb_robot_get_device("m3_motor");
  WbDeviceTag m4 = wb_robot_get_device("m4_motor");
  WbDeviceTag gps = wb_robot_get_device("gps");
  WbDeviceTag imu = wb_robot_get_device("inertial_unit");
  WbDeviceTag gyro = wb_robot_get_device("gyro");
  WbDeviceTag range_front = wb_robot_get_device("range_front");
  WbDeviceTag range_back = wb_robot_get_device("range_back");
  WbDeviceTag range_left = wb_robot_get_device("range_left");
  WbDeviceTag range_right = wb_robot_get_device("range_right");
  WbDeviceTag range_up = wb_robot_get_device("range_up");
  WbDeviceTag color_led = wb_robot_get_device("color_led");

  if (!m1 || !m2 || !m3 || !m4 || !gps || !imu || !gyro || !range_front || !range_back || !range_left || !range_right || !range_up || !color_led) {
    fprintf(stderr, PREFIX " FATAL missing required Webots device\n");
    wb_robot_cleanup();
    return 1;
  }

  WbNodeRef self_node = wb_supervisor_node_get_self();
  WbFieldRef translation_field = self_node ? wb_supervisor_node_get_field(self_node, "translation") : 0;
  WbFieldRef rotation_field = self_node ? wb_supervisor_node_get_field(self_node, "rotation") : 0;
  if (!self_node || !translation_field || !rotation_field) {
    fprintf(stderr, PREFIX " FATAL supervisor reset fields unavailable\n");
    wb_robot_cleanup();
    return 1;
  }
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
#else
  const double *initial_translation_ref = wb_supervisor_field_get_sf_vec3f(translation_field);
  const double *initial_rotation_ref = wb_supervisor_field_get_sf_rotation(rotation_field);
  double initial_translation[3] = {initial_translation_ref[0], initial_translation_ref[1], initial_translation_ref[2]};
  double initial_rotation[4] = {initial_rotation_ref[0], initial_rotation_ref[1], initial_rotation_ref[2], initial_rotation_ref[3]};
#endif

  wb_motor_set_position(m1, INFINITY);
  wb_motor_set_position(m2, INFINITY);
  wb_motor_set_position(m3, INFINITY);
  wb_motor_set_position(m4, INFINITY);
  stop_motors(m1, m2, m3, m4);

  wb_gps_enable(gps, step);
  wb_inertial_unit_enable(imu, step);
  wb_gyro_enable(gyro, step);
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
  wb_distance_sensor_enable(range_front, range_step);
  wb_distance_sensor_enable(range_back, range_step);
  wb_distance_sensor_enable(range_left, range_step);
  wb_distance_sensor_enable(range_right, range_step);
  wb_distance_sensor_enable(range_up, range_step);
#else
  wb_distance_sensor_enable(range_front, step);
  wb_distance_sensor_enable(range_back, step);
  wb_distance_sensor_enable(range_left, step);
  wb_distance_sensor_enable(range_right, step);
  wb_distance_sensor_enable(range_up, step);
#endif
  wb_led_set(color_led, 0);
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
  wb_supervisor_node_save_state(self_node, "webeeblocks-reset-origin");
#endif

  while (wb_robot_step(step) != -1 && wb_robot_get_time() < 2.0) {
  }

  const double *position = wb_gps_get_values(gps);
  const double *rpy = wb_inertial_unit_get_roll_pitch_yaw(imu);
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
  if (!position || !isfinite(position[0]) || !isfinite(position[1]) ||
      !isfinite(position[2]) || !gp_valid_attitude(rpy)) {
    fprintf(stderr, "GP_U_PREPARE_ERROR invalid_initial_pose\n");
    wb_robot_cleanup(); return 1;
  }
#endif
  const double origin_x = position[0];
  const double origin_y = position[1];
  const double origin_z = position[2];
  const double origin_roll = rpy[0];
  const double origin_pitch = rpy[1];
  const double origin_yaw = rpy[2];
  double target_x = origin_x;
  double target_y = origin_y;
  double target_z = origin_z;
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
  gp_route_takeoff_profile_t gp_route_takeoff = {origin_z, 0.0};
#endif
  double target_yaw = origin_yaw;

  double previous_x = position[0];
  double previous_y = position[1];
  double previous_z = position[2];
  double previous_time = wb_robot_get_time();

  simulation_clock_t program_clock = {0.0, 0.0, 0};
  int airborne = 0;
  int failsafe_latched = 0;
  command_t command = CMD_IDLE;
  int active_id = -1;
  double active_value = 0.0;
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
  double gp_move_start_x = origin_x, gp_move_start_y = origin_y;
  double gp_turn_start_yaw = origin_yaw;
#endif
  double move_speed_limit = VX_MAX;
  char active_direction[32] = {0};
  double stable_since = -1.0;
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
  double gp_ground_since = -1.0;
#endif
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
  double gp_land_contact_since = -1.0;
#endif
  double action_start = 0.0;
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
  /* Native LAND contact diagnostics: observational, never decision authority. */
  double gp_land_diag_at = -1.0;
  int gp_land_diag_id = -1;
  unsigned long gp_land_diag_count = 0;
  unsigned long gp_land_diag_fails[9] = {0};
#endif
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
  int gp_route_move_completed = 0;
#endif
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
  double gp_a6_recovery_speed = 0.0;
  double gp_a7_recovery_speed = 0.0;
#endif
  double land_start_z = origin_z;
  int land_touchdown = 0;
  // Diagnostic only: count completed RESET samples before a timeout.
  unsigned long reset_pose_bad_samples = 0;
  unsigned long reset_motion_bad_samples = 0;
  unsigned long reset_both_ready_samples = 0;
  double reset_max_stable = 0.0;

#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
  gp_multirate_t gp_xy = {0};
  gp_reference_cache_t gp_ref = {0};
#endif
  gains_pid_t gains;
  memset(&gains, 0, sizeof(gains));
  gains.kp_att_y = 1.0;
  gains.kd_att_y = 0.5;
  gains.kp_att_rp = 0.5;
  gains.kd_att_rp = 0.1;
  gains.kp_vel_xy = 2.0;
  gains.kd_vel_xy = 0.5;
  gains.kp_z = 10.0;
  gains.ki_z = 5.0;
  gains.kd_z = 5.0;
  init_pid_attitude_fixed_height_controller();

  actual_state_t actual;
  desired_state_t desired;
  motor_power_t power;
  memset(&actual, 0, sizeof(actual));
  memset(&desired, 0, sizeof(desired));
  memset(&power, 0, sizeof(power));

#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
  if ((long long)llround(wb_robot_get_basic_time_step()) != 8) {
    fprintf(stderr, "GP_U_PREPARE_ERROR required_basic_step_ms=8\n");
    wb_robot_cleanup(); return 1;
  }
#endif
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
  if (wb_gps_get_sampling_period(gps) != step ||
      wb_inertial_unit_get_sampling_period(imu) != step ||
      wb_gyro_get_sampling_period(gyro) != step) {
    fprintf(stderr, "GP_ROUTE_CONTROL_PERIOD_MISMATCH\n");
    wb_robot_cleanup(); return 1;
  }
  printf("GP_ROUTE_CONTROL_TIMING physics_ms=%d control_ms=%d range_ms=%d\n",
         (int)wb_robot_get_basic_time_step(), step, range_step);
  fflush(stdout);
#endif
  send_text(PREFIX " READY");

#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
  while (wb_robot_step(gp_u_next_step(step)) != -1) {
#else
  while (wb_robot_step(step) != -1) {
#endif
    const double now = wb_robot_get_time();
    const double dt = now - previous_time;
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
    if (dt <= 0.0) {
      gp_ground_since = -1.0;
      stable_since = -1.0;
      continue;
    }
#else
    if (dt <= 0.0)
      continue;
#endif

    position = wb_gps_get_values(gps);
    rpy = wb_inertial_unit_get_roll_pitch_yaw(imu);
    const double *gyro_values = wb_gyro_get_values(gyro);
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
    /* Unavailable native measurements must revoke confirmation, not crash. */
    const double gp_missing[3] = {NAN, NAN, NAN};
    if (!position) position = gp_missing;
    if (!gp_valid_attitude(rpy)) rpy = gp_missing;
    if (!gyro_values) gyro_values = gp_missing;
#endif
    const double x = position[0];
    const double y = position[1];
    const double z = position[2];
    const double yaw = rpy[2];
    const double vx_global = (x - previous_x) / dt;
    const double vy_global = (y - previous_y) / dt;
    const double vz = (z - previous_z) / dt;
    const double cy = cos(yaw);
    const double sy = sin(yaw);

    actual.roll = rpy[0];
    actual.pitch = rpy[1];
    actual.yaw_rate = gyro_values[2];
    actual.altitude = z;
    actual.vx = vx_global * cy + vy_global * sy;
    actual.vy = -vx_global * sy + vy_global * cy;

    desired.roll = 0.0;
    desired.pitch = 0.0;
    desired.vx = 0.0;
    desired.vy = 0.0;
    desired.yaw_rate = 0.0;
    desired.altitude = airborne ? target_z : origin_z;

#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
    /* IDLE/airborne=0 also follows UNSAFE_OR_TIMEOUT: it is not a pose.
       Confirm fresh, finite ground observations independently of command state.
       A lost sample/gap revokes the whole continuous stability window. */
#endif
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
    const int gp_control_sample = isfinite(now) && isfinite(dt) && dt <= 0.008001 &&
      wb_gps_get_sampling_period(gps) == step &&
      wb_inertial_unit_get_sampling_period(imu) == step &&
      wb_gyro_get_sampling_period(gyro) == step &&
#elif defined(WEBEEBLOCKS_GP_U_COMPOSITION)
    const int gp_control_sample = isfinite(now) && isfinite(dt) && dt <= 0.032001 &&
#endif
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
      isfinite(x) && isfinite(y) && isfinite(z) && isfinite(origin_z) &&
      isfinite(vx_global) && isfinite(vy_global) && isfinite(vz) &&
      isfinite(rpy[0]) && isfinite(rpy[1]) && isfinite(rpy[2]) &&
      isfinite(gyro_values[0]) && isfinite(gyro_values[1]) && isfinite(gyro_values[2]);
    const int gp_ground_sample = gp_control_sample &&
      fabs(z - origin_z) < ALT_TOL && hypot(vx_global, vy_global) < SPEED_TOL &&
      fabs(vz) < VZ_TOL && fabs(rpy[0] - origin_roll) < YAW_TOL &&
      fabs(rpy[1] - origin_pitch) < YAW_TOL &&
      fabs(gyro_values[0]) < YAW_RATE_TOL && fabs(gyro_values[1]) < YAW_RATE_TOL &&
      fabs(gyro_values[2]) < YAW_RATE_TOL;
    if (!gp_ground_sample) gp_ground_since = -1.0;
    else if (gp_ground_since < 0.0) gp_ground_since = now;
#endif
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
    const int gp_land_contact_sampled = command == CMD_LAND;
    const int gp_land_contact_before_requests = gp_land_contact_sampled && land_has_ground_contact(z, origin_z);
    if (gp_land_contact_before_requests && !land_touchdown) {
      land_touchdown = 1;
      stop_motors(m1, m2, m3, m4);
      printf(PREFIX " TRACE LAND_TOUCHDOWN time=%.9f\n", now);
      fflush(stdout);
    }
#endif
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
    /* After genuine touchdown, compare exact raw sensor inputs with each
       * unchanged GP ground predicate. Counts include intermediate failures
       * (which a half-second snapshot alone could miss). Not used by control. */
    if (command == CMD_LAND && land_touchdown) {
      if (gp_land_diag_id != active_id) {
        gp_land_diag_id = active_id;
        gp_land_diag_at = -1.0;
        gp_land_diag_count = 0;
        for (int k = 0; k < 9; ++k) gp_land_diag_fails[k] = 0;
      }
      const int gp_land_bad[9] = {
        !gp_control_sample,
        !(fabs(z - origin_z) < ALT_TOL),
        !(hypot(vx_global, vy_global) < SPEED_TOL),
        !(fabs(vz) < VZ_TOL),
        !(fabs(rpy[0] - origin_roll) < YAW_TOL),
        !(fabs(rpy[1] - origin_pitch) < YAW_TOL),
        !(fabs(gyro_values[0]) < YAW_RATE_TOL),
        !(fabs(gyro_values[1]) < YAW_RATE_TOL),
        !(fabs(gyro_values[2]) < YAW_RATE_TOL)
      };
      ++gp_land_diag_count;
      for (int k = 0; k < 9; ++k)
        if (gp_land_bad[k]) ++gp_land_diag_fails[k];
      if (gp_land_diag_at < 0.0 || now - gp_land_diag_at >= 0.5) {
        int gp_contact_count = 0;
        const WbContactPoint *gp_contacts =
          wb_supervisor_node_get_contact_points(self_node, true, &gp_contact_count);
        double gp_lowest_contact = NAN;
        for (int k = 0; gp_contacts && k < gp_contact_count; ++k)
          if (isfinite(gp_contacts[k].point[2]) &&
              (!isfinite(gp_lowest_contact) || gp_contacts[k].point[2] < gp_lowest_contact))
            gp_lowest_contact = gp_contacts[k].point[2];
        printf("GP_U_LAND_DIAG t=%.6f id=%d ground=%d window=%.6f "
               "dt=%.6f z=%.8f origin_z=%.8f vx=%.6f vy=%.6f vz=%.6f "
               "roll=%.6f pitch=%.6f origin_roll=%.6f origin_pitch=%.6f "
               "gyro=%.6f,%.6f,%.6f contacts=%d lowest_contact=%.8f "
               "samples=%lu reject=control:%lu,z:%lu,xy:%lu,vz:%lu,"
               "roll:%lu,pitch:%lu,gx:%lu,gy:%lu,gz:%lu\n",
               now, active_id, gp_ground_sample,
               gp_ground_since < 0.0 ? -1.0 : now - gp_ground_since,
               dt, z, origin_z, vx_global, vy_global, vz,
               rpy[0], rpy[1], origin_roll, origin_pitch,
               gyro_values[0], gyro_values[1], gyro_values[2],
               gp_contact_count, gp_lowest_contact, gp_land_diag_count,
               gp_land_diag_fails[0], gp_land_diag_fails[1],
               gp_land_diag_fails[2], gp_land_diag_fails[3],
               gp_land_diag_fails[4], gp_land_diag_fails[5],
               gp_land_diag_fails[6], gp_land_diag_fails[7], gp_land_diag_fails[8]);
        fflush(stdout);
        gp_land_diag_at = now;
        gp_land_diag_count = 0;
        for (int k = 0; k < 9; ++k) gp_land_diag_fails[k] = 0;
      }
    }
    const int gp_pose_confirmed = !airborne && command == CMD_IDLE &&
      gp_ground_since >= 0.0 && now - gp_ground_since >= STOP_WINDOW;
#endif
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
    /* Host-only evidence, measured on this Robot, after the native step.
       Verify the effective 32-ms device periods without assuming phase zero. */
    const double gp_route_ranges[5] = {
      wb_distance_sensor_get_value(range_front) / 1000.0,
      wb_distance_sensor_get_value(range_back) / 1000.0,
      wb_distance_sensor_get_value(range_left) / 1000.0,
      wb_distance_sensor_get_value(range_right) / 1000.0,
      wb_distance_sensor_get_value(range_up) / 1000.0
    };
    const int gp_route_periods_valid =
      wb_distance_sensor_get_sampling_period(range_front) == range_step &&
      wb_distance_sensor_get_sampling_period(range_back) == range_step &&
      wb_distance_sensor_get_sampling_period(range_left) == range_step &&
      wb_distance_sensor_get_sampling_period(range_right) == range_step &&
      wb_distance_sensor_get_sampling_period(range_up) == range_step;
    gp_route_observe_native(now, gp_control_sample && gp_route_periods_valid,
                            gp_pose_confirmed, gp_route_ranges);
#endif
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
    if (gp_u_deadline(now, gp_pose_confirmed)) {
      simulation_clock_revoke(&program_clock);
      const int interrupted_id = active_id;
      if (active_id >= 1) response_error(active_id, "TIME_LIMIT");
#endif
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
      gp_a6_recovery_speed = 0.0;
      gp_a7_recovery_speed = 0.0;
      const double retreat_distance = 0.12;
      const double move_cos = cos(target_yaw), move_sin = sin(target_yaw);
      const double to_target_x = target_x - x, to_target_y = target_y - y;
      const double remaining = to_target_x * move_cos + to_target_y * move_sin;
      const double sideways = to_target_y * move_cos - to_target_x * move_sin;
      const int backtrack = gp_control_sample && gp_route_periods_valid &&
        command == CMD_MOVE && strcmp(active_direction, "forward") == 0 &&
        fabs(wrap_angle(yaw - target_yaw)) < YAW_TOL &&
        fabs(sideways) < POSITION_TOL && active_value - remaining >= retreat_distance &&
        gp_route_ranges[0] >= 0.0 && gp_route_ranges[0] < 0.12 &&
        gp_route_ranges[1] > 0.25 && gp_route_ranges[1] <= 2.001 &&
        gp_route_a6_envelope_contact(now);
      target_x = x; target_y = y; target_yaw = yaw; target_z = origin_z;
      if (backtrack) {
        target_x -= retreat_distance * move_cos;
        target_y -= retreat_distance * move_sin;
        gp_a6_recovery_speed = fmin(0.14, move_speed_limit);
        printf("GP_U_A6_RETREAT t=%.9f front=%.9f back=%.9f\n",
               now, gp_route_ranges[0], gp_route_ranges[1]);
        fflush(stdout);
      }
      if (gp_control_sample && gp_route_periods_valid &&
          command == CMD_MOVE && strcmp(active_direction, "forward") == 0 &&
          gp_route_ranges[0] >= 0.0 && gp_route_ranges[0] < 0.12 &&
          gp_route_ranges[1] > 0.25 && gp_route_ranges[1] <= 2.001 &&
          hypot(vx_global, vy_global) <= 0.15 && fabs(vz) <= 0.03) {
        const int direction = gp_route_a7_retreat(now);
        if (direction >= 0 &&
            fabs(wrap_angle(yaw - direction * PI / 2.0)) < YAW_TOL) {
          const int forward_x[] = {1, 0, -1, 0}, forward_y[] = {0, 1, 0, -1};
          target_x -= retreat_distance * forward_x[direction];
          target_y -= retreat_distance * forward_y[direction];
          gp_a7_recovery_speed = fmin(0.14, move_speed_limit);
          printf("GP_U_A7_RETREAT t=%.9f x=%.9f y=%.9f target_x=%.9f target_y=%.9f\n",
                 now, x, y, target_x, target_y);
          fflush(stdout);
        }
      }
#elif defined(WEBEEBLOCKS_GP_U_COMPOSITION)
      target_x = x; target_y = y; target_yaw = yaw; target_z = origin_z;
#endif
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
      land_start_z = z; /* Immediate LAND reference starts at the expiry pose. */
#endif
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
      /* Preserve any earlier motor cutoff, even after a mode change. */
      gp_land_contact_since = -1.0;
#elif defined(WEBEEBLOCKS_GP_U_COMPOSITION)
      land_touchdown = 0;
#endif
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
      airborne = 1; /* Native LAND also completes if already grounded. */
      command = CMD_LAND; active_id = 2147483646;
      active_value = 0.0; active_direction[0] = '\0';
      stable_since = -1.0; action_start = now;
      printf("GP_U_DEADLINE time_ms=%lld command=LAND interrupted_id=%d\n",
             (long long)llround(now * 1000.0), interrupted_id);
      fflush(stdout);
    }
#endif
    const char *message;
    while (
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
      /* Re-evaluate after each runtime request, before draining the broker.
         An admitted TAKEOFF/RESET in this same tick must close file access. */
      gp_u_file_idle(command == CMD_IDLE && !airborne && gp_ground_sample),
#endif
      (message = wb_robot_wwi_receive_text()) != NULL) {
      if (strncmp(message, PREFIX " REQUEST ", strlen(PREFIX " REQUEST ")) != 0)
        continue;
      request_t request = parse_request(message);
      if (request.id < 1)
        continue;
      if (request.kind == REQUEST_INVALID) {
        response_error(request.id, "INVALID_REQUEST");
        continue;
      }
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
      /* The deadline already ran for this tick. Refuse malformed samples
         before any command can consume them; RESET still times out natively. */
      if (!gp_control_sample) {
        response_error(request.id, "UNSAFE_OR_TIMEOUT");
        continue;
      }
#endif
      if (request.kind == REQUEST_STOP) {
        simulation_clock_revoke(&program_clock);
        if (command == CMD_RESET) {
          response_error(request.id, "NOT_RUNNING");
          continue;
        }
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        if (command == CMD_LAND && active_id == 2147483646) {
          response_error(request.id, "TIME_LIMIT");
          continue;
        }
#endif
        if (active_id >= 1)
          response_error(active_id, "USER_STOPPED");
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        if (command == CMD_LAND && active_id != 2147483646) {
          if (active_id >= 1) gp_route_stop_land();
          active_id = -1; failsafe_latched = 1;
          stable_since = -1.0;
          gp_land_contact_since = -1.0;
          response_ok(request.id);
          continue; /* Retain LAND until independent ownership, including pre-contact STOP. */
        }
#endif
        target_x = x;
        target_y = y;
        target_z = z;
        target_yaw = yaw;
        airborne = z > origin_z + ALT_TOL ? 1 : 0;
        failsafe_latched = 1;
        command = CMD_IDLE;
        active_id = -1;
        active_value = 0.0;
        active_direction[0] = '\0';
        stable_since = -1.0;
        response_ok(request.id);
        if (!airborne)
          stop_motors(m1, m2, m3, m4);
        continue;
      }
      if (command != CMD_IDLE) {
        response_error(request.id, "BUSY");
        continue;
      }
      if (request.kind == REQUEST_RESET) {
        simulation_clock_revoke(&program_clock);
        stop_motors(m1, m2, m3, m4);
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        // The local load resets native motor modes. Restore zero thrust.
        wb_supervisor_node_load_state(self_node, "webeeblocks-reset-origin");
        wb_motor_set_position(m1, INFINITY);
        wb_motor_set_position(m2, INFINITY);
        wb_motor_set_position(m3, INFINITY);
        wb_motor_set_position(m4, INFINITY);
        stop_motors(m1, m2, m3, m4);
#else
        wb_supervisor_field_set_sf_vec3f(translation_field, initial_translation);
        wb_supervisor_field_set_sf_rotation(rotation_field, initial_rotation);
        wb_supervisor_node_reset_physics(self_node);
#endif
        wb_led_set(color_led, 0);
        init_pid_attitude_fixed_height_controller();
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        memset(&gp_xy, 0, sizeof(gp_xy));
        memset(&gp_ref, 0, sizeof(gp_ref));
#endif
        airborne = 0;
        failsafe_latched = 0;
        target_x = origin_x;
        target_y = origin_y;
        target_z = origin_z;
        target_yaw = origin_yaw;
        active_id = request.id;
        active_value = 0.0;
        active_direction[0] = '\0';
        move_speed_limit = VX_MAX;
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
        gp_ground_since = -1.0; /* Require post-teleport observations. */
#endif
        command = CMD_RESET;
        stable_since = -1.0;
        reset_pose_bad_samples = 0;
        reset_motion_bad_samples = 0;
        reset_both_ready_samples = 0;
        reset_max_stable = 0.0;
        action_start = now;
        continue;
      }
      if (failsafe_latched) {
        response_error(request.id, "RESET_REQUIRED");
        continue;
      }
      if (request.kind == REQUEST_SCENE) {
        if (airborne || hypot(x - origin_x, y - origin_y) > POSITION_TOL ||
            fabs(z - origin_z) > ALT_TOL || hypot(vx_global, vy_global) > SPEED_TOL || fabs(vz) > VZ_TOL) {
          response_error(request.id, "RESET_REQUIRED");
        } else if (!webeeblocks_select_activity_scene(request.direction)) {
          response_error(request.id, "SCENE_UNAVAILABLE");
        } else {
          if (request.scene_nonce[0]) {
            char acknowledgement[192];
            snprintf(acknowledgement, sizeof(acknowledgement), PREFIX " RESPONSE %d SCENE_OK %s", request.id, request.scene_nonce);
            send_text(acknowledgement);
          } else {
            response_ok(request.id);
          }
        }
        continue;
      }
      if (request.kind == REQUEST_ELAPSED) {
        double seconds = 0.0;
        if (!airborne || !simulation_clock_read(&program_clock, now, &seconds))
          response_error(request.id, "TIME_UNAVAILABLE");
        else
          response_value(request.id, seconds);
        continue;
      }
      if (request.kind == REQUEST_RANGE) {
        WbDeviceTag range_sensor = 0;
        if (strcmp(request.direction, "front") == 0)
          range_sensor = range_front;
        else if (strcmp(request.direction, "back") == 0)
          range_sensor = range_back;
        else if (strcmp(request.direction, "left") == 0)
          range_sensor = range_left;
        else if (strcmp(request.direction, "right") == 0)
          range_sensor = range_right;
        else if (strcmp(request.direction, "up") == 0)
          range_sensor = range_up;
        if (!range_sensor) {
          response_error(request.id, "CAPABILITY_UNAVAILABLE");
          continue;
        }
        const double range_m = wb_distance_sensor_get_value(range_sensor) / 1000.0;
        if (!isfinite(range_m) || range_m < 0.0 || range_m > 2.001) {
          response_error(request.id, "INVALID_RANGE_SAMPLE");
          continue;
        }
        trace_range(request.direction, range_m);
        response_value(request.id, range_m);
        continue;
      }
      if (request.kind == REQUEST_SPEED) {
        if (!isfinite(request.value) || request.value < 0.1 || request.value > VX_MAX) {
          response_error(request.id, "INVALID_SPEED");
          continue;
        }
        move_speed_limit = request.value;
        trace_speed(move_speed_limit);
        response_ok(request.id);
        continue;
      }
      if (request.kind == REQUEST_LIGHT) {
        int rgb = 0;
        if (!light_value(request.direction, &rgb)) {
          response_error(request.id, "INVALID_LIGHT");
          continue;
        }
        wb_led_set(color_led, rgb);
        trace_light(request.direction, rgb);
        response_ok(request.id);
        continue;
      }
      if (request.kind == REQUEST_TAKEOFF) {
        if (!webeeblocks_activity_scene_ready()) {
          response_error(request.id, "SCENE_UNAVAILABLE");
          continue;
        }
        if (airborne || !isfinite(request.value) || request.value < 0.2 || request.value > 1.5) {
          response_error(request.id, "INVALID_TAKEOFF");
          continue;
        }
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        /* Reject before assigning active_id, target or any flight state. */
        const double gp_headroom = gp_route_upward_headroom(vz, 0.0);
        if (!isfinite(gp_headroom) ||
            origin_z + request.value > origin_z + 1.15 - gp_headroom) {
          fprintf(stderr,
             "GP_CEILING_PREFLIGHT_V1 command=TAKEOFF z=%.9f vz=%.9f "
             "target=%.9f headroom=%.9f ceiling=%.9f "
             "code=INVALID_TAKEOFF\n",
             z, vz, origin_z + request.value, gp_headroom, origin_z + 1.15);
          response_error(request.id, "INVALID_TAKEOFF");
          continue;
        }
#endif
        active_id = request.id;
        active_value = request.value;
        active_direction[0] = '\0';
        target_x = x;
        target_y = y;
        target_yaw = yaw;
        target_z = origin_z + request.value;
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        gp_route_takeoff_begin(&gp_route_takeoff, z);
#endif
        simulation_clock_begin(&program_clock, now);
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
        if (!gp_u_start(now)) {
          simulation_clock_revoke(&program_clock);
          response_error(active_id, "INVALID_ATTEMPT");
          active_id = -1; command = CMD_IDLE;
          continue;
        }
#endif
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        land_touchdown = 0; /* New admitted TAKEOFF only. */
#endif
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
        gp_ground_since = -1.0;
        command = CMD_TAKEOFF;
#else
        command = CMD_TAKEOFF;
#endif
        stable_since = -1.0;
        action_start = now;
        continue;
      }
      if (request.kind == REQUEST_MOVE) {
        if (!airborne || !isfinite(request.value) || request.value < 0.01 || request.value > 2.0 ||
            (strcmp(request.direction, "forward") != 0 && strcmp(request.direction, "back") != 0 &&
             strcmp(request.direction, "left") != 0 && strcmp(request.direction, "right") != 0)) {
          response_error(request.id, "INVALID_MOVE");
          continue;
        }
        active_id = request.id;
        active_value = request.value;
        strncpy(active_direction, request.direction, sizeof(active_direction) - 1);
        active_direction[sizeof(active_direction) - 1] = '\0';
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        /* Keep the commanded heading; XY/Z start from observation. */
#else
        target_yaw = yaw;
#endif
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        if (strcmp(request.direction, "forward") == 0) {
          target_x = x + cos(target_yaw) * request.value;
          target_y = y + sin(target_yaw) * request.value;
        } else if (strcmp(request.direction, "back") == 0) {
          target_x = x - cos(target_yaw) * request.value;
          target_y = y - sin(target_yaw) * request.value;
        } else if (strcmp(request.direction, "left") == 0) {
          target_x = x - sin(target_yaw) * request.value;
          target_y = y + cos(target_yaw) * request.value;
        } else {
          target_x = x + sin(target_yaw) * request.value;
          target_y = y - cos(target_yaw) * request.value;
        }
#else
        if (strcmp(request.direction, "forward") == 0) {
          target_x = x + cos(yaw) * request.value;
          target_y = y + sin(yaw) * request.value;
        } else if (strcmp(request.direction, "back") == 0) {
          target_x = x - cos(yaw) * request.value;
          target_y = y - sin(yaw) * request.value;
        } else if (strcmp(request.direction, "left") == 0) {
          target_x = x - sin(yaw) * request.value;
          target_y = y + cos(yaw) * request.value;
        } else {
          target_x = x + sin(yaw) * request.value;
          target_y = y - cos(yaw) * request.value;
        }
#endif
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        gp_move_start_x = x;
        gp_move_start_y = y;
#endif
        command = CMD_MOVE;
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        printf("GP_HORIZONTAL_START id=%d t=%.9f x=%.9f y=%.9f gx=%.9f gy=%.9f yaw=%.9f speed=%.9f vx=%.9f vy=%.9f\n",
               active_id, now, x, y, target_x, target_y, yaw, move_speed_limit, vx_global, vy_global);
        fflush(stdout);
#endif
        stable_since = -1.0;
        action_start = now;
        continue;
      }
      if (request.kind == REQUEST_VERTICAL) {
        if (!airborne || !isfinite(request.value) || request.value < 0.1 || request.value > 0.8 ||
            (strcmp(request.direction, "up") != 0 && strcmp(request.direction, "down") != 0)) {
          response_error(request.id, "INVALID_VERTICAL");
          continue;
        }
        const double next_target_z = z + (strcmp(request.direction, "up") == 0 ? request.value : -request.value);
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        if (strcmp(request.direction, "up") == 0) {
          const double gp_headroom = gp_route_upward_headroom(vz, request.value);
          const double gp_safe_top = origin_z + 1.15 - gp_headroom;
          if (!isfinite(gp_safe_top) || next_target_z > gp_safe_top) {
            fprintf(stderr,
              "GP_CEILING_PREFLIGHT_V1 command=VERTICAL z=%.9f vz=%.9f "
              "target=%.9f top=%.9f headroom=%.9f ceiling=%.9f "
              "code=VERTICAL_LIMIT\n",
              z, vz, next_target_z, gp_safe_top, gp_headroom,
              origin_z + 1.15);
            response_error(request.id, "VERTICAL_LIMIT");
            continue;
          }
        }

#endif
        if (next_target_z < origin_z + 0.2 || next_target_z > origin_z + 1.5) {
          response_error(request.id, "VERTICAL_LIMIT");
          continue;
        }
        active_id = request.id;
        active_value = request.value;
        strncpy(active_direction, request.direction, sizeof(active_direction) - 1);
        active_direction[sizeof(active_direction) - 1] = '\0';
        target_x = x;
        target_y = y;
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        /* Keep the commanded heading; XY/Z start from observation. */
#else
        target_yaw = yaw;
#endif
        target_z = next_target_z;
        command = CMD_VERTICAL;
        stable_since = -1.0;
        action_start = now;
        continue;
      }
      if (request.kind == REQUEST_TURN) {
        if (!airborne || !isfinite(request.value) || fabs(request.value) < 1.0 || fabs(request.value) > 179.0) {
          response_error(request.id, "INVALID_TURN");
          continue;
        }
        active_id = request.id;
        active_value = request.value;
        active_direction[0] = '\0';
        target_x = x;
        target_y = y;
        target_z = z;
        target_yaw = wrap_angle(yaw + request.value * PI / 180.0);
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        gp_turn_start_yaw = yaw;
#endif
        command = CMD_TURN;
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        printf("GP_TURN_START id=%d t=%.9f yaw=%.9f goal=%.9f angle_deg=%.9f rate=%.9f\n",
               active_id, now, yaw, target_yaw, active_value, actual.yaw_rate);
        fflush(stdout);
#endif
        stable_since = -1.0;
        action_start = now;
        continue;
      }
      if (request.kind == REQUEST_WAIT) {
        if (!airborne || !isfinite(request.value) || request.value < 0.1 || request.value > 5.0) {
          response_error(request.id, "INVALID_WAIT");
          continue;
        }
        active_id = request.id;
        active_value = request.value;
        active_direction[0] = '\0';
        target_x = x;
        target_y = y;
        target_z = z;
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        /* Keep the commanded heading; XY/Z start from observation. */
#else
        target_yaw = yaw;
#endif
        command = CMD_WAIT;
        stable_since = -1.0;
        action_start = now;
        continue;
      }
      if (request.kind == REQUEST_LAND) {
        if (!airborne) {
          response_error(request.id, "INVALID_LAND");
          continue;
        }
        active_id = request.id;
        active_value = 0.0;
        active_direction[0] = '\0';
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        /* A normal LAND after an acknowledged MOVE may keep the active XY
           reference within the existing MOVE position tolerance. Forced LAND
           still starts from the current observation. */
        const int gp_keep_move_target = gp_route_move_completed &&
          hypot(target_x - x, target_y - y) <= POSITION_TOL;
        if (!gp_keep_move_target) {
          target_x = x;
          target_y = y;
        }
#else
        target_x = x;
        target_y = y;
#endif
        target_yaw = yaw;
        target_z = origin_z;
        land_start_z = z;
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        /* A LAND request cannot clear a previous cutoff. */
#else
        land_touchdown = 0;
#endif
        command = CMD_LAND;
        stable_since = -1.0;
        action_start = now;
      }
    }

#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
    if (command != CMD_IDLE) gp_route_move_completed = 0;

#endif
    // The PID also drives motors while airborne with no active request.
    // An unsafe attitude in that state has no request id to fail: latch the
    // fail-safe without inventing a WWI response or a successful RESET.
    if (command == CMD_IDLE && airborne &&
        (fabs(actual.roll) > 1.2 || fabs(actual.pitch) > 1.2)) {
      fprintf(stderr, PREFIX " FATAL unsafe airborne idle attitude\n");
      fflush(stderr);
      stop_motors(m1, m2, m3, m4);
      airborne = 0;
      simulation_clock_revoke(&program_clock);
      failsafe_latched = 1;
      active_id = -1;
      stable_since = -1.0;
      previous_time = now;
      previous_x = x;
      previous_y = y;
      previous_z = z;
      continue;
    }

#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
    if (command != CMD_RESET &&
        ((!gp_control_sample && (airborne || command != CMD_IDLE)) ||
         (command != CMD_IDLE && (fabs(actual.roll) > 1.2 || fabs(actual.pitch) > 1.2 || now - action_start > ACTION_TIMEOUT)))) {
#else
    if (command != CMD_IDLE && command != CMD_RESET &&
        (fabs(actual.roll) > 1.2 || fabs(actual.pitch) > 1.2 || now - action_start > ACTION_TIMEOUT)) {
#endif
      response_error(active_id, "UNSAFE_OR_TIMEOUT");
      fprintf(stderr, PREFIX " FATAL unsafe attitude or action timeout\n");
      stop_motors(m1, m2, m3, m4);
      airborne = 0;
      simulation_clock_revoke(&program_clock);
      failsafe_latched = 1;
      command = CMD_IDLE;
      active_id = -1;
      stable_since = -1.0;
      previous_time = now;
      previous_x = x;
      previous_y = y;
      previous_z = z;
      continue;
    }

    if (command == CMD_RESET && now - action_start > RESET_TIMEOUT) {
      // Preserve fail-closed Reset semantics; retain the measured state that
      // prevented a fresh attempt after a native Webots collision.
      fprintf(stderr, PREFIX " RESET_TIMEOUT_DIAGNOSTIC id=%d elapsed=%.6f "
                      "position=%.9f,%.9f,%.9f origin=%.9f,%.9f,%.9f "
                      "rpy=%.9f,%.9f,%.9f origin_rpy=%.9f,%.9f,%.9f "
                      "velocity_world=%.9f,%.9f,%.9f yaw_rate=%.9f "
                      "stable_duration=%.6f dt=%.6f pose_bad=%lu motion_bad=%lu "
                      "both_ready=%lu max_stable=%.6f\n",
              active_id, now - action_start,
              x, y, z, origin_x, origin_y, origin_z,
              rpy[0], rpy[1], yaw, origin_roll, origin_pitch, origin_yaw,
              vx_global, vy_global, vz, actual.yaw_rate,
              stable_since < 0.0 ? -1.0 : now - stable_since, dt,
              reset_pose_bad_samples, reset_motion_bad_samples,
              reset_both_ready_samples, reset_max_stable);
      fflush(stderr);
      response_error(active_id, "RESET_TIMEOUT");
      stop_motors(m1, m2, m3, m4);
      airborne = 0;
      simulation_clock_revoke(&program_clock);
      failsafe_latched = 1;
      command = CMD_IDLE;
      active_id = -1;
      stable_since = -1.0;
      previous_time = now;
      previous_x = x;
      previous_y = y;
      previous_z = z;
      continue;
    }

    if (command == CMD_RESET) {
      stop_motors(m1, m2, m3, m4);
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
      const int pose_ready = gp_ground_sample && fabs(x - origin_x) < POSITION_TOL && fabs(y - origin_y) < POSITION_TOL &&
#else
      const int pose_ready = fabs(x - origin_x) < POSITION_TOL && fabs(y - origin_y) < POSITION_TOL &&
#endif
                             fabs(z - origin_z) < ALT_TOL && fabs(rpy[0] - origin_roll) < YAW_TOL &&
                             fabs(rpy[1] - origin_pitch) < YAW_TOL && fabs(wrap_angle(yaw - origin_yaw)) < YAW_TOL;
      const int motion_ready = hypot(actual.vx, actual.vy) < SPEED_TOL && fabs(vz) < VZ_TOL &&
                               fabs(actual.yaw_rate) < YAW_RATE_TOL;
      if (!pose_ready)
        ++reset_pose_bad_samples;
      if (!motion_ready)
        ++reset_motion_bad_samples;
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
      if (pose_ready && motion_ready && gp_ground_sample && now > action_start) {
#else
      if (pose_ready && motion_ready) {
#endif
        ++reset_both_ready_samples;
        if (stable_since < 0.0)
          stable_since = now;
        if (now - stable_since > reset_max_stable)
          reset_max_stable = now - stable_since;
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
        /* The administrative RESET window cannot finalize recovery.
           Every observation since teleport/loss must confirm the full pose. */
        if (now - stable_since >= STOP_WINDOW) {
#else
        if (now - stable_since >= RESET_WINDOW) {
#endif
          trace_reset(x, y, z, origin_x, origin_y, origin_z);
          response_ok(active_id);
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
          gp_ground_since = -1.0;
#endif
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
          land_touchdown = 0; /* Qualified RESET only. */
#endif
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
          gp_u_reset_complete();
#endif
          command = CMD_IDLE;
          active_id = -1;
          stable_since = -1.0;
        }
      } else {
        stable_since = -1.0;
      }
      previous_time = now;
      previous_x = x;
      previous_y = y;
      previous_z = z;
      continue;
    }

#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
    if (command != CMD_LAND) gp_land_contact_since = -1.0;
    if (command == CMD_TAKEOFF && gp_route_waiting_for_first_alive()) {
      /* Admission is not yet authority to apply thrust. */
      stop_motors(m1, m2, m3, m4);
      previous_time = now; previous_x = x; previous_y = y; previous_z = z;
      continue;
    }
#endif
    if (command == CMD_TAKEOFF) {
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
      desired.altitude = gp_route_takeoff_next(&gp_route_takeoff,
        target_z, z, vz, dt);
      if (!isfinite(desired.altitude)) {
        response_error(active_id, "UNSAFE_OR_TIMEOUT");
        stop_motors(m1, m2, m3, m4);
        airborne = 0; simulation_clock_revoke(&program_clock);
        failsafe_latched = 1; command = CMD_IDLE; active_id = -1;
        stable_since = -1.0;
        previous_time = now; previous_x = x; previous_y = y; previous_z = z;
        continue;
      }
#else
      desired.altitude = target_z;
#endif
      if (fabs(z - target_z) < ALT_TOL && fabs(vz) < VZ_TOL && hypot(actual.vx, actual.vy) < SPEED_TOL &&
          fabs(actual.yaw_rate) < YAW_RATE_TOL) {
        if (stable_since < 0.0)
          stable_since = now;
        if (now - stable_since >= STOP_WINDOW) {
          airborne = 1;
          trace_takeoff(active_value);
          response_ok(active_id);
          command = CMD_IDLE;
          active_id = -1;  // Completed request must not be canceled again by a later STOP.
          stable_since = -1.0;
        }
      } else {
        stable_since = -1.0;
      }
    } else if (command == CMD_MOVE) {
      const double error_x = target_x - x;
      const double error_y = target_y - y;
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
      const double dx = target_x - gp_move_start_x, dy = target_y - gp_move_start_y;
      double fraction, reference_speed, reference_duration;
      gp_reference_cached(&gp_ref, command, active_id, action_start, now,
                          active_value, move_speed_limit,
                        &fraction, &reference_speed, &reference_duration);
      const double reference_x = gp_move_start_x + fraction * dx;
      const double reference_y = gp_move_start_y + fraction * dy;
      const double world_vx = POSITION_KP * (reference_x - x) + reference_speed * dx / active_value;
      const double world_vy = POSITION_KP * (reference_y - y) + reference_speed * dy / active_value;
      desired.vx = world_vx * cy + world_vy * sy;
      desired.vy = -world_vx * sy + world_vy * cy;
      clip_vector(&desired.vx, &desired.vy, move_speed_limit);
#else
      const double body_x = error_x * cy + error_y * sy;
      const double body_y = -error_x * sy + error_y * cy;
      desired.vx = POSITION_KP * body_x;
      desired.vy = POSITION_KP * body_y;
      clip_vector(&desired.vx, &desired.vy, move_speed_limit);
#endif
      desired.yaw_rate = clip(YAW_KP * wrap_angle(target_yaw - yaw), YAW_RATE_MAX);
      desired.altitude = target_z;
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
      if (now - action_start >= reference_duration &&
          hypot(error_x, error_y) <= POSITION_TOL && fabs(wrap_angle(target_yaw - yaw)) <= YAW_TOL &&
#else
      if (hypot(error_x, error_y) <= POSITION_TOL && fabs(wrap_angle(target_yaw - yaw)) <= YAW_TOL &&
#endif
          hypot(actual.vx, actual.vy) < SPEED_TOL && fabs(actual.yaw_rate) < YAW_RATE_TOL && fabs(vz) < VZ_TOL &&
          fabs(z - target_z) < ALT_TOL) {
        if (stable_since < 0.0)
          stable_since = now;
        if (now - stable_since >= STOP_WINDOW) {
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
          gp_route_move_completed = 1;
          printf("GP_HORIZONTAL_ACK id=%d t=%.9f x=%.9f y=%.9f gx=%.9f gy=%.9f vx=%.9f vy=%.9f\n",
                 active_id, now, x, y, target_x, target_y, vx_global, vy_global);
          fflush(stdout);
#endif
          trace_move(active_direction, active_value);
          response_ok(active_id);
          command = CMD_IDLE;
          active_id = -1;  // Completed request must not be canceled again by a later STOP.
          stable_since = -1.0;
        }
      } else {
        stable_since = -1.0;
      }
    } else if (command == CMD_VERTICAL) {
      const double error_x = target_x - x;
      const double error_y = target_y - y;
      const double body_x = error_x * cy + error_y * sy;
      const double body_y = -error_x * sy + error_y * cy;
      desired.vx = POSITION_KP * body_x;
      desired.vy = POSITION_KP * body_y;
      clip_vector(&desired.vx, &desired.vy, VX_MAX);
      desired.yaw_rate = clip(YAW_KP * wrap_angle(target_yaw - yaw), YAW_RATE_MAX);
      desired.altitude = target_z;
      if (hypot(error_x, error_y) <= POSITION_TOL && fabs(wrap_angle(target_yaw - yaw)) <= YAW_TOL &&
          hypot(actual.vx, actual.vy) < SPEED_TOL && fabs(actual.yaw_rate) < YAW_RATE_TOL && fabs(vz) < VZ_TOL &&
          fabs(z - target_z) < ALT_TOL) {
        if (stable_since < 0.0)
          stable_since = now;
        if (now - stable_since >= STOP_WINDOW) {
          trace_vertical(active_direction, active_value);
          response_ok(active_id);
          command = CMD_IDLE;
          active_id = -1;  // Completed request must not be canceled again by a later STOP.
          stable_since = -1.0;
        }
      } else {
        stable_since = -1.0;
      }
    } else if (command == CMD_TURN) {
      const double error_x = target_x - x;
      const double error_y = target_y - y;
      const double body_x = error_x * cy + error_y * sy;
      const double body_y = -error_x * sy + error_y * cy;
      desired.vx = POSITION_KP * body_x;
      desired.vy = POSITION_KP * body_y;
      clip_vector(&desired.vx, &desired.vy, VX_MAX);
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
      const double angle = active_value * PI / 180.0;
      double fraction, reference_rate, reference_duration;
      gp_reference_cached(&gp_ref, command, active_id, action_start, now,
                          fabs(angle), YAW_RATE_MAX,
                          &fraction, &reference_rate, &reference_duration);
      const double reference_yaw = wrap_angle(gp_turn_start_yaw + fraction * angle);
      desired.yaw_rate = clip(copysign(reference_rate, angle) +
                              YAW_KP * wrap_angle(reference_yaw - yaw), YAW_RATE_MAX);
#else
      desired.yaw_rate = clip(YAW_KP * wrap_angle(target_yaw - yaw), YAW_RATE_MAX);
#endif
      desired.altitude = target_z;
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
      if (now - action_start >= reference_duration &&
          hypot(error_x, error_y) <= POSITION_TOL && fabs(wrap_angle(target_yaw - yaw)) <= YAW_TOL &&
#else
      if (hypot(error_x, error_y) <= POSITION_TOL && fabs(wrap_angle(target_yaw - yaw)) <= YAW_TOL &&
#endif
          hypot(actual.vx, actual.vy) < SPEED_TOL && fabs(actual.yaw_rate) < YAW_RATE_TOL && fabs(vz) < VZ_TOL &&
          fabs(z - target_z) < ALT_TOL) {
        if (stable_since < 0.0)
          stable_since = now;
        if (now - stable_since >= STOP_WINDOW) {
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
          printf("GP_TURN_ACK id=%d t=%.9f yaw=%.9f goal=%.9f rate=%.9f\n",
                 active_id, now, yaw, target_yaw, actual.yaw_rate);
          fflush(stdout);
#endif
          trace_turn(active_value);
          response_ok(active_id);
          command = CMD_IDLE;
          active_id = -1;  // Completed request must not be canceled again by a later STOP.
          stable_since = -1.0;
        }
      } else {
        stable_since = -1.0;
      }
    } else if (command == CMD_WAIT) {
      const double error_x = target_x - x;
      const double error_y = target_y - y;
      const double body_x = error_x * cy + error_y * sy;
      const double body_y = -error_x * sy + error_y * cy;
      desired.vx = POSITION_KP * body_x;
      desired.vy = POSITION_KP * body_y;
      clip_vector(&desired.vx, &desired.vy, VX_MAX);
      desired.yaw_rate = clip(YAW_KP * wrap_angle(target_yaw - yaw), YAW_RATE_MAX);
      desired.altitude = target_z;
      if (now - action_start >= active_value &&
          hypot(error_x, error_y) <= POSITION_TOL && fabs(wrap_angle(target_yaw - yaw)) <= YAW_TOL &&
          hypot(actual.vx, actual.vy) < SPEED_TOL && fabs(actual.yaw_rate) < YAW_RATE_TOL && fabs(vz) < VZ_TOL &&
          fabs(z - target_z) < ALT_TOL) {
        trace_wait(active_value, now - action_start);
        response_ok(active_id);
        command = CMD_IDLE;
        active_id = -1;  // Completed request must not be canceled again by a later STOP.
        stable_since = -1.0;
      }
    } else if (command == CMD_LAND) {
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
      const int gp_contact_now = gp_land_contact_sampled ? gp_land_contact_before_requests : land_has_ground_contact(z, origin_z);
      if (!gp_contact_now) gp_land_contact_since = -1.0;
      else if (gp_land_contact_since < 0.0) gp_land_contact_since = now;
      if (!land_touchdown && gp_contact_now) {
#else
      if (!land_touchdown && land_has_ground_contact(z, origin_z)) {
#endif
        land_touchdown = 1;
        printf(PREFIX " TRACE LAND_TOUCHDOWN time=%.9f\n", now);
        fflush(stdout);
      }
      // Preserve the requested landing point during the descent. A velocity
      // brake alone can stop horizontal motion at a different position.
      const double error_x = target_x - x;
      const double error_y = target_y - y;
      const double body_x = error_x * cy + error_y * sy;
      const double body_y = -error_x * sy + error_y * cy;
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
      if (active_id == 2147483646 && gp_route_a6_forced_land()) {
        desired.vx = POSITION_KP * body_x;
        desired.vy = POSITION_KP * body_y;
        clip_vector(&desired.vx, &desired.vy, gp_a6_recovery_speed);
      } else {
        desired.vx = POSITION_KP * body_x;
        desired.vy = POSITION_KP * body_y;
        clip_vector(&desired.vx, &desired.vy,
                    active_id == 2147483646 && gp_a7_recovery_speed > 0.0
                    ? gp_a7_recovery_speed : VX_MAX);
      }
#else
      desired.vx = POSITION_KP * body_x;
      desired.vy = POSITION_KP * body_y;
      clip_vector(&desired.vx, &desired.vy, VX_MAX);
#endif
      desired.yaw_rate = clip(YAW_KP * wrap_angle(target_yaw - yaw), YAW_RATE_MAX);
      desired.altitude = land_altitude_reference(land_start_z, origin_z, now - action_start);
      if (z <= origin_z + ALT_TOL && fabs(vz) < VZ_TOL) {
        if (stable_since < 0.0)
          stable_since = now;
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
        /* LAND must not ACK on vertical-only stability before the full
           independent ground observation that RESET already requires. */
#endif
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
        if (active_id >= 1 && now - stable_since >= STOP_WINDOW && gp_ground_sample &&
            land_touchdown && gp_land_contact_since >= 0.0 && now - gp_land_contact_since >= STOP_WINDOW && gp_ground_since >= 0.0 && now - gp_ground_since >= STOP_WINDOW) {
#elif defined(WEBEEBLOCKS_GP_U_COMPOSITION)
        if (now - stable_since >= STOP_WINDOW && gp_ground_sample &&
            gp_ground_since >= 0.0 && now - gp_ground_since >= STOP_WINDOW) {
#else
        if (now - stable_since >= STOP_WINDOW) {
#endif
          stop_motors(m1, m2, m3, m4);
#ifdef WEBEEBLOCKS_GP_U_COMPOSITION
          printf("GP_U_LAND_GROUND_READY t=%.9f window=%.9f\n",
                 now, now - gp_ground_since);
          fflush(stdout);
#endif
          airborne = 0;
          simulation_clock_revoke(&program_clock);
          trace_land();
          response_ok(active_id);
          command = CMD_IDLE;
          active_id = -1;  // Completed request must not be canceled again by a later STOP.
          stable_since = -1.0;
          previous_time = now;
          previous_x = x;
          previous_y = y;
          previous_z = z;
          continue;
        }
      } else {
        stable_since = -1.0;
      }
    } else if (airborne) {
      const double error_x = target_x - x;
      const double error_y = target_y - y;
      const double body_x = error_x * cy + error_y * sy;
      const double body_y = -error_x * sy + error_y * cy;
      desired.vx = POSITION_KP * body_x;
      desired.vy = POSITION_KP * body_y;
      clip_vector(&desired.vx, &desired.vy, VX_MAX);
      desired.yaw_rate = clip(YAW_KP * wrap_angle(target_yaw - yaw), YAW_RATE_MAX);
      desired.altitude = target_z;
    }

#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
    if (land_touchdown) {
#else
    if (command == CMD_LAND && land_touchdown) {
#endif
      // Latch through loss of contact during a rebound. Do not reapply thrust
      // until a separate, admitted takeoff; LAND still waits for its window.
      stop_motors(m1, m2, m3, m4);
    } else if (airborne || command != CMD_IDLE) {
#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
      gp_multirate_pid(&gp_xy, actual, &desired, gains, dt, &power);
      if (gp_xy.ticks % 125 == 0) {
        printf("GP_ROUTE_MULTIRATE ticks=%llu xy_updates=%llu\n",
               gp_xy.ticks, gp_xy.updates);
        printf("GP_ROUTE_REFERENCE calls=%llu knots=%llu period_ms=32\n",
               gp_ref.calls, gp_ref.knots);
        fflush(stdout);
      }
      /* Native R2025a route-only vertical trim shared by all aerial modes.
       * Does not add a second trajectory governor to VERTICAL.
       */
      if (command == CMD_TAKEOFF ||
          (airborne && (command == CMD_IDLE || command == CMD_MOVE ||
                        command == CMD_VERTICAL || command == CMD_TURN ||
                        command == CMD_WAIT || command == CMD_LAND))) {
        const double old_u = (power.m1 + power.m2 + power.m3 + power.m4) / 4.0;
        const double e = desired.altitude - z;
        if (altitudeIntegrator > 0.20) altitudeIntegrator = 0.20;
        if (altitudeIntegrator < -0.20) altitudeIntegrator = -0.20;
        const double p_z = gains.kp_z * fmax(-1.0, fmin(1.0, e));
        const double i_z = gains.ki_z * altitudeIntegrator;
        const double d_z = -gains.kd_z * vz;
        const double corrected_u = 55.368085898 + p_z + i_z + d_z;
        const double trim = corrected_u - old_u;
        power.m1 += trim;
        power.m2 += trim;
        power.m3 += trim;
        power.m4 += trim;
      }

#else
      pid_velocity_fixed_height_controller(actual, &desired, gains, dt, &power);
#endif
      wb_motor_set_velocity(m1, -motor_power(power.m1));
      wb_motor_set_velocity(m2, motor_power(power.m2));
      wb_motor_set_velocity(m3, -motor_power(power.m3));
      wb_motor_set_velocity(m4, motor_power(power.m4));
    } else {
      stop_motors(m1, m2, m3, m4);
    }

#ifdef WEBEEBLOCKS_GP_ROUTE_COMPOSITION
    if (getenv("WBB_GP_PRODUCT_TRACE") &&
        strcmp(getenv("WBB_GP_PRODUCT_TRACE"), "1") == 0) {
      int gp_contact = -1;
      WbNodeRef gp_vehicle = wb_supervisor_node_get_self();
      if (gp_vehicle) {
        int gp_n = -1;
        const WbContactPoint *gp_points =
          wb_supervisor_node_get_contact_points(gp_vehicle, true, &gp_n);
        if (gp_n >= 0 && (gp_n == 0 || gp_points != NULL)) {
          gp_contact = 0;
          for (int k = 0; k < gp_n; ++k)
            if (isfinite(gp_points[k].point[2]) &&
                gp_points[k].point[2] <= origin_z) {
              gp_contact = 1; break;
            }
        }
      }
      const char *gp_phase =
          command == CMD_TAKEOFF ? "TAKEOFF" :
          command == CMD_MOVE ? "MOVE" :
          command == CMD_VERTICAL ? "VERTICAL" :
          command == CMD_TURN ? "TURN" :
          command == CMD_WAIT ? "WAIT" :
          command == CMD_LAND ? "LAND" : "IDLE";
      printf("GP_PRODUCT_SAMPLE t=%.6f cmd=%s x=%.9f y=%.9f "
             "z=%.9f vz=%.9f yaw=%.9f ref=%.9f target=%.9f "
             "contact=%d touchdown=%d airborne=%d\n",
             now, gp_phase, x, y, z, vz, yaw,
             desired.altitude, target_z, gp_contact, land_touchdown, airborne);
      fflush(stdout);
    }
#endif
    previous_time = now;
    previous_x = x;
    previous_y = y;
    previous_z = z;
  }

  stop_motors(m1, m2, m3, m4);
  wb_led_set(color_led, 0);
  wb_robot_cleanup();
  return 0;
}
