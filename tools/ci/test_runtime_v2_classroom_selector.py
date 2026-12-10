#!/usr/bin/env python3
"""Compile and falsify the distinct school-only scene selector.

The test executes the actual standalone C++ selector against bounded fake
Webots node/scene failures, without touching the locked production executable.
No Webots R2025a or Windows product PASS is claimed by this mock.
"""
from pathlib import Path
import importlib.util
import subprocess
import tempfile
import shutil
import unittest

ROOT = Path(__file__).resolve().parents[2]
CPP = ROOT / "controllers/crazyflie_classroom_v2/classroom_scene.cpp"
MAKE = ROOT / "controllers/crazyflie_classroom_v2/Makefile"
PHYSICAL = ROOT / "controllers/crazyflie_runtime_v2/activity_scene.cpp"

spec = importlib.util.spec_from_file_location(
    "webeeblocks_scene_harness",
    ROOT / "tools/ci/test_runtime_v2_activity_scene.py"
)
harness = importlib.util.module_from_spec(spec)
spec.loader.exec_module(harness)

DRIVER = r"""
#include "activity_scene.h"
#include <cassert>
#include <cstring>
#include <iostream>
#include <string>
#include <vector>
#include <webots/supervisor.h>
struct Node {std::string def,type,text;bool alive;int count;};
Node root{"","Group","",true,0};
Node viewpoint{"","Viewpoint","",true,0};
Node legacy{"WEBEEBLOCKS_LEGACY_SCENE","Group",
 "DEF WEBEEBLOCKS_LEGACY_SCENE Group { children [] }",true,32};
Node evaluators{"WEBEEBLOCKS_LEGACY_EVALUATORS","Group",
 "DEF WEBEEBLOCKS_LEGACY_EVALUATORS Group { children [] }",true,6};
Node sequence{"WEBEEBLOCKS_SEQUENCE_SCENE","Group","",false,18};
Node seqOrigin{"","Pose","",false,2};
Node seqGlyph{"","Shape","",false,0};
Node seqObserver{"","Robot","",false,0};
std::string seqController="progression_sequence_3d";
std::string seqName="Progression sequence 3D evaluator";
int seqSupervisor=1,seqSynchronization=1;
Node altitude{"WEBEEBLOCKS_ALTITUDE_SCENE","Group","",false,22};
Node altOrigin{"","Pose","",false,2};
Node altGlyph{"","Shape","",false,0};
Node altObserver{"","Robot","",false,0};
std::string altController="progression_altitude_v1";
std::string altName="Progression altitude native evaluator";
int altSupervisor=1,altSynchronization=1;
Node orientScene{"WEBEEBLOCKS_ORIENTATION_SCENE","Group","",false,24};
Node orientOrigin{"","Pose","",false,2};
Node orientGlyph{"","Shape","",false,0};
Node orientObserver{"","Robot","",false,0};
std::string orientController="progression_orientation_3d";
std::string orientName="Progression orientation 3D evaluator";
int orientSupervisor=1,orientSynchronization=1;
Node canopy{"ACTIVITY2_START_CANOPY","Solid","",false,0};
Node barrier{"ACTIVITY2_LOW_BARRIER","Solid","",false,0};
Node left{"ACTIVITY2_LEFT_WALL","Solid","",false,0};
Node right{"ACTIVITY2_RIGHT_WALL","Solid","",false,0};
Node canopyBox{"","Box","",true,0};
Node barrierBox{"","Box","",true,0};
Node leftBox{"","Box","",true,0};
Node rightBox{"","Box","",true,0};
double canopyPosition[3]={0.0,0.0,0.70},barrierPosition[3]={0.62,0.0,0.31},leftPosition[3]={0.68,0.51,0.425},rightPosition[3]={0.68,-0.51,0.425};
double canopySize[3]={0.34,0.86,0.08},barrierSize[3]={0.12,0.84,0.62},leftSize[3]={1.65,0.08,0.85},rightSize[3]={1.65,0.08,0.85};
std::vector<Node*> all{&viewpoint,&legacy,&evaluators,&sequence,&altitude,&orientScene,&canopy,&barrier,&left,&right};
int rootChildren=0, position=0, orientation=0;
double pos[3]={-2,-2,2},rot[4]={0,0,1,1};
double colliderIdentity[9]={1,0,0,0,1,0,0,0,1};
double colliderTurned[9]={0,-1,0,1,0,0,0,0,1};
std::string project;
bool partial=false,missingCollider=false,missingCanopy=false;
bool missingBounds=false,badShape=false,badPosition=false,badDimensions=false,badRotation=false;
bool missingCanopyBounds=false,badCanopyShape=false,badCanopyPosition=false,badCanopySize=false;
std::vector<std::string> removals;
extern "C" const char* wb_robot_get_project_path(void){return project.c_str();}
extern "C" void* wb_supervisor_node_get_root(void){return &root;}
extern "C" void* wb_supervisor_node_get_from_def(const char *def){
 for (Node *n : all) {
  if (n->alive && n->def == def) return n;
 }
 return nullptr;
}
extern "C" const char* wb_supervisor_node_get_type_name(void*n){return static_cast<Node*>(n)->type.c_str();}
extern "C" const char* wb_supervisor_node_get_def(void*n){return static_cast<Node*>(n)->def.c_str();}
extern "C" const char* wb_supervisor_node_export_string(void*n){return static_cast<Node*>(n)->text.c_str();}
extern "C" void wb_supervisor_node_remove(void*n){
 Node*p=static_cast<Node*>(n);assert(p->alive);p->alive=false;
 removals.push_back(p->def);
 if(p==&altitude){canopy.alive=barrier.alive=left.alive=right.alive=false;altOrigin.alive=altGlyph.alive=altObserver.alive=false;}
 if(p==&sequence){seqOrigin.alive=seqGlyph.alive=seqObserver.alive=false;}
 if(p==&orientScene){orientOrigin.alive=orientGlyph.alive=orientObserver.alive=false;}
}
extern "C" void* wb_supervisor_node_get_field(void*n,const char*field){
 if(n==&root && !std::strcmp(field,"children"))return &rootChildren;
 if(n==&viewpoint && !std::strcmp(field,"position"))return &position;
 if(n==&viewpoint && !std::strcmp(field,"orientation"))return &orientation;
 Node*p=static_cast<Node*>(n);
 if(!std::strcmp(field,"children")&&(p->type=="Group"||p==&orientOrigin||p==&seqOrigin||p==&altOrigin))return &p->count;
 if(p==&altObserver){
  if(!std::strcmp(field,"controller"))return &altController;
  if(!std::strcmp(field,"name"))return &altName;
  if(!std::strcmp(field,"supervisor"))return &altSupervisor;
  if(!std::strcmp(field,"synchronization"))return &altSynchronization;
 }
 if(p==&seqObserver){
  if(!std::strcmp(field,"controller"))return &seqController;
  if(!std::strcmp(field,"name"))return &seqName;
  if(!std::strcmp(field,"supervisor"))return &seqSupervisor;
  if(!std::strcmp(field,"synchronization"))return &seqSynchronization;
 }
 if(p==&orientObserver){
  if(!std::strcmp(field,"controller"))return &orientController;
  if(!std::strcmp(field,"name"))return &orientName;
  if(!std::strcmp(field,"supervisor"))return &orientSupervisor;
  if(!std::strcmp(field,"synchronization"))return &orientSynchronization;
 }
 if(!std::strcmp(field,"boundingObject")) {
  if(p==&canopy)return missingCanopyBounds?nullptr:&canopyBox;
  if(p==&barrier)return missingBounds?nullptr:&barrierBox;
  if(p==&left)return &leftBox;
  if(p==&right)return &rightBox;
 }
 if(!std::strcmp(field,"size")) {
  if(p==&canopyBox)return canopySize;
  if(p==&barrierBox)return barrierSize;
  if(p==&leftBox)return leftSize;
  if(p==&rightBox)return rightSize;
 }
 return nullptr;
}
extern "C" int wb_supervisor_field_get_count(void*f){
 if(f!=&rootChildren)return *static_cast<int*>(f);
 int n=0;
 for (Node *p : all) {
  if (p->alive) ++n;
 }
 return n;
}
extern "C" void* wb_supervisor_field_get_mf_node(void*f,int index){
 if(f==&rootChildren){
  for (Node *p : all) {
   if (p->alive && index-- == 0) return p;
  }
  return nullptr;
 }
 if(f==&altitude.count)
  return index==0 ? (altOrigin.alive?&altOrigin:nullptr)
      : index>0&&index<altitude.count?&viewpoint:nullptr;
 if(f==&altOrigin.count)
  return index==0 ? (altGlyph.alive?&altGlyph:nullptr)
      : index==1&&altObserver.alive?&altObserver:nullptr;
 if(f==&sequence.count)
  return index==0 ? (seqOrigin.alive?&seqOrigin:nullptr)
      : index>0&&index<sequence.count?&viewpoint:nullptr;
 if(f==&seqOrigin.count)
  return index==0 ? (seqGlyph.alive?&seqGlyph:nullptr)
      : index==1&&seqObserver.alive?&seqObserver:nullptr;
 if(f==&orientScene.count)
  return index==0 ? (orientOrigin.alive?&orientOrigin:nullptr)
      : index>0&&index<orientScene.count?&viewpoint:nullptr;
 if(f==&orientOrigin.count)
  return index==0 ? (orientGlyph.alive?&orientGlyph:nullptr)
      : index==1&&orientObserver.alive?&orientObserver:nullptr;
 return index>=0&&index<*static_cast<int*>(f)?&viewpoint:nullptr;
}
extern "C" const char* wb_supervisor_field_get_sf_string(void*f){
 return static_cast<std::string*>(f)->c_str();
}
extern "C" int wb_supervisor_field_get_sf_bool(void*f){
 return *static_cast<int*>(f);
}
extern "C" const double* wb_supervisor_field_get_sf_vec3f(void*f){
 if(f==canopySize)return canopySize;
 if(f==barrierSize)return barrierSize;
 if(f==leftSize)return leftSize;
 if(f==rightSize)return rightSize;
 return pos;
}
extern "C" void* wb_supervisor_field_get_sf_node(void*f){return f;}
extern "C" const double* wb_supervisor_node_get_position(void*n){
 if(n==&canopy)return canopyPosition;
 if(n==&barrier)return barrierPosition;
 if(n==&left)return leftPosition;
 if(n==&right)return rightPosition;
 return nullptr;
}
extern "C" const double* wb_supervisor_node_get_orientation(void*n){
 if(n==&right && badRotation)return colliderTurned;
 if(n==&canopy || n==&barrier || n==&left || n==&right)return colliderIdentity;
 return nullptr;
}
extern "C" const double* wb_supervisor_field_get_sf_rotation(void*){return rot;}
extern "C" void wb_supervisor_field_set_sf_vec3f(void*,const double*p){std::memcpy(pos,p,sizeof(pos));}
extern "C" void wb_supervisor_field_set_sf_rotation(void*,const double*p){std::memcpy(rot,p,sizeof(rot));}
extern "C" void wb_supervisor_field_import_mf_node_from_string(void*,int,const char*data){
 const std::string src=data;
 if(src.find("DEF WEBEEBLOCKS_ORIENTATION_SCENE Group {")!=std::string::npos){
  orientScene.alive=true;orientScene.count=partial?23:24;
  orientOrigin.alive=orientGlyph.alive=orientObserver.alive=true;
  // The 24-child count remains 24 if a nested observer is replaced by Shape.
  // Never infer a real Robot from a controller string in an WBO comment.
  orientObserver.type=src.find("      Robot {")!=std::string::npos?"Robot":"Shape";
  orientController=src.find("controller \"unexpected\"")!=std::string::npos
    ?"unexpected":"progression_orientation_3d";
  orientName=src.find("name \"Wrong evaluator\"")!=std::string::npos
    ?"Wrong evaluator":"Progression orientation 3D evaluator";
  orientSupervisor=src.find("supervisor FALSE")!=std::string::npos?0:1;
  orientSynchronization=src.find("synchronization FALSE")!=std::string::npos?0:1;
 } else if(src.find("DEF WEBEEBLOCKS_ALTITUDE_SCENE Group {")!=std::string::npos){
  altitude.alive=true;altitude.count=partial?21:22;
  altOrigin.alive=altGlyph.alive=altObserver.alive=true;
  // Only an actual native Robot, not a controller string in a comment.
  altObserver.type=src.find("      Robot {")!=std::string::npos?"Robot":"Shape";
  altController=src.find("controller \"unexpected\"")!=std::string::npos
    ?"unexpected":"progression_altitude_v1";
  altName=src.find("name \"Wrong evaluator\"")!=std::string::npos
    ?"Wrong evaluator":"Progression altitude native evaluator";
  altSupervisor=src.find("supervisor FALSE")!=std::string::npos?0:1;
  altSynchronization=src.find("synchronization FALSE")!=std::string::npos?0:1;
  canopy.alive=!missingCanopy;
  barrier.alive=true;left.alive=true;right.alive=!missingCollider;
 } else if(src.find("DEF WEBEEBLOCKS_LEGACY_SCENE Group {")!=std::string::npos){
  legacy.alive=true;
 } else if(src.find("DEF WEBEEBLOCKS_LEGACY_EVALUATORS Group {")!=std::string::npos){
  evaluators.alive=true;
 } else if(src.find("DEF WEBEEBLOCKS_SEQUENCE_SCENE Group {")!=std::string::npos){
  sequence.alive=true;sequence.count=partial?17:18;
  seqOrigin.alive=seqGlyph.alive=seqObserver.alive=true;
  // The root 18-count remains 18 after replacing a real nested Robot by Shape.
  // The text "controller progression_sequence_3d" may still be in a comment.
  seqObserver.type=src.find("  Robot {")!=std::string::npos?"Robot":"Shape";
  seqController=src.find("controller \"unexpected\"")!=std::string::npos
    ?"unexpected":"progression_sequence_3d";
  seqName=src.find("name \"Wrong evaluator\"")!=std::string::npos
    ?"Wrong evaluator":"Progression sequence 3D evaluator";
  seqSupervisor=src.find("supervisor FALSE")!=std::string::npos?0:1;
  seqSynchronization=src.find("synchronization FALSE")!=std::string::npos?0:1;
 }
}
int main(int argc,char**argv){
 assert(argc==3);project=argv[1];std::string mode=argv[2];
 missingCanopy=mode=="missing-canopy";
 missingCanopyBounds=mode=="missing-canopy-bounds";
 badCanopyShape=mode=="wrong-canopy-box-type";
 badCanopyPosition=mode=="wrong-canopy-position";
 badCanopySize=mode=="wrong-canopy-size";
 missingBounds=mode=="missing-bounds";
 badShape=mode=="wrong-box-type";
 badPosition=mode=="wrong-box-position";
 badDimensions=mode=="wrong-box-size";
 badRotation=mode=="wrong-box-rotation";
 if(badCanopyShape)canopyBox.type="Sphere";
 if(badCanopyPosition)canopyPosition[2]=0.91;
 if(badCanopySize)canopySize[2]=0.18;
 if(badShape)barrierBox.type="Sphere";
 if(badPosition)barrierPosition[0]=0.81;
 if(badDimensions)barrierSize[0]=0.30;
 assert(webeeblocks_activity_scene_ready());
 assert(!webeeblocks_select_activity_scene("nonexistent-v1"));
 assert(!webeeblocks_select_activity_scene(""));
 assert(!webeeblocks_select_activity_scene(nullptr));
 assert(removals.empty());
 if(mode.rfind("sequence-",0)==0){
  if(mode=="sequence-missing" || mode=="sequence-malformed"){
   assert(!webeeblocks_select_activity_scene("sequence-v1"));
   assert(removals.empty() && legacy.alive && evaluators.alive);
   assert(webeeblocks_activity_scene_ready());
   std::cout<<"PASS school sequence preflight: "<<mode<<"\n";
   return 0;
  }
  partial=mode=="sequence-partial";
  const bool seqValid=mode=="sequence-valid";
  assert(bool(webeeblocks_select_activity_scene("sequence-v1"))==seqValid);
  assert(sequence.alive && !legacy.alive && !evaluators.alive);
  assert(bool(webeeblocks_activity_scene_ready())==seqValid);
  assert(!altitude.alive && !orientScene.alive);
  assert(webeeblocks_select_activity_scene("legacy-v1"));
  assert(webeeblocks_activity_scene_ready());
  assert(legacy.alive && evaluators.alive && !sequence.alive);
  if(seqValid){
   assert(webeeblocks_select_activity_scene("sequence-v1"));
   assert(webeeblocks_activity_scene_ready());
   // A live damaged observer must revoke scene identity even when the
   // checkerboard still contains all 18 direct visual children.
   seqObserver.type="Shape";
   assert(sequence.count==18);
   assert(!webeeblocks_activity_scene_ready());
   // A fresh valid import may reconstruct readiness, not the old identity.
   assert(webeeblocks_select_activity_scene("sequence-v1"));
   assert(webeeblocks_activity_scene_ready());
   assert(seqObserver.type=="Robot");
   assert(webeeblocks_select_activity_scene("legacy-v1"));
   assert(webeeblocks_activity_scene_ready());
  }
  std::cout<<"PASS school sequence selector: "<<mode<<"\n";
  return 0;
 }
 if(mode.rfind("orientation-",0)==0){
  if(mode=="orientation-missing" || mode=="orientation-malformed"){
   assert(!webeeblocks_select_activity_scene("orientation-v1"));
   assert(removals.empty() && legacy.alive && evaluators.alive);
   assert(webeeblocks_activity_scene_ready());
   std::cout<<"PASS school orientation fail-closed before removal\n";
   return 0;
  }
  partial=mode=="orientation-partial";
  const bool orientValid=mode=="orientation-valid";
  assert(bool(webeeblocks_select_activity_scene("orientation-v1"))==orientValid);
  assert(orientScene.alive && !legacy.alive && !evaluators.alive);
  assert(bool(webeeblocks_activity_scene_ready())==orientValid);
  assert(!altitude.alive && !sequence.alive);
  assert(webeeblocks_select_activity_scene("legacy-v1"));
  assert(webeeblocks_activity_scene_ready());
  assert(legacy.alive && evaluators.alive && !orientScene.alive);
  assert(pos[0]==-2);
  if(orientValid){
   assert(webeeblocks_select_activity_scene("sequence-v1"));
   assert(webeeblocks_activity_scene_ready());
   assert(webeeblocks_select_activity_scene("orientation-v1"));
   assert(webeeblocks_activity_scene_ready());
   assert(!sequence.alive && !legacy.alive);
   orientScene.count=23;
   assert(!webeeblocks_activity_scene_ready());
   // A stale same-scene identity must be rejected, then a fresh versioned
   // import may repair it; no false READY survives the damaged live group.
   assert(webeeblocks_select_activity_scene("orientation-v1"));
   assert(webeeblocks_activity_scene_ready());
   assert(webeeblocks_select_activity_scene("legacy-v1"));
   assert(webeeblocks_activity_scene_ready());
  }
  std::cout<<"PASS school orientation selector: "<<mode<<"\n";
  return 0;
 }
 if(mode=="missing" || mode=="malformed"){
  assert(!webeeblocks_select_activity_scene("altitude-v1"));
  assert(webeeblocks_activity_scene_ready());
  assert(removals.empty());assert(legacy.alive && evaluators.alive);
  std::cout<<"PASS fail-closed unknown/missing/malformed asset\n";
  return 0;
 }
 partial=mode=="partial"; missingCollider=mode=="missing-collider";
 const bool valid=mode=="valid";
 assert(bool(webeeblocks_select_activity_scene("altitude-v1"))==valid);
 assert(!legacy.alive && !evaluators.alive);
 assert(altitude.alive);
 assert(bool(webeeblocks_activity_scene_ready())==valid);
 assert(pos[0]==-1.8);
 if(!valid){
  assert(!webeeblocks_select_activity_scene("altitude-v1"));
  assert(!webeeblocks_activity_scene_ready());
 }
 // The stateful classroom runtime can always restore the saved legacy
 // scene after a failed partial import, without reusing a stale Ready.
 assert(webeeblocks_select_activity_scene("legacy-v1"));
 assert(webeeblocks_activity_scene_ready());
 assert(legacy.alive&&evaluators.alive&&!altitude.alive);
 assert(pos[0]==-2);
 if(valid){
  assert(webeeblocks_select_activity_scene("sequence-v1"));
  assert(webeeblocks_activity_scene_ready());
  assert(!altitude.alive && sequence.alive);
  assert(webeeblocks_select_activity_scene("legacy-v1"));
  assert(webeeblocks_activity_scene_ready());
  assert(webeeblocks_select_activity_scene("altitude-v1"));
  assert(webeeblocks_activity_scene_ready());
  assert(!legacy.alive && !sequence.alive);
  // The nested observer is not one of the 22 direct scene children.
  altObserver.type="Shape";
  assert(altitude.count==22);
  assert(!webeeblocks_activity_scene_ready());
  assert(webeeblocks_select_activity_scene("altitude-v1"));
  assert(webeeblocks_activity_scene_ready());
  assert(altObserver.type=="Robot");
 }
 std::cout<<"PASS classroom-only selector: "<<mode<<"\n";
}
"""


