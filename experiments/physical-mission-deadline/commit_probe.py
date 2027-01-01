"""Reproduce independent R1/R2 at real transaction boundaries, with fake radio."""
from contextlib import contextmanager, redirect_stderr
from io import StringIO
from pathlib import Path
import socket
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "tools/ci"), str(ROOT / "tools/physical")]
from caller_lifetime import CallerLifetime
from physical_execution_domain import PhysicalExecutionDomain, FLYING, INACTIVE
import test_physical_setpoint_hl_transport as motion
import test_physical_controlled_landing_transport as land
import test_physical_abort_landing as recovery
import test_physical_takeoff_transport as takeoff
import test_physical_color_led_transport as color
from probe import Clock


@contextmanager
def attempt():
    host, peer = socket.socketpair()
    reader = host.makefile("r")
    clock = Clock()
    lifetime = CallerLifetime(reader, max_message_bytes=8192, clock=clock)
    lifetime.begin_mission(210)
    def expire():
        clock.now = 210
        assert lifetime.close_reason == "mission deadline reached"
    try:
        yield lifetime, expire
    finally:
        peer.close()
        host.shutdown(socket.SHUT_RD)
        reader.close()
        host.close()
        lifetime._thread.join(1)
        assert not lifetime._thread.is_alive()


def veto(call):
    try:
        call()
    except RuntimeError as exc:
        assert "mission deadline reached" in str(exc), repr(exc)
    else:
        raise AssertionError("ordinary effect escaped observed expiration")


def inject_callback(cf, expire):
    original = cf.add_port_callback
    def callback(*args):
        original(*args)
        expire()
    cf.add_port_callback = callback
    return original


def bind_domain(fixture, lifetime, transport):
    # The fixture has already established the trusted global phase. Supply the
    # same guarded handle as the production root, with all other facts unchanged.
    domain = PhysicalExecutionDomain(assert_ordinary_open=lifetime.assert_open)
    fixture.domain = domain
    transport._execution = domain
    return domain


def motion_veto(position):
    with attempt() as (life, expire):
        cf = motion.FakeCrazyflie(reply_status=0)
        fixture = motion.Fixture("commit-" + position, cf)
        domain = bind_domain(fixture, life, fixture.transport)
        try:
            if position == "callback":
                inject_callback(cf, expire)
            else:
                # The last epoch verification in mark_emitted can itself be
                # fallible/blocking. Inject expiry during that exact verification.
                verify = fixture.ack._verify_epoch
                def epoch(*, poison_on_change):
                    verify(poison_on_change=poison_on_change)
                    if poison_on_change:
                        expire()
                fixture.ack._verify_epoch = epoch
            veto(lambda: fixture.transport.send_turn(angle_deg=20,
                timing_policy=motion.timing.HighLevelTimingPolicy()))
            assert not cf.send_calls
            assert domain.phase == FLYING and not fixture.ack.poisoned
            assert not cf.callbacks.get(8, [])
        finally:
            fixture.close()
    print("PASS motion veto after", position, ": no packet, no lost known flight/ACK")


def takeoff_veto():
    with attempt() as (life, expire):
        fixture = takeoff.Fixture("deadline-commit")
        fixture.execution = PhysicalExecutionDomain(assert_ordinary_open=life.assert_open)
        fixture.queue_states(fixture.state())
        inject_callback(fixture.cf, expire)
        veto(takeoff.HostBoundTakeoffTransport(fixture).send_from_authorized_ast)
        assert not fixture.cf.send_calls and fixture.execution.phase == INACTIVE
        assert not fixture.ack.poisoned
    print("PASS takeoff veto at commitment: no packet, known inactive")


def landing_veto_or_reject(reject):
    with attempt() as (life, expire):
        fixture, transport = land.make_fixture("commit-land-" + str(reject),
            reply_status=17 if reject else 0)
        domain = bind_domain(fixture, life, transport)
        owner = recovery.controller_for(fixture)
        # Real production commitment method reused by both lexical ordinary
        # compositions, on the real landing and acknowledgement transports.
        transport._commit_landing = owner.commit_ordinary_landing
        land.queue_pre_land(fixture)
        try:
            if reject:
                assert not transport.send_controlled_landing().accepted
                assert owner._landing_started and len(fixture.cf.send_calls) == 1
            else:
                callback = inject_callback(fixture.cf, expire)
                veto(transport.send_controlled_landing)
                fixture.cf.add_port_callback = callback
                assert not owner._landing_started and not fixture.cf.send_calls
            assert domain.phase == FLYING and not fixture.ack.poisoned
            fixture.supervisor_reads.clear()
            fixture.cf.reply_status = 0
            land.queue_pre_land(fixture, completion=motion.state(
                is_flying=False, hl_control_active=False, hl_traj_finished=True))
            recovery.shutdown_with_causal_log(owner, fixture)
            assert len(fixture.cf.send_calls) == 1
            assert not fixture.authorization.active and not fixture.watchdog.active
            if reject:
                assert domain.phase == FLYING and "already attempted" in owner.recovery_outcome
            else:
                assert domain.phase == INACTIVE and owner.recovery_outcome.startswith("landed:")
        finally:
            fixture.close()
    print("PASS LAND", "committed/rejected -> no retry" if reject else
        "veto before commitment -> one independent recovery")


def color_veto():
    with attempt() as (life, expire):
        fixture = color.Fixture("commit-color", color.FakeCrazyflie())
        domain = bind_domain(fixture, life, fixture.transport)
        original = fixture.transport._add_header_callback
        def callback(cb, port, channel):
            original(cb, port, channel)
            if channel == 2:
                expire()
        fixture.transport._add_header_callback = callback
        try:
            veto(lambda: fixture.transport.send_color(color="red"))
            # The existing receive fence is read-only. No PARAM WRITE follows it.
            assert color.channels(fixture.cf) == [1], color.channels(fixture.cf)
            assert domain.phase == FLYING
        finally:
            fixture.close()
    print("PASS Color LED veto: read-only fence, no write")


if __name__ == "__main__":
    # Fresh process per case keeps the test fixtures' global execution/ACK state
    # independent, and avoids the two fake cflib packet factories interfering.
    case = sys.argv[1]
    if case == "motion-callback":
        motion_veto("callback")
    elif case == "motion-epoch":
        motion_veto("epoch")
    elif case == "takeoff":
        takeoff_veto()
    elif case == "land-veto":
        landing_veto_or_reject(False)
    elif case == "land-reject":
        landing_veto_or_reject(True)
    elif case == "color":
        color_veto()
    else:
        raise ValueError(case)
