#!/usr/bin/env python3
"""Compile the production native broker against injected Webots transport stubs.

The probe locks two mission-channel invariants:
- COMPLETE must not erase an already-published terminal result for the current
  attempt and oracle, while stale/malformed/cross-oracle results are not promoted;
- FAILURE may name one exact current-attempt oracle without asserting executable
  completion, preserving an already-matching terminal result and otherwise
  publishing only the bounded failure-probe marker consumed by world evaluators.
"""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys
import tempfile
import textwrap

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
BROKER = ROOT / "controllers" / "crazyflie_runtime_v2" / "file_broker_runtime.cpp"
CONTROLLER_DIR = BROKER.parent

ROBOT_H = r"""
#pragma once
#ifdef __cplusplus
extern "C" {
#endif
const char *wb_robot_wwi_receive_text(void);
void wb_robot_wwi_send_text(const char *text);
void wb_robot_wwi_send(const void *data, int size);
void wb_robot_cleanup(void);
#ifdef __cplusplus
}
#endif
"""

SUPERVISOR_H = r"""
#pragma once
#ifdef __cplusplus
extern "C" {
#endif
typedef void *WbNodeRef;
typedef void *WbFieldRef;
WbNodeRef wb_supervisor_node_get_self(void);
WbFieldRef wb_supervisor_node_get_field(WbNodeRef node, const char *name);
void wb_supervisor_field_set_sf_string(WbFieldRef field, const char *value);
const char *wb_supervisor_field_get_sf_string(WbFieldRef field);
#ifdef __cplusplus
}
#endif
"""

