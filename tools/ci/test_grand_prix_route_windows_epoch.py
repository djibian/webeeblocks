"""Source contract for directly compiled Windows route epoch generation."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[2]


class WindowsNativeRouteEpochTest(unittest.TestCase):
    def test_os_rng_failure_precedes_epoch_publication(self):
        source = (ROOT / "controllers/grand_prix_u_flight/grand_prix_u_deadline.cpp").read_text(encoding="utf-8")
        self.assertEqual(source.count("BCryptGenRandom("), 1)
        self.assertIn("#ifdef WEBEEBLOCKS_GP_ROUTE_MODE", source)
        self.assertIn("#ifdef WEBEEBLOCKS_GP_ROUTE_WINDOWS_CNG\n#ifndef _WIN32\n#error", source)
        self.assertIn("unsigned char epoch[16];", source)
        self.assertIn("BCryptGenRandom(nullptr, epoch, static_cast<ULONG>(sizeof(epoch)),", source)
        self.assertIn("BCRYPT_USE_SYSTEM_PREFERRED_RNG) != 0) return false;", source)
        self.assertIn('std::fprintf(stderr, "GP_ROUTE_EPOCH_CNG_UNAVAILABLE\\n");\n        clearRouteEpoch();\n#endif\n        return;', source)
        self.assertIn('std::snprintf(token + i * 2, 3, "%02x", static_cast<unsigned>(epoch[i]));', source)
        self.assertEqual(source.count("routeEpoch=token;routeConfig=config;"), 1)
        self.assertIn("#else\n  std::random_device random;", source)
        self.assertIn("if (random.entropy() <= 0) return false;", source)
        self.assertIn("if (!freshNativeToken(token)) {", source)
        self.assertIn("if (freshNativeToken(token)) return token;", source)
        self.assertIn("GP_ROUTE_CHALLENGE_V1 attempt=%llu", source)

    def test_no_generated_deadline_source(self):
        prepare = (ROOT / "tools/grand_prix/prepare_route_runtime.py").read_text(encoding="utf-8")
        self.assertNotIn("grand_prix_route_deadline.cpp", prepare)
        self.assertNotIn("route_windows_epoch", prepare)
        makefile = (ROOT / "controllers/grand_prix_route_flight/Makefile").read_text(encoding="utf-8")
        self.assertIn("GP_DEADLINE_SOURCE = ../grand_prix_u_flight/grand_prix_u_deadline.cpp", makefile)
        self.assertIn("ifeq ($(OS),Windows_NT)\nGP_EXTRA_CFLAGS += -DWEBEEBLOCKS_GP_ROUTE_WINDOWS_CNG\nDYNAMIC_LIBRARIES += -lbcrypt\nendif", makefile)
        for profile in ("grand_prix_u_flight", "grand_prix_route_publisher_probe"):
            other = (ROOT / "controllers" / profile / "Makefile").read_text(encoding="utf-8")
            self.assertNotIn("WEBEEBLOCKS_GP_ROUTE_WINDOWS_CNG", other)


if __name__ == "__main__":
    unittest.main()
