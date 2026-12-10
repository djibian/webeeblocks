#ifndef WEBEEBLOCKS_SEQUENCE_3D_CORE_H
#define WEBEEBLOCKS_SEQUENCE_3D_CORE_H

/* Activity 1. Pure C scene-local oracle: no Webots API, AST or flight control.
 * Exact attempt isolation, fail-closed observations and terminal outcome.
 * All dimensions are meters, velocities meters per second.
 */
#include <math.h>
#include <stdio.h>
#include <string.h>

#define WB_SEQ_ORACLE "progression-sequence-3d-v1"
#define WB_SEQ_CHILDREN 18
#define WB_SEQ_X 0.35
#define WB_SEQ_Y 0.28
/* Full craft on 0.28 x 0.34 pad with conservative 0.09 half-span:
 * maximum center offsets = 0.14-0.09 and 0.17-0.09.
 */
#define WB_SEQ_X_TOL 0.05
#define WB_SEQ_Y_TOL 0.08
#define WB_SEQ_AIRBORNE 0.20
#define WB_SEQ_LAND_HEIGHT 0.07
/* A low stationary hover must never count as an actual floor landing.
 * Require the independent Webots contact observation as well. */
#define WB_SEQ_MAX_SPEED 0.12
#define WB_SEQ_SETTLE 1.5
/* Sustained native pose/velocity, not an instantaneous slow sample. */
#define WB_SEQ_LAND_DWELL 0.25
/* Activity 1 classroom WorldInfo uses 32-ms physics steps. A 64-ms gap
 * cannot certify an unobserved interval of physical floor contact. */
#define WB_SEQ_MAX_LAND_SAMPLE_GAP 0.048

/* Exact native attempt/completion wire grammar, shared by the real supervisor
 * and the compiled pure-C adversarial driver. */
static inline int wb_seq_parse_attempt(const char *data, unsigned long long *out) {
  unsigned long long identity = 0;
  char trailing = '\0';
  if (!data || !out || sscanf(data, "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 %llu%c",
                              &identity, &trailing) != 1 || identity == 0)
    return 0;
  char canonical[120];
  const int size = snprintf(canonical, sizeof(canonical),
                            "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 %llu", identity);
  if (size < 1 || (size_t)size >= sizeof(canonical) ||
      strcmp(data, canonical) != 0) return 0;
  *out = identity;
  return 1;
}

static inline int wb_seq_parse_completion(const char *data, unsigned long long identity) {
  char canonical[180];
  const int size = snprintf(canonical, sizeof(canonical),
      "WEBEEBLOCKS_ACTIVITY_COMPLETION_V1 attempt=%llu oracle=%s",
      identity, WB_SEQ_ORACLE);
  return data && size > 0 && (size_t)size < sizeof(canonical) &&
         strcmp(data, canonical) == 0;
}

typedef enum {
  WB_SEQ_WAIT = 0,
  WB_SEQ_ACHIEVED = 1,
  WB_SEQ_NOT_ACHIEVED = 2
} wb_seq_verdict;

/* Only causes established by a valid native observation may be exposed.
 * An unavailable/corrupt observation fails closed without a guessed cause. */
typedef enum {
  WB_SEQ_REASON_NONE = 0,
  WB_SEQ_REASON_NO_FLIGHT,
  WB_SEQ_REASON_WRONG_PAD,
  WB_SEQ_REASON_LANDING_TIMEOUT
} wb_seq_reason;

static inline const char *wb_seq_reason_token(wb_seq_reason reason) {
  switch (reason) {
    case WB_SEQ_REASON_NO_FLIGHT: return "flight-not-observed";
    case WB_SEQ_REASON_WRONG_PAD: return "wrong-pad";
    case WB_SEQ_REASON_LANDING_TIMEOUT: return "landing-timeout";
    default: return NULL;
  }
}

typedef struct {
  double time, x, y, z, vx, vy, vz;
  int completed;
  /* -1=invalid native evidence, 0=no floor contact, 1=physical contact. */
  int floor_contact;
} wb_seq_sample;

typedef struct {
  unsigned long long attempt;
  double origin_z;
  double completion_at;
  double stable_since;
  double last_time;
  int stable_since_valid;
  int sampled;
  int airborne;
  int completion_seen;
  wb_seq_verdict result;
  wb_seq_reason reason;
} wb_seq_mission;