PROBE = r'''#include "file_broker_c.h"

#include <cassert>
#include <cstdio>
#include <cstring>
#include <deque>
#include <iostream>
#include <string>
#include <vector>

extern "C" const char *webeeblocks_file_broker_receive_text(void);
extern "C" void webeeblocks_file_broker_send(const char *data, int size);
extern "C" void webeeblocks_file_broker_robot_cleanup(void);

struct WbFileBroker {};

static std::deque<std::string> incoming;
static std::string current_message;
// Model the R2025a borrowed text cursor, including its unchanged old length
// after an immediate reply refills the backing storage. Exact native witness
// #1260 establishes this schedule; the test exercises the real adapter.
static bool borrowed_mode = false, refill_on_send = false;
static char borrowed_buffer[256];
static std::size_t borrowed_cursor = 0, borrowed_length = 0, next_length = 0;
static const char *request1 = "WEBEEBLOCKS_RUNTIME_V2 REQUEST 2000000001 SPIN";
static const char *request2 = "WEBEEBLOCKS_RUNTIME_V2 REQUEST 2000000002 TAKEOFF not-a-number";
static const char *request3 = "WEBEEBLOCKS_RUNTIME_V2 REQUEST 2000000003 MOVE forward 0.3 extra";
static const char *request4 = "WEBEEBLOCKS_RUNTIME_V2 REQUEST 2000000004 LAND extra";
static std::size_t overwrite_native(const char *a, const char *b) {
  const auto n = std::strlen(a)+1, m = std::strlen(b)+1;
  assert(n+m <= sizeof borrowed_buffer);
  std::memcpy(borrowed_buffer, a, n);
  std::memcpy(borrowed_buffer+n, b, m);
  return n+m;
}
static void immediate_refill() {
  if (refill_on_send) {
    refill_on_send = false;
    next_length = overwrite_native(request3, request4);
  }
}
static std::vector<std::string> sent_text;
static std::vector<std::string> sent_binary;
static std::string custom_data;
static int node_token = 0;
static int field_token = 0;

// No Qt is loaded: exercise the production adapter with a spy provider.
static bool provider_available = true;
static int provider_creations = 0, provider_destructions = 0, provider_messages = 0;
static std::string provider_reply;
extern "C" WbFileBroker *wb_file_broker_create_qt(void) {
  ++provider_creations;
  return provider_available ? new WbFileBroker{} : nullptr;
}
extern "C" void wb_file_broker_destroy(WbFileBroker *broker) {
  ++provider_destructions;
  delete broker;
}
extern "C" const char *wb_file_broker_handle_message(WbFileBroker *, const char *message) {
  ++provider_messages;
  int id = -1;
  if (message)
    std::sscanf(message, "WEBEEBLOCKS_FILE_BROKER_V1 REQUEST %d", &id);
  provider_reply = "WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE " + std::to_string(id) + " ERR FAKE_PROVIDER";
  return provider_reply.c_str();
}

extern "C" const char *wb_robot_wwi_receive_text(void) {
  if (borrowed_mode) {
    if (borrowed_cursor >= borrowed_length)
      return nullptr;
    const char *message = borrowed_buffer + borrowed_cursor;
    borrowed_cursor += std::strlen(message) + 1;
    return message;
  }
  if (incoming.empty())
    return nullptr;
  current_message = incoming.front();
  incoming.pop_front();
  return current_message.c_str();
}

extern "C" void wb_robot_wwi_send_text(const char *text) {
  sent_text.emplace_back(text ? text : "");
  immediate_refill();
}

extern "C" void wb_robot_wwi_send(const void *data, int size) {
  if (!data || size <= 0) {
    sent_binary.emplace_back();
    return;
  }
  const char *bytes = static_cast<const char *>(data);
  sent_binary.emplace_back(bytes, bytes + size);
  immediate_refill();
}

extern "C" void wb_robot_cleanup(void) {}

extern "C" void *wb_supervisor_node_get_self(void) {
  return &node_token;
}

extern "C" void *wb_supervisor_node_get_field(void *, const char *name) {
  return name && std::strcmp(name, "customData") == 0 ? static_cast<void *>(&field_token) : nullptr;
}

extern "C" void wb_supervisor_field_set_sf_string(void *, const char *value) {
  custom_data = value ? value : "";
}

extern "C" const char *wb_supervisor_field_get_sf_string(void *) {
  return custom_data.c_str();
}

static void reset_harness() {
  webeeblocks_file_broker_robot_cleanup();
  incoming.clear();
  borrowed_mode = refill_on_send = false;
  borrowed_cursor = borrowed_length = next_length = 0;
  sent_text.clear();
  sent_binary.clear();
  custom_data.clear();
  provider_available = true;
  provider_creations = provider_destructions = provider_messages = 0;
  provider_reply.clear();
  assert(webeeblocks_file_broker_receive_text() == nullptr);
  assert(custom_data == "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 1");
}

static void process(std::initializer_list<std::string> messages) {
  for (const std::string &message : messages)
    incoming.push_back(message);
  assert(webeeblocks_file_broker_receive_text() == nullptr);
}

#ifdef WB_DOCUMENT_BROKER_TEST
// The production broker is compiled with both route selectors. The filter
// and Qt are spies; no physical flight or native GUI PASS is claimed.
#include "document_session.h"
static const std::string epoch(32, '1'), otherEpoch(32, '2');
static const std::string owner(64, 'a'), foreign(64, 'b');
static const std::string prefix(wbb_document::prefix);
static std::vector<std::string> filtered;
static int entropyCalls = 0;
std::string wbb_document::freshEpoch() { ++entropyCalls; return epoch; }
extern "C" int gp_route_recovery_message(const char *) { return 0; }
extern "C" int gp_u_filter_raw(const char *raw) {
  filtered.emplace_back(raw);
  return filtered.back().rfind("GP_ROUTE_FPS_V1 ", 0) != 0;
}
static std::string discover(const std::string &doc) { return prefix+"DISCOVER "+doc; }
static std::string claim(const std::string &e, const std::string &doc) { return prefix+"CLAIM "+e+" "+doc; }
static std::string data(const std::string &e, const std::string &doc, const std::string &payload) {
  return prefix+"DATA "+e+" "+doc+" "+payload;
}
static std::string owned(const std::string &payload) { return data(epoch, owner, payload); }
static void native_send(const std::string &payload) {
  webeeblocks_file_broker_send(payload.c_str(), static_cast<int>(payload.size()+1));
}
static void test_document_session() {
  using wbb_document::Session;
  const auto &a=owner, &b=foreign, &e=epoch, &f=otherEpoch, &p=prefix;
  auto oldEpoch=[]()->std::string { return epoch; };
  auto newEpoch=[]()->std::string { return otherEpoch; };
  auto absent=[]()->std::string { return {}; };
  Session s; assert(!s.receive("WEBEEBLOCKS_RUNTIME_V2 HELLO",oldEpoch).payload);
  assert(s.receive(discover(a).c_str(),absent).reply.empty());
  assert(s.receive(claim(e,a).c_str(),oldEpoch).reply.empty());
  assert(s.receive(discover(a).c_str(),oldEpoch).reply==p+"CHALLENGE "+e+" "+a);
  assert(s.receive(discover(b).c_str(),newEpoch).reply==p+"CHALLENGE "+e+" "+b);
  assert(!s.receive(data(e,a,"STOP").c_str(),oldEpoch).payload);
  assert(s.frame("OK").empty());
  assert(std::string(s.receive(claim(e,a).c_str(),oldEpoch).payload)==wbb_document::hello);
  assert(std::string(s.receive(claim(e,a).c_str(),newEpoch).payload)==wbb_document::hello);
  assert(s.receive(claim(e,b).c_str(),oldEpoch).reply==p+"REFUSED "+e+" "+b);
  assert(s.receive(discover(b).c_str(),oldEpoch).reply==p+"REFUSED "+e+" "+b);
  for(auto msg:{"WEBEEBLOCKS_RUNTIME_V2 REQUEST 1 STOP","WEBEEBLOCKS_RUNTIME_V2 REQUEST 1 RESET","WEBEEBLOCKS_FILE_BROKER_V1 REQUEST 2 SAVE_AS x y","GP_ROUTE_PAUSE_V1 PING nonce=x","GP_ROUTE_CLOCK_V1 SUBSCRIBE nonce=x","GP_ROUTE_FPS_V1 GET nonce=x"}){
    assert(!s.receive(msg,oldEpoch).payload);
    assert(!s.receive(data(e,b,msg).c_str(),oldEpoch).payload);
    assert(!s.receive(data(f,a,msg).c_str(),oldEpoch).payload);
    const auto wire=data(e,a,msg); assert(std::string(s.receive(wire.c_str(),oldEpoch).payload)==msg);
    assert(s.frame(msg)==wire);
  }
  assert(!s.receive(data(e,a,"").c_str(),oldEpoch).payload);
  assert(!s.receive(data(e,a,"a\nb").c_str(),oldEpoch).payload);
  assert(!s.receive((claim(e,b)+" extra").c_str(),oldEpoch).payload);
  assert(s.frame(wbb_document::startup)==wbb_document::startup);
  Session next; assert(next.receive(discover(a).c_str(),newEpoch).reply==p+"CHALLENGE "+f+" "+a);
  assert(!next.receive(claim(e,a).c_str(),newEpoch).payload);
  assert(!next.receive(data(e,a,"STOP").c_str(),newEpoch).payload);
  assert(next.receive(discover(b).c_str(),newEpoch).reply==p+"CHALLENGE "+f+" "+b);
  assert(next.receive(claim(f,b).c_str(),newEpoch).payload);
  assert(next.frame("OK")==data(f,b,"OK"));assert(s.frame("OK")==data(e,a,"OK"));
  const std::string key(64,'c');
  Session recovered;
  assert(recovered.receive(discover(a).c_str(),oldEpoch).reply==p+"CHALLENGE "+e+" "+a);
  assert(recovered.receive((claim(e,a)+" "+key).c_str(),oldEpoch).payload);
  const auto request=p+"RECOVER "+e+" "+key+" "+b;
  assert(!recovered.recover(p+"RECOVER "+e+" "+a+" "+b,newEpoch));
  assert(!recovered.recover(p+"RECOVER "+f+" "+key+" "+b,newEpoch));
  assert(!recovered.recover(request,oldEpoch)); // entropy must rotate
  assert(recovered.recover(request,newEpoch));
  assert(!recovered.recover(request,newEpoch));
  assert(!recovered.receive(data(e,a,"STOP").c_str(),oldEpoch).payload);
  assert(!recovered.receive(data(f,b,"STOP").c_str(),oldEpoch).payload);
  assert(recovered.receive(discover(a).c_str(),oldEpoch).reply==p+"REFUSED "+f+" "+a);
  assert(recovered.receive(discover(b).c_str(),oldEpoch).reply==p+"CHALLENGE "+f+" "+b);
  assert(!recovered.receive(claim(f,b).c_str(),oldEpoch).payload);
  assert(recovered.receive((claim(f,b)+" "+key).c_str(),oldEpoch).payload);
  assert(recovered.receive(data(f,b,"STOP").c_str(),oldEpoch).payload);
  assert(!recovered.receive(data(f,a,"STOP").c_str(),oldEpoch).payload);
  // The next page may disappear after rotation but before its CLAIM. The
  // same recovery-only secret can rotate again, never replay the old epoch.
  const std::string thirdEpoch(32,'3'), thirdOwner(64,'d'), fourthEpoch(32,'4');
  auto third=[]()->std::string { return std::string(32,'3'); };
  auto fourth=[]()->std::string { return std::string(32,'4'); };
  assert(recovered.recover(p+"RECOVER "+f+" "+key+" "+thirdOwner,third));
  assert(!recovered.receive(data(thirdEpoch,thirdOwner,"STOP").c_str(),oldEpoch).payload);
  assert(recovered.recover(p+"RECOVER "+thirdEpoch+" "+key+" "+a,fourth));
  assert(!recovered.receive((claim(thirdEpoch,thirdOwner)+" "+key).c_str(),oldEpoch).payload);
  assert(!recovered.receive((claim(e,a)+" "+key).c_str(),oldEpoch).payload);
  assert(recovered.receive((claim(fourthEpoch,a)+" "+key).c_str(),oldEpoch).payload);

  std::cout<<"PASS exclusive document session with native challenge\n";
}
int main() {
  test_document_session();
  reset_harness();
  const std::string save="WEBEEBLOCKS_FILE_BROKER_V1 REQUEST 2 SAVE_AS bmFtZQ== dGV4dA==";
  const std::string complete="WEBEEBLOCKS_RUNTIME_V2 REQUEST 3 COMPLETE grand-prix-route-v2";
  const std::string failure="WEBEEBLOCKS_RUNTIME_V2 REQUEST 4 FAILURE grand-prix-route-v2";
  const std::string reset="WEBEEBLOCKS_RUNTIME_V2 REQUEST 5 RESET";
  const std::string fps="GP_ROUTE_FPS_V1 GET nonce=123";
  const std::string stop="WEBEEBLOCKS_RUNTIME_V2 REQUEST 6 STOP";
  const std::string hello=wbb_document::hello;
  const std::string helloReady="WEBEEBLOCKS_RUNTIME_V2 READY HELLO";
  const std::string startup(wbb_document::startup);
  native_send(startup);
  native_send(helloReady);
  assert(sent_binary==std::vector<std::string>{startup+char(0)});
  process({request1, request2, hello, save, complete, failure, reset, fps, stop,
           claim(epoch, owner), owned(stop), discover(owner+"a")});
  assert(filtered.empty() && sent_text.empty() && provider_creations==0 && entropyCalls==0);
  assert(custom_data=="WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 1");
  process({discover(owner)});
  assert(sent_text==std::vector<std::string>{prefix+"CHALLENGE "+epoch+" "+owner});

  // Challenge emission may refill the Webots borrowed cursor. The already
  // queued CLAIM must survive exactly once, with no raw refilled effects.
  borrowed_mode=true;
  borrowed_length=overwrite_native(discover(foreign).c_str(), claim(epoch,owner).c_str());
  refill_on_send=true;
  process({});
  assert(!refill_on_send && next_length>0);
  assert(filtered==std::vector<std::string>{hello});
  assert(sent_text.size()==3 && sent_text[1]==prefix+"CHALLENGE "+epoch+" "+foreign);
  assert(sent_text[2]==owned(helloReady));
  borrowed_cursor=0; borrowed_length=next_length;
  process({});
  borrowed_mode=false;
  assert(filtered.size()==1 && sent_text.size()==3 && entropyCalls==1);
  process({claim(epoch,foreign), claim(otherEpoch,foreign)});
  assert(sent_text.size()==4 && sent_text.back()==prefix+"REFUSED "+epoch+" "+foreign);
  for (const auto &payload : {save, complete, failure, reset, fps, stop})
    process({payload, data(epoch,foreign,payload), data(otherEpoch,owner,payload)});
  assert(filtered.size()==1 && sent_text.size()==4 && provider_creations==0);
  assert(custom_data=="WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 1");

  // A raw/foreign RESET must not register the pending-reset observer.
  native_send("WEBEEBLOCKS_RUNTIME_V2 RESPONSE 5 OK");
  assert(custom_data=="WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 1");
  assert(sent_binary.back()==owned("WEBEEBLOCKS_RUNTIME_V2 RESPONSE 5 OK")+char(0));
  provider_available=false;
  process({owned(save)});
  assert(provider_creations==1 && provider_messages==0);
  assert(sent_text.back()==owned("WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE 2 ERR UNAVAILABLE"));
  provider_available=true;
  process({owned(save)});
  assert(provider_creations==2 && provider_messages==1);
  assert(sent_text.back()==owned("WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE 2 ERR FAKE_PROVIDER"));
  process({owned(complete), owned(fps)});
  assert(custom_data=="WEBEEBLOCKS_ACTIVITY_COMPLETION_V1 attempt=1 oracle=grand-prix-route-v2");
  assert(sent_text.back()==owned("WEBEEBLOCKS_RUNTIME_V2 RESPONSE 3 OK"));
  custom_data="WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=grand-prix-route-v2 status=not-achieved reason=altitude";
  process({owned(failure), owned("WEBEEBLOCKS_RUNTIME_V2 REQUEST 7 OUTCOME grand-prix-route-v2")});
  assert(custom_data=="WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=grand-prix-route-v2 status=not-achieved reason=altitude");
  assert(sent_text.back()==owned("WEBEEBLOCKS_RUNTIME_V2 RESPONSE 7 STATE not-achieved reason=altitude"));
  incoming.push_back(owned(reset));
  const char *command=webeeblocks_file_broker_receive_text();
  assert(command && reset==command);
  native_send("WEBEEBLOCKS_RUNTIME_V2 RESPONSE 5 OK");
  assert(custom_data=="WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 2");
  process({claim(epoch,foreign), discover(foreign), data(epoch,foreign,save)});
  assert(sent_text.back()==prefix+"REFUSED "+epoch+" "+foreign && provider_messages==1);
  incoming.push_back(owned(stop));
  command=webeeblocks_file_broker_receive_text();
  assert(command && stop==command);
  const auto count=sent_binary.size();
  const std::string malformed=std::string("WEBEEBLOCKS_RUNTIME_V2 RESPONSE 6 OK")+char(0)+"tail";
  webeeblocks_file_broker_send(malformed.data(), static_cast<int>(malformed.size()));
  assert(sent_binary.size()==count);
  native_send("WEBEEBLOCKS_RUNTIME_V2 RESPONSE 6 OK");
  assert(sent_binary.back()==owned("WEBEEBLOCKS_RUNTIME_V2 RESPONSE 6 OK")+char(0));
  assert((filtered==std::vector<std::string>{hello,save,save,complete,fps,failure,
    "WEBEEBLOCKS_RUNTIME_V2 REQUEST 7 OUTCOME grand-prix-route-v2",reset,stop}));
  assert(webeeblocks_file_broker_receive_text()==nullptr && entropyCalls==1);
  webeeblocks_file_broker_robot_cleanup();
  assert(provider_destructions==1);
  std::cout << "PASS route document boundary through production broker and borrowed WWI batch\n";
}
#else
static void expect_unavailable_after_complete(const std::string &seed) {
  reset_harness();
  custom_data = seed;
  process({
    "WEBEEBLOCKS_RUNTIME_V2 REQUEST 20 COMPLETE progression-precise-movement-v1",
    "WEBEEBLOCKS_RUNTIME_V2 REQUEST 21 OUTCOME progression-precise-movement-v1"
  });
  assert(custom_data ==
    "WEBEEBLOCKS_ACTIVITY_COMPLETION_V1 attempt=1 oracle=progression-precise-movement-v1");
  assert(sent_text.size() == 2);
  assert(sent_text[0] == "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 20 OK");
  assert(sent_text[1] == "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 21 ERR OUTCOME_UNAVAILABLE");
}

int main() {
  reset_harness();
  borrowed_mode = true;
  borrowed_length = overwrite_native(request1, request2);
  refill_on_send = true;
  const char *first = webeeblocks_file_broker_receive_text();
  assert(first && std::strcmp(first, request1) == 0);
  const char reply1[] = "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 2000000001 ERR INVALID_REQUEST";
  webeeblocks_file_broker_send(reply1, sizeof reply1);
  assert(!refill_on_send && next_length > 0);
  const char *second = webeeblocks_file_broker_receive_text();
  assert(second && std::strcmp(second, request2) == 0);
  assert(webeeblocks_file_broker_receive_text() == nullptr);
  // A new native step exposes only the new batch, never a copy of the old one.
  borrowed_cursor = 0;
  borrowed_length = next_length;
  const char *third = webeeblocks_file_broker_receive_text();
  assert(third && std::strcmp(third, request3) == 0);
  const char *fourth = webeeblocks_file_broker_receive_text();
  assert(fourth && std::strcmp(fourth, request4) == 0);
  assert(webeeblocks_file_broker_receive_text() == nullptr);
  std::cout << "PASS owned native WWI batch: immediate refill preserves 1,2 then 3,4\n";
  reset_harness();
  process({"WEBEEBLOCKS_RUNTIME_V2 HELLO", "WEBEEBLOCKS_RUNTIME_V2 HELLO"});
  assert(sent_text.size() == 2);
  assert(sent_text[0] == "WEBEEBLOCKS_RUNTIME_V2 READY HELLO");
  assert(sent_text[1] == "WEBEEBLOCKS_RUNTIME_V2 READY HELLO");
  assert(custom_data == "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 1");
  for (const char *status : {"achieved", "not-achieved", "interrupted"}) {
    reset_harness();
    custom_data = std::string("WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-precise-movement-v1 status=") + status;
    const std::string original = custom_data;
    process({
      "WEBEEBLOCKS_RUNTIME_V2 REQUEST 10 COMPLETE progression-precise-movement-v1",
      "WEBEEBLOCKS_RUNTIME_V2 REQUEST 11 OUTCOME progression-precise-movement-v1"
    });
    assert(custom_data == original);
    assert(sent_text.size() == 2);
    assert(sent_text[0] == "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 10 OK");
    assert(sent_text[1] == std::string("WEBEEBLOCKS_RUNTIME_V2 RESPONSE 11 STATE ") + status);
  }

#ifdef WB_ROUTE_REASON_TEST
  // Approved first-cause evidence survives COMPLETE and is transmitted only
  // for the current Grand Prix attempt/oracle, including across RESETs.
  reset_harness();
  const std::string causal =
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=grand-prix-route-v2 status=not-achieved reason=altitude";
  custom_data = causal;
  process({
    "WEBEEBLOCKS_RUNTIME_V2 REQUEST 14 COMPLETE grand-prix-route-v2",
    "WEBEEBLOCKS_RUNTIME_V2 REQUEST 15 OUTCOME grand-prix-route-v2"
  });
  assert(custom_data == causal);
  assert(sent_text[1] == "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 15 STATE not-achieved reason=altitude");
  process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 16 OUTCOME other-oracle"});
  assert(sent_text.back() == "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 16 ERR OUTCOME_MISMATCH");
  incoming.push_back("WEBEEBLOCKS_RUNTIME_V2 REQUEST 17 RESET");
  assert(webeeblocks_file_broker_receive_text() != nullptr);
  const std::string reset_reply = "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 17 OK";
  webeeblocks_file_broker_send(reset_reply.c_str(), static_cast<int>(reset_reply.size()+1));
  process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 18 OUTCOME grand-prix-route-v2"});
  assert(sent_text.back() == "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 18 ERR OUTCOME_UNAVAILABLE");
  custom_data =
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=2 oracle=grand-prix-route-v2 status=not-achieved reason=wrong-landing";
  process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 19 OUTCOME grand-prix-route-v2"});
  assert(sent_text.back() == "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 19 STATE not-achieved reason=wrong-landing");

  for (const char *bad : {
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=0 oracle=grand-prix-route-v2 status=not-achieved reason=altitude",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=grand-prix-route-v2 status=achieved reason=altitude",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=other-oracle status=not-achieved reason=altitude",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=grand-prix-route-v2 status=not-achieved reason=unknown",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=grand-prix-route-v2 status=not-achieved reason=altitude extra",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=+1 oracle=grand-prix-route-v2 status=not-achieved reason=altitude"
  }) {
    reset_harness();
    custom_data = bad;
    process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 40 OUTCOME grand-prix-route-v2"});
    assert(sent_text.back() != "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 40 STATE not-achieved reason=altitude");
  }

#endif


#ifdef WB_CLASSROOM_A4_REASON_TEST
  // Activity 1 reports only a physically established school-simulation
  // negative cause. These tokens must never escape through another oracle,
  // a stale attempt, a malformed suffix, or the locked physical broker.
  for (const char *cause : {"flight-not-observed", "wrong-pad", "landing-timeout"}) {
    reset_harness();
    const std::string a1 =
      "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-sequence-3d-v1 status=not-achieved reason=" +
      std::string(cause);
    custom_data = a1;
    process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 91 COMPLETE progression-sequence-3d-v1",
             "WEBEEBLOCKS_RUNTIME_V2 REQUEST 92 OUTCOME progression-sequence-3d-v1"});
    assert(custom_data == a1);
    assert(sent_text.back() == "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 92 STATE not-achieved reason=" +
                               std::string(cause));
    process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 93 OUTCOME progression-altitude-3d-v1"});
    assert(sent_text.back() ==
      "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 93 ERR OUTCOME_MISMATCH");
  }
  for (const char *bad : {
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-sequence-3d-v1 status=achieved reason=wrong-pad",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-sequence-3d-v1 status=not-achieved reason=forged",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=grand-prix-route-v2 status=not-achieved reason=flight-not-observed",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-sequence-3d-v1 status=not-achieved reason=wrong-pad trailing",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=+1 oracle=progression-sequence-3d-v1 status=not-achieved reason=wrong-pad",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=0 oracle=progression-sequence-3d-v1 status=not-achieved reason=wrong-pad",
  }) {
    reset_harness();
    custom_data = bad;
    process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 94 OUTCOME progression-sequence-3d-v1"});
    assert(sent_text.back() !=
      "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 94 STATE not-achieved reason=wrong-pad");
  }
  reset_harness();
  custom_data =
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-sequence-3d-v1 status=not-achieved reason=wrong-pad";
  incoming.push_back("WEBEEBLOCKS_RUNTIME_V2 REQUEST 95 RESET");
  assert(webeeblocks_file_broker_receive_text() != nullptr);
  const std::string a1_reset = "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 95 OK";
  webeeblocks_file_broker_send(a1_reset.c_str(), static_cast<int>(a1_reset.size()+1));
  process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 96 OUTCOME progression-sequence-3d-v1"});
  assert(sent_text.back() == "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 96 ERR OUTCOME_UNAVAILABLE");

  reset_harness();
  const std::string a4 =
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-decision-h-v1 status=not-achieved reason=obstacle-contact";
  custom_data = a4;
  process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 60 COMPLETE progression-decision-h-v1",
           "WEBEEBLOCKS_RUNTIME_V2 REQUEST 61 OUTCOME progression-decision-h-v1"});
  assert(custom_data == a4);
  assert(sent_text.size() == 2);
  assert(sent_text[1] ==
    "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 61 STATE not-achieved reason=obstacle-contact");
  process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 62 OUTCOME another-oracle"});
  assert(sent_text.back() ==
    "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 62 ERR OUTCOME_MISMATCH");
  for (const char *bad : {
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-decision-h-v1 status=achieved reason=obstacle-contact",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-decision-h-v1 status=not-achieved reason=fake",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=another-oracle status=not-achieved reason=obstacle-contact",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-decision-h-v1 status=not-achieved reason=obstacle-contact trailing",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=+1 oracle=progression-decision-h-v1 status=not-achieved reason=obstacle-contact",
  }) {
    reset_harness();
    custom_data = bad;
    process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 63 OUTCOME progression-decision-h-v1"});
    assert(sent_text.back() !=
      "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 63 STATE not-achieved reason=obstacle-contact");
  }
  reset_harness();
  custom_data = a4;
  incoming.push_back("WEBEEBLOCKS_RUNTIME_V2 REQUEST 64 RESET");
  assert(webeeblocks_file_broker_receive_text() != nullptr);
  const std::string reset_ok = "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 64 OK";
  webeeblocks_file_broker_send(reset_ok.c_str(), static_cast<int>(reset_ok.size()+1));
  process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 65 OUTCOME progression-decision-h-v1"});
  assert(sent_text.back() ==
    "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 65 ERR OUTCOME_UNAVAILABLE");

  // Activity 7 reasons are accepted ONLY by the composed school binary;
  // the original physical broker and route-only composite remain unchanged.
  reset_harness();
  const std::string a7 =
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-mini-grand-prix-v1 status=not-achieved reason=unsafe-h-crossing";
  custom_data = a7;
  process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 66 COMPLETE progression-mini-grand-prix-v1",
           "WEBEEBLOCKS_RUNTIME_V2 REQUEST 67 OUTCOME progression-mini-grand-prix-v1"});
  assert(custom_data == a7);
  assert(sent_text.back() ==
    "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 67 STATE not-achieved reason=unsafe-h-crossing");
  for (const char *bad : {
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-mini-grand-prix-v1 status=achieved reason=unsafe-h-crossing",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-mini-grand-prix-v1 status=not-achieved reason=untrusted",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-mini-grand-prix-v1 status=not-achieved reason=unsafe-clearance",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=grand-prix-route-v2 status=not-achieved reason=unsafe-h-crossing",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-mini-grand-prix-v1 status=not-achieved reason=unsafe-h-crossing trailing",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=+1 oracle=progression-mini-grand-prix-v1 status=not-achieved reason=unsafe-h-crossing",
  }) {
    reset_harness();
    custom_data = bad;
    process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 68 OUTCOME progression-mini-grand-prix-v1"});
    assert(sent_text.back() !=
      "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 68 STATE not-achieved reason=unsafe-h-crossing");
  }
  reset_harness();
  custom_data = a7;
  incoming.push_back("WEBEEBLOCKS_RUNTIME_V2 REQUEST 69 RESET");
  assert(webeeblocks_file_broker_receive_text()!=nullptr);
  const std::string reset_a7="WEBEEBLOCKS_RUNTIME_V2 RESPONSE 69 OK";
  webeeblocks_file_broker_send(reset_a7.c_str(),static_cast<int>(reset_a7.size()+1));
  process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 70 OUTCOME progression-mini-grand-prix-v1"});
  assert(sent_text.back() ==
    "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 70 ERR OUTCOME_UNAVAILABLE");

  // A2 first-cause diagnostics are permitted in the school executable only.
  // The physical shared broker and Grand Prix route-only parser remain sealed.
  reset_harness();
  const std::string a2 =
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-altitude-3d-v1 status=not-achieved reason=unsafe-clearance";
  custom_data = a2;
  process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 80 COMPLETE progression-altitude-3d-v1",
           "WEBEEBLOCKS_RUNTIME_V2 REQUEST 81 OUTCOME progression-altitude-3d-v1"});
  assert(custom_data == a2);
  assert(sent_text.back() ==
    "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 81 STATE not-achieved reason=unsafe-clearance");
  for (const char *bad : {
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-altitude-3d-v1 status=achieved reason=unsafe-clearance",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-altitude-3d-v1 status=not-achieved reason=forged",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-altitude-3d-v1 status=not-achieved reason=unsafe-h-crossing",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=grand-prix-route-v2 status=not-achieved reason=unsafe-clearance",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-altitude-3d-v1 status=not-achieved reason=unsafe-clearance trailing",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=+1 oracle=progression-altitude-3d-v1 status=not-achieved reason=unsafe-clearance"
  }) {
    reset_harness();
    custom_data = bad;
    process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 82 OUTCOME progression-altitude-3d-v1"});
    assert(sent_text.back() !=
      "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 82 STATE not-achieved reason=unsafe-clearance");
  }
  reset_harness();
  custom_data = a2;
  incoming.push_back("WEBEEBLOCKS_RUNTIME_V2 REQUEST 83 RESET");
  assert(webeeblocks_file_broker_receive_text() != nullptr);
  const std::string a2_reset = "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 83 OK";
  webeeblocks_file_broker_send(a2_reset.c_str(), static_cast<int>(a2_reset.size() + 1));
  process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 84 OUTCOME progression-altitude-3d-v1"});
  assert(sent_text.back() ==
    "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 84 ERR OUTCOME_UNAVAILABLE");

  // A3 reason is accepted only for the current school-only oracle and attempt.
  reset_harness();
  const std::string a3 =
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-orientation-3d-v1 status=not-achieved reason=route-incomplete";
  custom_data = a3;
  process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 85 COMPLETE progression-orientation-3d-v1",
           "WEBEEBLOCKS_RUNTIME_V2 REQUEST 86 OUTCOME progression-orientation-3d-v1"});
  assert(custom_data == a3);
  assert(sent_text.back() ==
    "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 86 STATE not-achieved reason=route-incomplete");
  for (const char *bad : {
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-orientation-3d-v1 status=achieved reason=route-incomplete",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-orientation-3d-v1 status=not-achieved reason=fake",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=other-oracle status=not-achieved reason=route-incomplete",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-orientation-3d-v1 status=not-achieved reason=route-incomplete trailing",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=+1 oracle=progression-orientation-3d-v1 status=not-achieved reason=route-incomplete"
  }) {
    reset_harness();
    custom_data = bad;
    process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 87 OUTCOME progression-orientation-3d-v1"});
    assert(sent_text.back() !=
      "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 87 STATE not-achieved reason=route-incomplete");
  }
  // A3 physical off-pad verdict is transported only for its exact oracle.
  reset_harness();
  custom_data =
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-orientation-3d-v1 status=not-achieved reason=wrong-pad";
  process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 188 OUTCOME progression-orientation-3d-v1"});
  assert(sent_text.back() ==
    "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 188 STATE not-achieved reason=wrong-pad");
  for (const char *bad : {
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-orientation-3d-v1 status=achieved reason=wrong-pad",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=other-oracle status=not-achieved reason=wrong-pad",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=2 oracle=progression-orientation-3d-v1 status=not-achieved reason=wrong-pad",
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-orientation-3d-v1 status=not-achieved reason=wrong-pad trailing"
  }) {
    reset_harness();
    custom_data = bad;
    process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 187 OUTCOME progression-orientation-3d-v1"});
    assert(sent_text.back() !=
      "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 187 STATE not-achieved reason=wrong-pad");
  }
  reset_harness();
  custom_data =
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-orientation-3d-v1 status=not-achieved reason=landing-timeout";
  process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 88 OUTCOME progression-orientation-3d-v1"});
  assert(sent_text.back() ==
    "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 88 STATE not-achieved reason=landing-timeout");
  incoming.push_back("WEBEEBLOCKS_RUNTIME_V2 REQUEST 89 RESET");
  assert(webeeblocks_file_broker_receive_text() != nullptr);
  const std::string a3_reset = "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 89 OK";
  webeeblocks_file_broker_send(a3_reset.c_str(), static_cast<int>(a3_reset.size()+1));
  process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 90 OUTCOME progression-orientation-3d-v1"});
  assert(sent_text.back() ==
    "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 90 ERR OUTCOME_UNAVAILABLE");
#endif

#ifndef WB_CLASSROOM_A4_REASON_TEST
  // Neither the shared physical broker nor the Grand Prix-only comparison
  // broker may transport A1 school-specific reason tokens.
  reset_harness();
  custom_data =
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-sequence-3d-v1 status=not-achieved reason=wrong-pad";
  process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 97 OUTCOME progression-sequence-3d-v1"});
  assert(sent_text.back() ==
    "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 97 ERR OUTCOME_UNAVAILABLE");
#endif

  expect_unavailable_after_complete(
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=0 oracle=progression-precise-movement-v1 status=not-achieved");
  expect_unavailable_after_complete(
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=other-oracle status=not-achieved");
  expect_unavailable_after_complete(
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-precise-movement-v1 status=mystery");
  expect_unavailable_after_complete("malformed terminal evidence");

  // FAILURE preserves already-authoritative exact-oracle terminal evidence and
  // never rewrites it into a synthetic completion/probe marker.
  reset_harness();
  custom_data =
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-repeat-v1 status=not-achieved";
  const std::string exact_failure = custom_data;
  process({
    "WEBEEBLOCKS_RUNTIME_V2 REQUEST 22 FAILURE progression-repeat-v1",
    "WEBEEBLOCKS_RUNTIME_V2 REQUEST 23 OUTCOME progression-repeat-v1"
  });
  assert(custom_data == exact_failure);
  assert(sent_text.size() == 2);
  assert(sent_text[0] == "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 22 OK");
  assert(sent_text[1] == "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 23 STATE not-achieved");

  // Missing/cross-oracle evidence may be replaced only with a non-completion
  // failure-probe marker for the exact current attempt and requested oracle.
  reset_harness();
  custom_data =
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-precise-movement-v1 status=not-achieved";
  process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 24 FAILURE progression-repeat-v1"});
  assert(custom_data ==
    "WEBEEBLOCKS_ACTIVITY_FAILURE_PROBE_V1 attempt=1 oracle=progression-repeat-v1");
  assert(sent_text.size() == 1);
  assert(sent_text[0] == "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 24 OK");
  process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 25 OUTCOME progression-repeat-v1"});
  assert(sent_text.size() == 2);
  assert(sent_text[1] == "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 25 ERR OUTCOME_UNAVAILABLE");

  reset_harness();
  process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 26 FAILURE bad/oracle"});
  assert(custom_data == "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 1");
  assert(sent_text.size() == 1);
  assert(sent_text[0] == "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 26 ERR INVALID_MISSION_REQUEST");

  reset_harness();
  custom_data =
    "WEBEEBLOCKS_ACTIVITY_OUTCOME_V1 attempt=1 oracle=progression-precise-movement-v1 status=not-achieved";
  incoming.push_back("WEBEEBLOCKS_RUNTIME_V2 REQUEST 30 RESET");
  const char *reset = webeeblocks_file_broker_receive_text();
  assert(reset != nullptr);
  assert(std::string(reset) == "WEBEEBLOCKS_RUNTIME_V2 REQUEST 30 RESET");
  const std::string response = "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 30 OK";
  webeeblocks_file_broker_send(response.c_str(), static_cast<int>(response.size() + 1));
  assert(custom_data == "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 2");
  process({"WEBEEBLOCKS_RUNTIME_V2 REQUEST 31 OUTCOME progression-precise-movement-v1"});
  assert(sent_text.size() == 1);
  assert(sent_text[0] == "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 31 ERR OUTCOME_UNAVAILABLE");

  // B4-I0: late file messages stay inside the broker; HELLO remains a
  // no-effect liveness reply. A single lazy provider serves multiple requests.
  reset_harness();
  process({
    "WEBEEBLOCKS_RUNTIME_V2 HELLO",
    "WEBEEBLOCKS_FILE_BROKER_V1 REQUEST 71 OPEN",
    "WEBEEBLOCKS_FILE_BROKER_V1 REQUEST 72 CAPABILITIES",
    "WEBEEBLOCKS_RUNTIME_V2 HELLO"
  });
  assert(provider_creations == 1 && provider_messages == 2);
  assert(provider_destructions == 0);
  assert(sent_text.size() == 4);
  assert(sent_text[0] == "WEBEEBLOCKS_RUNTIME_V2 READY HELLO");
  assert(sent_text[1] == "WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE 71 ERR FAKE_PROVIDER");
  assert(sent_text[2] == "WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE 72 ERR FAKE_PROVIDER");
  assert(sent_text[3] == "WEBEEBLOCKS_RUNTIME_V2 READY HELLO");
  assert(custom_data == "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 1");
  webeeblocks_file_broker_robot_cleanup();
  assert(provider_destructions == 1);

  // Unavailable Qt provider reports a bounded error without swallowing the
  // following flight RESET request or forging successful attempt freshness.
  reset_harness();
  provider_available = false;
  incoming.push_back("WEBEEBLOCKS_FILE_BROKER_V1 REQUEST 73 OPEN");
  incoming.push_back("WEBEEBLOCKS_RUNTIME_V2 REQUEST 74 RESET");
  const char *after_unavailable = webeeblocks_file_broker_receive_text();
  assert(after_unavailable && std::strcmp(after_unavailable, "WEBEEBLOCKS_RUNTIME_V2 REQUEST 74 RESET") == 0);
  assert(provider_creations == 1 && provider_messages == 0);
  assert(sent_text.size() == 1 && sent_text[0] ==
    "WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE 73 ERR UNAVAILABLE");
  const std::string failed_reset = "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 74 ERR RESET_TIMEOUT";
  webeeblocks_file_broker_send(failed_reset.c_str(), static_cast<int>(failed_reset.size() + 1));
  assert(custom_data == "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 1");

  // B4-I0: the unavailable-provider fallback must preserve the same strict
  // request-ID grammar as the Qt-free FileBroker parser. Otherwise malformed
  // "73junk" can forge a response for an unrelated pending browser request 73.
  reset_harness();
  provider_available = false;
  incoming.push_back("WEBEEBLOCKS_FILE_BROKER_V1 REQUEST 73junk OPEN");
  incoming.push_back("WEBEEBLOCKS_FILE_BROKER_V1 REQUEST 2147483648 OPEN");
  incoming.push_back("WEBEEBLOCKS_FILE_BROKER_V1 REQUEST 0 OPEN");
  incoming.push_back("WEBEEBLOCKS_FILE_BROKER_V1 REQUEST 75 OPEN");
  incoming.push_back("WEBEEBLOCKS_RUNTIME_V2 REQUEST 76 RESET");
  const char *after_malformed_files = webeeblocks_file_broker_receive_text();
  assert(after_malformed_files &&
    std::strcmp(after_malformed_files, "WEBEEBLOCKS_RUNTIME_V2 REQUEST 76 RESET") == 0);
  assert(provider_creations == 4 && provider_messages == 0);
  assert(sent_text.size() == 1);
  assert(sent_text[0] == "WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE 75 ERR UNAVAILABLE");
  assert(custom_data == "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 1");
  const std::string no_reset = "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 76 ERR RESET_TIMEOUT";
  webeeblocks_file_broker_send(no_reset.c_str(), static_cast<int>(no_reset.size() + 1));
  assert(custom_data == "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 1");

  // A second overlapping RESET B cannot steal pending RESET A, even if B
  // replies first. The first successful matching ID rotates exactly once.
  reset_harness();
  incoming.push_back("WEBEEBLOCKS_RUNTIME_V2 REQUEST 80 RESET");
  incoming.push_back("WEBEEBLOCKS_FILE_BROKER_V1 REQUEST 81 OPEN");
  incoming.push_back("WEBEEBLOCKS_RUNTIME_V2 REQUEST 82 RESET");
  const char *reset_a = webeeblocks_file_broker_receive_text();
  assert(reset_a && std::strcmp(reset_a, "WEBEEBLOCKS_RUNTIME_V2 REQUEST 80 RESET") == 0);
  const char *reset_b = webeeblocks_file_broker_receive_text();
  assert(reset_b && std::strcmp(reset_b, "WEBEEBLOCKS_RUNTIME_V2 REQUEST 82 RESET") == 0);
  assert(provider_creations == 1 && provider_messages == 1);
  assert(sent_text.size() == 1 && sent_text[0] ==
    "WEBEEBLOCKS_FILE_BROKER_V1 RESPONSE 81 ERR FAKE_PROVIDER");
  const std::string busy_b = "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 82 ERR BUSY";
  webeeblocks_file_broker_send(busy_b.c_str(), static_cast<int>(busy_b.size() + 1));
  assert(custom_data == "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 1");
  const std::string ok_a = "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 80 OK";
  webeeblocks_file_broker_send(ok_a.c_str(), static_cast<int>(ok_a.size() + 1));
  assert(custom_data == "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 2");
  const std::string stale_ok_b = "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 82 OK";
  webeeblocks_file_broker_send(stale_ok_b.c_str(), static_cast<int>(stale_ok_b.size() + 1));
  assert(custom_data == "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 2");

  // Extra RESET tokens and frames containing embedded NUL are not exact
  // protocol messages and may not rotate an attempt on coincident IDs.
  reset_harness();
  incoming.push_back("WEBEEBLOCKS_RUNTIME_V2 REQUEST 90 RESET extra");
  const char *bad_reset = webeeblocks_file_broker_receive_text();
  assert(bad_reset && std::strcmp(bad_reset, "WEBEEBLOCKS_RUNTIME_V2 REQUEST 90 RESET extra") == 0);
  const std::string fake_ok = "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 90 OK";
  webeeblocks_file_broker_send(fake_ok.c_str(), static_cast<int>(fake_ok.size() + 1));
  assert(custom_data == "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 1");
  incoming.push_back("WEBEEBLOCKS_RUNTIME_V2 REQUEST 91 RESET");
  const char *valid_reset = webeeblocks_file_broker_receive_text();
  assert(valid_reset && std::strcmp(valid_reset, "WEBEEBLOCKS_RUNTIME_V2 REQUEST 91 RESET") == 0);
  const std::string valid_ok = "WEBEEBLOCKS_RUNTIME_V2 RESPONSE 91 OK";
  const std::string embedded_nul = valid_ok + std::string(1, char(0)) + "trailing";
  webeeblocks_file_broker_send(embedded_nul.data(), static_cast<int>(embedded_nul.size()));
  assert(custom_data == "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 1");
  webeeblocks_file_broker_send(valid_ok.c_str(), static_cast<int>(valid_ok.size() + 1));
  assert(custom_data == "WEBEEBLOCKS_ACTIVITY_ATTEMPT_V1 2");

  webeeblocks_file_broker_robot_cleanup();
  std::cout << "PASS native mission broker: COMPLETE preserves exact terminal outcomes; FAILURE scopes non-completion world probes; stale/cross/malformed evidence is not promoted; Reset rotates freshness\n";
  return 0;
}
#endif
'''


