#!/usr/bin/env python3
"""CI-only entrypoint: delegate to unchanged real route evaluator."""
import os
from pathlib import Path
import sys
import tempfile
import unittest


def quit_supervisor(base, request, ack, token):
    class QuitSupervisor(base):
        def step(self, duration):
            if not request.exists():
                return super().step(duration)
            if (duration != 8 or request.read_text() != token + '\n'
                    or ack.exists()):
                raise RuntimeError('invalid or duplicate experimental quit')
            with ack.open('x') as out:
                out.write(token + '\n')
                out.flush()
                os.fsync(out.fileno())
            print('GP_ROUTE_EXPERIMENT_SUPERVISOR_QUIT', flush=True)
            self.simulationQuit(0)
            return -1
    return QuitSupervisor


def main():
    args = sys.argv[1:]
    if len(args) != 1:
        raise RuntimeError('evaluator requires one canonical host course identifier')
    sys.path.insert(0, os.environ['GP_ROUTE_EVALUATOR_SOURCE'])
    from controller import Supervisor
    from tools.grand_prix.evaluator_publisher_v2 import serve_native
    request = Path(os.environ['WBB_EXPERIMENT_QUIT_REQUEST'])
    ack = Path(os.environ['WBB_EXPERIMENT_QUIT_ACK'])
    token = os.environ['WBB_EXPERIMENT_QUIT_TOKEN']
    if (len(token) != 32 or any(ch not in '0123456789abcdef' for ch in token)
            or not request.is_absolute() or ack.parent != request.parent
            or request.exists() or ack.exists()):
        raise RuntimeError('invalid private experiment paths or token')
    serve_native(quit_supervisor(Supervisor, request, ack, token)(), args[0])


class QuitProbeContract(unittest.TestCase):
    def test_native_step_preserved_until_exact_single_request(self):
        class Fake:
            def __init__(self):
                self.calls = []
            def step(self, duration):
                self.calls.append(('step', duration))
                return 0
            def simulationQuit(self, code):
                self.calls.append(('quit', code))
        with tempfile.TemporaryDirectory() as tmp:
            request, ack = Path(tmp)/'request', Path(tmp)/'ack'
            token = '1'*32
            robot = quit_supervisor(Fake, request, ack, token)()
            self.assertEqual(robot.step(8), 0)
            self.assertFalse(ack.exists())
            request.write_text('wrong\n')
            with self.assertRaises(RuntimeError):
                robot.step(8)
            request.write_text(token + '\n')
            with self.assertRaises(RuntimeError):
                robot.step(32)
            self.assertEqual(robot.calls, [('step', 8)])
            self.assertEqual(robot.step(8), -1)
            self.assertEqual(ack.read_text(), token + '\n')
            self.assertEqual(robot.calls, [('step', 8), ('quit', 0)])
            with self.assertRaises(RuntimeError):
                robot.step(8)
            self.assertEqual(robot.calls, [('step', 8), ('quit', 0)])


if __name__ == '__main__':
    if sys.argv[1:] == ['--self-test']:
        unittest.main(argv=[sys.argv[0]])
    else:
        main()
