"""The audio bridge: one loopback capture -> N independent sinks."""
from __future__ import annotations

import math
import threading
import time

import numpy as np

from . import devices
from .config import BridgeConfig, SinkConfig
from .dsp import Delay, Eq, VarRate, db_to_gain, route, soft_clip
from .ring import RingBuffer

CLICK_MS = 6.0
CLICK_HZ = 2000.0


class Sink(threading.Thread):
    """One output device: own ring buffer, own drift controller, own DSP."""

    Kp = 0.08
    Ki = 0.005
    DEADBAND = 0.05

    def __init__(self, index: int, ring: RingBuffer, cfg: SinkConfig,
                 sr: int, block: int, buffer_ms: float, max_drift_pct: float):
        super().__init__(name=f"sink{index}", daemon=True)
        self.index = index
        self.ring = ring
        self.sr = sr
        self.block = block
        self.buffer_ms = buffer_ms
        self.max_drift = max_drift_pct / 100.0
        self._cfg = cfg
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._reopen = threading.Event()

        self.eq = Eq(2, sr)
        self.delay = Delay(2, sr, max_ms=1000.0)
        self.vr = VarRate(2)
        self._integ = 0.0
        self._fill_ema = None
        self._open_device_id = ""
        self._mix_cur = None
        self._click_at = 0.0
        self._click_done = True

        self.state = {
            "connected": False,
            "fill_ms": 0.0,
            "ratio_ppm": 0.0,
            "underruns": 0,
            "frames": 0,
            "skips": 0,
            "skipped_ms": 0.0,
            "peak": 0.0,
            "error": "",
            "restarts": 0,
        }

    # -- control ---------------------------------------------------------
    @property
    def cfg(self) -> SinkConfig:
        with self._lock:
            return self._cfg

    def set_config(self, cfg: SinkConfig) -> None:
        with self._lock:
            self._cfg = cfg
        # Compare against the device actually open right now -- the config
        # object is mutated in place by the UI, so its own "previous" value
        # is useless for this decision.
        if cfg.device_id != self._open_device_id:
            self._reopen.set()

    def arm_click(self, delay_s: float = 0.05) -> None:
        self._click_at = time.perf_counter() + delay_s
        self._click_done = False

    def stop(self) -> None:
        self._stop.set()

    # -- thread ----------------------------------------------------------
    def run(self) -> None:
        devices.com_init()
        try:
            while not self._stop.is_set():
                cfg = self.cfg
                if not cfg.device_id:
                    self.state["connected"] = False
                    time.sleep(0.1)
                    continue
                try:
                    self._session(cfg)
                except Exception as exc:                    # device gone / BT drop
                    self.state["connected"] = False
                    self.state["error"] = str(exc)
                    self._reopen.clear()
                    if not self._stop.is_set():
                        time.sleep(0.7)
        finally:
            devices.com_uninit()

    def _session(self, cfg: SinkConfig) -> None:
        self._reopen.clear()
        self.vr.reset()
        self.eq.reset()
        self._integ = 0.0
        self._fill_ema = None
        with devices.open_player(cfg.device_id, self.sr, self.buffer_ms) as player:
            self.state["connected"] = True
            self.state["restarts"] += 1
            self.state["error"] = ""
            self._open_device_id = cfg.device_id
            # Pre-fill the device queue with silence.  A fresh WASAPI stream
            # accepts a whole buffer immediately, which would otherwise suck
            # the ring dry during the first 100 ms.
            prefill = max(1, int(self.sr * self.buffer_ms / 1000.0))
            player.play(np.zeros((prefill, 2), dtype=np.float32))
            self._prime()
            self._align()
            while not self._stop.is_set() and not self._reopen.is_set():
                self._step(player, self.cfg)

    def _align(self, timeout: float = 2.5) -> None:
        """Start from exactly the target fill level.

        Excess (piled up while the device was opening) is dropped; a
        deficit is waited out, because correcting it with the ±0.6 %
        pitch budget would take minutes.
        """
        target = max(240.0, self.cfg.target_ms * self.sr / 1000.0)
        for _ in range(6):
            excess = self.ring.available - target
            if excess <= self.sr * 0.004:
                break
            self.ring.read(int(excess))
        deadline = time.perf_counter() + timeout
        while (self.ring.available < target * 0.95
               and time.perf_counter() < deadline
               and not self._stop.is_set()):
            time.sleep(0.01)
        self._fill_ema = None
        self._integ = 0.0

    def _prime(self, timeout_s: float = 3.0) -> None:
        need = self.cfg.target_ms * self.sr / 1000.0
        deadline = time.perf_counter() + timeout_s
        while not self._stop.is_set():
            if self.ring.available >= need:
                return
            if time.perf_counter() > deadline:
                return
            time.sleep(0.01)

    def _mix(self, x: np.ndarray, cfg: SinkConfig) -> np.ndarray:
        """Turn the captured stereo block into this speaker's signal.

        Matrix mode (use_matrix) is what the room layout drives: one
        L/R coefficient pair per speaker.  Because the coefficients can
        move while audio plays (an orbiting source), they are ramped
        instead of switched, which keeps the pan glide click-free.
        """
        if not cfg.use_matrix:
            return route(x, cfg.source)
        target = np.array([cfg.mix_l, cfg.mix_r], dtype=np.float32)
        if self._mix_cur is None:
            self._mix_cur = target.copy()
        else:
            self._mix_cur += (target - self._mix_cur) * 0.08
            if np.allclose(self._mix_cur, target, atol=1e-4):
                self._mix_cur = target.copy()
        m = x[:, :1] * self._mix_cur[0] + x[:, 1:2] * self._mix_cur[1]
        return np.repeat(m, 2, axis=1)

    def _step(self, player, cfg: SinkConfig) -> None:
        block = self.block
        sr = self.sr
        dt = block / sr
        target = max(240.0, cfg.target_ms * sr / 1000.0)
        limit = max(0.0005, self.max_drift)

        fill = float(self.ring.available)

        # A big backlog (late start, device re-plug) is dropped outright:
        # pitch-bending it away at 0.6 %/s would take a minute.
        if fill > target + 0.100 * sr:
            dropped = int(fill - target)
            self.ring.read(dropped)
            self.state["skips"] += 1
            self.state["skipped_ms"] += dropped * 1000.0 / sr
            self._fill_ema = target
            self._integ = 0.0
            fill = float(self.ring.available)

        # smoothed fill -> the raw value jitters by a whole block
        if self._fill_ema is None:
            self._fill_ema = fill
        self._fill_ema += (1.0 - math.exp(-dt / 0.75)) * (fill - self._fill_ema)

        # dead band: inside it the controller stays silent, so tiny scheduling
        # jitter never turns into audible pitch movement
        err = (self._fill_ema - target) / target
        if abs(err) < self.DEADBAND:
            err = 0.0
        else:
            err -= math.copysign(self.DEADBAND, err)

        integ_max = max(0.05, 0.9 * limit / self.Ki)
        self._integ = float(np.clip(self._integ + err * dt, -integ_max, integ_max))
        ratio = 1.0 + self.Kp * err + self.Ki * self._integ
        ratio = float(np.clip(ratio, 1.0 - limit, 1.0 + limit))

        need = self.vr.needed(block, ratio)
        if need > 0:
            got = self.ring.read(need)
            if got.shape[0] < need:
                self.state["underruns"] += 1
                pad = np.zeros((need - got.shape[0], 2), dtype=np.float32)
                got = np.vstack((got, pad))
            self.vr.feed(got)

        out = self.vr.produce(block, ratio)
        if out is None:                                    # should not happen
            self._integ = 0.0
            out = np.zeros((block, 2), dtype=np.float32)
            self.state["underruns"] += 1
        else:
            out = self._mix(out, cfg)
            if cfg.invert:
                out = -out
            self.eq.update(cfg.hpf_hz, cfg.low_db, cfg.low_hz,
                           cfg.mid_db, cfg.mid_hz, cfg.mid_q,
                           cfg.high_db, cfg.high_hz)
            out = self.eq.process(out)
            g = db_to_gain(cfg.gain_db + cfg.trim_db)
            if g != 1.0:
                out = out * g
            self.delay.set_ms(cfg.delay_ms)
            out = self.delay.process(out)

        if cfg.mute:
            out = np.zeros_like(out)

        if not self._click_done and time.perf_counter() >= self._click_at:
            self._click_done = True
            n = min(int(self.sr * CLICK_MS / 1000.0), len(out))
            burst = (0.6 * np.sin(2 * np.pi * CLICK_HZ * np.arange(n) / self.sr)
                     * np.hanning(n)).astype(np.float32)
            out[:n, 0] += burst
            out[:n, 1] += burst

        out = soft_clip(out)
        player.play(out)

        self.state["fill_ms"] = (self._fill_ema or fill) * 1000.0 / self.sr
        self.state["ratio_ppm"] = (ratio - 1.0) * 1e6
        self.state["frames"] += block
        self.state["peak"] = float(np.max(np.abs(out))) if out.size else 0.0


