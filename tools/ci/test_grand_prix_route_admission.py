"""Exercise the real route-mode C++ guard with controlled native channels.

These adversarial interleavings prove the hook's decisions, not a Webots flight.
The canonical native job additionally builds the complete route controller.
"""
from pathlib import Path
import shutil
import sys
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

# Keep the new control-law tests in the existing canonical native guard suite.
from tools.ci.test_gp_multirate import MultirateTests
from tools.ci.test_gp_multirate_reference import ReferenceTests
from tools.ci.test_gp_land_latch import LandLatchTests


class VariableNativeAdmissionTests(unittest.TestCase):
    def test_real_guard_admission_liveness_deadline_and_reset(self):
        compiler = shutil.which('c++')
        self.assertIsNotNone(compiler, 'C++ compiler required for route admission')
        with tempfile.TemporaryDirectory(prefix='gp-route-admission-') as tmp:
            base = Path(tmp)
            (base / 'webots/plugins/robot_window').mkdir(parents=True)
            (base / 'webots/robot.h').write_text(
                'extern "C" const char* wb_robot_get_world_path();\n'
                'extern "C" double wb_robot_get_time();\n'
                'extern "C" double wb_robot_get_basic_time_step();\n'
                'extern "C" void wb_robot_wwi_send_text(const char*);\n'
                'extern "C" int wb_robot_step(int);\n'
                'extern "C" const char* wb_robot_wwi_receive_text();\n')
            (base / 'webots/plugins/robot_window/default.h').write_text('')
            (base / 'webots/supervisor.h').write_text('''typedef void* WbNodeRef; typedef void* WbFieldRef;
#define WB_SF_FLOAT 1
extern "C" WbNodeRef wb_supervisor_node_get_from_def(const char*);
extern "C" WbNodeRef wb_supervisor_node_get_self();
extern "C" const char* wb_supervisor_node_get_type_name(WbNodeRef);
extern "C" WbFieldRef wb_supervisor_node_get_field(WbNodeRef,const char*);
extern "C" int wb_supervisor_field_get_type(WbFieldRef);
extern "C" double wb_supervisor_field_get_sf_float(WbFieldRef);
extern "C" void wb_supervisor_field_set_sf_float(WbFieldRef,double);
extern "C" void wb_supervisor_field_set_sf_string(WbFieldRef,const char*);
extern "C" const char* wb_supervisor_field_get_sf_string(WbFieldRef);
extern "C" int wb_supervisor_field_get_count(WbFieldRef);
extern "C" const char* wb_supervisor_field_get_mf_string(WbFieldRef,int);
#define WB_SUPERVISOR_SIMULATION_MODE_PAUSE 0
#define WB_SUPERVISOR_SIMULATION_MODE_REAL_TIME 1
extern "C" void wb_supervisor_simulation_set_mode(int);
extern "C" int wb_supervisor_simulation_get_mode();
extern "C" void wb_supervisor_world_load(const char*);
''')
            test = base / 'test.cpp'
            test.write_text(r'''#include <webots/supervisor.h>
#include <cassert>
#include <cmath>
#include <cstring>
#include <limits>
#include <string>
#include <deque>
#include <vector>
#include <algorithm>
#include "grand_prix_u_hook.h"
#include "document_session.h"
std::string vehicle, request, evidence, config, reply, sample;
std::string worldPath="fixed.wbt", loadedWorld;
extern "C" const char* wb_robot_get_world_path(){return worldPath.c_str();}
extern "C" void wb_supervisor_world_load(const char* path){assert(loadedWorld.empty());loadedWorld=path;}
const std::string canonical="gp-route-v2-L2000-2500-3000-TGD-s17-H2";
int argsCount=1; double now=2.112; bool present=true, description=true;
// The WorldInfo.FPS fake mimics Webots' deferred write between actual steps.
int worldMarker=0,worldFieldType=WB_SF_FLOAT;
bool worldAvailable=true;
double worldFps=20,stagedFps=std::numeric_limits<double>::quiet_NaN();
double stagedAt=-1,basicStep=8;
int simMode=WB_SUPERVISOR_SIMULATION_MODE_REAL_TIME,zeroSteps=0;
bool loseBrowserOnPauseAck=false;
bool overwritePausedTailOnElapsed=false;
extern "C" int gp_route_test_pause_watchdog_after_ms(int);
extern "C" void gp_route_test_age_pause_heartbeat_ms(int);
std::deque<std::string> messages;std::string delivered;
std::vector<std::string> sent,wireRefusals;
const std::string documentPrefix="WEBEEBLOCKS_DOCUMENT_V1 ";
std::string documentOwner(64,'a');const std::string foreignDocument(64,'b');
std::string documentEpoch,oldDocumentEpoch;
std::string documentFrame(const std::string& payload,
                          const std::string& doc=documentOwner,
                          const std::string& epoch=documentEpoch){
 return documentPrefix+"DATA "+epoch+" "+doc+" "+payload;
}
void enqueueDocument(const std::string& payload){messages.push_back(documentFrame(payload));}
extern "C" double wb_robot_get_time(){return now;}
extern "C" double wb_robot_get_basic_time_step(){return basicStep;}
extern "C" void wb_robot_wwi_send_text(const char* s){
 const std::string wire=s;
 const std::string refused=documentPrefix+"REFUSED "+documentEpoch+" "+foreignDocument;
 if(wire==refused){wireRefusals.push_back(wire);return;}
 const std::string tag=documentPrefix+"DATA "+documentEpoch+" "+documentOwner+" ";
 assert(wire.compare(0,tag.size(),tag)==0 && wire.size()>tag.size());
 const std::string inner=wire.substr(tag.size());
 s=inner.c_str(); // Existing guard assertions observe only correctly correlated native output.
 reply=s;sent.push_back(s);
 if(overwritePausedTailOnElapsed && std::string(s).rfind("WEBEEBLOCKS_RUNTIME_V2 RESPONSE 54 VALUE ",0)==0){
  // An immediate native reply invalidates unread borrowed frames. The owned
  // paused batch must already contain STOP and discard its trailing motion.
  overwritePausedTailOnElapsed=false;
  messages.clear();
  gp_route_test_age_pause_heartbeat_ms(16000);
 }
 if(loseBrowserOnPauseAck && !std::strncmp(s,"GP_ROUTE_PAUSE_V1 PAUSED ",25)){
  loseBrowserOnPauseAck=false;
  gp_route_test_age_pause_heartbeat_ms(16000); // Test-only lost window: no PING ever arrives.
 }
}
extern "C" int wb_robot_step(int duration){assert(duration==0);++zeroSteps;return 0;}
extern "C" void wb_supervisor_simulation_set_mode(int mode){simMode=mode;}
extern "C" int wb_supervisor_simulation_get_mode(){return simMode;}
extern "C" void* wb_supervisor_node_get_self(){return &vehicle;}
extern "C" void* wb_supervisor_node_get_from_def(const char* def){
 if(!std::strcmp(def,"WEBEEBLOCKS_DEDICATED_RUNTIME_WORLD"))
  return worldAvailable?&worldMarker:nullptr;
 assert(!std::strcmp(def,"GP_ROUTE_EVALUATOR"));return present?&request:nullptr;
}
extern "C" const char* wb_supervisor_node_get_type_name(void* node){
 return node==&worldMarker?"WorldInfo":"Other";
}
extern "C" void* wb_supervisor_node_get_field(void* node,const char* field){
 if(node==&worldMarker){
  if(!std::strcmp(field,"FPS"))return &worldFps;
 }else if(node==&vehicle){
  if(!std::strcmp(field,"customData"))return &vehicle;
  if(!std::strcmp(field,"controllerArgs"))return &config;
 }else if(node==&request){
  if(!std::strcmp(field,"customData"))return &request;
  if(!std::strcmp(field,"model"))return &sample;
  if(!std::strcmp(field,"description"))return description?&evidence:nullptr;
 }
 return nullptr;
}
extern "C" int wb_supervisor_field_get_type(void* f){
 return f==&worldFps?worldFieldType:0;
}
extern "C" double wb_supervisor_field_get_sf_float(void* f){
 assert(f==&worldFps);
 if(std::isfinite(stagedFps) && std::isfinite(now) && now>stagedAt){
  worldFps=stagedFps;
  stagedFps=std::numeric_limits<double>::quiet_NaN();
  stagedAt=-1;
 }
 return worldFps;
}
extern "C" void wb_supervisor_field_set_sf_float(void* f,double value){
 assert(f==&worldFps && value>=1 && value<=60 && std::isfinite(value));
 assert(!std::isfinite(stagedFps)); // No overlapping native field mutation.
 stagedFps=value;stagedAt=now;
}
extern "C" const char* wb_supervisor_field_get_sf_string(void* f){return static_cast<std::string*>(f)->c_str();}
extern "C" void wb_supervisor_field_set_sf_string(void* f,const char* value){
 assert(f!=&evidence); // The flight side must never overwrite evaluator evidence.
 *static_cast<std::string*>(f)=value;
}
extern "C" int wb_supervisor_field_get_count(void* f){assert(f==&config);return argsCount;}
extern "C" const char* wb_supervisor_field_get_mf_string(void* f,int index){assert(f==&config&&index==0);return config.c_str();}
// The actual file broker does NOT call gp_u_filter_raw. During PAUSE,
 // the route-only pump must read raw WWI and recognize RESUME/PING itself.
extern "C" const char* wb_robot_wwi_receive_text(){
 if(messages.empty())return nullptr;
 delivered=messages.front();messages.pop_front();return delivered.c_str();
}
extern "C" const char* webeeblocks_file_broker_receive_text(){
 return wb_robot_wwi_receive_text();
}
extern "C" void webeeblocks_file_broker_send(const char*,int){}
std::string challenge;
void fresh(const std::string& identifier=canonical){
 present=true;description=true;gp_u_reset_complete();
 vehicle="WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 1";
 config=identifier;argsCount=1;now=2.112;evidence.clear();reply.clear();
 gp_u_file_idle(1);challenge=request;
 assert(challenge.find("GP_ROUTE_CHALLENGE_V1 attempt=1 config="+identifier+" epoch=")==0);
 assert(challenge.substr(challenge.find(" epoch=")+7).size()==32);
}
std::string response(const char* kind,const std::string& time){
 return std::string("GP_ROUTE_")+kind+"_V1"+
  challenge.substr(std::strlen("GP_ROUTE_CHALLENGE_V1"))+" time_ms="+time;
}
void ready(){evidence=response("READY","2112");}
void admit(){fresh();ready();assert(gp_u_start(now)==1);}
void alive(long long ms){now=ms/1000.0;evidence=response("ALIVE",std::to_string(ms));}
const std::string failed="WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=grand-prix-route-v2 status=not-achieved";
const std::string achieved="WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=grand-prix-route-v2 status=achieved";
const std::string timed=failed+" reason=time-limit";
void oneLand(){
 assert(gp_u_deadline(now,0)==1);assert(vehicle==failed);
 vehicle=achieved;assert(gp_u_deadline(now+0.032,1)==0);assert(vehicle==failed);
}
void query(int expected){
 const std::string beforeRequest=request,beforeEvidence=evidence,beforeSample=sample;
 assert(gp_u_filter_raw("WEBEEBLOCKS_RUNTIME_V2 REQUEST 91 ADMISSION")==0);
 assert(reply=="WEBEEBLOCKS_RUNTIME_V2 RESPONSE 91 VALUE "+std::to_string(expected));
 assert(request==beforeRequest && evidence==beforeEvidence && sample==beforeSample);
}
int main(int argc,char** argv){
 assert(argc==2);
  // Model admission at the normal broker seam, then test the real native
  // paused WWI pump with both production selectors and the same Session.
  const auto discover=wbb_document::session.receive((documentPrefix+"DISCOVER "+documentOwner).c_str());
  const std::string challengePrefix=documentPrefix+"CHALLENGE ";
  assert(discover.payload==nullptr && discover.reply.compare(0,challengePrefix.size(),challengePrefix)==0);
  assert(discover.reply.size()==challengePrefix.size()+32+1+documentOwner.size());
  documentEpoch=discover.reply.substr(challengePrefix.size(),32);
  assert(documentEpoch.find_first_not_of("0123456789abcdef")==std::string::npos);
  assert(discover.reply==challengePrefix+documentEpoch+" "+documentOwner);
  oldDocumentEpoch=documentEpoch;
  oldDocumentEpoch[0]=oldDocumentEpoch[0]=='0'?'1':'0';
  const std::string recoveryKey(64,'c');
  const auto claim=wbb_document::session.receive((documentPrefix+"CLAIM "+documentEpoch+" "+documentOwner+" "+recoveryKey).c_str());
  assert(claim.reply.empty() && claim.payload && !std::strcmp(claim.payload,"WEBEEBLOCKS_RUNTIME_V2 HELLO"));

  // Forced-LAND velocity braking is admitted only for a FAILED native A6
  // attempt of the same canonical evaluator incarnation. This tests the
  // production C++ hook; it is not a substitute for Webots contact dynamics.
  for(int variant=1;variant<=5;++variant){
    const std::string id="gp-progression-v1-a6-v"+std::to_string(variant);
    fresh(id);ready();assert(gp_u_start(now)==1);
    assert(gp_route_a6_forced_land()==0); // Healthy A6/pupil LAND: position hold.
    alive(2144);assert(gp_u_deadline(now,0)==0);
    now=2.176; // No NEW native ALIVE: independent safety LAND is mandatory.
    assert(gp_u_deadline(now,0)==1);
    assert(gp_route_a6_forced_land()==1);
    assert(gp_route_a6_envelope_contact(now)==0); // Liveness failure is not a contact.
    evidence=response("TERMINAL","2176")+" reason=course-boundary";
    assert(gp_route_a6_envelope_contact(now)==0);
    evidence=response("TERMINAL","2176")+" reason=envelope-contact";
    assert(gp_route_a6_envelope_contact(now)==1);
    assert(gp_route_a6_envelope_contact(now-.008)==0); // Future evidence.
    config="gp-progression-v1-a6-v"+std::to_string(variant==5?1:variant+1);
    assert(gp_route_a6_forced_land()==0); // Cross-variant identity is not trusted.
    assert(gp_route_a6_envelope_contact(now)==0);
    config=id;assert(gp_route_a6_forced_land()==1);
    gp_u_reset_complete();
    assert(gp_route_a6_forced_land()==0); // Never survive RESET.
    assert(gp_route_a6_envelope_contact(now)==0);
  }
  // A8's own independently failed attempt MUST retain the historical hold.
  admit();assert(gp_route_a6_forced_land()==0);
  alive(2144);assert(gp_u_deadline(now,0)==0);
  now=2.176;assert(gp_u_deadline(now,0)==1);
  assert(gp_route_a6_forced_land()==0);
  evidence=response("TERMINAL","2176")+" reason=envelope-contact";
  assert(gp_route_a6_envelope_contact(now)==0);
  gp_u_reset_complete();

  // Free flight is a separate context, not a ninth progression route.
  fresh("gp-free-flight-v1");ready();query(1);
  config="gp-free-flight-v2";query(0);
  config="gp-progression-v1-a1-v1";query(0);
  fresh("gp-free-flight-v1");ready();assert(gp_u_start(now)==1);
  alive(2144);assert(gp_u_deadline(now,0)==0);
  now=2.176;oneLand();
  gp_u_reset_complete();

  // A1 shares admission, epoch freshness, and exact deadline with A8.
  fresh("gp-progression-v1-a1-v1");ready();query(1);
  config="gp-progression-v1-a1-v2";query(0);
  config="gp-progression-v1-a4-v4";query(0);
  config="gp-progression-v1-a5-v1";query(0);
  config="gp-progression-v1-a5-v6";query(0);
  config="gp-progression-v1-a5-v01";query(0);
  config="gp-progression-v1-a6-v6";query(0);
  config="gp-progression-v1-a7-v8";query(0);
  fresh("gp-progression-v1-a2-v1");ready();query(1);
  fresh("gp-progression-v1-a3-v1");ready();query(1);
  fresh("gp-progression-v1-a4-v1");ready();query(1);
  config="gp-progression-v1-a4-v2";query(0); // Variant 1 READY cannot admit variant 2.
  fresh("gp-progression-v1-a4-v2");ready();query(1);
  fresh("gp-progression-v1-a4-v3");ready();query(1);
  fresh("gp-progression-v1-a5-v1");ready();query(1);
  fresh("gp-progression-v1-a5-v2");ready();query(1);
  fresh("gp-progression-v1-a5-v3");ready();query(1);
  fresh("gp-progression-v1-a5-v4");ready();query(1);
  fresh("gp-progression-v1-a5-v5");ready();query(1);
  for (int variant=1;variant<=5;++variant) {
    fresh("gp-progression-v1-a6-v"+std::to_string(variant));ready();query(1);
  }
  for (int variant=1;variant<=7;++variant) {
    fresh("gp-progression-v1-a7-v"+std::to_string(variant));ready();query(1);
  }
  fresh("gp-progression-v1-a7-v2");ready();assert(gp_u_start(now)==1);
  alive(2144);assert(gp_u_deadline(now,0)==0);
  const std::string contact=response("TERMINAL","2168")+" reason=envelope-contact";
  evidence=contact+" retreat_dir=3";
  now=2.176;assert(gp_u_deadline(now,0)==1);
  assert(gp_route_a7_attempt() && gp_route_a7_retreat(now)==3);
  assert(vehicle.find("reason=envelope-contact")!=std::string::npos);
  assert(gp_route_a7_retreat(2.160)==-1); // Future evidence.
  assert(gp_route_a7_retreat(2.208)==-1); // Stale evidence.
  evidence=contact;assert(gp_route_a7_retreat(now)==-1); // Cause alone.
  evidence=contact+" retreat_dir=4";assert(gp_route_a7_retreat(now)==-1);
  evidence=contact+" retreat_dir=3 extra";assert(gp_route_a7_retreat(now)==-1);
  evidence=contact+" retreat_dir=3";config="gp-progression-v1-a7-v5";
  assert(gp_route_a7_retreat(now)==-1); // Other configuration.
  config="gp-progression-v1-a7-v2";gp_u_reset_complete();
  assert(!gp_route_a7_attempt() && gp_route_a7_retreat(now)==-1);
  fresh("gp-progression-v1-a7-v2");ready();assert(gp_u_start(now)==1);
  alive(2144);assert(gp_u_deadline(now,0)==0);
  evidence=contact+" retreat_dir=3"; // Previous native incarnation.
  now=2.176;assert(gp_u_deadline(now,0)==1);
  assert(gp_route_a7_retreat(now)==-1);
  fresh("gp-progression-v1-a1-v1");ready();assert(gp_u_start(now)==1);
  alive(212080);assert(gp_u_deadline(now,0)==0);
  alive(212112);assert(gp_u_deadline(now,0)==1);assert(vehicle==timed);
 // Route-only native PAUSE freezes the Webots clock across step(0),
 // rejects stale epochs, and STOP wakes without bypassing the native parser.
 {
  fresh();ready();
  std::string nonce(32,'a');
  std::string sub="GP_ROUTE_CLOCK_V1 SUBSCRIBE nonce="+nonce;
  assert(gp_u_filter_raw(sub.c_str())==0);
  assert(reply=="GP_ROUTE_CLOCK_V1 ACK nonce="+nonce+" attempt=1");
  std::string pause="GP_ROUTE_PAUSE_V1 PAUSE nonce="+nonce+" attempt=1 seq=1";
  std::string resume="GP_ROUTE_PAUSE_V1 RESUME nonce="+nonce+" attempt=1 seq=1";
  assert(gp_u_filter_raw(pause.c_str())==0);
  int steps=zeroSteps;double frozen=now;
  enqueueDocument("GP_ROUTE_PAUSE_V1 RESUME nonce="+nonce+" attempt=1 seq=2");
  enqueueDocument("GP_ROUTE_PAUSE_V1 PING nonce="+nonce+" attempt=1 seq=1");
  enqueueDocument(resume);
  assert(gp_u_next_step(32)==32);
  assert(simMode==WB_SUPERVISOR_SIMULATION_MODE_REAL_TIME);
  assert(now==frozen && zeroSteps>=steps+2);
  assert(std::find(sent.begin(),sent.end(),
    "GP_ROUTE_PAUSE_V1 PAUSED nonce="+nonce+" attempt=1 seq=1")!=sent.end());
  const std::string resumeAck=
    "GP_ROUTE_PAUSE_V1 RESUMED nonce="+nonce+" attempt=1 seq=1";
  // The first RESUMED ACK cannot be emitted before the real flight loop
  // has returned from a strictly POSITIVE wb_robot_step() after resume.
  assert(std::find(sent.begin(),sent.end(),resumeAck)==sent.end());
  steps=zeroSteps;
  now += 0.032; // Native 32ms positive step has returned to the pilot.
  assert(gp_u_next_step(32)==32 && zeroSteps==steps);
  assert(std::count(sent.begin(),sent.end(),resumeAck)==1);
  steps=zeroSteps;
  assert(gp_u_filter_raw(pause.c_str())==0); // Completed seq=1 cannot be replayed.
  assert(gp_u_next_step(32)==32 && zeroSteps==steps);
  std::string wrong="GP_ROUTE_PAUSE_V1 PAUSE nonce="+nonce+" attempt=2 seq=2";
  assert(gp_u_filter_raw(wrong.c_str())==0);
  assert(gp_u_next_step(32)==32&&zeroSteps==steps);
  gp_u_reset_complete();
  assert(gp_u_filter_raw(pause.c_str())==0);
  assert(gp_u_next_step(32)==32&&zeroSteps==steps);
  fresh();ready();assert(gp_u_filter_raw(sub.c_str())==0);
  assert(gp_u_start(now)==1);
  assert(gp_u_filter_raw(pause.c_str())==0);
  const auto beforeForeign=sent.size(),beforeRefusals=wireRefusals.size();
  messages.push_back(documentPrefix+"DISCOVER "+foreignDocument);
  messages.push_back("WEBEEBLOCKS_RUNTIME_V2 REQUEST 10 STOP");
  messages.push_back(documentFrame("WEBEEBLOCKS_RUNTIME_V2 REQUEST 11 STOP",foreignDocument));
  messages.push_back(documentFrame("WEBEEBLOCKS_RUNTIME_V2 REQUEST 12 STOP",documentOwner,oldDocumentEpoch));
  messages.push_back(documentFrame("WEBEEBLOCKS_RUNTIME_V2 REQUEST 13 ELAPSED",foreignDocument));
  messages.push_back(documentFrame("WEBEEBLOCKS_RUNTIME_V2 REQUEST 14 RESET",documentOwner,oldDocumentEpoch));
  enqueueDocument("WEBEEBLOCKS_RUNTIME_V2 REQUEST 54 ELAPSED");
  enqueueDocument("WEBEEBLOCKS_RUNTIME_V2 REQUEST 55 STOP");
  enqueueDocument("WEBEEBLOCKS_RUNTIME_V2 REQUEST 56 MOVE forward 0.1");
  overwritePausedTailOnElapsed=true;
  steps=zeroSteps;
  assert(gp_u_next_step(32)==32 && zeroSteps>=steps+2);
  assert(simMode==WB_SUPERVISOR_SIMULATION_MODE_REAL_TIME);
  assert(std::count(sent.begin(),sent.end(),resumeAck)==1);
  const char *stop=gp_u_receive();
  assert(!overwritePausedTailOnElapsed);
  assert(wireRefusals.size()==beforeRefusals+1);
  assert(std::none_of(sent.begin()+beforeForeign,sent.end(),[](const std::string& s){
    return s.find("WEBEEBLOCKS_RUNTIME_V2 RESPONSE 13 ")==0 ||
           s.find("WEBEEBLOCKS_RUNTIME_V2 RESPONSE 14 ")==0;
  }));
  assert(stop&&!std::strcmp(stop,"WEBEEBLOCKS_RUNTIME_V2 REQUEST 55 STOP"));
  assert(gp_u_receive()==nullptr); // No paused trailing MOVE becomes flight traffic.
  assert(std::none_of(sent.begin(),sent.end(),[](const std::string& s){
    return s.find("WEBEEBLOCKS_RUNTIME_V2 RESPONSE 56 ")==0;
  }));
  steps=zeroSteps;
  assert(gp_u_filter_raw(pause.c_str())==0);
  assert(gp_u_next_step(32)==32 && zeroSteps==steps); // STOP revoked nonce.
  gp_u_reset_complete();
  // Distinct race: RESUME was accepted under PAUSE, but the *normal*
  // native STOP arrives before the first positive-step RESUMED ACK.
  // STOP must suppress that ACK without introducing a second safety LAND.
  fresh();ready();
  assert(gp_u_filter_raw(sub.c_str())==0);
  assert(gp_u_start(now)==1);
  assert(gp_u_filter_raw(pause.c_str())==0);
  enqueueDocument(resume);
  const int acknowledgements=std::count(sent.begin(),sent.end(),resumeAck);
  assert(gp_u_next_step(32)==32); // Return from PAUSE, still RESUMING.
  assert(std::count(sent.begin(),sent.end(),resumeAck)==acknowledgements);
  assert(gp_u_filter_raw("WEBEEBLOCKS_RUNTIME_V2 REQUEST 66 STOP")==1);
  now+=0.032; // The stopped native pilot completed one positive step.
  alive(2144);
  assert(gp_u_deadline(now,0)==0); // No spurious independent LAND from STOP.
  assert(gp_u_next_step(32)==32);
  assert(std::count(sent.begin(),sent.end(),resumeAck)==acknowledgements);
  gp_u_reset_complete();
 }
 // A genuinely lost Robot Window cannot leave a frozen airborne attempt hanging.
 // Test-only heartbeat aging happens at the native PAUSED ACK, not via a forged
 // RESUME. The compiled production watchdog and ordinary LAND handler run.
 {
  assert(gp_route_test_pause_watchdog_after_ms(14999)==0);
  assert(gp_route_test_pause_watchdog_after_ms(15000)==1);
  admit();
  const std::string nonce(32,'d');
  const std::string subscribe="GP_ROUTE_CLOCK_V1 SUBSCRIBE nonce="+nonce;
  assert(gp_u_filter_raw(subscribe.c_str())==0);
  const std::string pause="GP_ROUTE_PAUSE_V1 PAUSE nonce="+nonce+" attempt=1 seq=1";
  const std::string resume="GP_ROUTE_PAUSE_V1 RESUME nonce="+nonce+" attempt=1 seq=1";
  assert(gp_u_filter_raw(pause.c_str())==0);
  const auto before=sent.size();
  loseBrowserOnPauseAck=true;
  const std::string ping="GP_ROUTE_PAUSE_V1 PING nonce="+nonce+" attempt=1 seq=1";
  // A correct debugger nonce is not enough: foreign, raw and stale document
  // messages cannot keep this freeze alive or resume the lost document.
  messages.push_back(ping);
  messages.push_back(resume);
  messages.push_back(documentFrame(ping,foreignDocument));
  messages.push_back(documentFrame(resume,foreignDocument));
  messages.push_back(documentFrame(ping,documentOwner,oldDocumentEpoch));
  messages.push_back(documentFrame(resume,documentOwner,oldDocumentEpoch));
  const double frozen=now;
  assert(gp_u_next_step(32)==32 && !loseBrowserOnPauseAck);
  assert(simMode==WB_SUPERVISOR_SIMULATION_MODE_REAL_TIME && now==frozen);
  const std::string paused="GP_ROUTE_PAUSE_V1 PAUSED nonce="+nonce+" attempt=1 seq=1";
  const std::string resumed="GP_ROUTE_PAUSE_V1 RESUMED nonce="+nonce+" attempt=1 seq=1";
  assert(std::count(sent.begin()+before,sent.end(),paused)==1);
  assert(std::find(sent.begin()+before,sent.end(),resumed)==sent.end());
  assert(gp_u_filter_raw(resume.c_str())==0);
  const auto after=sent.size();
  assert(gp_u_next_step(32)==32 && sent.size()==after); // No late RESUMED.
  alive(2144);
  assert(gp_u_deadline(now,0)==1 && vehicle==failed); // Independent safety LAND.
  assert(gp_u_filter_raw("WEBEEBLOCKS_RUNTIME_V2 REQUEST 96 RESET")==0);
  assert(reply=="WEBEEBLOCKS_RUNTIME_V2 RESPONSE 96 ERR TIME_LIMIT");
  assert(gp_u_deadline(now+0.032,1)==0); // Landing cannot be faked by RESET.
  gp_u_reset_complete();
 }
 // A lost classroom browser before TAKEOFF denies later admission until RESET.
 {
  fresh();ready();
  const std::string nonce(32,'e');
  assert(gp_u_filter_raw(("GP_ROUTE_CLOCK_V1 SUBSCRIBE nonce="+nonce).c_str())==0);
  assert(gp_u_filter_raw(("GP_ROUTE_PAUSE_V1 PAUSE nonce="+nonce+
                         " attempt=1 seq=1").c_str())==0);
  loseBrowserOnPauseAck=true;
  assert(gp_u_next_step(32)==32 && !loseBrowserOnPauseAck);
  assert(simMode==WB_SUPERVISOR_SIMULATION_MODE_REAL_TIME);
  assert(gp_u_start(now)==0); // A lost preflight cannot authorize a late TAKEOFF.
  gp_u_reset_complete();
 }
 // PAUSE immediately before the irreversible 210 s mission cap must neither
 // spend time during the frozen wait nor extend the cap after the positive step.
 {
  admit();
  const std::string nonce(32,'f');
  assert(gp_u_filter_raw(("GP_ROUTE_CLOCK_V1 SUBSCRIBE nonce="+nonce).c_str())==0);
  alive(212080);assert(gp_u_deadline(now,0)==0); // 32 ms remain.
  assert(gp_u_filter_raw(("GP_ROUTE_PAUSE_V1 PAUSE nonce="+nonce+
                         " attempt=1 seq=1").c_str())==0);
  const std::string resumed="GP_ROUTE_PAUSE_V1 RESUMED nonce="+nonce+
                            " attempt=1 seq=1";
  const auto countBefore=std::count(sent.begin(),sent.end(),resumed);
  enqueueDocument("GP_ROUTE_PAUSE_V1 RESUME nonce="+nonce+" attempt=1 seq=1");
  const double frozen=now;
  assert(gp_u_next_step(32)==32 && now==frozen);
  assert(std::count(sent.begin(),sent.end(),resumed)==countBefore);
  now=212.112; // The next POSITIVE 32-ms flight step has completed.
  assert(gp_u_next_step(32)==32);
  assert(std::count(sent.begin(),sent.end(),resumed)==countBefore+1);
  assert(gp_u_deadline(now,0)==1 && vehicle==timed);
  assert(gp_u_deadline(now+0.032,1)==0 && vehicle==timed);
  gp_u_reset_complete();
 }
 // ADMISSION observes only the current native READY; it never creates authority.
 fresh();query(0);assert(request==challenge);ready();query(1);query(1);
 assert(vehicle=="WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 1");
 now=2.144;query(1);now=2.145;query(0);now=2.111;query(0);
 now=std::numeric_limits<double>::quiet_NaN();query(0);now=2.112;query(1);
 present=false;query(0);present=true;description=false;query(0);description=true;
 config="gp-route-v2-L2000-2500-3000-TDG-s17-H2";query(0);config=canonical;
 vehicle="WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 2";query(0);
 vehicle="WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 1";query(1);
 assert(gp_u_start(now)==1);query(0); // peek did not consume READY or start the clock
 alive(2144);query(0);assert(gp_u_deadline(now,0)==0); // peek never consumes ALIVE
 fresh();ready();std::string peekStale=evidence;gp_u_reset_complete();gp_u_file_idle(1);
 evidence=peekStale;query(0); // old epoch is refused even at the same timestamp/attempt
 fresh();ready();gp_u_file_idle(0);query(0);
 fresh();assert(gp_u_start(now)==0);ready();query(0); // failed admission stays unavailable
 for(const char* raw:{"WEBEEBLOCKS_RUNTIME_V2 REQUEST 0 ADMISSION",
                     "WEBEEBLOCKS_RUNTIME_V2 REQUEST -1 ADMISSION",
                     "WEBEEBLOCKS_RUNTIME_V2 REQUEST 091 ADMISSION",
                     "WEBEEBLOCKS_RUNTIME_V2 REQUEST 2147483648 ADMISSION",
                     "WEBEEBLOCKS_RUNTIME_V2 REQUEST 91 ADMISSION extra"}){
  fresh();ready();reply.clear();assert(gp_u_filter_raw(raw)==1);assert(reply.empty());
 }
 // Presence, identity strings and a leftover READY never establish admission.
 fresh();assert(gp_u_start(now)==0);
 fresh();ready();present=false;assert(gp_u_start(now)==0);
 fresh();ready();description=false;assert(gp_u_start(now)==0);
 for(const char* time:{"2079","2113","+2112","02112","2112 ","2112junk","-1","9223372036854775808"}){
  fresh();evidence=response("READY",time);assert(gp_u_start(now)==0);
 }
 fresh();now=2.144;evidence=response("READY","2080");assert(gp_u_start(now)==0); // predates challenge
 for(const char* wrong:{"attempt=1","config=gp-route-v2-","epoch="}){
  fresh();ready();auto position=evidence.find(wrong)+std::strlen(wrong);
  evidence.insert(position,"0");assert(gp_u_start(now)==0);
 }
 for(const char* bad:{"WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 0","WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 01",
                     "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 -1","WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 1junk"}){
  fresh();ready();vehicle=bad;gp_u_file_idle(1);assert(gp_u_start(now)==0);
 }
 for(const char* bad:{"grand-prix-u-v1","gp-route-v2- with-space","gp-route-v2-\n"}){
  fresh();ready();config=bad;gp_u_file_idle(1);assert(gp_u_start(now)==0);
 }
 for(int count:{0,2}){fresh();ready();argsCount=count;gp_u_file_idle(1);assert(gp_u_start(now)==0);}
 fresh();ready();config=std::string(81,'x');gp_u_file_idle(1);assert(gp_u_start(now)==0);
 fresh();ready();config="gp-route-v2-L2000-2500-3000-TDG-s17-H2";assert(gp_u_start(now)==0);
 fresh();ready();gp_u_file_idle(0);assert(gp_u_start(now)==0);
 // RESET and lost idle each invalidate even a same-attempt, same-time response.
 fresh();ready();std::string stale=evidence;std::string old=challenge;
 gp_u_reset_complete();gp_u_file_idle(1);assert(request!=old);evidence=stale;assert(gp_u_start(now)==0);
 fresh();ready();stale=evidence;old=challenge;
 gp_u_file_idle(0);gp_u_file_idle(1);assert(request!=old);evidence=stale;assert(gp_u_start(now)==0);
 fresh();ready();stale=evidence;vehicle="WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 2";
 gp_u_file_idle(1);evidence=stale;assert(gp_u_start(now)==0);
 // Repeated idle polling does not destroy READY: distinct, single-writer channels.
 fresh();ready();stale=evidence;gp_u_file_idle(1);assert(evidence==stale);
 assert(gp_u_start(now)==1);assert(evidence==stale);
 assert(request.find("GP_ROUTE_START_V1 attempt=1 config="+canonical)==0);
 assert(request.find(" start_ms=2112 state=admitted")!=std::string::npos);
 assert(gp_u_start(now)==0); // a second admission cannot restart the clock
 // 8-ms admission propagation: READY is not authority for thrust.
 // Hold until the first genuine post-admission ALIVE; no extension of clock.
 admit();assert(gp_route_waiting_for_first_alive()==1);
 now=2.120;assert(gp_u_deadline(now,0)==0);
 assert(gp_route_waiting_for_first_alive()==1);
 evidence=response("ALIVE","2120");now=2.128;
 assert(gp_u_deadline(now,0)==0 && gp_route_waiting_for_first_alive()==0);
 // In flight, reuse of the same ALIVE fails immediately, even just 8 ms later.
 now=2.136;oneLand();
 admit();evidence.clear();now=2.120;
 assert(gp_u_deadline(now,0)==0 && gp_route_waiting_for_first_alive()==1);
 now=2.128;oneLand();
 admit();evidence=response("TERMINAL","2120 reason=altitude");now=2.120;
 assert(gp_u_deadline(now,0)==1 && gp_route_waiting_for_first_alive()==0);
 assert(vehicle==failed+" reason=altitude");
 admit();evidence=response("READY","2112");config="gp-route-v2-L2000-2500-3000-TDG-s17-H2";
 now=2.120;oneLand();
 admit();gp_u_reset_complete();assert(gp_route_waiting_for_first_alive()==0);
 // Route STOP of a nominal LAND must not wait for an evaluator round trip.
 fresh("gp-progression-v1-a7-v5");ready();assert(gp_u_start(now)==1);
 now=2.128;evidence=response("ALIVE","2120");assert(gp_u_deadline(now,0)==0);
 gp_route_stop_land();gp_route_stop_land();
 now=2.136;evidence=response("ALIVE","2128");oneLand();
 gp_route_stop_land();assert(gp_u_deadline(now+0.040,0)==0);
 fresh("gp-progression-v1-a7-v5");ready();assert(gp_u_start(now)==1);
 gp_route_stop_land();admit();alive(2144);assert(gp_u_deadline(now,0)==0); // RESET clears the old local STOP.
 // A NEW nominal LAND STOP in the new A8 attempt is now applicable too.
 gp_route_stop_land();alive(2176);oneLand();
 fresh("gp-progression-v1-a7-v5");ready();assert(gp_u_start(now)==1);
 gp_route_stop_land();now=212.112;assert(gp_u_deadline(now,0)==1);assert(vehicle==timed);
 gp_u_reset_complete();gp_route_stop_land();assert(gp_u_deadline(now,0)==0);
 // Non-A7 LAND uses the same local transfer; repeated requests cannot re-arm it.
 for(const auto &identifier : {canonical,std::string("gp-progression-v1-a6-v5")}) {
   fresh(identifier);ready();assert(gp_u_start(now)==1);
   now=2.128;evidence=response("ALIVE","2120");assert(gp_u_deadline(now,0)==0);
   gp_route_stop_land();gp_route_stop_land();
   now=2.136;evidence=response("ALIVE","2128");oneLand();
   gp_route_stop_land();assert(gp_u_deadline(now+0.008,0)==0);
   gp_u_reset_complete();
 }
 // A new native observation is required each pilot tick, not merely a live node.
 admit();alive(2144);assert(gp_u_deadline(now,0)==0);
 now=2.176;oneLand(); // frozen ALIVE is within age budget but has already been consumed
 admit();alive(2144);evidence=response("READY","2144");oneLand();
 admit();alive(2144);evidence=response("ALIVE","2111");oneLand();
 admit();alive(2144);evidence=response("ALIVE","2112");oneLand();
 admit();alive(2144);evidence=response("ALIVE","2145");oneLand();
 admit();alive(2144);present=false;oneLand();
 admit();alive(2144);config="gp-route-v2-L2000-2500-3000-TDG-s17-H2";oneLand();
 admit();alive(2144);evidence.insert(evidence.find("epoch=")+6,"0");oneLand();
 admit();now=std::numeric_limits<double>::quiet_NaN();assert(gp_u_next_step(32)==32);oneLand();
 admit();now=2.111;oneLand();
 // Only the variable Grand Prix native pilot may publish read-only simulated
 // seconds. A canonical browser nonce must be bound to the current challenge,
 // and neither malformed requests nor a stale post-RESET nonce authorize ticks.
 const std::string clockNonce="0123456789abcdef0123456789abcdef";
 fresh();ready();
 assert(gp_u_filter_raw("GP_ROUTE_CLOCK_V1 SUBSCRIBE nonce=invalid")==0);
 assert(reply.empty());
 const std::string subscribe="GP_ROUTE_CLOCK_V1 SUBSCRIBE nonce="+clockNonce;
 assert(gp_u_filter_raw(subscribe.c_str())==0);
 assert(reply=="GP_ROUTE_CLOCK_V1 ACK nonce="+clockNonce+" attempt=1");
 assert(gp_u_start(now)==1);alive(2144);
 assert(gp_u_deadline(now,0)==0);
 assert(reply=="GP_ROUTE_CLOCK_V1 TICK nonce="+clockNonce+" attempt=1 seconds=0");
 const std::string firstClock=reply;
 alive(2176);assert(gp_u_deadline(now,0)==0);assert(reply==firstClock);
 alive(3120);assert(gp_u_deadline(now,0)==0);
 assert(reply=="GP_ROUTE_CLOCK_V1 TICK nonce="+clockNonce+" attempt=1 seconds=1");
 gp_u_reset_complete();reply.clear();
 assert(gp_u_filter_raw(subscribe.c_str())==0);
 assert(reply.empty()); // Old subscription cannot bind without a fresh challenge.
 // Flight STOP also retires the non-authoritative clock stream.
 admit();assert(gp_u_filter_raw(subscribe.c_str())==0);
 assert(gp_u_filter_raw("WEBEEBLOCKS_RUNTIME_V2 REQUEST 77 STOP")==1);
 const std::string stoppedClock=reply;
 alive(2144);assert(gp_u_deadline(now,0)==0);
 assert(reply==stoppedClock);
 // The clock may show exactly 03:30 at the native 210000 ms terminal boundary;
 // its read-only notification never suppresses the irreversible safety LAND.
 admit();assert(gp_u_filter_raw(subscribe.c_str())==0);
 now=212.112;assert(gp_u_deadline(now,0)==1);
 assert(reply=="GP_ROUTE_CLOCK_V1 TICK nonce="+clockNonce+" attempt=1 seconds=210");
 assert(vehicle==timed);
 // Failure remains terminal, files stay fenced, RESET waits for actual landing.
 admit();alive(2144);evidence.clear();oneLand();
 // Evaluator's first factual cause must survive the subsequent independent
 // LAND; neither a generic TIME_LIMIT nor LAND can overwrite it.
 admit();alive(2144);vehicle=failed+" reason=altitude";evidence.clear();
 now=2.176;assert(gp_u_deadline(now,0)==1);
 assert(vehicle==failed+" reason=altitude");
 assert(gp_u_deadline(now+0.032,1)==0);
 assert(vehicle==failed+" reason=altitude");
 // Route-only cause authority: evaluator supplies typed evidence, while this
 // native pilot is the only writer of negative vehicle outcomes.
 admit();alive(2144);evidence=response("TERMINAL","2176 reason=altitude");
 now=2.176;assert(gp_u_deadline(now,0)==1);
 assert(vehicle==failed+" reason=altitude");
 assert(gp_u_deadline(now+0.032,1)==0);
 assert(vehicle==failed+" reason=altitude");
 // Pilot may run first: generic LAND followed by a persistent terminal
 // witness must enrich in this same controller without inventing a cause.
 admit();alive(2144);evidence.clear();now=2.176;
 assert(gp_u_deadline(now,0)==1);assert(vehicle==failed);
 evidence=response("TERMINAL","2176 reason=course-boundary");
 now=2.208;assert(gp_u_deadline(now,0)==0);
 assert(vehicle==failed+" reason=course-boundary");
 // Last pilot failure belongs to an older attempt: later RESET is inviolable.
 vehicle="WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 2";
 assert(gp_u_deadline(now+0.032,0)==0);
 assert(vehicle=="WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 2");
 // Unknown/stale/malformed reason/identity never becomes a diagnosis.
 for(const std::string suffix:{
   "2176 reason=invalid-route-observation",
   "2176 reason=time-limit",
   "2176 reason=altitude extra",
   "+2176 reason=altitude",
   "02176 reason=altitude",
   "2111 reason=altitude",
   "212112 reason=altitude"
 }) {
   admit();alive(2144);evidence=response("TERMINAL",suffix);
   now=2.176;assert(gp_u_deadline(now,0)==1);assert(vehicle==failed);
 }
 admit();alive(2144);evidence=response("TERMINAL","2176 reason=altitude");
 auto epochPosition=evidence.find("epoch=")+6;
 evidence.replace(epochPosition,1,evidence[epochPosition]=='f'?"e":"f");
 now=2.176;assert(gp_u_deadline(now,0)==1);assert(vehicle==failed);
 admit();alive(2144);evidence=response("TERMINAL","2176 reason=altitude");
 evidence.replace(evidence.find("attempt=1"),9,"attempt=2");
 now=2.176;assert(gp_u_deadline(now,0)==1);assert(vehicle==failed);
 // Time-limit alone belongs to the independent 210000 ms clock, even when a
 // valid earlier witness was not consumed before the exact deadline.
 admit();alive(2144);evidence=response("TERMINAL","2176 reason=altitude");
 now=212.112;assert(gp_u_deadline(now,0)==1);assert(vehicle==timed);
 // A real native landing must be reported before the existing RESET assertion.
 assert(gp_u_deadline(now+0.032,1)==0);assert(vehicle==timed);
 assert(gp_u_filter_raw("WEBEEBLOCKS_RUNTIME_V2 REQUEST 17 RESET")==1);
 gp_u_deadline(now+0.064,0);
 assert(gp_u_filter_raw("WEBEEBLOCKS_RUNTIME_V2 REQUEST 17 RESET")==0);
 assert(gp_u_filter_raw("WEBEEBLOCKS_FILE_BROKER_V1 REQUEST 77 OPEN")==0);
 assert(reply=="WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE 77 ERR BUSY");
 // Both later flight ticks and broker OUTCOME must restore the same first
 // native time-limit cause after an adversarial stale "achieved" marker.
 vehicle=achieved;assert(gp_u_deadline(now+0.080,0)==0);assert(vehicle==timed);
 vehicle=achieved;assert(gp_u_filter_raw("WEBEEBLOCKS_RUNTIME_V2 REQUEST 18 OUTCOME grand-prix-route-v2")==1);
 assert(vehicle==timed);
 // Freshness does not relax the exact cap, even with an achieved outcome.
 for(int elapsed:{209999,210000,210001}){
  admit();alive(2112+elapsed);vehicle=achieved;
  assert(gp_u_deadline(now,1)==(elapsed>=210000));
  if(elapsed<210000){now=212.112;assert(gp_u_deadline(now,1)==0);}
  else {assert(vehicle==timed);assert(request.find("state=deadline")!=std::string::npos);}
 }
 // At the off-grid origin the native step is shortened to the exact 8 ms grid cap.
 admit();alive(212096);assert(gp_u_deadline(now,0)==0);assert(gp_u_next_step(32)==16);
 alive(212112);vehicle=achieved;assert(gp_u_deadline(now,1)==1);assert(vehicle==timed);
 // Airborne success cannot disarm; a later stale success cannot rescue failure.
 admit();alive(212111);vehicle=achieved;assert(gp_u_deadline(now,0)==0);
 alive(212112);assert(gp_u_deadline(now,1)==1);assert(vehicle==timed);
 // A healthy evaluator can sustain the entire native pilot interval to the cap.
 admit();
 for(long long t=2144;t<212112;t+=32){alive(t);assert(gp_u_deadline(now,0)==0);}
 alive(212112);assert(gp_u_deadline(now,0)==1);assert(vehicle==timed);
 gp_u_deadline(now+0.032,1);gp_u_reset_complete();
 assert(request.empty());assert(gp_u_filter_raw("WEBEEBLOCKS_FILE_BROKER_V1 REQUEST 77 OPEN")==0);
 vehicle="WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 2";gp_u_file_idle(1);
 challenge=request;evidence=response("READY","212112");assert(gp_u_start(now)==1);
 // Real snapshot writer, same compiled hook as the native flight controller.
 const double ranges[5]={0.,.2,1.234567,2.,2.001};
 fresh();gp_route_observe_native(now,1,1,ranges);
 assert(sample=="GP_ROUTE_SAMPLE_V1"+challenge.substr(std::strlen("GP_ROUTE_CHALLENGE_V1"))+
  " time_ms=2112 period_ms=32 ground=1 ranges_um=0,200000,1234567,2000000,2001000");
 std::printf("GP_ROUTE_CAPTURED %s|%s\n",challenge.c_str(),sample.c_str());
 // Sampling does not overwrite the outcome or the evaluator-owned fields.
 assert(vehicle=="WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 1");assert(request==challenge);assert(evidence.empty());
 gp_route_observe_native(now,1,1,ranges);assert(sample.empty()); // no invented refresh
 fresh();now=2.128;gp_route_observe_native(now,1,0,ranges);assert(!sample.empty());
 assert(sample.find("time_ms=2128 period_ms=32")!=std::string::npos);
 gp_u_file_idle(0);assert(sample.empty());
 for(int fault=0;fault<11;++fault){
  fresh();gp_route_observe_native(now,1,1,ranges);assert(!sample.empty());
  double changed[5]={0.,.2,1.234567,2.,2.001};
  now=2.144;
  if(fault==0)changed[0]=std::numeric_limits<double>::quiet_NaN();
  if(fault==1)changed[1]=std::numeric_limits<double>::infinity();
  if(fault==2)changed[2]=-.001;
  if(fault==3)changed[3]=2.001001;
  if(fault==4)config="gp-route-v2-L2000-2500-3000-TDG-s17-H2";
  if(fault==5)vehicle="WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 2";
  if(fault==6)now=2.113; // outside the native 8-ms clock grid
  if(fault==7)now=2.080; // clock rewind
  gp_route_observe_native(now,fault==8?0:1,fault==9?2:1,fault==10?nullptr:changed);
  assert(sample.empty());
 }
 fresh();gp_route_observe_native(now,1,1,ranges);std::string previous=sample;
 gp_u_reset_complete();assert(sample.empty());gp_u_file_idle(1);challenge=request;
 gp_route_observe_native(now,1,1,ranges);assert(!sample.empty()&&sample!=previous);
 std::printf("GP_ROUTE_CAPTURED %s|%s\n",challenge.c_str(),sample.c_str());
 admit();vehicle="WEBEEBLOCKS_ACTIVITY_COMPLETION_V1 attempt=1 oracle=grand-prix-route-v2";
 gp_u_file_idle(0);now=2.144;gp_route_observe_native(now,1,0,ranges);
 assert(!sample.empty()); // active attempt binds the private epoch, not the completion text
 std::printf("GP_ROUTE_CAPTURED %s|%s\n",request.c_str(),sample.c_str());
 admit();now=212.112;gp_route_observe_native(now,1,0,ranges);assert(sample.empty());
 assert(gp_u_deadline(now,0)==1); // snapshot publication cannot rescue exact expiry
 // Prove the compiled route-only FPS guard with a deferred Supervisor fake.
 // These tests do not simulate rendering and do not replace real Webots CI.
 {
  const std::string nonce(32,'f');
  const std::string get="GP_ROUTE_FPS_V1 GET nonce="+nonce;
  const std::string set17="GP_ROUTE_FPS_V1 SET fps=17 nonce="+nonce;
  fresh();ready();assert(worldFps==20 && basicStep==8);
  assert(gp_u_filter_raw(get.c_str())==0);
  assert(reply=="GP_ROUTE_FPS_V1 CURRENT nonce="+nonce+" fps=20");
  assert(gp_u_filter_raw(("GP_ROUTE_FPS_V1 SET fps=61 nonce="+nonce).c_str())==0);
  assert(reply=="GP_ROUTE_FPS_V1 REFUSED nonce="+nonce+" reason=INVALID");
  reply.clear();
  assert(gp_u_filter_raw(set17.c_str())==0);
  assert(reply.empty() && worldFps==20 && std::isfinite(stagedFps));
  gp_u_file_idle(1); // Same native step: no premature confirmation.
  assert(reply.empty() && worldFps==20);
  assert(gp_u_filter_raw("WEBEEBLOCKS_RUNTIME_V2 REQUEST 55 TAKEOFF")==0);
  assert(reply=="WEBEEBLOCKS_RUNTIME_V2 RESPONSE 55 ERR BUSY");
  reply.clear();now+=0.008;
  gp_u_file_idle(1);
  assert(reply=="GP_ROUTE_FPS_V1 APPLIED nonce="+nonce+" fps=17");
  assert(worldFps==17 && !std::isfinite(stagedFps));
  assert(gp_u_filter_raw(get.c_str())==0);
  assert(reply=="GP_ROUTE_FPS_V1 CURRENT nonce="+nonce+" fps=17");

  admit();reply.clear();
  assert(gp_u_filter_raw(("GP_ROUTE_FPS_V1 SET fps=18 nonce="+nonce).c_str())==0);
  assert(reply=="GP_ROUTE_FPS_V1 REFUSED nonce="+nonce+" reason=BUSY");
  assert(worldFps==17 && !std::isfinite(stagedFps));
  gp_u_reset_complete();

  // Test both permitted extremes and return to 20, retaining 8-ms physics.
  for(int wanted:{1,60,20}){
   fresh();ready();reply.clear();
   const std::string set="GP_ROUTE_FPS_V1 SET fps="+std::to_string(wanted)+" nonce="+nonce;
   assert(gp_u_filter_raw(set.c_str())==0);
   assert(reply.empty() && std::isfinite(stagedFps));
   gp_u_file_idle(1);assert(reply.empty());
   now+=0.008;gp_u_file_idle(1);
   assert(reply=="GP_ROUTE_FPS_V1 APPLIED nonce="+nonce+
          " fps="+std::to_string(wanted));
   assert(worldFps==wanted && !std::isfinite(stagedFps));
  }

  fresh();ready();worldAvailable=false;reply.clear();
  assert(gp_u_filter_raw(get.c_str())==0);
  assert(reply=="GP_ROUTE_FPS_V1 REFUSED nonce="+nonce+" reason=WORLD_UNAVAILABLE");
  worldAvailable=true;basicStep=16;reply.clear();
  assert(gp_u_filter_raw(get.c_str())==0);
  assert(reply=="GP_ROUTE_FPS_V1 REFUSED nonce="+nonce+" reason=WORLD_UNAVAILABLE");
  basicStep=8;worldFieldType=0;reply.clear();
  assert(gp_u_filter_raw(get.c_str())==0);
  assert(reply=="GP_ROUTE_FPS_V1 REFUSED nonce="+nonce+" reason=WORLD_UNAVAILABLE");
  worldFieldType=WB_SF_FLOAT;reply.clear();
  assert(gp_u_filter_raw("GP_ROUTE_FPS_V1 GET nonce=invalid")==0);
  assert(reply.empty()); // Noncanonical nonce never grants an API operation.
 }
 // Real compiled world lifecycle admission, in a controlled Supervisor fake.
 // Execute the retiring case last: no subsequent Runtime command may run.
 {
  const std::string nonce(32,'d');
  const std::string get="GP_CONTEXT_V1 GET nonce="+nonce;
  fresh();ready();reply.clear();
  assert(gp_u_filter_raw(get.c_str())==0 && reply.empty()); // old fixed CLI
  worldPath=std::string(argv[1])+"/webeeblocks-classroom-start.wbt";
  assert(gp_u_filter_raw(get.c_str())==0 && reply.empty()); // alias with a different course
  fresh("gp-free-flight-v1");ready();
  assert(gp_u_filter_raw(get.c_str())==0);
  const std::string startupPrefix="GP_CONTEXT_V1 CURRENT nonce="+nonce+" course=gp-free-flight-v1 epoch=";
  assert(reply.rfind(startupPrefix,0)==0 && reply.size()==startupPrefix.size()+32);
  fresh();ready();
  worldPath=std::string(argv[1])+"/webeeblocks-course-00.wbt";
  assert(gp_u_filter_raw(get.c_str())==0);
  const std::string prefix="GP_CONTEXT_V1 CURRENT nonce="+nonce+" course="+canonical+" epoch=";
  assert(reply.rfind(prefix,0)==0 && reply.size()==prefix.size()+32);
  const std::string epoch=reply.substr(prefix.size());
  auto load=[&](int index,const std::string& token){
    return gp_u_filter_raw(("GP_CONTEXT_V1 LOAD index="+std::to_string(index)+" nonce="+nonce+" epoch="+token).c_str());
  };
  const std::string refused="GP_CONTEXT_V1 REFUSED nonce="+nonce;
  assert(load(1,std::string(32,'a'))==0 && reply==refused && loadedWorld.empty());
  assert(load(35,epoch)==0 && reply==refused && loadedWorld.empty());
  assert(load(36,epoch)==0 && reply==refused && loadedWorld.empty());
  assert(load(2,epoch)==0 && reply==refused && loadedWorld.empty());
  admit();assert(load(1,epoch)==0 && reply==refused && loadedWorld.empty());
  const auto recover=documentPrefix+"RECOVER "+documentEpoch+" "+recoveryKey+" "+foreignDocument;
  assert(gp_route_recovery_message(recover.c_str())==1); // active attempt must refuse
  assert(wbb_document::session.receive(documentFrame("STOP").c_str()).payload);
  fresh();ready();gp_u_deadline(now,0);
  assert(gp_route_recovery_message(recover.c_str())==1); // no proven ground
  assert(wbb_document::session.receive(documentFrame("STOP").c_str()).payload);
  gp_u_deadline(now,1);reply.clear();
  assert(gp_route_recovery_message(recover.c_str())==1);
  assert(!wbb_document::session.receive(documentFrame("STOP").c_str()).payload);
  assert(loadedWorld.empty()); // native context remains, but old document fenced
  const auto challengeNew=wbb_document::session.receive((documentPrefix+"DISCOVER "+foreignDocument).c_str());
  const auto epochNew=challengeNew.reply.substr(challengePrefix.size(),32);
  assert(epochNew!=documentEpoch && challengeNew.reply==challengePrefix+epochNew+" "+foreignDocument);
  assert(wbb_document::session.receive((documentPrefix+"CLAIM "+epochNew+" "+foreignDocument+" "+recoveryKey).c_str()).payload);
  documentEpoch=epochNew;documentOwner=foreignDocument; // harness follows fresh owner only now
  assert(gp_u_filter_raw(get.c_str())==0);
  assert(reply.rfind(prefix,0)==0 && reply.substr(prefix.size())==epoch);
  // F2: an achieved outcome replaces ATTEMPT, but not the context/broker.
  // Recovery is authorized only by the already latched native landing,
  // the current idle evidence and the original document's secret.
  admit();alive(2144);vehicle=achieved;
  assert(gp_u_deadline(now,1)==0);gp_u_file_idle(1);
  const std::string terminalDocument(64,'e');
  const auto terminalRecovery=documentPrefix+"RECOVER "+documentEpoch+" "+recoveryKey+" "+terminalDocument;
  auto oldDocumentStillOwns=[&](){assert(wbb_document::session.receive(documentFrame("STOP").c_str()).payload);};
  gp_u_deadline(now,0); // no current physical grounding
  assert(gp_route_recovery_message(terminalRecovery.c_str())==1);oldDocumentStillOwns();
  gp_u_deadline(now,1);gp_u_file_idle(0);
  assert(gp_route_recovery_message(terminalRecovery.c_str())==1);oldDocumentStillOwns();
  gp_u_file_idle(1);
  config="gp-free-flight-v1"; // different native configuration is not the attained one
  assert(gp_route_recovery_message(terminalRecovery.c_str())==1);oldDocumentStillOwns();
  config=canonical;
  vehicle=failed; // current contradictory outcome must fail closed even after success latch
  assert(gp_route_recovery_message(terminalRecovery.c_str())==1);oldDocumentStillOwns();
  vehicle=achieved;
  now=2.0;
  assert(gp_route_recovery_message(terminalRecovery.c_str())==1);oldDocumentStillOwns();
  now=2.144;
  const auto wrongKey=documentPrefix+"RECOVER "+documentEpoch+" "+std::string(64,'f')+" "+terminalDocument;
  assert(gp_route_recovery_message(wrongKey.c_str())==1);oldDocumentStillOwns();
  reply.clear();assert(gp_u_filter_raw(get.c_str())==0 &&
    reply=="GP_CONTEXT_V1 RESET_REQUIRED nonce="+nonce+" course="+canonical+" epoch="+epoch); // capability, not READY
  assert(load(1,epoch)==0 && reply==refused && loadedWorld.empty());
  assert(gp_route_recovery_message(terminalRecovery.c_str())==1);
  assert(!wbb_document::session.receive(documentFrame("RESET").c_str()).payload); // old owner revoked
  const auto terminalChallenge=wbb_document::session.receive((documentPrefix+"DISCOVER "+terminalDocument).c_str());
  const auto terminalEpoch=terminalChallenge.reply.substr(challengePrefix.size(),32);
  assert(terminalEpoch!=documentEpoch && terminalChallenge.reply==challengePrefix+terminalEpoch+" "+terminalDocument);
  assert(wbb_document::session.receive((documentPrefix+"CLAIM "+terminalEpoch+" "+terminalDocument+" "+recoveryKey).c_str()).payload);
  documentEpoch=terminalEpoch;documentOwner=terminalDocument;
  assert(gp_u_filter_raw(get.c_str())==0);
  assert(reply=="GP_CONTEXT_V1 RESET_REQUIRED nonce="+nonce+" course="+canonical+" epoch="+epoch);
  assert(load(1,epoch)==0 && reply==refused && loadedWorld.empty());
  assert(gp_u_filter_raw("WEBEEBLOCKS_RUNTIME_V2 REQUEST 99 ADMISSION")==0 &&
    reply=="WEBEEBLOCKS_RUNTIME_V2 RESPONSE 99 VALUE 0");
  for(const char* effect:{"TAKEOFF 0.4","MOVE 0.1","LAND","STOP"}) {
    const std::string request="WEBEEBLOCKS_RUNTIME_V2 REQUEST 99 "+std::string(effect);
    assert(gp_u_filter_raw(request.c_str())==0 && reply=="WEBEEBLOCKS_RUNTIME_V2 RESPONSE 99 ERR BUSY");
  }
  gp_u_deadline(now,0); // loss of physical grounding after rotation
  reply.clear();assert(gp_u_filter_raw(get.c_str())==0 && reply.empty());
  assert(gp_u_filter_raw("WEBEEBLOCKS_RUNTIME_V2 REQUEST 99 RESET")==0);
  gp_u_deadline(now,1);
  assert(gp_u_filter_raw("WEBEEBLOCKS_RUNTIME_V2 REQUEST 99 RESET")==1);
  fresh(); // model only the completed native RESET; READY must still arrive
  reply.clear();assert(gp_u_filter_raw(get.c_str())==0 && reply.empty());
  assert(load(1,epoch)==0 && reply==refused && loadedWorld.empty());
  ready();assert(gp_u_filter_raw(get.c_str())==0);
  assert(reply==prefix+epoch);
  std::printf("F2_TERMINAL_LAND_RECOVER_RESET_REQUIRED_THEN_READY\n");
  // Same native capability, independent of the pedagogical failure cause.
  for(bool deadline:{false,true}) {
    admit();alive(2144);
    if(deadline) {
      now=212.112;
      assert(gp_u_deadline(now,0)==1 && vehicle==timed);
    } else {
      assert(gp_u_filter_raw("WEBEEBLOCKS_RUNTIME_V2 REQUEST 99 STOP")==1);
      vehicle=failed;
      assert(gp_u_deadline(now,0)==0);
    }
    const auto newOwner=std::string(64,deadline?'f':'d');
    const auto rotate=documentPrefix+"RECOVER "+documentEpoch+" "+recoveryKey+" "+newOwner;
    assert(gp_route_recovery_message(rotate.c_str())==1);oldDocumentStillOwns();
    if(!deadline)alive(2176);else now+=.032;
    assert(gp_u_deadline(now,1)==0);gp_u_file_idle(1);
    const auto verdict=vehicle;
    assert(verdict==(deadline?timed:failed));
    assert(gp_u_filter_raw("WEBEEBLOCKS_RUNTIME_V2 REQUEST 99 RESET")==1);
    gp_u_file_idle(0);
    assert(gp_route_recovery_message(rotate.c_str())==1);oldDocumentStillOwns();
    gp_u_file_idle(1);
    vehicle="WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=2 oracle=grand-prix-route-v2 status=not-achieved";
    assert(gp_route_recovery_message(rotate.c_str())==1);oldDocumentStillOwns();
    vehicle=verdict;
    reply.clear();assert(gp_u_filter_raw(get.c_str())==0 &&
      reply=="GP_CONTEXT_V1 RESET_REQUIRED nonce="+nonce+" course="+canonical+" epoch="+epoch);
    assert(gp_route_recovery_message(rotate.c_str())==1 && vehicle==verdict);
    assert(!wbb_document::session.receive(documentFrame("RESET").c_str()).payload);
    const auto newChallenge=wbb_document::session.receive((documentPrefix+"DISCOVER "+newOwner).c_str());
    const auto newEpoch=newChallenge.reply.substr(challengePrefix.size(),32);
    assert(newEpoch!=documentEpoch && newChallenge.reply==challengePrefix+newEpoch+" "+newOwner);
    assert(wbb_document::session.receive((documentPrefix+"CLAIM "+newEpoch+" "+newOwner+" "+recoveryKey).c_str()).payload);
    documentEpoch=newEpoch;documentOwner=newOwner;
    assert(gp_u_filter_raw(get.c_str())==0 &&
      reply=="GP_CONTEXT_V1 RESET_REQUIRED nonce="+nonce+" course="+canonical+" epoch="+epoch);
    assert(load(1,epoch)==0 && reply==refused && loadedWorld.empty());
    query(0);
    for(const char* effect:{"TAKEOFF 0.4","MOVE 0.1","LAND","STOP"}) {
      const std::string request="WEBEEBLOCKS_RUNTIME_V2 REQUEST 99 "+std::string(effect);
      assert(gp_u_filter_raw(request.c_str())==0);
    }
    assert(vehicle==verdict);
    assert(gp_u_filter_raw("WEBEEBLOCKS_RUNTIME_V2 REQUEST 99 RESET")==1);
    fresh();reply.clear();assert(gp_u_filter_raw(get.c_str())==0 && reply.empty());
    ready();assert(gp_u_filter_raw(get.c_str())==0 && reply==prefix+epoch);
    std::printf("F2_BIS_%s_RECOVER_RESET_ONLY_THEN_READY\n",deadline?"DEADLINE":"STOP");
  }
  fresh();ready();assert(load(1,epoch)==0);
  assert(reply=="GP_CONTEXT_V1 SWITCHING nonce="+nonce);
  assert(loadedWorld==std::string(argv[1])+"/webeeblocks-course-01.wbt");
  reply.clear();assert(load(1,epoch)==0&&reply.empty());
  assert(gp_u_filter_raw("WEBEEBLOCKS_RUNTIME_V2 REQUEST 99 TAKEOFF")==0&&reply.empty());
 }
}
''')
            binary = base / 'test'
            subprocess.run([
                compiler, '-std=c++17', '-DWEBEEBLOCKS_GP_ROUTE_MODE',
                '-DWEBEEBLOCKS_GP_BROKER_FILTER', '-DWEBEEBLOCKS_GP_ROUTE_TEST_HOOKS',
                '-I' + str(base), '-I' + str(ROOT / 'controllers/grand_prix_u_flight'),
                str(test), str(ROOT / 'controllers/grand_prix_u_flight/grand_prix_u_deadline.cpp'),
                '-o', str(binary),
            ], check=True)
            (base / 'webeeblocks-course-01.wbt').touch()
            result = subprocess.run([str(binary), str(base)], capture_output=True, text=True, timeout=10)
            self.assertEqual(result.returncode, 0, result.stdout[-2000:] + result.stderr)
            from tools.grand_prix.route_evaluator_wire_v2 import parse_flight_channel
            from tools.grand_prix.route_flight_observation_v2 import parse_flight_observation
            captures = [line.split(' ', 1)[1].split('|') for line in result.stdout.splitlines()
                        if line.startswith('GP_ROUTE_CAPTURED ')]
            self.assertEqual(len(captures), 3)
            for i, (channel, raw) in enumerate(captures):
                config = 'gp-route-v2-L2000-2500-3000-TGD-s17-H2'
                event = parse_flight_channel(channel, config)
                observed = parse_flight_observation(raw, event, 2144 if i == 2 else 2112)
                self.assertEqual(observed.ranges_m, (0., .2, 1.234567, 2., 2.001))
                self.assertEqual(observed.ground_confirmed, i != 2)



if __name__ == '__main__':
    unittest.main()