class ClassroomRuntimeSelectorTest(unittest.TestCase):
    def test_school_adapter_has_no_physical_mutation_or_implicit_student_activation(self):
        mk = MAKE.read_text()
        cpp = CPP.read_text()
        phys = PHYSICAL.read_text()
        self.assertIn("CXX_SOURCES = ../crazyflie_runtime_v2/file_broker.cpp", mk)
        self.assertIn("classroom_scene.cpp", mk)
        self.assertNotIn(" activity_scene.cpp", mk)
        self.assertIn("altitude-v1", cpp)
        self.assertIn("orientation-v1", cpp)
        self.assertIn("kOrientationSceneChildren = 24", cpp)
        self.assertIn("kSequenceSceneChildren = 18", cpp)
        self.assertIn("sequenceObserver()", cpp)
        self.assertIn("sequenceObserver() &&", cpp)
        self.assertIn("WEBEEBLOCKS_ORIENTATION_SCENE", cpp)
        self.assertNotIn('"orientation-v1"', phys)
        self.assertIn("kAltitudeSceneChildren = 22", cpp)
        self.assertIn("ACTIVITY2_START_CANOPY", cpp)
        self.assertIn("altitudeObserver()", cpp)
        self.assertIn("altitudeObserver() &&", cpp)
        self.assertIn("WEBEEBLOCKS_ALTITUDE_SCENE", cpp)
        self.assertNotIn('"altitude-v1"', phys)
        self.assertIn("constexpr int kLegacySceneChildren = 32", cpp)
        self.assertIn("constexpr int kLegacyEvaluatorChildren = 6", cpp)

    def test_real_r2025a_native_build_is_enforced_by_progression_ci(self):
        # A mock-only green cannot substitute for a Webots-linked executable.
        runner = (ROOT / "tools/ci/run_progression_sequence_mission.py").read_text()
        self.assertIn("make -C ../crazyflie_classroom_v2 clean", runner)
        self.assertIn("make -C ../crazyflie_classroom_v2 && test -s", runner)
        self.assertIn("../crazyflie_classroom_v2/crazyflie_classroom_v2", runner)
        # The school executable must come from the ORIGINAL C source, before
        # legacy diagnostic instrumentation. Merely compiling after the
        # monkeypatch does not attest the shipped classroom binary.
        self.assertIn("classroom-original-build.log", runner)
        self.assertIn("classroom_built = run([", runner)
        self.assertLess(runner.index("classroom_built = run(["),
                        runner.index("controller.write_bytes(diagnostic)"))
        self.assertNotIn("crazyflie_classroom_v2", PHYSICAL.read_text())
        make = MAKE.read_text()
        self.assertIn("C_SOURCES = ../crazyflie_runtime_v2/crazyflie_runtime_v2.c", make)
        self.assertIn("CXX_SOURCES = ../crazyflie_runtime_v2/file_broker.cpp", make)

    def test_school_entry_links_only_flight_and_rejects_all_evaluator_roles(self):
        # The school pilot never runs historical evaluator Robots. Test the
        # actual entrypoint with only a distinctive flight stub: no Webots or
        # evaluator implementation is needed to link this dispatch boundary.
        expected = ["../crazyflie_runtime_v2/crazyflie_runtime_v2.c",
                    "classroom_entry.c", "../crazyflie_square/pid_controller.c"]
        sources = [line.split("=", 1)[1].split()
                   for line in MAKE.read_text().splitlines()
                   if line.startswith("C_SOURCES =")]
        self.assertEqual(sources, [expected])
        cc = shutil.which("cc")
        self.assertIsNotNone(cc, "C compiler required for school entry qualification")
        with tempfile.TemporaryDirectory(prefix="wb-classroom-entry-") as tmp:
            root = Path(tmp)
            stub = root / "flight.c"
            stub.write_text("int webeeblocks_runtime_flight_main(void) { return 73; }\n")
            binary = root / "entry"
            subprocess.run(
                [cc, "-std=c11", "-Wall", "-Wextra", "-Werror", "-pedantic",
                 "-Dmain=webeeblocks_runtime_flight_main",
                 str(MAKE.parent / "classroom_entry.c"), str(stub),
                 "-o", str(binary)], check=True, capture_output=True, timeout=30)
            roles = ("sequence", "precise", "repeat", "simple-decision",
                     "reactive", "combined-decisions", "autonomous")
            for args in ([role + "-evaluator-v1"] for role in roles):
                with self.subTest(args=args):
                    refused = subprocess.run([str(binary), *args], capture_output=True,
                                             text=True, timeout=5)
                    self.assertEqual(refused.returncode, 2)
                    self.assertEqual(refused.stderr,
                                     "WEBEEBLOCKS_RUNTIME_V2 FATAL invalid controllerArgs\n")
            for args in (["unexpected"], ["sequence-evaluator-v1", "extra"]):
                refused = subprocess.run([str(binary), *args], capture_output=True,
                                         text=True, timeout=5)
                self.assertEqual(refused.returncode, 2)
            accepted = subprocess.run([str(binary)], capture_output=True,
                                      text=True, timeout=5)
            self.assertEqual(accepted.returncode, 73)
            self.assertEqual(accepted.stderr, "")

    def test_real_cpp_selector_accepts_only_complete_typed_scene(self):
        gpp = shutil.which("g++")
        self.assertIsNotNone(gpp, "C++17 compiler required for CI qualification")
        with tempfile.TemporaryDirectory(prefix="wb-classroom-select-") as tmp:
            root = Path(tmp)
            for file in ("webots/robot.h","webots/supervisor.h"):
                p=root/file;p.parent.mkdir(parents=True,exist_ok=True)
                p.write_text(harness.HEADER.replace(
                    "void wb_supervisor_node_remove(WbNodeRef);",
                    "void wb_supervisor_node_remove(WbNodeRef);\n"
                    "WbNodeRef wb_supervisor_field_get_sf_node(WbFieldRef);\n"
                    "const double *wb_supervisor_node_get_position(WbNodeRef);\n"
                    "const double *wb_supervisor_node_get_orientation(WbNodeRef);\n"
                    "const char *wb_supervisor_field_get_sf_string(WbFieldRef);\n"
                    "int wb_supervisor_field_get_sf_bool(WbFieldRef);"
                ))
            scenes=root/"worlds/scenes"
            scenes.mkdir(parents=True)
            (scenes/"legacy-scene-v1.wbo").write_text(
                "DEF WEBEEBLOCKS_LEGACY_SCENE Group { children [] }")
            (scenes/"legacy-evaluators-v1.wbo").write_text(
                "DEF WEBEEBLOCKS_LEGACY_EVALUATORS Group { children [] }")
            sequence_authentic=(ROOT/"worlds/scenes/sequence-v1.wbo").read_text(encoding="utf-8")
            real_sequence_observer=(
                '  Robot {\n'
                '    name "Progression sequence 3D evaluator"\n'
                '    controller "progression_sequence_3d"\n'
                '    supervisor TRUE\n'
                '    synchronization TRUE\n'
                '  }'
            )
            self.assertEqual(sequence_authentic.count(real_sequence_observer),1)
            sequence_fake_comment=sequence_authentic.replace(
                real_sequence_observer,
                '  Shape { geometry Box { size 0.01 0.01 0.01 } }\n'
                '  # controller "progression_sequence_3d"',
                1)
            self.assertEqual(sequence_fake_comment.count('  Robot {'),0)
            self.assertEqual(sequence_fake_comment.count('controller "progression_sequence_3d"'),1)
            self.assertEqual(
                sequence_authentic.count('Pose { translation '),
                sequence_fake_comment.count('Pose { translation '))
            (scenes/"sequence-v1.wbo").write_text(sequence_authentic)
            (root/"test.cpp").write_text(DRIVER)
            out=root/"test"
            cmd=[gpp,"-std=c++17","-Wall","-Wextra","-Werror",
                 "-I",str(root),
                 "-I",str(ROOT/"controllers/crazyflie_runtime_v2"),
                 str(CPP),str(root/"test.cpp"),"-o",str(out)]
            built=subprocess.run(cmd,text=True,stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT,timeout=45)
            self.assertEqual(built.returncode,0,built.stdout)
            authentic=(ROOT/"worlds/scenes/orientation-v1.wbo").read_text(encoding="utf-8")
            real_observer = (
                '      Robot {\n'
                '        name "Progression orientation 3D evaluator"\n'
                '        controller "progression_orientation_3d"\n'
                '        supervisor TRUE\n'
                '        synchronization TRUE\n'
                '      }'
            )
            self.assertEqual(authentic.count(real_observer),1)
            # The exact counterexample from independent NO_GO: same 24 direct
            # children and literal controller text, but no actual Robot.
            fake_comment=authentic.replace(
                real_observer,
                '      Shape { geometry Box { size 0.01 0.01 0.01 } }\n'
                '      # controller "progression_orientation_3d"',
                1)
            self.assertEqual(fake_comment.count('      Robot {'),0)
            self.assertEqual(fake_comment.count('controller "progression_orientation_3d"'),1)
            self.assertEqual(fake_comment.count('    Pose { translation '),
                             authentic.count('    Pose { translation '))
            altitude_authentic=(ROOT/"worlds/scenes/altitude-v1.wbo").read_text(encoding="utf-8")
            real_altitude_observer=(
                '      Robot {\n'
                '        name "Progression altitude native evaluator"\n'
                '        controller "progression_altitude_v1"\n'
                '        supervisor TRUE\n'
                '        synchronization TRUE\n'
                '      }'
            )
            self.assertEqual(altitude_authentic.count(real_altitude_observer),1)
            altitude_fake_comment=altitude_authentic.replace(
                real_altitude_observer,
                '      Shape { geometry Box { size 0.01 0.01 0.01 } }\n'
                '      # controller "progression_altitude_v1"',
                1)
            self.assertEqual(altitude_fake_comment.count('      Robot {'),0)
            self.assertEqual(altitude_fake_comment.count('controller "progression_altitude_v1"'),1)
            self.assertEqual(
                altitude_authentic.count('Pose { translation '),
                altitude_fake_comment.count('Pose { translation '))
            cases={
                "missing":None,
                "malformed":"DEF WEBEEBLOCKS_ALTITUDE_SCENE Group { children [] }",
                "valid": altitude_authentic,
                "partial": altitude_authentic,
                "missing-collider": altitude_authentic,
                "missing-canopy": altitude_authentic,
                "missing-canopy-bounds": altitude_authentic,
                "wrong-canopy-box-type": altitude_authentic,
                "wrong-canopy-position": altitude_authentic,
                "wrong-canopy-size": altitude_authentic,
                "missing-bounds": altitude_authentic,
                "wrong-box-type": altitude_authentic,
                "wrong-box-position": altitude_authentic,
                "wrong-box-size": altitude_authentic,
                "wrong-box-rotation": altitude_authentic,
                "altitude-comment-only": altitude_fake_comment,
                "altitude-wrong-controller": altitude_authentic.replace(
                    'controller "progression_altitude_v1"',
                    'controller "unexpected"',1)
                    + '\n# controller "progression_altitude_v1"\n',
                "altitude-wrong-name": altitude_authentic.replace(
                    'name "Progression altitude native evaluator"',
                    'name "Wrong evaluator"',1),
                "altitude-not-supervisor": altitude_authentic.replace(
                    'supervisor TRUE','supervisor FALSE',1),
                "altitude-not-synchronized": altitude_authentic.replace(
                    'synchronization TRUE','synchronization FALSE',1),
                "sequence-missing": None,
                "sequence-malformed": "DEF WEBEEBLOCKS_SEQUENCE_SCENE Group { children [] }",
                "sequence-valid": sequence_authentic,
                "sequence-partial": sequence_authentic,
                "sequence-comment-only": sequence_fake_comment,
                "sequence-wrong-controller": sequence_authentic.replace(
                    'controller "progression_sequence_3d"',
                    'controller "unexpected"', 1)
                    + '\n# controller "progression_sequence_3d"\n',
                "sequence-wrong-name": sequence_authentic.replace(
                    'name "Progression sequence 3D evaluator"',
                    'name "Wrong evaluator"', 1),
                "sequence-not-supervisor": sequence_authentic.replace(
                    'supervisor TRUE', 'supervisor FALSE', 1),
                "sequence-not-synchronized": sequence_authentic.replace(
                    'synchronization TRUE', 'synchronization FALSE', 1),
                "orientation-missing": None,
                "orientation-malformed": 'DEF WEBEEBLOCKS_ORIENTATION_SCENE Group { children [] }',
                "orientation-valid": authentic,
                "orientation-partial": authentic,
                "orientation-comment-only": fake_comment,
                "orientation-wrong-controller": authentic.replace(
                    'controller "progression_orientation_3d"',
                    'controller "unexpected"',1)
                    + '\n# controller "progression_orientation_3d"\n',
                "orientation-wrong-name": authentic.replace(
                    'name "Progression orientation 3D evaluator"',
                    'name "Wrong evaluator"',1),
                "orientation-not-supervisor": authentic.replace(
                    'supervisor TRUE','supervisor FALSE',1),
                "orientation-not-synchronized": authentic.replace(
                    'synchronization TRUE','synchronization FALSE',1),
            }
            for name,scene in cases.items():
                with self.subTest(case=name):
                    # Each native child process may re-select sequence-v1 after
                    # testing a different scene. Never leave the preceding
                    # negative mutant behind as an accidental shared fixture.
                    if not name.startswith("sequence-"):
                        (scenes/"sequence-v1.wbo").write_text(sequence_authentic)
                    target=scenes/(
                        "orientation-v1.wbo" if name.startswith("orientation-") else
                        "sequence-v1.wbo" if name.startswith("sequence-") else
                        "altitude-v1.wbo")
                    if target.exists():target.unlink()
                    if scene is not None:target.write_text(scene)
                    run=subprocess.run([str(out),str(root),name],
                                       text=True,stdout=subprocess.PIPE,
                                       stderr=subprocess.STDOUT,timeout=30)
                    self.assertEqual(run.returncode,0,run.stdout)
                    self.assertIn("PASS ",run.stdout)


if __name__=="__main__":
    unittest.main()
