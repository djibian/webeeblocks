#include "document_session.h"
#include <cassert>
#include <iostream>
using wbb_document::Session;
const std::string p(wbb_document::prefix), a(64, 'a'), b(64, 'b');
std::string claim(const std::string &t) {return p+"CLAIM "+t;}
std::string data(const std::string &t,const std::string &s) {return p+"DATA "+t+" "+s;}
void blocked(Session &s,const std::string &r){auto result=s.receive(r.c_str());assert(!result.payload&&result.refusal.empty());}
void accepted(Session &s,const std::string &r,const std::string &expected){auto result=s.receive(r.c_str());assert(result.payload&&result.payload==expected&&result.refusal.empty());}
int main(){Session s;blocked(s,"WEBEEBLOCKS_RUNTIME_V2 HELLO");blocked(s,data(a,"RESET"));blocked(s,claim(a+"x"));blocked(s,claim(std::string(64,'Z')));accepted(s,claim(a),wbb_document::hello);accepted(s,claim(a),wbb_document::hello);auto refusal=s.receive(claim(b).c_str());assert(!refusal.payload&&refusal.refusal==p+"REFUSED "+b);for(auto msg:{"WEBEEBLOCKS_RUNTIME_V2 REQUEST 1 STOP","WEBEEBLOCKS_RUNTIME_V2 REQUEST 1 RESET","WEBEEBLOCKS_FILE_BROKER_V1 REQUEST 2 SAVE_AS x y","GP_ROUTE_PAUSE_V1 PING nonce=x","GP_ROUTE_CLOCK_V1 SUBSCRIBE nonce=x","GP_ROUTE_FPS_V1 GET nonce=x"}){blocked(s,msg);blocked(s,data(b,msg));accepted(s,data(a,msg),msg);assert(s.frame(msg)==data(a,msg));}blocked(s,data(a,""));blocked(s,p+"DATA "+a+"XSTOP");assert(s.frame(wbb_document::startup)==wbb_document::startup);Session next;blocked(next,data(a,"STOP"));accepted(next,claim(b),wbb_document::hello);blocked(next,data(a,"RESET"));assert(next.frame("OK")==data(b,"OK"));assert(s.frame("OK")==data(a,"OK"));std::cout<<"PASS exclusive document session boundary\n";}
