"""Simulation-only extension of the generated native mission-result broker.

The shared broker is part of a hash-locked physical qualification controller;
do not mutate it or its lock to introduce simulation-only course explanations.
This is a deterministic, strict-anchor build transform, not a second runtime
transport, oracle or source of diagnostic authority.
"""

# Keep the two simulation grammars explicit. Select one before composing the
# shared reader; the physical reader is never changed.
_ROUTE_REASONS = """  if (!reason.empty()) {
    if (oracle != "grand-prix-route-v2" || status != "not-achieved" ||
        (reason != "envelope-contact" && reason != "course-boundary" &&
         reason != "altitude" && reason != "low-outside-zone" &&
         reason != "wrong-landing" && reason != "time-limit"))
      return false;
  }
"""

_CLASSROOM_REASONS = """  if (!reason.empty()) {
    const bool route =
      oracle == "grand-prix-route-v2" &&
      (reason == "envelope-contact" || reason == "course-boundary" ||
       reason == "altitude" || reason == "low-outside-zone" ||
       reason == "wrong-landing" || reason == "time-limit");
    const bool classroom =
      oracle == "progression-decision-h-v1" &&
      (reason == "obstacle-contact" || reason == "unsafe-clearance" ||
       reason == "route-incomplete" || reason == "early-finish" ||
       reason == "landing-timeout" || reason == "wrong-pad" ||
       reason == "invalid-start");
    const bool altitude =
      oracle == "progression-altitude-3d-v1" &&
      (reason == "obstacle-contact" || reason == "unsafe-clearance" ||
       reason == "early-finish" || reason == "landing-timeout" ||
       reason == "wrong-pad");
    const bool orientation =
      oracle == "progression-orientation-3d-v1" &&
      (reason == "route-incomplete" || reason == "landing-timeout" ||
        reason == "wrong-pad");
    const bool sequence =
      oracle == "progression-sequence-3d-v1" &&
      (reason == "flight-not-observed" || reason == "wrong-pad" ||
       reason == "landing-timeout");
    const bool mini =
      oracle == "progression-mini-grand-prix-v1" &&
      (reason == "obstacle-contact" || reason == "invalid-start" ||
       reason == "unsafe-h-crossing" || reason == "route-incomplete" ||
       reason == "wrong-heading" || reason == "course-boundary" ||
       reason == "early-finish" || reason == "landing-timeout" ||
       reason == "wrong-pad");
    if (status != "not-achieved" ||
        (!route && !classroom && !altitude && !orientation && !sequence && !mini))
      return false;
  }
"""


