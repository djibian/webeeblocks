"""Bounded graphical diagnostic for the existing Firefox classroom witness.

Read the private Xvfb screen mmap without querying the renderer, issuing
controller commands or taking screenshots through the simulator. Changed RGB
samples describe visible image updates, not GL swap counts or measured FPS.
"""
import ctypes as C
import hashlib
import json
import mmap
from pathlib import Path
import struct
import threading
import time

from firefox_project_dialog_driver import Attributes, XDriver

# On the actual 1280x900 full-screen Vol libre view, the drone at rest is
# around y=688 (verified in the original XWD pair). The original center crop
# ended at y=675 and missed the drone on the ground. Keep the same pixel area,
# shift it down, and exclude the top-left sensor overlay region.
SAMPLE_CROP = (320, 360, 640, 450)


def screen_layout(buffer):
    # XWD stores its header and color entries in network order. The pinned
    # Xvfb screen is 1280x900x24 with 32-bit, little-endian TrueColor pixels.
    h = struct.unpack_from('>25I', buffer)
    header, version, fmt, depth, width, height = h[:6]
    if (version, fmt, depth, width, height) != (7, 2, 24, 1280, 900):
        raise RuntimeError(f'unexpected Xvfb screen format: {h[:6]}')
    if (h[6], h[7], h[11], h[14], h[15], h[16]) != (0, 0, 32, 0xff0000, 0xff00, 0xff):
        raise RuntimeError('unexpected Xvfb RGB layout')
    stride, colors = h[12], h[19]
    offset = header + colors * 12
    if header < 100 or stride < width * 4 or len(buffer) < offset + stride * height:
        raise RuntimeError('incomplete Xvfb framebuffer')
    return offset, stride, width, height


def central_digest(buffer, layout):
    offset, stride, width, height = layout
    x, y, crop_width, crop_height = SAMPLE_CROP
    if x + crop_width > width or y + crop_height > height:
        raise RuntimeError('framebuffer crop outside screen')
    digest = hashlib.sha256()
    for row in range(y, y + crop_height):
        start = offset + row * stride + x * 4
        rgbx = buffer[start:start + crop_width * 4]
        for channel in range(3):
            digest.update(rgbx[channel::4])
    return digest.hexdigest()


class ScreenObservation:
    def __init__(self, path, output):
        self.path, self.output = Path(path), Path(output)
        self.stop = threading.Event()
        self.thread = None
        self.error = None

    def start(self):
        if self.thread is not None:
            raise RuntimeError('screen sampling already started')
        self.thread = threading.Thread(target=self._sample, daemon=True)
        self.thread.start()

    def _sample(self):
        try:
            with self.path.open('rb') as source, mmap.mmap(source.fileno(), 0, access=mmap.ACCESS_READ) as screen:
                layout = screen_layout(screen)
                with (self.output / 'render-frames.jsonl').open('w', encoding='utf-8') as journal:
                    while not self.stop.is_set():
                        start = time.monotonic_ns()
                        digest = central_digest(screen, layout)
                        end = time.monotonic_ns()
                        journal.write(json.dumps({'start_ns': start, 'end_ns': end, 'rgb_sha256': digest}) + '\n')
                        self.stop.wait(max(0, 1 / 60 - (time.monotonic_ns() - start) / 1e9))
        except Exception as error:
            self.error = error

    def picture(self, label):
        # Record actual composited screen bytes for later visual inspection,
        # not a synthetic rendering or the declared FPS setting.
        data = self.path.read_bytes()
        screen_layout(data)
        (self.output / f'render-{label}.xwd').write_bytes(data)

    def finish(self):
        if self.thread is None:
            return
        self.stop.set()
        self.thread.join(timeout=3)
        if self.thread.is_alive():
            raise RuntimeError('screen sampler failed to retire')
        if self.error is not None:
            raise RuntimeError('screen sampler failed') from self.error


def mapped_view(world_stem):
    """Observe the native top-level geometry without sending X11 input."""
    driver = XDriver()
    driver.bind(driver.x, 'XCloseDisplay', C.c_int, C.c_void_p)
    try:
        records = []
        for xid, titles, wm_class in driver.mapped_titles():
            a = Attributes()
            if driver._volatile_window_query(xid, lambda: driver.x.XGetWindowAttributes(
                    driver.display, xid, C.byref(a))) and a.map_state == 2:
                records.append({'xid': xid, 'titles': titles, 'class': wm_class,
                                'geometry': [a.x, a.y, a.width, a.height]})
        matching = [r for r in records if any(world_stem in t and 'Webots R2025a' in t for t in r['titles'])]
        if len(matching) != 1:
            raise RuntimeError(f'active native window not uniquely observed: {records}')
        return {'window': matching[0], 'mapped': records, 'host_ns': time.monotonic_ns()}
    finally:
        driver.x.XCloseDisplay(driver.display)
