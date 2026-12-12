// Isolated native experiment. No flight, no product authority.
#include <webots/robot.h>
#include <webots/plugins/robot_window/robot_wwi.h>
#include <chrono>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <string>
#include <thread>
#include <vector>
#include <stdexcept>
#include "file_broker_c.h"

extern "C" const char *webeeblocks_file_broker_receive_text(void);
extern "C" void webeeblocks_file_broker_send(const char *, int);
// No provider is needed for these four runtime messages. Abort if the
// production adapter tries to enter Qt or the broker provider.
extern "C" WbFileBroker *wb_file_broker_create_qt(void) { std::abort(); }
extern "C" void wb_file_broker_destroy(WbFileBroker *) { std::abort(); }
extern "C" const char *wb_file_broker_handle_message(WbFileBroker *, const char *) { std::abort(); }

static const std::string folder = std::getenv("WWI_EXPERIMENT_DIR");
static void mark(const char *name) {
  std::ofstream out(folder + "/" + name);
  out << name << "\n";
}
static void wait_for(const char *name) {
  for (int i=0;i<600;++i) {
    if (std::ifstream(folder + "/" + name).good()) return;
    std::this_thread::sleep_for(std::chrono::milliseconds(25));
  }
  throw std::runtime_error(std::string("missing host marker: ") + name);
}
static void step() {
  if (wb_robot_step(8)==-1) throw std::runtime_error("native step ended");
}
static std::vector<std::string> snapshot() {
  int size=0;
  const char *data=wb_robot_wwi_receive(&size);
  std::vector<std::string> result;
  if (!data) return result;
  for (int pos=0;pos<size;) {
    const char *end=static_cast<const char *>(std::memchr(data+pos,0,size-pos));
    if (!end) throw std::runtime_error("unterminated native frame");
    result.emplace_back(data+pos,end);
    pos=static_cast<int>(end-data)+1;
  }
  return result;
}
static void observe(const char *phase, const char *message) {
  std::printf("RX %s %s\n",phase,message);
  std::fflush(stdout);
}
int main() {
  try {
    wb_robot_init();
    step();
    mark("prime-ready"); wait_for("prime-sent"); step();
    // Prime the real library buffer, avoiding realloc in the test contrast.
    auto prime=snapshot();
    bool primed=false;
    for(const auto &m:prime) if(m==std::string(512,'P')) primed=true;
    if(!primed) throw std::runtime_error("priming frame not received");
    std::puts("PRIMED 513"); std::fflush(stdout);
    mark("first-ready"); wait_for("first-sent"); step();
    const bool product=std::strcmp(std::getenv("WWI_EXPERIMENT_ARM"),"product")==0;
    const auto receive=product ? webeeblocks_file_broker_receive_text : wb_robot_wwi_receive_text;
    const char *message=receive();
    observe("first",message?message:"<NULL>");
    if(!message || std::strcmp(message,"WEBEEBLOCKS_RUNTIME_V2 REQUEST 2000000001 SPIN"))
      throw std::runtime_error("first frame identity");
    mark("first-read"); wait_for("second-sent");
    // Real immediate native call, not a mock replacement of the buffer.
    const char response[]="WEBEEBLOCKS_RUNTIME_V2 RESPONSE 2000000001 ERR INVALID_REQUEST";
    if(product) webeeblocks_file_broker_send(response,sizeof response);
    else wb_robot_wwi_send_text(response);
    std::puts("FLUSH_RETURN"); std::fflush(stdout);
    while((message=receive())) observe("first",message);
    step();
    while((message=receive())) observe("second",message);
    mark("done");
    while(wb_robot_step(8)!=-1) {}
    wb_robot_cleanup();
    return 0;
  } catch(const std::exception &e) {
    std::fprintf(stderr,"EXPERIMENT_ERROR %s\n",e.what()); std::fflush(stderr);
    mark("error"); wb_robot_cleanup(); return 2;
  }
}
