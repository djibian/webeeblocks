#include "grand_prix_u_hook.h"
#include <webots/robot.h>
#include <webots/plugins/robot_window/default.h>
#include <webots/supervisor.h>
#include <cmath>
#include <cstdio>
#include <cstring>
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
#include <algorithm>
#include <chrono>
#include <thread>
#include <charconv>
#include <random>
#include <filesystem>
#ifdef WEBEEBLOCKS_GP_ROUTE_WINDOWS_CNG
#ifndef _WIN32
#error "Windows route CNG requires Windows"
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#include <bcrypt.h>
#endif
#include <string>
#include <vector>
#endif
#if defined(WEBEEBLOCKS_GP_ROUTE_MODE) && defined(WEBEEBLOCKS_GP_BROKER_FILTER)
#include "document_session.h"
#endif
extern "C" const char *webeeblocks_file_broker_receive_text(void);
extern "C" void webeeblocks_file_broker_send(const char *, int);
namespace {
void sendRouteText(const char *text) {
#if defined(WEBEEBLOCKS_GP_ROUTE_MODE) && defined(WEBEEBLOCKS_GP_BROKER_FILTER)
  const auto wire = wbb_document::session.frame(text);
  if (!wire.empty()) wb_robot_wwi_send_text(wire.c_str());
#else
  wb_robot_wwi_send_text(text);
#endif
}
long long begin=-1;
unsigned long long attempt=0;
bool expired=false,landed=false,success=false;
bool fileIdle=false;
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
constexpr const char *oracleName="grand-prix-route-v2";
constexpr const char *evaluatorDef="GP_ROUTE_EVALUATOR";
std::string routeConfig,routeEpoch;
// Classroom lifecycle is opt-in by the staged world identity. Explicit CLI
// qualification worlds continue to use their existing fixed-document policy.
std::string contextEpoch;
bool contextRetiring=false;
bool contextRecoveredTerminal=false; // Only the explicit native RESET may reopen this recovery.
std::string classroomWorld() {
  const char *path=wb_robot_get_world_path();
  const std::string world=path?path:"";
  const auto slash=world.find_last_of("/\\");
  if(slash==world.npos)return {};
  const auto name=world.substr(slash+1);
  // The Linux startup perspective alone opens the browser. The identical
  // free-flight LOAD target retains it; the startup alias is never a target.
  if(name=="webeeblocks-classroom-start.wbt" && routeConfig=="gp-free-flight-v1")return world;
  if(name.size()!=sizeof("webeeblocks-course-00.wbt")-1 ||
     name.compare(0,19,"webeeblocks-course-") ||
     name[19]<'0' || name[19]>'3' || name[20]<'0' || name[20]>'9' ||
     (name[19]=='3' && name[20]>'5') || name.substr(21)!=".wbt")return {};
  return world;
}
unsigned long long routeAttempt=0;
long long routeIssued=-1,routeAlive=-1,routeObserved=-1;
bool nativeRouteDeadline=false; // Latched only at the real 210000 ms boundary.
bool routeLockedLandStop=false; // Local STOP handoff pending; never a thrust permission.
// Route-only, non-authoritative clock stream, bound to one private browser nonce.
std::string routeClockNonce;
long long routeClockLastSecond=-1;
// This is a graphical preference, not a flight/AST/mission command.
// Only the flight Supervisor, while physically idle on the ground, can
// change the one WorldInfo.FPS field. A pending change is verified next tick.
std::string routeFpsPendingNonce;
int routeFpsPendingValue=0;
double routeFpsPendingAt=-1.0;
WbFieldRef routeFpsField() {
  WbNodeRef world=wb_supervisor_node_get_from_def("WEBEEBLOCKS_DEDICATED_RUNTIME_WORLD");
  const char *kind=world?wb_supervisor_node_get_type_name(world):nullptr;
  if(!kind || std::strcmp(kind,"WorldInfo"))return nullptr;
  WbFieldRef field=wb_supervisor_node_get_field(world,"FPS");
  if(!field || wb_supervisor_field_get_type(field)!=WB_SF_FLOAT ||
     wb_robot_get_basic_time_step()!=8.0)return nullptr;
  return field;
}
bool routeFpsNonce(const std::string& token) {
  return token.size()==32 && std::all_of(token.begin(),token.end(),
    [](char ch){return (ch>='0'&&ch<='9')||(ch>='a'&&ch<='f');});
}
void routeFpsReply(const char *result,const std::string& token,const char *key,const char *value) {
  char reply[160];
  std::snprintf(reply,sizeof(reply),"GP_ROUTE_FPS_V1 %s nonce=%s %s=%s",
    result,token.c_str(),key,value);
  sendRouteText(reply);
}
void routeFpsReplyValue(const char *result,const std::string& token,int value) {
  char valueText[16];std::snprintf(valueText,sizeof(valueText),"%d",value);
  routeFpsReply(result,token,"fps",valueText);
}
// Route-only PAUSE token is the already-bound native clock nonce of this run.
// No new authority or command is ever exposed to real-flight or legacy U.
enum class RoutePausePhase { IDLE, REQUESTED, PAUSED, RESUMING };
RoutePausePhase routePausePhase=RoutePausePhase::IDLE;
std::string routePauseNonce,routePauseEpoch,routeDeferredStop,routeDeliveredStop;
unsigned long long routePauseAttempt=0,routePauseSeq=0,routePauseLastSeq=0;
bool routePauseResume=false;
double routePauseFrozen=-1.0;
bool routePauseAbortLanding=false,routePauseAbortAdmission=false;
std::chrono::steady_clock::time_point routePauseHeartbeat;
// Browser PINGs every second; a vanished Robot Window must stop a PAUSED
// in-flight simulator within 15 s of the last actual native heartbeat.
static bool routePauseHeartbeatLost(std::chrono::steady_clock::time_point now,
                                   std::chrono::steady_clock::time_point last) {
  return now-last>=std::chrono::seconds(15);
}
#ifdef WEBEEBLOCKS_GP_ROUTE_TEST_HOOKS
// Compiled only by the deterministic native harness; never in the product.
extern "C" int gp_route_test_pause_watchdog_after_ms(int elapsedMs) {
  const auto current=std::chrono::steady_clock::now();
  return routePauseHeartbeatLost(current,current-std::chrono::milliseconds(elapsedMs))?1:0;
}
extern "C" void gp_route_test_age_pause_heartbeat_ms(int elapsedMs) {
  routePauseHeartbeat=std::chrono::steady_clock::now()-std::chrono::milliseconds(elapsedMs);
}
#endif
void resetRoutePause() {
  routePausePhase=RoutePausePhase::IDLE;
  routePauseNonce.clear();routePauseEpoch.clear();routePauseAttempt=0;
  routePauseSeq=0;routePauseResume=false;routePauseFrozen=-1.0;
}
bool currentAttempt(unsigned long long& current);
bool pauseIdentityCurrent() {
  if(routePausePhase==RoutePausePhase::IDLE || routePauseNonce.empty() ||
     routePauseNonce!=routeClockNonce || routeEpoch.empty() ||
     routeEpoch!=routePauseEpoch || routeAttempt!=routePauseAttempt ||
     expired || success) return false;
  if(begin>=0)return attempt==routePauseAttempt;
  unsigned long long current=0;
  return fileIdle && currentAttempt(current) && current==routePauseAttempt;
}
#else
constexpr const char *oracleName="grand-prix-u-v1";
constexpr const char *evaluatorDef="GP_U_EVALUATOR";
#endif
WbFieldRef channel() {
  WbNodeRef node=wb_supervisor_node_get_from_def(evaluatorDef);
  return node ? wb_supervisor_node_get_field(node,"customData") : nullptr;
}
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
template<class T> bool canonicalNumber(const std::string& text,T& result) {
  if(text.empty() || text.size()>20)return false;
  auto parsed=std::from_chars(text.data(),text.data()+text.size(),result);
  return parsed.ec==std::errc() && parsed.ptr==text.data()+text.size() &&
         std::to_string(result)==text;
}
bool routeTime(double now,long long& ms) {
  if(!std::isfinite(now) || now<0 || now>1e12)return false;
  ms=std::llround(now*1000);return true;
}
bool currentAttempt(unsigned long long& current) {
  WbFieldRef f=wb_supervisor_node_get_field(wb_supervisor_node_get_self(),"customData");
  const char *raw=f?wb_supervisor_field_get_sf_string(f):nullptr;
  const std::string prefix="WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 ";
  return raw && !std::strncmp(raw,prefix.c_str(),prefix.size()) &&
         canonicalNumber(std::string(raw+prefix.size()),current) && current>0;
}
bool currentConfig(std::string& config) {
  WbFieldRef f=wb_supervisor_node_get_field(wb_supervisor_node_get_self(),"controllerArgs");
  if(!f || wb_supervisor_field_get_count(f)!=1)return false;
  const char *raw=wb_supervisor_field_get_mf_string(f,0);
  if(!raw || std::strlen(raw)>80 ||
     (std::strncmp(raw,"gp-route-v2-",12) &&
      std::strcmp(raw,"gp-free-flight-v1") &&
      std::strcmp(raw,"gp-progression-v1-a1-v1") &&
      std::strcmp(raw,"gp-progression-v1-a2-v1") &&
      std::strcmp(raw,"gp-progression-v1-a3-v1") &&
      std::strcmp(raw,"gp-progression-v1-a4-v1") &&
      std::strcmp(raw,"gp-progression-v1-a4-v2") &&
      std::strcmp(raw,"gp-progression-v1-a4-v3") &&
      std::strcmp(raw,"gp-progression-v1-a5-v1") &&
      std::strcmp(raw,"gp-progression-v1-a5-v2") &&
      std::strcmp(raw,"gp-progression-v1-a5-v3") &&
      std::strcmp(raw,"gp-progression-v1-a5-v4") &&
      std::strcmp(raw,"gp-progression-v1-a5-v5") &&
      std::strcmp(raw,"gp-progression-v1-a6-v1") &&
      std::strcmp(raw,"gp-progression-v1-a6-v2") &&
      std::strcmp(raw,"gp-progression-v1-a6-v3") &&
      std::strcmp(raw,"gp-progression-v1-a6-v4") &&
      std::strcmp(raw,"gp-progression-v1-a6-v5") &&
      std::strcmp(raw,"gp-progression-v1-a7-v1") &&
      std::strcmp(raw,"gp-progression-v1-a7-v2") &&
      std::strcmp(raw,"gp-progression-v1-a7-v3") &&
      std::strcmp(raw,"gp-progression-v1-a7-v4") &&
      std::strcmp(raw,"gp-progression-v1-a7-v5") &&
      std::strcmp(raw,"gp-progression-v1-a7-v6") &&
      std::strcmp(raw,"gp-progression-v1-a7-v7")))return false;
  for(const char *p=raw;*p;++p)
    if(!((*p>='0'&&*p<='9')||(*p>='a'&&*p<='z')||(*p>='A'&&*p<='Z')||*p=='-'))return false;
  config=raw;return true; // The evaluator independently decodes the canonical CoursePlan.
}
void clearRouteObservation() {
  WbNodeRef node=wb_supervisor_node_get_from_def(evaluatorDef);
  WbFieldRef f=node?wb_supervisor_node_get_field(node,"model"):nullptr;
  if(f)wb_supervisor_field_set_sf_string(f,"");
}
void clearRouteEpoch() {
  routeEpoch.clear();routeConfig.clear();routeAttempt=0;
  routeIssued=-1;routeAlive=-1;routeObserved=-1;clearRouteObservation();
  routeLockedLandStop=false;
  routeClockNonce.clear();routeClockLastSecond=-1;
  resetRoutePause();routePauseLastSeq=0;
}
bool freshNativeToken(char (&token)[33]) {
#ifdef WEBEEBLOCKS_GP_ROUTE_WINDOWS_CNG
  unsigned char epoch[16];
  if (BCryptGenRandom(nullptr, epoch, static_cast<ULONG>(sizeof(epoch)),
                      BCRYPT_USE_SYSTEM_PREFERRED_RNG) != 0) return false;
  for (int i = 0; i < 16; ++i)
    std::snprintf(token + i * 2, 3, "%02x", static_cast<unsigned>(epoch[i]));
#else
  std::random_device random;
  if (random.entropy() <= 0) return false;
  for(int i=0;i<4;++i)std::snprintf(token+i*8,9,"%08x",static_cast<unsigned>(random()));
#endif
  return true;
}
void challengeRoute() {
  unsigned long long current=0;std::string config;long long now=0;
  WbFieldRef f=channel();
  if(!f || !routeTime(wb_robot_get_time(),now) || !currentAttempt(current) ||
     !currentConfig(config)) {clearRouteEpoch();return;}
  if(routeEpoch.empty() || current!=routeAttempt || config!=routeConfig) {
    clearRouteEpoch();
    try {
      char token[33];
      if (!freshNativeToken(token)) {
#ifdef WEBEEBLOCKS_GP_ROUTE_WINDOWS_CNG
        std::fprintf(stderr, "GP_ROUTE_EPOCH_CNG_UNAVAILABLE\n");
        clearRouteEpoch();
#endif
        return;
      }
#ifdef WEBEEBLOCKS_GP_ROUTE_WINDOWS_CNG
      std::printf("GP_ROUTE_EPOCH_CNG_ACQUIRED attempt=%llu\n", current);
      std::fflush(stdout);
#endif
      routeEpoch=token;routeConfig=config;routeAttempt=current;routeIssued=now;
    } catch(...) {clearRouteEpoch();return;}
  }
  char request[320];
  std::snprintf(request,sizeof(request),"GP_ROUTE_CHALLENGE_V1 attempt=%llu config=%s epoch=%s",
                routeAttempt,routeConfig.c_str(),routeEpoch.c_str());
  wb_supervisor_field_set_sf_string(f,request);
}
bool freshRouteEvidence(const char *kind,long long now) {
  std::string config;
  if(routeEpoch.empty() || !currentConfig(config) || config!=routeConfig)return false;
  WbNodeRef node=wb_supervisor_node_get_from_def(evaluatorDef);
  // One writer per direction: flight owns customData; evaluator owns description.
  WbFieldRef f=node?wb_supervisor_node_get_field(node,"description"):nullptr;
  const char *raw=f?wb_supervisor_field_get_sf_string(f):nullptr;
  const std::string prefix=std::string("GP_ROUTE_")+kind+"_V1 attempt="+
    std::to_string(routeAttempt)+" config="+routeConfig+" epoch="+routeEpoch+" time_ms=";
  long long observed=-1;
  const bool fresh=raw && !std::strncmp(raw,prefix.c_str(),prefix.size()) &&
    canonicalNumber(std::string(raw+prefix.size()),observed) &&
    observed>=routeIssued && observed<=now && now-observed<=32;
  if(!fresh)return false;
  if(!std::strcmp(kind,"ALIVE")) {
    if(observed<=begin || observed<=routeAlive)return false;
    routeAlive=observed;
  }
  return true;
}
// Terminal causes are attested by the evaluator on description, never by
// flight heuristics or a transport TIME_LIMIT. The pilot alone writes the
// negative outcome into vehicle.customData, including late enrichment.
bool admittedA7() {
  return begin>=0 && routeAttempt==attempt &&
    routeConfig.size()==sizeof("gp-progression-v1-a7-v1")-1 &&
    routeConfig.compare(0,sizeof("gp-progression-v1-a7-v")-1,"gp-progression-v1-a7-v")==0;
}
bool routeTerminalCause(long long now,std::string &cause,int *retreat=nullptr) {
  cause.clear();
  if(begin<0 || routeEpoch.empty() || routeAttempt!=attempt || now<begin)
    return false;
  std::string config;
  if(!currentConfig(config) || config!=routeConfig)return false;
  WbNodeRef node=wb_supervisor_node_get_from_def(evaluatorDef);
  WbFieldRef field=node?wb_supervisor_node_get_field(node,"description"):nullptr;
  const char *raw=field?wb_supervisor_field_get_sf_string(field):nullptr;
  if(!raw || std::strlen(raw)>383)return false;
  const std::string prefix="GP_ROUTE_TERMINAL_V1 attempt="+
    std::to_string(attempt)+" config="+routeConfig+" epoch="+routeEpoch+" time_ms=";
  const std::string witness(raw);
  if(witness.compare(0,prefix.size(),prefix)!=0)return false;
  const std::string rest=witness.substr(prefix.size());
  const auto split=rest.find(" reason=");
  if(split==std::string::npos)return false;
  long long stamp=-1;
  if(!canonicalNumber(rest.substr(0,split),stamp) ||
     stamp<routeIssued || stamp<begin || stamp>now ||
     stamp>=begin+210000)return false;
  cause=rest.substr(split+8);
  const std::string recovery="envelope-contact retreat_dir=";
  if(admittedA7() && cause.size()==recovery.size()+1 &&
     cause.compare(0,recovery.size(),recovery)==0 &&
     cause.back()>='0' && cause.back()<='3') {
    if(retreat && stamp>begin && stamp%8==0 && now-stamp<=32)
      *retreat=cause.back()-'0';
    cause="envelope-contact";
  }
  if(cause!="envelope-contact" && cause!="course-boundary" &&
     cause!="altitude" && cause!="low-outside-zone" &&
     cause!="wrong-landing") {
    cause.clear();
    return false;
  }
  return true;
}
#endif
void publish(const char *state) {
  char data[384];
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
  std::snprintf(data,sizeof(data),"GP_ROUTE_START_V1 attempt=%llu config=%s epoch=%s start_ms=%lld state=%s",
                attempt,routeConfig.c_str(),routeEpoch.c_str(),begin,state);
#else
  std::snprintf(data,sizeof(data),"GP_U_START attempt=%llu start_ms=%lld state=%s",attempt,begin,state);
#endif
  WbFieldRef field=channel();
  if(field)wb_supervisor_field_set_sf_string(field,data);
}
void failed_outcome(const char *cause=nullptr) {
  WbFieldRef field=wb_supervisor_node_get_field(wb_supervisor_node_get_self(),"customData");
  if(!field)return;
  char result[192];
  std::snprintf(result,sizeof(result),"WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=%llu oracle=%s status=not-achieved",attempt,oracleName);
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
  // One negative-outcome writer: the native pilot. A newer RESET marker or
  // another oracle is never replaced by an older attempt's outcome.
  const char *current=wb_supervisor_field_get_sf_string(field);
  const std::string existing=current?current:"", generic(result);
  if(existing.compare(0,generic.size()+8,generic+" reason=")==0) {
    const std::string first=existing.substr(generic.size()+8);
    if(first=="envelope-contact" || first=="course-boundary" ||
       first=="altitude" || first=="low-outside-zone" ||
       first=="wrong-landing" || first=="time-limit")return;
  }
  const std::string currentMarker="WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 "+std::to_string(attempt);
  if(existing.rfind("WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 ",0)==0 &&
     existing!=currentMarker)return;
  if(existing.rfind("WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=",0)==0 &&
     existing.compare(0,generic.size(),generic)!=0 &&
     existing!="WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt="+std::to_string(attempt)+
       " oracle="+std::string(oracleName)+" status=achieved")return;
  // A generic pilot failure may be enriched after the independent safety
  // LAND. This retry runs in the SAME flight controller as native RESET.
  if(existing==generic && cause!=nullptr)return;
  std::string witnessed;
  long long routeNow=0;
  const bool terminal=cause==nullptr && routeTime(wb_robot_get_time(),routeNow) &&
     routeTerminalCause(routeNow,witnessed);
  if(existing==generic && !terminal)return;
  if(cause && std::strcmp(cause,"time-limit")==0)
    std::strncat(result," reason=time-limit",sizeof(result)-std::strlen(result)-1);
  else if(terminal) {
    std::strncat(result," reason=",sizeof(result)-std::strlen(result)-1);
    std::strncat(result,witnessed.c_str(),sizeof(result)-std::strlen(result)-1);
  }
#else
  (void)cause;
#endif
  wb_supervisor_field_set_sf_string(field,result);
}
}
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
/* Emergency correction is A6-only. In particular A8, the other Grand Prix
   profiles and pupil-requested LAND retain their existing position hold.
   Read only the admitted, canonical route configuration of this incarnation. */