/* One physical oracle serves two distinct transports. School diagnostic
 * tokens must never be emitted into the hash-locked real-flight broker.
 * Only the caller's independently attested school world/role may opt in. */
static inline const char *wb_seq_reason_for_channel(const wb_seq_mission *m,
                                                    int school_channel) {
  return m && school_channel && m->result == WB_SEQ_NOT_ACHIEVED
    ? wb_seq_reason_token(m->reason) : NULL;
}

static inline void wb_seq_reset(wb_seq_mission *m,
                                unsigned long long attempt, double origin_z) {
  if (!m) return;
  memset(m, 0, sizeof(*m));
  m->attempt = attempt;
  m->origin_z = origin_z;
  m->last_time = -1.0;
}

static inline int wb_seq_sample_valid(const wb_seq_sample *s) {
  return s && isfinite(s->time) && isfinite(s->x) && isfinite(s->y) &&
    isfinite(s->z) && isfinite(s->vx) && isfinite(s->vy) && isfinite(s->vz) &&
    (s->floor_contact == 0 || s->floor_contact == 1);
}

static inline wb_seq_verdict wb_seq_sample_mission(wb_seq_mission *m,
                                                   const wb_seq_sample *s) {
  if (!m || !m->attempt || !isfinite(m->origin_z)) return WB_SEQ_NOT_ACHIEVED;
  if (m->result != WB_SEQ_WAIT) return m->result;
  if (!wb_seq_sample_valid(s)) {
    /* Before completion a missed observation does not grant success.
     * Once completion was seen, an unknown physical state is terminal negative.
     */
    if ((s && s->completed) || m->completion_seen)
      m->result = WB_SEQ_NOT_ACHIEVED;
    return m->result;
  }
  if (s->time < 0.0 || (m->sampled && s->time <= m->last_time)) {
    m->result = WB_SEQ_NOT_ACHIEVED;
    return m->result;
  }
  if (m->completion_seen && m->stable_since_valid && m->sampled &&
      s->time - m->last_time > WB_SEQ_MAX_LAND_SAMPLE_GAP)
    m->stable_since_valid = 0;
  m->last_time = s->time;
  m->sampled = 1;
  if (s->z >= m->origin_z + WB_SEQ_AIRBORNE)
    m->airborne = 1;
  if (s->completed && !m->completion_seen) {
    m->completion_seen = 1;
    m->completion_at = s->time;
  }
  if (!m->completion_seen) return WB_SEQ_WAIT;
  /* The post-completion deadline is terminal, even with a perfect pose. */
  if (s->time - m->completion_at >= WB_SEQ_SETTLE) {
    /* At the terminal deadline classify only what the last valid physical
     * sample proves; no AST inference or speculative obstacle cause. */
    const int grounded = s->z <= m->origin_z + WB_SEQ_LAND_HEIGHT &&
                         s->floor_contact == 1;
    const int on_pad = fabs(s->x - WB_SEQ_X) <= WB_SEQ_X_TOL &&
                       fabs(s->y - WB_SEQ_Y) <= WB_SEQ_Y_TOL;
    m->reason = !m->airborne ? WB_SEQ_REASON_NO_FLIGHT
                : grounded && !on_pad ? WB_SEQ_REASON_WRONG_PAD
                : WB_SEQ_REASON_LANDING_TIMEOUT;
    m->result = WB_SEQ_NOT_ACHIEVED;
    return m->result;
  }
  const int landed =
    s->z <= m->origin_z + WB_SEQ_LAND_HEIGHT &&
    s->floor_contact == 1;
  const int stationary = hypot(s->vx, s->vy) <= WB_SEQ_MAX_SPEED &&
                         fabs(s->vz) <= WB_SEQ_MAX_SPEED;
  const int on_pad = fabs(s->x - WB_SEQ_X) <= WB_SEQ_X_TOL &&
                     fabs(s->y - WB_SEQ_Y) <= WB_SEQ_Y_TOL;
  if (m->airborne && landed && stationary && on_pad) {
    if (!m->stable_since_valid) {
      m->stable_since = s->time;
      m->stable_since_valid = 1;
    }
    if (s->time - m->stable_since >= WB_SEQ_LAND_DWELL)
      m->result = WB_SEQ_ACHIEVED;
  } else {
    /* Any renewed movement or loss of full-pad containment resets the dwell. */
    m->stable_since_valid = 0;
  }
  return m->result;
}

#endif
