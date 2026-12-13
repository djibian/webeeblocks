#include "document_session.h"
#include <cassert>
#include <iostream>
using wbb_document::Session;
const std::string p(wbb_document::prefix), a(64, 'a'), b(64, 'b'), e(32,'1'), f(32,'2');
std::string oldEpoch(){return e;}
std::string newEpoch(){return f;}
std::string absent(){return {};}
std::string discover(const std::string &d){return p+"DISCOVER "+d;}
std::string claim(const std::string &x,const std::string &d){return p+"CLAIM "+x+" "+d;}
std::string data(const std::string &x,const std::string &d,const std::string &s){return p+"DATA "+x+" "+d+" "+s;}
int main(){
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
  std::cout<<"PASS exclusive document session with native challenge\n";
}
