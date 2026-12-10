/* School pilot only. Historical evaluator Robots keep their own runtime_v2
 * executable and must never be dispatched by the pupil flight process. */
#ifdef main
#undef main
#endif

#include <stdio.h>

int webeeblocks_runtime_flight_main(void);

int main(int argc, char **argv) {
  (void)argv;
  if (argc != 1) {
    fprintf(stderr, "WEBEEBLOCKS_RUNTIME_V2 FATAL invalid controllerArgs\n");
    return 2;
  }
  return webeeblocks_runtime_flight_main();
}