class Bridge:
    def __init__(self, cfg: BridgeConfig):
        self.cfg = cfg
        self.sr = int(cfg.sample_rate)
        self.block = int(cfg.block_frames)
        pct = float(getattr(cfg, "volume_pct", 100))
        self._out_gain = 0.0 if pct <= 0 else (pct / 100.0) ** 2.0
        self._prepare_bands()
        cap = self.sr * 3
        self.rings = [RingBuffer(2, cap) for _ in cfg.sinks]
        self.sinks = [
            Sink(i, self.rings[i], cfg.sinks[i], self.sr, self.block,
                 cfg.sink_buffer_ms, cfg.max_drift_pct)
            for i in range(len(cfg.sinks))
        ]
        self._stop = threading.Event()
        self._capture_thread: threading.Thread | None = None
        self._running = False
        self._calibrated = False
        self._orig_volume = None
        self._cap_gain = 1.0
        self.cap_state = {
            "connected": False, "frames": 0, "peak": 0.0,
            "error": "", "restarts": 0, "device": cfg.tap_device_name,
            "trim_db": 0.0,
            # three-band level in dB, for the main-screen meter
            "bands": [-90.0, -90.0, -90.0],
            "spectrum": [-90.0] * 64,
        }

    # -- spectrum --------------------------------------------------------
    SPECTRUM_BINS = 64

    def _prepare_bands(self) -> None:
        """Window and bin ranges for the three bands and the 64-bin spectrum."""
        n = int(self.block)
        self._band_window = np.hanning(n).astype(np.float32)
        freqs = np.fft.rfftfreq(n, 1.0 / self.sr)
        edges = ((20.0, 250.0), (250.0, 2000.0), (2000.0, 16000.0))
        self._band_slices = []
        for lo, hi in edges:
            idx = np.flatnonzero((freqs >= lo) & (freqs < hi))
            if idx.size == 0:
                idx = np.array([1])
            self._band_slices.append((int(idx[0]), int(idx[-1]) + 1))
        # scale so a full-scale sine in that band lands near 0 dB
        self._band_scale = 4.0 / (n * n)
        self._bands = [-90.0, -90.0, -90.0]

        # log-spaced slices for the waterfall: equal musical width per row
        log_edges = np.geomspace(40.0, 16000.0, self.SPECTRUM_BINS + 1)
        idx = np.searchsorted(freqs, log_edges)
        self._spec_slices = []
        for i in range(self.SPECTRUM_BINS):
            lo = int(idx[i])
            hi = max(lo + 1, int(idx[i + 1]))
            hi = min(hi, freqs.size)
            self._spec_slices.append((lo, hi))
        self._spec = [-90.0] * self.SPECTRUM_BINS
        if hasattr(self, "cap_state"):
            self.cap_state["spectrum"] = list(self._spec)

    def _update_bands(self, data: np.ndarray) -> None:
        mono = data.mean(axis=1)
        power = np.abs(np.fft.rfft(mono * self._band_window)) ** 2
        for i, (lo, hi) in enumerate(self._band_slices):
            val = float(power[lo:hi].mean()) * self._band_scale
            db = 10.0 * float(np.log10(val + 1e-12))
            # fast attack, slow release -- reads as a meter rather than noise
            prev = self._bands[i]
            self._bands[i] = db if db > prev else prev + (db - prev) * 0.18
        self.cap_state["bands"] = [round(v, 1) for v in self._bands]

        for i, (lo, hi) in enumerate(self._spec_slices):
            val = float(power[lo:hi].mean()) * self._band_scale
            db = 10.0 * float(np.log10(val + 1e-12))
            prev = self._spec[i]
            self._spec[i] = db if db > prev else prev + (db - prev) * 0.35
        self.cap_state["spectrum"] = [round(v, 1) for v in self._spec]

    # -- lifecycle -------------------------------------------------------
    @property
    def running(self) -> bool:
        return self._running

    def start(self) -> None:
        if self._running:
            return
        self._stop.clear()
        for r in self.rings:
            r.clear()
        self._running = True
        if (self.cfg.tap_device_id and self.cfg.tap_volume_lock
                and self._orig_volume is None):
            # opt-in only: pinning gives a repeatable capture level, but it
            # also makes the system volume keys do nothing
            self._orig_volume = devices.get_volume(self.cfg.tap_device_id)
            devices.set_volume(self.cfg.tap_device_id, 1.0)
        self._calibrated = True
        self._cap_gain = db_to_gain(self.cfg.tap_trim_db) if self.cfg.tap_trim_db else 1.0
        self.cap_state["trim_db"] = self.cfg.tap_trim_db
        for s in self.sinks:
            s.stop()
        self.sinks = [
            Sink(i, self.rings[i], self.cfg.sinks[i], self.sr, self.block,
                 self.cfg.sink_buffer_ms, self.cfg.max_drift_pct)
            for i in range(len(self.cfg.sinks))
        ]
        for s in self.sinks:
            s.start()
        self._capture_thread = threading.Thread(target=self._capture_run,
                                                name="capture", daemon=True)
        self._capture_thread.start()

    def stop(self) -> None:
        self._stop.set()
        for s in self.sinks:
            s.stop()
        if self._capture_thread is not None:
            self._capture_thread.join(timeout=2.0)
            self._capture_thread = None
        if self._orig_volume is not None and self.cfg.tap_device_id:
            devices.set_volume(self.cfg.tap_device_id, self._orig_volume)
            self._orig_volume = None
        self._running = False

    def apply(self, cfg: BridgeConfig) -> None:
        """Live-update everything except sample rate / block size / sink count."""
        restart = (int(cfg.sample_rate) != self.sr
                   or int(cfg.block_frames) != self.block
                   or len(cfg.sinks) != len(self.sinks))
        self.cfg = cfg
        if restart:
            was = self._running
            self.stop()
            self.sr = int(cfg.sample_rate)
            self.block = int(cfg.block_frames)
            pct = float(getattr(cfg, "volume_pct", 100))
            self._out_gain = 0.0 if pct <= 0 else (pct / 100.0) ** 2.0
            self._prepare_bands()
            cap = self.sr * 3
            self.rings = [RingBuffer(2, cap) for _ in cfg.sinks]
            self.sinks = [
                Sink(i, self.rings[i], cfg.sinks[i], self.sr, self.block,
                     cfg.sink_buffer_ms, cfg.max_drift_pct)
                for i in range(len(cfg.sinks))
            ]
            if was:
                self.start()
            return

        self.cap_state["device"] = cfg.tap_device_name
        self._cap_gain = db_to_gain(cfg.tap_trim_db) if cfg.tap_trim_db else 1.0
        self.cap_state["trim_db"] = cfg.tap_trim_db
        for i, s in enumerate(self.sinks):
            s.buffer_ms = cfg.sink_buffer_ms
            s.max_drift = cfg.max_drift_pct / 100.0
            s.set_config(cfg.sinks[i])
        if cfg.tap_device_id != self._tap_id:
            self._restart_capture()

    _tap_id = ""

    def _restart_capture(self) -> None:
        if self._capture_thread is not None:
            self._stop.set()
            self._capture_thread.join(timeout=1.0)
            self._stop.clear()
        self._capture_thread = threading.Thread(target=self._capture_run,
                                                name="capture", daemon=True)
        self._capture_thread.start()

    # -- capture ---------------------------------------------------------
    def _capture_run(self) -> None:
        devices.com_init()
        self._tap_id = self.cfg.tap_device_id
        try:
            while not self._stop.is_set():
                if not self._tap_id:
                    self.cap_state["connected"] = False
                    time.sleep(0.1)
                    continue
                try:
                    with devices.open_loopback(self._tap_id, self.sr,
                                               self.cfg.capture_buffer_ms) as rec:
                        self.cap_state["connected"] = True
                        self.cap_state["restarts"] += 1
                        self.cap_state["error"] = ""
                        self._pump(rec)
                except Exception as exc:
                    self.cap_state["connected"] = False
                    self.cap_state["error"] = str(exc)
                    if not self._stop.is_set():
                        time.sleep(0.7)
        finally:
            devices.com_uninit()

    def set_volume_pct(self, pct: float) -> None:
        """App volume: a plain gain on the samples we hand to the speakers.

        The endpoint volume cannot be used for this: on some drivers (measured
        on Realtek) the loopback tap sits *before* the volume stage, so moving
        it does nothing to what the app passes through.
        """
        pct = max(0.0, min(100.0, float(pct)))
        self._out_gain = 0.0 if pct <= 0 else (pct / 100.0) ** 2.0
        self.cap_state["volume_pct"] = pct

    def _pump(self, rec) -> None:
        while not self._stop.is_set():
            data = rec.record(numframes=self.block)
            if data is None or len(data) == 0:
                continue
            if data.ndim == 1:
                data = data[:, None]
            if data.shape[1] == 1:
                data = np.repeat(data, 2, axis=1)
            elif data.shape[1] > 2:
                data = data[:, :2]
            data = np.ascontiguousarray(data, dtype=np.float32)
            if self._cap_gain != 1.0:
                data = data * self._cap_gain
            gain = getattr(self, "_out_gain", 1.0)
            if gain != 1.0:
                data = data * gain
            for r in self.rings:
                r.write(data)
            self.cap_state["frames"] += len(data)
            self.cap_state["peak"] = float(np.max(np.abs(data)))
            try:
                self._update_bands(data)
            except Exception:
                pass

    # -- misc ------------------------------------------------------------
    def fire_click(self) -> None:
        for s in self.sinks:
            s.arm_click(0.05)

    def stats(self) -> dict:
        return {
            "running": self._running,
            "capture": dict(self.cap_state),
            "sinks": [
                {"device": s.cfg.device_name, **s.state} for s in self.sinks
            ],
        }