def compose_route_outcome_broker(source: str, *, classroom: bool = False) -> str:
    if type(source) is not str:
        raise TypeError("native broker source must be text")
    reasons = _CLASSROOM_REASONS if classroom else _ROUTE_REASONS
    edits = (
        ("bool hasCurrentActivityOutcome(const char *oracle) {\n  if (!gActivityCustomData || !isSafeOracle(oracle))\n    return false;\n  const char *data = wb_supervisor_field_get_sf_string(gActivityCustomData);\n  unsigned long long attempt = 0;\n  char publishedOracle[64] = {0};\n  char status[32] = {0};\n  char trailing[2] = {0};\n  if (!data || std::sscanf(data,\n      \"WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=%llu oracle=%63s status=%31s %1s\",\n      &attempt, publishedOracle, status, trailing) != 3)\n    return false;\n  if (attempt != gActivityAttempt || std::strcmp(publishedOracle, oracle) != 0)\n    return false;\n  return std::strcmp(status, \"achieved\") == 0 || std::strcmp(status, \"not-achieved\") == 0 ||\n         std::strcmp(status, \"interrupted\") == 0;\n}\n\n",
         "bool parseActivityOutcome(const char *data, unsigned long long &attempt,\n                          std::string &oracle, std::string &status, std::string &reason) {\n  if (!data || std::strlen(data) > 255) return false;\n  char name[64] = {0}, state[32] = {0}, cause[48] = {0}, extra[2] = {0};\n  const int fields = std::sscanf(data,\n      \"WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=%llu oracle=%63s status=%31s reason=%47s %1s\",\n      &attempt, name, state, cause, extra);\n  if (fields != 3 && fields != 4) return false;\n  oracle = name; status = state; reason = fields == 4 ? cause : \"\";\n  if (!isSafeOracle(oracle.c_str()) ||\n      (status != \"achieved\" && status != \"not-achieved\" && status != \"interrupted\"))\n    return false;\n" + reasons + "  // Reject trailing bytes, malformed suffixes and noncanonical attempt tokens.\n  std::string canonical = \"WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=\" +\n      std::to_string(attempt) + \" oracle=\" + oracle + \" status=\" + status;\n  if (!reason.empty()) canonical += \" reason=\" + reason;\n  return canonical == data;\n}\n\nbool hasCurrentActivityOutcome(const char *oracle) {\n  if (!gActivityCustomData || !isSafeOracle(oracle))\n    return false;\n  const char *data = wb_supervisor_field_get_sf_string(gActivityCustomData);\n  unsigned long long attempt = 0;\n  std::string publishedOracle, status, reason;\n  return parseActivityOutcome(data, attempt, publishedOracle, status, reason) &&\n         attempt == gActivityAttempt && publishedOracle == oracle;\n}\n\n"),
        ("bool handleOutcomeRequest(const char *message) {\n  if (!message)\n    return false;\n  int id = -1;\n  char command[32] = {0};\n  if (std::sscanf(message, \"WEBEEBLOCKS_RUNTIME_V2 REQUEST %d %31s\", &id, command) != 2 ||\n      std::strcmp(command, \"OUTCOME\") != 0)\n    return false;\n\n  char oracle[64] = {0};\n  char extra[2] = {0};\n  if (id < 1 || std::sscanf(message, \"WEBEEBLOCKS_RUNTIME_V2 REQUEST %d OUTCOME %63s %1s\", &id, oracle, extra) != 2 ||\n      !isSafeOracle(oracle)) {\n    if (id >= 1)\n      sendRuntimeError(id, \"INVALID_OUTCOME_REQUEST\");\n    return true;\n  }\n  if (!ensureActivityChannel()) {\n    sendRuntimeError(id, \"OUTCOME_UNAVAILABLE\");\n    return true;\n  }\n\n  const char *data = wb_supervisor_field_get_sf_string(gActivityCustomData);\n  unsigned long long attempt = 0;\n  char publishedOracle[64] = {0};\n  char status[32] = {0};\n  char trailing[2] = {0};\n  if (!data || std::sscanf(data,\n      \"WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=%llu oracle=%63s status=%31s %1s\",\n      &attempt, publishedOracle, status, trailing) != 3) {\n    sendRuntimeError(id, \"OUTCOME_UNAVAILABLE\");\n    return true;\n  }\n  if (attempt != gActivityAttempt) {\n    sendRuntimeError(id, \"STALE_OUTCOME\");\n    return true;\n  }\n  if (std::strcmp(publishedOracle, oracle) != 0) {\n    sendRuntimeError(id, \"OUTCOME_MISMATCH\");\n    return true;\n  }\n  if (std::strcmp(status, \"achieved\") != 0 && std::strcmp(status, \"not-achieved\") != 0 &&\n      std::strcmp(status, \"interrupted\") != 0) {\n    sendRuntimeError(id, \"INVALID_OUTCOME\");\n    return true;\n  }\n  sendRuntimeState(id, status);\n  return true;\n}\n\n", "bool handleOutcomeRequest(const char *message) {\n  if (!message)\n    return false;\n  int id = -1;\n  char command[32] = {0};\n  if (std::sscanf(message, \"WEBEEBLOCKS_RUNTIME_V2 REQUEST %d %31s\", &id, command) != 2 ||\n      std::strcmp(command, \"OUTCOME\") != 0)\n    return false;\n\n  char oracle[64] = {0};\n  char extra[2] = {0};\n  if (id < 1 || std::sscanf(message, \"WEBEEBLOCKS_RUNTIME_V2 REQUEST %d OUTCOME %63s %1s\", &id, oracle, extra) != 2 ||\n      !isSafeOracle(oracle)) {\n    if (id >= 1)\n      sendRuntimeError(id, \"INVALID_OUTCOME_REQUEST\");\n    return true;\n  }\n  if (!ensureActivityChannel()) {\n    sendRuntimeError(id, \"OUTCOME_UNAVAILABLE\");\n    return true;\n  }\n\n  const char *data = wb_supervisor_field_get_sf_string(gActivityCustomData);\n  unsigned long long attempt = 0;\n  std::string publishedOracle, status, reason;\n  if (!parseActivityOutcome(data, attempt, publishedOracle, status, reason)) {\n    sendRuntimeError(id, \"OUTCOME_UNAVAILABLE\");\n    return true;\n  }\n  if (attempt != gActivityAttempt) {\n    sendRuntimeError(id, \"STALE_OUTCOME\");\n    return true;\n  }\n  if (publishedOracle != oracle) {\n    sendRuntimeError(id, \"OUTCOME_MISMATCH\");\n    return true;\n  }\n  if (reason.empty()) {\n    sendRuntimeState(id, status.c_str());\n  } else {\n    char response[256];\n    std::snprintf(response, sizeof(response),\n                  \"WEBEEBLOCKS_RUNTIME_V2 RESPONSE %d STATE %s reason=%s\",\n                  id, status.c_str(), reason.c_str());\n    wb_robot_wwi_send_text(response);\n  }\n  return true;\n}\n\n"),
    )
    for before, after in edits:
        if source.count(before) != 1:
            raise RuntimeError("route outcome broker composition anchor changed")
        source = source.replace(before, after, 1)
    return source