extern "C" int gp_route_waiting_for_first_alive(void) {
  return begin>=0 && !expired && !success && routeAlive<=begin;
}
extern "C" int gp_route_a6_forced_land(void) {
  std::string current;
  return begin>=0 && expired && !success && routeAttempt==attempt &&
         routeConfig.size()==sizeof("gp-progression-v1-a6-v1")-1 &&
         routeConfig.compare(0,sizeof("gp-progression-v1-a6-v")-1,
                             "gp-progression-v1-a6-v")==0 &&
         currentConfig(current) && current==routeConfig;
}
extern "C" int gp_route_a6_envelope_contact(double now) {
  long long time_ms=0;
  std::string cause;
  return gp_route_a6_forced_land() && routeTime(now,time_ms) &&
         routeTerminalCause(time_ms,cause) && cause=="envelope-contact";
}
extern "C" int gp_route_a7_attempt(void) {
  return admittedA7();
}
extern "C" void gp_route_stop_land(void) {
  // Only the active native flight parser invokes this for a canceled LAND.
  // Retain the current admission identity; never re-arm an expired attempt.
  if(begin>=0 && !expired && !success)routeLockedLandStop=true;
}
extern "C" int gp_route_a7_retreat(double now) {
  long long time_ms=0;
  std::string cause;
  int direction=-1;
  if(admittedA7() && expired && !success && !nativeRouteDeadline && routeTime(now,time_ms))
    routeTerminalCause(time_ms,cause,&direction);
  return direction;
}
extern "C" void gp_route_observe_native(double now,int controlValid,int ground,const double *ranges) {
  // Called after the native pilot step, with effective device periods checked
  // in the composed C. time_ms is the observation time, not a fabricated device
  // acquisition timestamp. A restart or shortened step can change phase.
  long long observed=0;unsigned long long current=0;std::string config;
  // Crazyflie's inherited description is not exposed by the pinned PROTO;
  // get_base_node_field would be read-only. The plain evaluator Robot's model
  // is an unused writable SFString, owned exclusively by this flight writer.
  WbNodeRef node=wb_supervisor_node_get_from_def(evaluatorDef);
  WbFieldRef f=node?wb_supervisor_node_get_field(node,"model"):nullptr;
  if(!f)return;
  if(controlValid!=1 || (ground!=0 && ground!=1) || !ranges || expired || success ||
     routeEpoch.empty() || !routeTime(now,observed) || observed%8 ||
     observed<routeIssued || observed<=routeObserved ||
     (begin>=0 && observed-begin>=210000) ||
     !currentConfig(config) || config!=routeConfig ||
     (begin<0 && (!fileIdle || !currentAttempt(current) || current!=routeAttempt))) {
    clearRouteObservation();return;
  }
  long long micrometres[5];
  for(int i=0;i<5;++i) {
    if(!std::isfinite(ranges[i]) || ranges[i]<0 || ranges[i]>2.001) {
      clearRouteObservation();return;
    }
    micrometres[i]=std::llround(ranges[i]*1000000);
  }
  char data[384];
  std::snprintf(data,sizeof(data),
    "GP_ROUTE_SAMPLE_V1 attempt=%llu config=%s epoch=%s time_ms=%lld period_ms=32 ground=%d ranges_um=%lld,%lld,%lld,%lld,%lld",
    routeAttempt,routeConfig.c_str(),routeEpoch.c_str(),observed,ground,
    micrometres[0],micrometres[1],micrometres[2],micrometres[3],micrometres[4]);
  routeObserved=observed;wb_supervisor_field_set_sf_string(f,data);
}
#endif
extern "C" int gp_u_start(double now) {
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
  unsigned long long current=0;long long observed=0;
  if(routePauseAbortLanding || routePauseAbortAdmission || !fileIdle ||
     !routeTime(now,observed) || !currentAttempt(current) ||
     current!=routeAttempt || begin>=0 || !freshRouteEvidence("READY",observed)) {
    expired=true;publish("failed");return 0;
  }
#else
  WbFieldRef field=wb_supervisor_node_get_field(wb_supervisor_node_get_self(),"customData");
  unsigned long long current=0;char tail[2]={0};
  const char *value=field?wb_supervisor_field_get_sf_string(field):nullptr;
  if(!value || std::sscanf(value,"WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 %llu %1s",&current,tail)!=1 || current<1 || begin>=0 || !channel()) {
    expired=true;publish("failed");return 0;
  }
#endif
  begin=std::llround(now*1000);attempt=current;expired=false;landed=false;success=false;
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
  nativeRouteDeadline=false;
  routeClockLastSecond=-1; // Retain pre-admission subscription of the current epoch.
#endif
  publish("admitted");
  std::printf("GP_U_ADMISSION attempt=%llu start_ms=%lld\n",attempt,begin);std::fflush(stdout);
  return 1;
}
extern "C" int gp_u_deadline(double now,int nativeLanded) {
  landed=nativeLanded!=0;
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
  if(routePauseAbortLanding && begin>=0 && !success && !expired) {
    // A PAUSE transport failure is not a 210-s expiry: it nevertheless
    // forces the SAME independent native LAND as other safety preemptions.
    routePauseAbortLanding=false;expired=true;
    publish("failed");failed_outcome();return 1;
  }
#endif
  if(begin<0 || success)return 0;
  if(expired){
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
    // Late broker/flight ticks must retain an already attested 210 s failure.
    failed_outcome(nativeRouteDeadline ? "time-limit" : nullptr);
#else
    failed_outcome();
#endif
    return 0;
  }
  WbFieldRef field=wb_supervisor_node_get_field(wb_supervisor_node_get_self(),"customData");
  const char *value=field?wb_supervisor_field_get_sf_string(field):nullptr;
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
  long long observed=0;
  if(!routeTime(now,observed) || observed<begin) {
    expired=true;publish("failed");failed_outcome();return 1;
  }
#endif
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
  // Read-only native time notifications: never derive mission time from wall
  // time or modify the irreversible deadline/oracle. One update per observed
  // simulated-second transition. No notifications before admission or after
  // the actual 210 s limit. Loss of a notification never grants authority.
  if(!routeClockNonce.empty() && observed>=begin && observed<=begin+210000) {
    const long long second=(observed-begin)/1000;
    if(second>routeClockLastSecond) {
      char event[180];
      std::snprintf(event,sizeof(event),
        "GP_ROUTE_CLOCK_V1 TICK nonce=%s attempt=%llu seconds=%lld",
        routeClockNonce.c_str(),attempt,second);
      sendRouteText(event);
      routeClockLastSecond=second;
    }
  }
#endif
  // Only a success already latched on an earlier pre-deadline observation
  // may bypass the deadline. The outcome channel has no validation timestamp:
  // first observations at/after expiry fail closed even if delivered late.
  if(std::llround(now*1000)-begin>=210000) {
    expired=true;
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
    nativeRouteDeadline=true; // Do not confuse broker TIME_LIMIT with elapsed time.
#endif
    publish("deadline");
    failed_outcome("time-limit");
    return 1;
  }
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
  if(routeLockedLandStop) {
    routeLockedLandStop=false;expired=true;
    publish("failed");failed_outcome();
    return 1; // STOP is local authority for LAND, independent of ALIVE propagation.
  }
  if(observed>begin && !freshRouteEvidence("ALIVE",observed)) {
    // With an 8-ms flight loop, admission is seen by the evaluator at +8 ms;
    // its first post-admission ALIVE can reach the pilot only at +16 ms.
    // The composed TAKEOFF holds all motors at zero until ALIVE is consumed.
    // Do not grant a grace period in flight or for a terminal/foreign witness.
    if(observed==begin+8 && gp_route_waiting_for_first_alive()) {
      std::string config;
      unsigned long long current=0;
      WbNodeRef node=wb_supervisor_node_get_from_def(evaluatorDef);
      WbFieldRef f=node?wb_supervisor_node_get_field(node,"description"):nullptr;
      const char *raw=f?wb_supervisor_field_get_sf_string(f):nullptr;
      if(raw && currentConfig(config) && config==routeConfig &&
         currentAttempt(current) && current==routeAttempt &&
         (!*raw || freshRouteEvidence("READY",observed))) {
        std::printf("GP_ROUTE_START_WAIT time_ms=%lld motors_inhibited=1\n",observed);
        std::fflush(stdout);
        return 0;
      }
    }
    expired=true;publish("failed");failed_outcome();
    std::fprintf(stderr,"GP_ROUTE_SAFETY_LAND evaluator-unavailable\n");
    return 1; // The shared flight loop consumes this as the same independent LAND.
  }
#endif
  unsigned long long a=0;char oracle[64]={0},status[32]={0},tail[2]={0};
  success=landed && value && std::sscanf(value,"WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=%llu oracle=%63s status=%31s %1s",&a,oracle,status,tail)==3 &&
          a==attempt && !std::strcmp(oracle,oracleName) && !std::strcmp(status,"achieved");
  return 0;
}
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE

// The only accepted pause identity is the previously acknowledged per-run
// simulated clock nonce PLUS the native attempt and native route epoch.
// A delayed previous-attempt PAUSE/RESUME cannot move this simulator.
static bool routePauseMessage(const char *message) {
  const std::string prefix="GP_ROUTE_PAUSE_V1 ";
  if(!message || std::strncmp(message,prefix.c_str(),prefix.size()))return false;
  const std::string raw(message+prefix.size());
  if(raw.size()>135)return true;
  const auto space=raw.find(' ');
  if(space==std::string::npos)return true;
  const std::string op=raw.substr(0,space),tail=raw.substr(space+1);
  const std::string head="nonce=";
  if(tail.compare(0,head.size(),head)!=0)return true;
  const auto split=tail.find(" attempt=");
  const auto last=tail.find(" seq=");
  if(split!=38 || last==std::string::npos || last<=split+9)return true;
  const std::string nonce=tail.substr(head.size(),32);
  const bool validNonce=std::all_of(nonce.begin(),nonce.end(),[](char ch){
    return (ch>='0'&&ch<='9')||(ch>='a'&&ch<='f');
  });
  unsigned long long requestedAttempt=0,seq=0;
  if(!validNonce || nonce.size()!=32 ||
     !canonicalNumber(tail.substr(split+9,last-(split+9)),requestedAttempt) ||
     !canonicalNumber(tail.substr(last+5),seq) || requestedAttempt==0 ||
     seq==0 || seq>1000000)return true;
  if(op=="PAUSE") {
    unsigned long long current=0;
    const bool correctAttempt=begin>=0 ? attempt==requestedAttempt :
      (fileIdle && currentAttempt(current) && current==requestedAttempt);
    if(routePausePhase==RoutePausePhase::IDLE && !expired && !success &&
       correctAttempt && routeAttempt==requestedAttempt && seq>routePauseLastSeq &&
       !routeEpoch.empty() && nonce==routeClockNonce) {
      routePauseNonce=nonce;routePauseEpoch=routeEpoch;
      routePauseAttempt=requestedAttempt;routePauseSeq=seq;routePauseLastSeq=seq;
      routePausePhase=RoutePausePhase::REQUESTED;
      routePauseResume=false;
    }
  } else if((op=="RESUME" || op=="PING") &&
            routePausePhase==RoutePausePhase::PAUSED &&
            pauseIdentityCurrent() && nonce==routePauseNonce &&
            requestedAttempt==routePauseAttempt && seq==routePauseSeq) {
    if(op=="RESUME")routePauseResume=true;
    else routePauseHeartbeat=std::chrono::steady_clock::now();
  }
  return true; // Unknown/malformed commands are never forwarded to flight.
}
static void routePauseFailClosed() {
  // The unchanged deadline handler performs the independent LAND on the next
  // physical step; the browser does not gain any admission or oracle authority.
  if(begin>=0 && !success)routePauseAbortLanding=true;
  else routePauseAbortAdmission=true; // Fresh RESET required before TAKEOFF.
  resetRoutePause();
}
static void routePauseStep() {
  if(routePausePhase!=RoutePausePhase::REQUESTED)return;
  if(!pauseIdentityCurrent()) {routePauseFailClosed();return;}
  const double frozen=wb_robot_get_time();
  wb_supervisor_simulation_set_mode(WB_SUPERVISOR_SIMULATION_MODE_PAUSE);
  if(wb_robot_step(0)==-1 ||
     wb_supervisor_simulation_get_mode()!=WB_SUPERVISOR_SIMULATION_MODE_PAUSE ||
     wb_robot_get_time()!=frozen) {
    wb_supervisor_simulation_set_mode(WB_SUPERVISOR_SIMULATION_MODE_REAL_TIME);
    routePauseFailClosed();return;
  }
  routePausePhase=RoutePausePhase::PAUSED;
  routePauseHeartbeat=std::chrono::steady_clock::now();
  char ack[200];
  std::snprintf(ack,sizeof(ack),
    "GP_ROUTE_PAUSE_V1 PAUSED nonce=%s attempt=%llu seq=%llu",
    routePauseNonce.c_str(),routePauseAttempt,routePauseSeq);
  sendRouteText(ack);
  bool stopped=false,failed=false;
  // While Webots is PAUSED only step(0) may service the actual Robot Window.
  // No positive step, evaluator tick or 210-s clock is advanced here.
  for(;;) {
    if(wb_robot_step(0)==-1 ||
       wb_supervisor_simulation_get_mode()!=WB_SUPERVISOR_SIMULATION_MODE_PAUSE ||
       wb_robot_get_time()!=frozen || !pauseIdentityCurrent()) {
      failed=true;break;
    }
    // Raw WWI is essential: broker outcomes must not execute while frozen.
    // Own the bounded batch before any response can invalidate Webots' cursor.
    // The local batch is discarded at this step's end (including STOP), never
    // carried into the resumed normal receive loop.
    std::vector<std::string> pausedBatch;
    for(int i=0;i<64;++i) {
      const char *message=wb_robot_wwi_receive_text();
      if(!message)break;
      pausedBatch.emplace_back(message);
    }
    for(const auto &owned : pausedBatch) {
      const char *message=owned.c_str();
#if defined(WEBEEBLOCKS_GP_ROUTE_MODE) && defined(WEBEEBLOCKS_GP_BROKER_FILTER)
      const auto incoming = wbb_document::session.receive(message);
      if (!incoming.reply.empty()) wb_robot_wwi_send_text(incoming.reply.c_str());
      if (!incoming.payload) continue;
      message = incoming.payload;
#endif
      if(routePauseMessage(message))continue;
      // STOP is the only actuation allowed to break a paused interpreter.
      // Preserve the exact original message for the unchanged flight parser.
      int id=0;char command[24]={0},extra[2]={0};
      if(std::sscanf(message,"WEBEEBLOCKS_RUNTIME_V2 REQUEST %d %23s %1s",
                     &id,command,extra)==2 &&
         id>0 && !std::strcmp(command,"STOP")) {
        routeDeferredStop=message;stopped=true;break;
      }
      // A clock fallback may read native frozen time without reactivating
      // any student effect or granting a mission result.
      if(std::sscanf(message,"WEBEEBLOCKS_RUNTIME_V2 REQUEST %d %23s %1s",
                     &id,command,extra)==2 && id>0 &&
         !std::strcmp(command,"ELAPSED")) {
        char reply[200];
        if(begin>=0 && !expired) {
          std::snprintf(reply,sizeof(reply),
            "WEBEEBLOCKS_RUNTIME_V2 RESPONSE %d VALUE %.3f",
            id,(frozen*1000.0-begin)/1000.0);
        } else {
          std::snprintf(reply,sizeof(reply),
            "WEBEEBLOCKS_RUNTIME_V2 RESPONSE %d ERR TIME_UNAVAILABLE",id);
        }
        sendRouteText(reply);
      } else if(id>0) {
        // Defensive rejection of any attempted motion/RESET during PAUSE.
        char reply[128];
        std::snprintf(reply,sizeof(reply),
          "WEBEEBLOCKS_RUNTIME_V2 RESPONSE %d ERR BUSY",id);
        sendRouteText(reply);
      }
    }
    if(stopped || routePauseResume)break;
    if(routePauseHeartbeatLost(std::chrono::steady_clock::now(),routePauseHeartbeat)) {
      failed=true;break; // Lost Robot Window: unpause, fail closed and trigger native LAND.
    }
    std::this_thread::sleep_for(std::chrono::milliseconds(10));
  }
  wb_supervisor_simulation_set_mode(WB_SUPERVISOR_SIMULATION_MODE_REAL_TIME);
  const bool recovered=wb_robot_step(0)!=-1 &&
    wb_supervisor_simulation_get_mode()==WB_SUPERVISOR_SIMULATION_MODE_REAL_TIME &&
    wb_robot_get_time()==frozen;
  if(!recovered || failed) {routePauseFailClosed();return;}
  if(stopped)routeClockNonce.clear(); // STOP revokes future PAUSE bindings.
  if(!stopped) {
    // Do not acknowledge a simulated RESUME on setMode() or step(0) alone.
    // The enclosing flight loop must return from its next positive step
    // and run its ordinary safety/deadline/body before Blockly is released.
    routePauseFrozen=frozen;
    routePausePhase=RoutePausePhase::RESUMING;
    routePauseResume=false;
  } else {
    resetRoutePause();
  }
}
static void routePauseAcknowledgePositiveStep() {
  if(routePausePhase!=RoutePausePhase::RESUMING)return;
  const double now=wb_robot_get_time();
  if(!pauseIdentityCurrent() || !std::isfinite(now) ||
     !std::isfinite(routePauseFrozen) || now<=routePauseFrozen ||
     wb_supervisor_simulation_get_mode()!=WB_SUPERVISOR_SIMULATION_MODE_REAL_TIME) {
    routePauseFailClosed();
    return;
  }
  char ack[200];
  std::snprintf(ack,sizeof(ack),
    "GP_ROUTE_PAUSE_V1 RESUMED nonce=%s attempt=%llu seq=%llu",
    routePauseNonce.c_str(),routePauseAttempt,routePauseSeq);
  sendRouteText(ack);
  resetRoutePause();
}
#endif
extern "C" int gp_u_next_step(int normal) {
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
  routePauseAcknowledgePositiveStep();
  routePauseStep();
#endif
  if(begin<0 || expired || success)return normal;
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
  long long observed=0;if(!routeTime(wb_robot_get_time(),observed))return normal;
#endif
  const long long left=begin+210000-std::llround(wb_robot_get_time()*1000);
  return left>0 && left<normal ? static_cast<int>(left) : normal;
}
extern "C" void gp_u_reset_complete(void) {
  begin=-1;attempt=0;expired=false;landed=false;success=false;
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
  nativeRouteDeadline=false;
  contextRecoveredTerminal=false;
  routeClockNonce.clear();routeClockLastSecond=-1;
  resetRoutePause();routePauseLastSeq=0;
  routePauseAbortLanding=false;routePauseAbortAdmission=false;
  routeDeferredStop.clear();routeDeliveredStop.clear();
#endif
  fileIdle=false; // Only the next native idle/ground observation reopens files.
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
  clearRouteEpoch();
#endif
  WbFieldRef field=channel();if(field)wb_supervisor_field_set_sf_string(field,"");
}
extern "C" void gp_u_file_idle(int idle) {
  fileIdle=idle!=0;
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
  // The file-broker loop can call gp_u_file_idle() more than once WITHIN
  // the same robot step. Supervisor SET is deferred: no readback/ACK before
  // native simulation time has advanced. Wait for a subsequent actual step.
  if(!routeFpsPendingNonce.empty()) {
    const double now=wb_robot_get_time();
    if(std::isfinite(now) && now>routeFpsPendingAt) {
      WbFieldRef fps=routeFpsField();
      const double observed=fps?wb_supervisor_field_get_sf_float(fps):NAN;
      bool terminal=false;
      if(!fileIdle || begin>=0 || expired) {
        routeFpsReply("REFUSED",routeFpsPendingNonce,"reason","UNCONFIRMED");
        terminal=true;
      } else if(std::isfinite(observed) && observed==routeFpsPendingValue) {
        routeFpsReplyValue("APPLIED",routeFpsPendingNonce,routeFpsPendingValue);
        terminal=true;
      } else if(now-routeFpsPendingAt>=0.25) {
        // Bounded reconciliation; UNKNOWN is not an assured failed write.
        routeFpsReply("REFUSED",routeFpsPendingNonce,"reason","UNCONFIRMED");
        terminal=true;
      }
      if(terminal) {
        routeFpsPendingNonce.clear();
        routeFpsPendingValue=0;
        routeFpsPendingAt=-1.0;
      }
    }
  }
  if(begin<0) {if(fileIdle)challengeRoute();else clearRouteEpoch();}
#endif
}
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
// The ordinary non-actuating admission query and classroom lifecycle share
// READY evidence, but only classroom contexts carry world/transition authority.
static bool routeReady() {
  unsigned long long current=0;long long now=0;
  return begin<0 && !expired && fileIdle &&
    currentAttempt(current) && current==routeAttempt &&
    routeTime(wb_robot_get_time(),now) && freshRouteEvidence("READY",now);
}
enum class ContextCapability { UNAVAILABLE, READY, RESET_ONLY };
static ContextCapability classroomCapability(const std::string& world) {
  if(world.empty() || contextRetiring || !fileIdle ||
     routePausePhase!=RoutePausePhase::IDLE || routePauseAbortLanding ||
     routePauseAbortAdmission || routeLockedLandStop || !routeFpsPendingNonce.empty())
    return ContextCapability::UNAVAILABLE;
  if(begin<0)
    return routeReady()?ContextCapability::READY:ContextCapability::UNAVAILABLE;
  // A terminal attempt must still belong to this native incarnation, with
  // current positive ground/idle observation. Its pedagogical result is NOT
  // the authority for RESET. A contradictory or foreign outcome stays fenced.
  if(contextEpoch.empty() || !landed || routeEpoch.empty() || attempt!=routeAttempt)
    return ContextCapability::UNAVAILABLE;
  std::string config;long long now=0;
  if(!currentConfig(config) || config!=routeConfig || !routeTime(wb_robot_get_time(),now) ||
     now<begin || now<routeAlive)return ContextCapability::UNAVAILABLE;
  WbFieldRef field=wb_supervisor_node_get_field(wb_supervisor_node_get_self(),"customData");
  const char *raw=field?wb_supervisor_field_get_sf_string(field):nullptr;
  const std::string prefix="WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt="+std::to_string(attempt)+
    " oracle="+oracleName+" status=";
  if(!raw)return ContextCapability::UNAVAILABLE;
  const std::string outcome(raw);
  if(success)
    return !expired && outcome==prefix+"achieved"?
      ContextCapability::RESET_ONLY:ContextCapability::UNAVAILABLE;
  const std::string negative=prefix+"not-achieved", reason=negative+" reason=";
  const bool terminal=outcome==negative ||
    (outcome.rfind(reason,0)==0 && outcome.size()>reason.size() &&
     std::all_of(outcome.begin()+reason.size(),outcome.end(),
       [](char ch){return (ch>='a'&&ch<='z')||ch=='-';}));
  return terminal?ContextCapability::RESET_ONLY:ContextCapability::UNAVAILABLE;
}
#endif
#if defined(WEBEEBLOCKS_GP_ROUTE_MODE) && defined(WEBEEBLOCKS_GP_BROKER_FILTER)
extern "C" int gp_route_recovery_message(const char *raw) {
  constexpr const char *prefix="WEBEEBLOCKS_DOCUMENT_V1 RECOVER ";
  if(!raw || std::strncmp(raw,prefix,std::strlen(prefix)))return 0;
  const auto capability=classroomCapability(classroomWorld());
  // Rotation authenticates the document, not a flight effect. READY
  // recovery retains its original additional positive-ground requirement.
  if((capability==ContextCapability::RESET_ONLY ||
      (capability==ContextCapability::READY && landed)) &&
     wbb_document::session.recover(raw)) {
    contextRecoveredTerminal=capability==ContextCapability::RESET_ONLY;
    routeClockNonce.clear();routeClockLastSecond=-1;
  }
  return 1;
}
#endif
extern "C" int gp_u_filter_raw(const char *message) {
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
  if(contextRetiring)return 0;
  if(routePauseMessage(message))return 0;
#endif
  if(expired && begin>=0) {
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
    failed_outcome(nativeRouteDeadline ? "time-limit" : nullptr);
#else
    failed_outcome();
#endif
  } // OUTCOME cannot expose a late overwrite
  // Every broker operation can enter a provider (including creation, metadata,
  // read/write and release). Fence the namespace before that shared path runs.
  // A failed/unfinished attempt stays fenced through confirmed RESET.
  // Verified success disarms the deadline, but still requires fresh landing.
  const char *prefix="WEBEEBLOCKS_FILE_BROKER_V1 ";
  if(message && !std::strncmp(message,prefix,std::strlen(prefix)) &&
     (!fileIdle || (begin>=0 && !(success && landed)))) {
    int fileId=-1;
    if(std::sscanf(message,"WEBEEBLOCKS_FILE_BROKER_V1 REQUEST %d",&fileId)==1 && fileId>=1) {
      char reply[128];
      std::snprintf(reply,sizeof(reply),"WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE %d ERR BUSY",fileId);
      sendRouteText(reply);
    }
    return 0;
  }
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
  // Classroom world lifecycle only. No actuation, mission or evaluation state
  // is changed here. The SAME fresh native idle admission as TAKEOFF is
  // required, so a failed/unknown attempt must be reset normally first.
  const std::string contextPrefix="GP_CONTEXT_V1 ";
  if(message && !std::strncmp(message,contextPrefix.c_str(),contextPrefix.size())) {
    const std::string request=message+contextPrefix.size();
    const std::string world=classroomWorld();
    if(world.empty())return 0;
    const auto slash=world.find_last_of("/\\");
    const auto capability=classroomCapability(world);
    const bool ready=capability==ContextCapability::READY;
    const std::string get="GET nonce=";
    if(request.rfind(get,0)==0 && routeFpsNonce(request.substr(get.size()))) {
      const bool resetRequired=capability==ContextCapability::RESET_ONLY;
      if(!ready && !resetRequired)return 0; // Poll only; never perform an effect.
      if(contextEpoch.empty()) {
        char token[33];if(!freshNativeToken(token))return 0;contextEpoch=token;
      }
      const std::string reply=contextPrefix+(resetRequired?"RESET_REQUIRED nonce=":"CURRENT nonce=")+request.substr(get.size())+
        " course="+routeConfig+" epoch="+contextEpoch;
      sendRouteText(reply.c_str());return 0;
    }
    const std::string load="LOAD index=";
    if(request.rfind(load,0)!=0)return 0;
    const auto n=request.find(" nonce=",load.size());
    const auto e=n==request.npos?n:request.find(" epoch=",n+7);
    if(n==request.npos || e==request.npos)return 0;
    const std::string nonce=request.substr(n+7,e-n-7);
    if(!routeFpsNonce(nonce))return 0;
    int index=-1;
    bool allowed=ready && !contextEpoch.empty() && request.substr(e+7)==contextEpoch &&
      canonicalNumber(request.substr(load.size(),n-load.size()),index) && index>=0 && index<=35;
    std::string target;
    if(allowed) {
      char name[40];std::snprintf(name,sizeof(name),"webeeblocks-course-%02d.wbt",index);
      target=world.substr(0,slash+1)+name;
      std::error_code error;
      allowed=std::filesystem::is_regular_file(std::filesystem::u8path(target),error) && !error;
    }
    const std::string reply=contextPrefix+(allowed?"SWITCHING nonce=":"REFUSED nonce=")+nonce;
    sendRouteText(reply.c_str());
    if(allowed) {
      contextRetiring=true;
      wb_supervisor_world_load(target.c_str());
    }
    return 0;
  }
  // Once a world load has been requested, no subsequent Runtime command may
  // be processed by that retiring controller. Native retirement is the only
  // way back to READY, never a retry in the old incarnation.
  // Dedicated graphical preference, never a Blockly/AST command. Native
  // grounding and flight-attempt state remain authoritative even if the
  // browser is modified or sends a stale request during TAKEOFF/STOP.
  const std::string fpsPrefix="GP_ROUTE_FPS_V1 ";
  if(message && !std::strncmp(message,fpsPrefix.c_str(),fpsPrefix.size())) {
    const std::string request=message+fpsPrefix.size();
    const auto pos=request.find(" nonce=");
    if(pos==std::string::npos)return 0;
    const std::string token=request.substr(pos+7);
    if(!routeFpsNonce(token))return 0;
    const std::string action=request.substr(0,pos);
    if(action=="GET") {
      WbFieldRef field=routeFpsField();
      const double current=field?wb_supervisor_field_get_sf_float(field):NAN;
      if(std::isfinite(current) && current>=1 && current<=60 &&
         current==std::floor(current))
        routeFpsReplyValue("CURRENT",token,static_cast<int>(current));
      else
        routeFpsReply("REFUSED",token,"reason","WORLD_UNAVAILABLE");
      return 0;
    }
    const std::string setPrefix="SET fps=";
    int requested=0;
    if(action.compare(0,setPrefix.size(),setPrefix)!=0 ||
       !canonicalNumber(action.substr(setPrefix.size()),requested) ||
       requested<1 || requested>60) {
      routeFpsReply("REFUSED",token,"reason","INVALID");
      return 0;
    }
    if(!routeFpsPendingNonce.empty() || !fileIdle || begin>=0 || expired) {
      routeFpsReply("REFUSED",token,"reason","BUSY");
      return 0;
    }
    WbFieldRef field=routeFpsField();
    if(!field) {
      routeFpsReply("REFUSED",token,"reason","WORLD_UNAVAILABLE");
      return 0;
    }
    const double current=wb_supervisor_field_get_sf_float(field);
    if(!std::isfinite(current) || current<1 || current>60) {
      routeFpsReply("REFUSED",token,"reason","WORLD_UNAVAILABLE");
      return 0;
    }
    if(current==requested) {
      routeFpsReplyValue("APPLIED",token,requested);
      return 0;
    }
    const double at=wb_robot_get_time();
    if(!std::isfinite(at) || at<0) {
      routeFpsReply("REFUSED",token,"reason","WORLD_UNAVAILABLE");
      return 0;
    }
    routeFpsPendingNonce=token;
    routeFpsPendingValue=requested;
    routeFpsPendingAt=at;
    wb_supervisor_field_set_sf_float(field,static_cast<double>(requested));
    return 0;
  }
  // A new TAKEOFF is forbidden while a requested render change has yet to
  // pass its native next-step readback; never grant flight during uncertainty.
  if(!routeFpsPendingNonce.empty() && message) {
    int requestId=0;
    const std::string takeoffPrefix="WEBEEBLOCKS_RUNTIME_V2 REQUEST ";
    if(!std::strncmp(message,takeoffPrefix.c_str(),takeoffPrefix.size())) {
      const std::string request=message+takeoffPrefix.size();
      const auto space=request.find(' ');
      if(space!=std::string::npos && request.substr(space)==" TAKEOFF" ) {
        if(canonicalNumber(request.substr(0,space),requestId) && requestId>0) {
          char reply[128];
          std::snprintf(reply,sizeof(reply),
            "WEBEEBLOCKS_RUNTIME_V2 RESPONSE %d ERR BUSY",requestId);
          sendRouteText(reply);
        }
        return 0;
      }
    }
  }
  // The browser can bind an opaque nonce for read-only simulated clock ticks.
  // Strictly route-mode, one currently evidenced attempt/epoch; never an
  // actuator, mission oracle, admission, real-flight or RESET channel.
  const std::string clockPrefix="GP_ROUTE_CLOCK_V1 SUBSCRIBE nonce=";
  if(message && !std::strncmp(message,clockPrefix.c_str(),clockPrefix.size())) {
    const std::string token=message+clockPrefix.size();
    const bool valid=token.size()==32 && std::all_of(token.begin(),token.end(),
      [](char ch){return (ch>='0'&&ch<='9')||(ch>='a'&&ch<='f');});
    unsigned long long current=0;
    if(valid && !expired && !success && !routeEpoch.empty() &&
       currentAttempt(current) && current==routeAttempt &&
       (begin<0 ? fileIdle : current==attempt)) {
      if(routeClockNonce!=token)routePauseLastSeq=0;
      routeClockNonce=token;routeClockLastSecond=-1;
      char ack[160];
      std::snprintf(ack,sizeof(ack),
        "GP_ROUTE_CLOCK_V1 ACK nonce=%s attempt=%llu",
        routeClockNonce.c_str(),current);
      sendRouteText(ack);
    }
    return 0; // Never forward unsupported clock messages to the flight parser.
  }
  // Host-only, non-actuating readiness peek. Do not consume ALIVE, rotate an
  // epoch, start an attempt or disclose the private evaluator context to WWI.
  const std::string queryPrefix="WEBEEBLOCKS_RUNTIME_V2 REQUEST ";
  if(message && !std::strncmp(message,queryPrefix.c_str(),queryPrefix.size())) {
    const std::string query=message+queryPrefix.size();
    const auto separator=query.find(' ');
    int queryId=0;
    if(separator!=std::string::npos && query.substr(separator)==" ADMISSION" &&
       canonicalNumber(query.substr(0,separator),queryId) && queryId>0) {
      const std::string world=classroomWorld();
      const bool available=world.empty()?routeReady():
        classroomCapability(world)==ContextCapability::READY;
      char reply[128];
      std::snprintf(reply,sizeof(reply),"WEBEEBLOCKS_RUNTIME_V2 RESPONSE %d VALUE %d",
                    queryId,available?1:0);
      sendRouteText(reply);return 0;
    }
  }
#endif
  int id=-1;char cmd[32]={0};
  const bool parsed=message && std::sscanf(message,"WEBEEBLOCKS_RUNTIME_V2 REQUEST %d %31s",&id,cmd)==2;
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
  // After ownership rotation, do not accept any flight-program effect from
  // the fresh document until the existing physical RESET has completed.
  // Read-only OUTCOME and the already guarded file operations remain safe.
  if(contextRecoveredTerminal && parsed && std::strcmp(cmd,"OUTCOME") &&
     (std::strcmp(cmd,"RESET") || classroomCapability(classroomWorld())!=ContextCapability::RESET_ONLY)) {
    char reply[128];std::snprintf(reply,sizeof(reply),
      "WEBEEBLOCKS_RUNTIME_V2 RESPONSE %d ERR BUSY",id);
    sendRouteText(reply);return 0;
  }
#endif
  // Also fence RESET after an abnormal termination before the deadline.
  // Filtering here precedes the broker's pending-reset/attempt bookkeeping.
  if(begin>=0 && parsed && !std::strcmp(cmd,"RESET") && !landed) {
    char reply[128];std::snprintf(reply,sizeof(reply),"WEBEEBLOCKS_RUNTIME_V2 RESPONSE %d ERR %s",id,expired?"TIME_LIMIT":"LANDING_UNCONFIRMED");
    sendRouteText(reply);return 0;
  }
  if(expired && parsed && std::strcmp(cmd,"OUTCOME") && !(landed && !std::strcmp(cmd,"RESET"))) {
    char reply[128];std::snprintf(reply,sizeof(reply),"WEBEEBLOCKS_RUNTIME_V2 RESPONSE %d ERR TIME_LIMIT",id);
    sendRouteText(reply);return 0;
  }
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
  if(parsed && !std::strcmp(cmd,"STOP")) {
    if(routePausePhase==RoutePausePhase::REQUESTED ||
       routePausePhase==RoutePausePhase::RESUMING)resetRoutePause();
    // Do not clear the nonce until PAUSE has actually been resumed and
    // the deferred native STOP is delivered to the normal flight parser.
    if(routePausePhase!=RoutePausePhase::PAUSED)routeClockNonce.clear();
  }
#endif
  if(begin>=0 && !expired && parsed && !std::strcmp(cmd,"STOP"))publish("failed");
  return 1;
}
#if defined(WEBEEBLOCKS_GP_ROUTE_MODE) && defined(WEBEEBLOCKS_GP_BROKER_FILTER)
std::string wbb_document::freshEpoch() {
  try {
    char token[33];
    if (freshNativeToken(token)) return token;
  } catch (...) {}
  return {};  // No document admission if native freshness is unavailable.
}
#endif
extern "C" const char *gp_u_receive(void) {
#ifdef WEBEEBLOCKS_GP_ROUTE_MODE
  if(!routeDeferredStop.empty()) {
    routeDeliveredStop.swap(routeDeferredStop);
    return routeDeliveredStop.c_str();
  }
#endif
  return webeeblocks_file_broker_receive_text();
}
extern "C" void gp_u_send(const char *data,int size) {
  webeeblocks_file_broker_send(data,size);
}
