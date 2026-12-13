// Experimental boundary only; no Webots, no integration authority.
#include <cassert>
#include <iostream>
#include <string>
#include <string_view>
#include <vector>
using namespace std::literals;
constexpr auto prefix = "WBB_SESSION_V1 "sv;
static bool token(std::string_view s) {
  return s.size()==32 && s.find_first_not_of("0123456789abcdef")==s.npos;
}
static bool line(std::string_view s) {
  return !s.empty() && s.find_first_of("\r\n\0"sv)==s.npos;
}
static std::string frame(std::string_view kind,std::string_view epoch,std::string_view doc,std::string_view body={}) {
  std::string out(prefix); out+=kind; out+=' '; out+=epoch; out+=' '; out+=doc;
  if(!body.empty()) {out+=' '; out+=body;} return out;
}
struct Result {std::string_view payload; std::string reply;};
class Boundary {
  const std::string epoch;
  std::string owner;
 public:
  explicit Boundary(std::string_view fresh):epoch(token(fresh)?fresh:""sv) {}
  Result receive(std::string_view raw) {
    if(epoch.empty() || !line(raw) || raw.substr(0,prefix.size())!=prefix) return {};
    raw.remove_prefix(prefix.size());
    if(raw.substr(0,9)=="DISCOVER "sv) {
      auto doc=raw.substr(9);
      if(!token(doc)) return {};
      return {{},frame(owner.empty()||owner==doc?"CHALLENGE":"REFUSE",epoch,doc)};
    }
    if(raw.size()<6) return {};
    const bool claim=raw.substr(0,6)=="CLAIM "sv;
    const bool data=raw.substr(0,5)=="DATA "sv;
    if(!claim && !data) return {};
    raw.remove_prefix(claim?6:5);
    if(raw.size()<65 || raw[32]!=' ' || raw.substr(0,32)!=epoch) return {};
    auto doc=raw.substr(33,32);
    if(!token(doc)) return {};
    if(claim) {
      if(raw.size()!=65) return {};
      if(owner.empty()) owner=doc;
      return {{},frame(owner==doc?"ACCEPT":"REFUSE",epoch,doc)};
    }
    if(raw.size()<67 || raw[65]!=' ' || owner!=doc) return {};
    return {raw.substr(66),{}};
  }
  std::string send(std::string_view payload) const {
    // Raw startup READY is a negative-only restart indication at the client.
    if(payload=="WEBEEBLOCKS_RUNTIME_V2 READY"sv) return std::string(payload);
    if(owner.empty() || !line(payload)) return {};
    return frame("DATA",epoch,owner,payload);
  }
};
int main() {
  std::string e(32,'1'),f(32,'2'),a(32,'a'),b(32,'b');
  const auto discover=[](const std::string& d){return std::string(prefix)+"DISCOVER "+d;};
  const auto stop="WEBEEBLOCKS_RUNTIME_V2 REQUEST 1 STOP"sv;
  const auto save="WEBEEBLOCKS_FILE_BROKER_V1 REQUEST 2 SAVE_AS bmFtZQ== Ynl0ZXM="sv;
  const auto reset="WEBEEBLOCKS_RUNTIME_V2 REQUEST 1 RESET"sv;
  const auto ack="WEBEEBLOCKS_RUNTIME_V2 RESPONSE 1 OK"sv;
  Boundary first(e);
  assert(first.receive(discover(a)).reply==frame("CHALLENGE",e,a));
  assert(first.receive(discover(b)).reply==frame("CHALLENGE",e,b));
  assert(first.receive(frame("DATA",e,a,stop)).payload.empty());
  assert(first.receive(stop).payload.empty());
  assert(first.send(ack).empty());
  assert(first.receive(frame("CLAIM",e,a)).reply==frame("ACCEPT",e,a));
  assert(first.receive(frame("CLAIM",e,a)).reply==frame("ACCEPT",e,a));
  assert(first.receive(frame("CLAIM",e,b)).reply==frame("REFUSE",e,b));
  assert(first.receive(discover(b)).reply==frame("REFUSE",e,b));
  assert(first.receive(frame("DATA",e,a,stop)).payload==stop);
  assert(first.receive(frame("DATA",e,a,save)).payload==save);
  assert(first.receive(frame("DATA",e,b,reset)).payload.empty());
  assert(first.receive(frame("DATA",f,a,reset)).payload.empty());
  assert(first.receive(frame("DATA",e,a)).payload.empty());
  assert(first.receive(frame("CLAIM",e,b,"extra")).reply.empty());
  assert(first.receive(frame("DATA",e,a,"one\ntwo")).payload.empty());
  assert(first.receive(frame("DATA",e,a,"a\0b"sv)).payload.empty());
  assert(first.send(ack)==frame("DATA",e,a,ack));
  // No release, no expiry, no rebind on RESET or CLOSE-like payloads.
  assert(first.receive(frame("DATA",e,a,reset)).payload==reset);
  assert(first.receive(frame("RELEASE",e,a)).reply.empty());
  assert(first.receive(frame("CLAIM",e,b)).reply==frame("REFUSE",e,b));
  Boundary next(f);
  assert(next.receive(frame("CLAIM",e,a)).reply.empty());
  assert(next.receive(frame("DATA",e,a,stop)).payload.empty());
  assert(next.receive(discover(b)).reply==frame("CHALLENGE",f,b));
  assert(next.receive(frame("CLAIM",f,b)).reply==frame("ACCEPT",f,b));
  assert(next.send(ack)==frame("DATA",f,b,ack));
  assert(next.send("WEBEEBLOCKS_RUNTIME_V2 READY")=="WEBEEBLOCKS_RUNTIME_V2 READY");
  Boundary unavailable("");
  assert(unavailable.receive(discover(a)).reply.empty());
  assert(unavailable.receive(frame("CLAIM",e,a)).reply.empty());
  assert(unavailable.send(ack).empty());
  // Distinct simulations have independent state.
  Boundary independent(std::string(32,'3'));
  assert(independent.receive(frame("CLAIM",std::string(32,'3'),a)).reply==frame("ACCEPT",std::string(32,'3'),a));
  std::cout << "31 assertions passed (standalone boundary, not Webots)\n";
}