def stub_headers(include):
    (include / "webots" / "plugins" / "robot_window").mkdir(parents=True)
    (include / "webots" / "plugins" / "robot_window" / "default.h").write_text("#pragma once\n", encoding="utf-8")
    (include / "webots" / "robot.h").write_text(textwrap.dedent(ROBOT_H), encoding="utf-8")
    (include / "webots" / "supervisor.h").write_text(textwrap.dedent(SUPERVISOR_H), encoding="utf-8")


def compiler_args(include):
    return [os.environ.get("CXX", "c++"), "-std=c++17",
            "-Wall", "-Wextra", "-Werror",
            "-I", str(include), "-I", str(CONTROLLER_DIR),
            "-I", str(ROOT / "controllers/grand_prix_u_flight")]


def broker_projection(*selectors):
    """Actual compiler projection for the existing source-level negative oracles."""
    with tempfile.TemporaryDirectory(prefix="webeeblocks-broker-projection-") as directory:
        include = pathlib.Path(directory) / "include"
        stub_headers(include)
        return subprocess.check_output(
            compiler_args(include) + list(selectors) + ["-E", "-P", str(BROKER)],
            cwd=ROOT, text=True)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="webeeblocks-broker-test-") as temp_name:
        temp = pathlib.Path(temp_name)
        include = temp / "include"
        stub_headers(include)
        probe = temp / "probe.cpp"
        probe.write_text(PROBE, encoding="utf-8")
        # Compile the exact shared source with the three existing grammar
        # profiles. The Grand Prix filter itself has its own compiled pose
        # and native guard/dispatch witnesses.
        for variant, selectors in (
                ("shared", []),
                ("route", ["-DWEBEEBLOCKS_GP_ROUTE_MODE", "-DWB_ROUTE_REASON_TEST"]),
                ("route_document", ["-DWEBEEBLOCKS_GP_ROUTE_MODE", "-DWEBEEBLOCKS_GP_BROKER_FILTER",
                                    "-DWB_DOCUMENT_BROKER_TEST"]),
                ("classroom", ["-DWEBEEBLOCKS_CLASSROOM_BROKER_REASONS",
                               "-DWB_ROUTE_REASON_TEST", "-DWB_CLASSROOM_A4_REASON_TEST"])):
            executable = temp / ("probe_" + variant)
            subprocess.run(compiler_args(include) + selectors +
                           [str(BROKER), str(probe), "-o", str(executable)],
                           cwd=ROOT, check=True)
            subprocess.run([str(executable)], cwd=ROOT, check=True)
        conflict = subprocess.run(compiler_args(include) +
            ["-DWEBEEBLOCKS_GP_ROUTE_MODE", "-DWEBEEBLOCKS_CLASSROOM_BROKER_REASONS",
             "-fsyntax-only", str(BROKER)], cwd=ROOT, capture_output=True, text=True)
        if conflict.returncode == 0 or "mutually exclusive" not in conflict.stderr:
            raise RuntimeError("incompatible native broker profiles did not fail closed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
