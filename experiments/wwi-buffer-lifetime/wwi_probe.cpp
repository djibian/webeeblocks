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
    const bool owned=std::strcmp(std::getenv("WWI_EXPERIMENT_ARM"),"owned")==0;
    std::vector<std::string> first;
    const char *message=nullptr;
    if(owned) {
      first=snapshot();
      if(first.size()!=2) throw std::runtime_error("first batch was not two frames");
      message=first.front().c_str();
    } else message=wb_robot_wwi_receive_text();
    observe("first",message?message:"<NULL>");
    if(!message || std::strcmp(message,"WEBEEBLOCKS_RUNTIME_V2 REQUEST 2000000001 SPIN"))
      throw std::runtime_error("first frame identity");
    mark("first-read"); wait_for("second-sent");
    // Real immediate native call, not a mock replacement of the buffer.
    wb_robot_wwi_send_text("EXPERIMENT FLUSH");
    std::puts("FLUSH_RETURN"); std::fflush(stdout);
    if(owned) {
      for(size_t i=1;i<first.size();++i) observe("first",first[i].c_str());
    } else {
      while((message=wb_robot_wwi_receive_text())) observe("first",message);
    }
    step();
    if(owned) {
      for(const auto &m:snapshot()) observe("second",m.c_str());
    } else {
      while((message=wb_robot_wwi_receive_text())) observe("second",message);
    }
    mark("done");
    while(wb_robot_step(8)!=-1) {}
    wb_robot_cleanup();
    return 0;
  } catch(const std::exception &e) {
    std::fprintf(stderr,"EXPERIMENT_ERROR %s\n",e.what()); std::fflush(stderr);
    mark("error"); wb_robot_cleanup(); return 2;
  }
}
