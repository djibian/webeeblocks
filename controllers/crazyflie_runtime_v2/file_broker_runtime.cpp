// Native build selects only the simulation-specific transport/filter profile.
// The ordinary comparator compiles the original status-only path.
#if defined(WEBEEBLOCKS_CLASSROOM_BROKER_REASONS) && (defined(WEBEEBLOCKS_GP_ROUTE_MODE) || defined(WEBEEBLOCKS_GP_BROKER_FILTER))
#error "Classroom and Grand Prix broker profiles are mutually exclusive"
#endif
#if defined(WEBEEBLOCKS_GP_BROKER_FILTER)
#include "grand_prix_u_hook.h"
#endif
#include "file_broker_c.h"

#include <webots/plugins/robot_window/default.h>
#include <webots/robot.h>
#include <webots/supervisor.h>

#include <cctype>
#include <climits>
#include <cstdio>
#include <cstring>
#include <sstream>
#include <string>
#include <vector>
#if defined(WEBEEBLOCKS_GP_ROUTE_MODE) && defined(WEBEEBLOCKS_GP_BROKER_FILTER)
#include "document_session.h"
#endif

namespace {
#if defined(WEBEEBLOCKS_GP_ROUTE_MODE) && defined(WEBEEBLOCKS_GP_BROKER_FILTER)
void sendBrokerText(const char *text) {
  const auto wire = wbb_document::session.frame(text);
  if (!wire.empty()) wb_robot_wwi_send_text(wire.c_str());
}
#else
// Preserve the original call sites in the locked non-route controller.
#define sendBrokerText wb_robot_wwi_send_text
#endif
constexpr const char *kPrefix = "WEBEEBLOCKS_FILE_BROKER_V1 ";
constexpr const char *kRuntimeHello = "WEBEEBLOCKS_RUNTIME_V2 HELLO";
constexpr const char *kRuntimeReady = "WEBEEBLOCKS_RUNTIME_V2 READY";
constexpr const char *kRuntimeHelloReady = "WEBEEBLOCKS_RUNTIME_V2 READY HELLO";
constexpr const char *kAttemptPrefix = "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 ";
constexpr const char *kCompletionPrefix = "WEBEEBLOCKS_ACTIVITY_COMPLETION_V1";
constexpr const char *kFailureProbePrefix = "WEBEEBLOCKS_ACTIVITY_FAILURE_PROBE_V1";
WbFileBroker *gBroker = nullptr;
WbFieldRef gActivityCustomData = 0;
unsigned long long gActivityAttempt = 1;
int gPendingResetRequest = -1;
bool gActivityChannelInitialized = false;

// R2025a receive_text iterates borrowed storage. Any immediate WWI send or
// Supervisor read can refill/reallocate that storage while the old cursor
// still refers to it (#1260). Drain before effects; dispatch remains strictly
// one message at a time, including the guard's current-state checks.
std::vector<std::string> gReceiveBatch;
std::size_t gReceiveIndex = 0;

const char *receiveOwnedMessage() {
  if (gReceiveIndex == gReceiveBatch.size()) {
    gReceiveBatch.clear();
    gReceiveIndex = 0;
    while (const char *message = wb_robot_wwi_receive_text())
      gReceiveBatch.emplace_back(message);
  }
  return gReceiveIndex < gReceiveBatch.size() ?
    gReceiveBatch[gReceiveIndex++].c_str() : nullptr;
}

bool isBrokerMessage(const char *message) {
  return message && std::strncmp(message, kPrefix, std::strlen(kPrefix)) == 0;
}

bool isRuntimeHello(const char *message) {
  return message && std::strcmp(message, kRuntimeHello) == 0;
}

int requestId(const char *message) {
  if (!message)
    return -1;
  const std::string text(message);
  const std::string prefix = std::string(kPrefix) + "REQUEST ";
  if (text.compare(0, prefix.size(), prefix) != 0)
    return -1;
  // Keep the unavailable-provider fallback aligned with FileBroker's normal
  // whole-token stoi parsing: "73junk" must not impersonate request 73.
  std::istringstream stream(text.substr(prefix.size()));
  std::string token;
  if (!(stream >> token))
    return -1;
  try {
    std::size_t consumed = 0;
    const int id = std::stoi(token, &consumed);
    return consumed == token.size() && id >= 1 ? id : -1;
  } catch (...) {
    return -1;
  }
}

void sendUnavailable(const char *message) {
  const int id = requestId(message);
  if (id < 1)
    return;
  const std::string response = "WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE " + std::to_string(id) + " ERR UNAVAILABLE";
  sendBrokerText(response.c_str());
}

bool isSafeOracle(const char *oracle) {
  if (!oracle || !*oracle)
    return false;
  for (const unsigned char *cursor = reinterpret_cast<const unsigned char *>(oracle); *cursor; ++cursor) {
    if (!std::isalnum(*cursor) && *cursor != '_' && *cursor != '-' && *cursor != '.')
      return false;
  }
  return true;
}

void publishActivityAttempt(void) {
  if (!gActivityCustomData)
    return;
  char marker[128];
  std::snprintf(marker, sizeof(marker), "%s%llu", kAttemptPrefix, gActivityAttempt);
  wb_supervisor_field_set_sf_string(gActivityCustomData, marker);
}

void publishActivityCompletion(const char *oracle) {
  if (!gActivityCustomData || !isSafeOracle(oracle))
    return;
  char marker[192];
  std::snprintf(marker, sizeof(marker), "%s attempt=%llu oracle=%s", kCompletionPrefix, gActivityAttempt, oracle);
  wb_supervisor_field_set_sf_string(gActivityCustomData, marker);
}

void publishActivityFailureProbe(const char *oracle) {
  if (!gActivityCustomData || !isSafeOracle(oracle))
    return;
  char marker[192];
  std::snprintf(marker, sizeof(marker), "%s attempt=%llu oracle=%s", kFailureProbePrefix, gActivityAttempt, oracle);
  wb_supervisor_field_set_sf_string(gActivityCustomData, marker);
}

#if defined(WEBEEBLOCKS_GP_ROUTE_MODE) || defined(WEBEEBLOCKS_CLASSROOM_BROKER_REASONS)
bool parseActivityOutcome(const char *data, unsigned long long &attempt,
                          std::string &oracle, std::string &status, std::string &reason) {
  if (!data || std::strlen(data) > 255) return false;
  char name[64] = {0}, state[32] = {0}, cause[48] = {0}, extra[2] = {0};
  const int fields = std::sscanf(data,
      "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=%llu oracle=%63s status=%31s reason=%47s %1s",
      &attempt, name, state, cause, extra);
  if (fields != 3 && fields != 4) return false;
  oracle = name; status = state; reason = fields == 4 ? cause : "";
  if (!isSafeOracle(oracle.c_str()) ||
      (status != "achieved" && status != "not-achieved" && status != "interrupted"))
    return false;
#if defined(WEBEEBLOCKS_CLASSROOM_BROKER_REASONS)
  if (!reason.empty()) {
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
#else
  if (!reason.empty()) {
    if (oracle != "grand-prix-route-v2" || status != "not-achieved" ||
        (reason != "envelope-contact" && reason != "course-boundary" &&
         reason != "altitude" && reason != "low-outside-zone" &&
         reason != "wrong-landing" && reason != "time-limit"))
      return false;
  }
#endif
  // Reject trailing bytes, malformed suffixes and noncanonical attempt tokens.
  std::string canonical = "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=" +
      std::to_string(attempt) + " oracle=" + oracle + " status=" + status;
  if (!reason.empty()) canonical += " reason=" + reason;
  return canonical == data;
}

bool hasCurrentActivityOutcome(const char *oracle) {
  if (!gActivityCustomData || !isSafeOracle(oracle))
    return false;
  const char *data = wb_supervisor_field_get_sf_string(gActivityCustomData);
  unsigned long long attempt = 0;
  std::string publishedOracle, status, reason;
  return parseActivityOutcome(data, attempt, publishedOracle, status, reason) &&
         attempt == gActivityAttempt && publishedOracle == oracle;
}

#else
bool hasCurrentActivityOutcome(const char *oracle) {
  if (!gActivityCustomData || !isSafeOracle(oracle))
    return false;
  const char *data = wb_supervisor_field_get_sf_string(gActivityCustomData);
  unsigned long long attempt = 0;
  char publishedOracle[64] = {0};
  char status[32] = {0};
  char trailing[2] = {0};
  if (!data || std::sscanf(data,
      "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=%llu oracle=%63s status=%31s %1s",
      &attempt, publishedOracle, status, trailing) != 3)
    return false;
  if (attempt != gActivityAttempt || std::strcmp(publishedOracle, oracle) != 0)
    return false;
  return std::strcmp(status, "achieved") == 0 || std::strcmp(status, "not-achieved") == 0 ||
         std::strcmp(status, "interrupted") == 0;
}

#endif
bool ensureActivityChannel(void) {
  if (gActivityChannelInitialized)
    return gActivityCustomData != 0;
  gActivityChannelInitialized = true;
  WbNodeRef self = wb_supervisor_node_get_self();
  if (!self)
    return false;
  gActivityCustomData = wb_supervisor_node_get_field(self, "customData");
  if (!gActivityCustomData)
    return false;
  publishActivityAttempt();
  return true;
}

void sendRuntimeError(int id, const char *code) {
  char response[192];
  std::snprintf(response, sizeof(response), "WEBEEBLOCKS_RUNTIME_V2 RESPONSE %d ERR %s", id, code);
  sendBrokerText(response);
}

void sendRuntimeState(int id, const char *status) {
  char response[192];
  std::snprintf(response, sizeof(response), "WEBEEBLOCKS_RUNTIME_V2 RESPONSE %d STATE %s", id, status);
  sendBrokerText(response);
}

bool handleMissionCompletionRequest(const char *message) {
  if (!message)
    return false;
  int id = -1;
  char command[32] = {0};
  if (std::sscanf(message, "WEBEEBLOCKS_RUNTIME_V2 REQUEST %d %31s", &id, command) != 2 ||
      std::strcmp(command, "COMPLETE") != 0)
    return false;

  char oracle[64] = {0};
  char extra[2] = {0};
  if (id < 1 || std::sscanf(message, "WEBEEBLOCKS_RUNTIME_V2 REQUEST %d COMPLETE %63s %1s", &id, oracle, extra) != 2 ||
      !isSafeOracle(oracle)) {
    if (id >= 1)
      sendRuntimeError(id, "INVALID_MISSION_REQUEST");
    return true;
  }
  if (!ensureActivityChannel()) {
    sendRuntimeError(id, "OUTCOME_UNAVAILABLE");
    return true;
  }
  if (!hasCurrentActivityOutcome(oracle))
    publishActivityCompletion(oracle);
  char response[192];
  std::snprintf(response, sizeof(response), "WEBEEBLOCKS_RUNTIME_V2 RESPONSE %d OK", id);
  sendBrokerText(response);
  return true;
}

bool handleMissionFailureProbeRequest(const char *message) {
  if (!message)
    return false;
  int id = -1;
  char command[32] = {0};
  if (std::sscanf(message, "WEBEEBLOCKS_RUNTIME_V2 REQUEST %d %31s", &id, command) != 2 ||
      std::strcmp(command, "FAILURE") != 0)
    return false;

  char oracle[64] = {0};
  char extra[2] = {0};
  if (id < 1 || std::sscanf(message, "WEBEEBLOCKS_RUNTIME_V2 REQUEST %d FAILURE %63s %1s", &id, oracle, extra) != 2 ||
      !isSafeOracle(oracle)) {
    if (id >= 1)
      sendRuntimeError(id, "INVALID_MISSION_REQUEST");
    return true;
  }
  if (!ensureActivityChannel()) {
    sendRuntimeError(id, "OUTCOME_UNAVAILABLE");
    return true;
  }
  if (!hasCurrentActivityOutcome(oracle))
    publishActivityFailureProbe(oracle);
  char response[192];
  std::snprintf(response, sizeof(response), "WEBEEBLOCKS_RUNTIME_V2 RESPONSE %d OK", id);
  sendBrokerText(response);
  return true;
}

#if defined(WEBEEBLOCKS_GP_ROUTE_MODE) || defined(WEBEEBLOCKS_CLASSROOM_BROKER_REASONS)
bool handleOutcomeRequest(const char *message) {
  if (!message)
    return false;
  int id = -1;
  char command[32] = {0};
  if (std::sscanf(message, "WEBEEBLOCKS_RUNTIME_V2 REQUEST %d %31s", &id, command) != 2 ||
      std::strcmp(command, "OUTCOME") != 0)
    return false;

  char oracle[64] = {0};
  char extra[2] = {0};
  if (id < 1 || std::sscanf(message, "WEBEEBLOCKS_RUNTIME_V2 REQUEST %d OUTCOME %63s %1s", &id, oracle, extra) != 2 ||
      !isSafeOracle(oracle)) {
    if (id >= 1)
      sendRuntimeError(id, "INVALID_OUTCOME_REQUEST");
    return true;
  }
  if (!ensureActivityChannel()) {
    sendRuntimeError(id, "OUTCOME_UNAVAILABLE");
    return true;
  }

  const char *data = wb_supervisor_field_get_sf_string(gActivityCustomData);
  unsigned long long attempt = 0;
  std::string publishedOracle, status, reason;
  if (!parseActivityOutcome(data, attempt, publishedOracle, status, reason)) {
    sendRuntimeError(id, "OUTCOME_UNAVAILABLE");
    return true;
  }
  if (attempt != gActivityAttempt) {
    sendRuntimeError(id, "STALE_OUTCOME");
    return true;
  }
  if (publishedOracle != oracle) {
    sendRuntimeError(id, "OUTCOME_MISMATCH");
    return true;
  }
  if (reason.empty()) {
    sendRuntimeState(id, status.c_str());
  } else {
    char response[256];
    std::snprintf(response, sizeof(response),
                  "WEBEEBLOCKS_RUNTIME_V2 RESPONSE %d STATE %s reason=%s",
                  id, status.c_str(), reason.c_str());
    sendBrokerText(response);
  }
  return true;
}

#else
bool handleOutcomeRequest(const char *message) {
  if (!message)
    return false;
  int id = -1;
  char command[32] = {0};
  if (std::sscanf(message, "WEBEEBLOCKS_RUNTIME_V2 REQUEST %d %31s", &id, command) != 2 ||
      std::strcmp(command, "OUTCOME") != 0)
    return false;

  char oracle[64] = {0};
  char extra[2] = {0};
  if (id < 1 || std::sscanf(message, "WEBEEBLOCKS_RUNTIME_V2 REQUEST %d OUTCOME %63s %1s", &id, oracle, extra) != 2 ||
      !isSafeOracle(oracle)) {
    if (id >= 1)
      sendRuntimeError(id, "INVALID_OUTCOME_REQUEST");
    return true;
  }
  if (!ensureActivityChannel()) {
    sendRuntimeError(id, "OUTCOME_UNAVAILABLE");
    return true;
  }

  const char *data = wb_supervisor_field_get_sf_string(gActivityCustomData);
  unsigned long long attempt = 0;
  char publishedOracle[64] = {0};
  char status[32] = {0};
  char trailing[2] = {0};
  if (!data || std::sscanf(data,
      "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=%llu oracle=%63s status=%31s %1s",
      &attempt, publishedOracle, status, trailing) != 3) {
    sendRuntimeError(id, "OUTCOME_UNAVAILABLE");
    return true;
  }
  if (attempt != gActivityAttempt) {
    sendRuntimeError(id, "STALE_OUTCOME");
    return true;
  }
  if (std::strcmp(publishedOracle, oracle) != 0) {
    sendRuntimeError(id, "OUTCOME_MISMATCH");
    return true;
  }
  if (std::strcmp(status, "achieved") != 0 && std::strcmp(status, "not-achieved") != 0 &&
      std::strcmp(status, "interrupted") != 0) {
    sendRuntimeError(id, "INVALID_OUTCOME");
    return true;
  }
  sendRuntimeState(id, status);
  return true;
}

#endif
bool resetRequestId(const char *message, int *id) {
  if (!message || !id)
    return false;
  int parsedId = -1;
  char command[32] = {0};
  char extra[2] = {0};
  if (std::sscanf(message, "WEBEEBLOCKS_RUNTIME_V2 REQUEST %d %31s %1s", &parsedId, command, extra) != 2 ||
      parsedId < 1 || std::strcmp(command, "RESET") != 0)
    return false;
  *id = parsedId;
  return true;
}

void observeRuntimeResponse(const char *message) {
  if (!message || gPendingResetRequest < 1)
    return;
  int id = -1;
  char payload[96] = {0};
  if (std::sscanf(message, "WEBEEBLOCKS_RUNTIME_V2 RESPONSE %d %95[^\n]", &id, payload) != 2 ||
      id != gPendingResetRequest)
    return;
  if (std::strcmp(payload, "OK") == 0) {
    if (gActivityAttempt == ULLONG_MAX)
      gActivityAttempt = 0;
    else
      ++gActivityAttempt;
    if (ensureActivityChannel())
      publishActivityAttempt();
  }
  gPendingResetRequest = -1;
}

const char *nullTerminatedMessage(const char *data, int size) {
  if (!data || size < 1)
    return nullptr;
  const void *terminator = std::memchr(data, '\0', static_cast<size_t>(size));
  if (terminator != data + size - 1)
    return nullptr;
  return data;
}
}  // namespace

extern "C" const char *webeeblocks_file_broker_receive_text(void) {
  ensureActivityChannel();
  const char *message = nullptr;
  while ((message = receiveOwnedMessage()) != nullptr) {
#if defined(WEBEEBLOCKS_GP_ROUTE_MODE) && defined(WEBEEBLOCKS_GP_BROKER_FILTER)
    if (gp_route_recovery_message(message)) continue;
    const auto incoming = wbb_document::session.receive(message);
    if (!incoming.reply.empty()) wb_robot_wwi_send_text(incoming.reply.c_str());
    if (!incoming.payload) continue;
    message = incoming.payload;
#endif
#if defined(WEBEEBLOCKS_GP_BROKER_FILTER)
    if (!gp_u_filter_raw(message)) continue;
#endif
    // A Robot Window may attach after the controller's one-shot startup READY.
    // Reply only once the controller has entered its normal receive loop; this
    // is a liveness handshake and never executes or replays a student action.
    if (isRuntimeHello(message)) {
      // Liveness is not a new controller process. The bare startup READY must
      // remain distinguishable so the browser can revoke old scene evidence.
      sendBrokerText(kRuntimeHelloReady);
      continue;
    }
    if (handleMissionCompletionRequest(message))
      continue;
    if (handleMissionFailureProbeRequest(message))
      continue;
    if (handleOutcomeRequest(message))
      continue;
    int resetId = -1;
    if (resetRequestId(message, &resetId) && gPendingResetRequest < 1)
      gPendingResetRequest = resetId;
    if (!isBrokerMessage(message))
      return message;
    if (!gBroker)
      gBroker = wb_file_broker_create_qt();
    if (!gBroker) {
      sendUnavailable(message);
      continue;
    }
    const char *response = wb_file_broker_handle_message(gBroker, message);
    if (response)
      sendBrokerText(response);
  }
  return nullptr;
}

extern "C" void webeeblocks_file_broker_send(const char *data, int size) {
  const char *message = nullTerminatedMessage(data, size);
  if (message && std::strcmp(message, kRuntimeReady) == 0)
    ensureActivityChannel();
  observeRuntimeResponse(message);
#if defined(WEBEEBLOCKS_GP_ROUTE_MODE) && defined(WEBEEBLOCKS_GP_BROKER_FILTER)
  if (message) {
    const auto wire = wbb_document::session.frame(message);
    if (!wire.empty() && wire.size() < INT_MAX)
      wb_robot_wwi_send(wire.c_str(), static_cast<int>(wire.size() + 1));
  }
#else
  wb_robot_wwi_send(data, size);
#endif
}

extern "C" void webeeblocks_file_broker_robot_cleanup(void) {
  if (gBroker) {
    wb_file_broker_destroy(gBroker);
    gBroker = nullptr;
  }
  gActivityCustomData = 0;
  gActivityAttempt = 1;
  gPendingResetRequest = -1;
  gActivityChannelInitialized = false;
  gReceiveBatch.clear();
  gReceiveIndex = 0;
  wb_robot_cleanup();
}
