"""Real-time Windows WASAPI Loopback audio capture and CAVA-style 18-band FFT analyzer."""
from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass, field

import numpy as np

from server.led_map import CAVA_BANDS


@dataclass
class AudioState:
    bands: list[float] = field(default_factory=lambda: [0.0] * CAVA_BANDS)
    bass: float = 0.0
    mid: float = 0.0
    treble: float = 0.0
    peak: float = 0.0
    beat_pulse: float = 0.0
    active: bool = False
    device_name: str = "None"
    error: str = ""


class AudioAnalyzer:
    """Computes balanced CAVA-like 18-band FFT spectrum with gravity fall and noise gate."""

    def __init__(self, sample_rate: int = 48000, fft_size: int = 2048) -> None:
        self.sample_rate = sample_rate
        self.fft_size = fft_size
        self._window = np.hanning(fft_size).astype(np.float32)
        self._band_bins = self._build_log_bands(sample_rate, fft_size, CAVA_BANDS)
        self._agc_peak = 0.04
        self._band_peaks = np.full(CAVA_BANDS, 0.03, dtype=np.float32)
        self._bass_avg = 0.05
        self._smooth_bands = np.zeros(CAVA_BANDS, dtype=np.float32)
        self._cava_bars = np.zeros(CAVA_BANDS, dtype=np.float32)
        self._fall_vel = np.zeros(CAVA_BANDS, dtype=np.float32)
        self._beat_pulse = 0.0
        self.gain = 1.0
        self._state = AudioState()
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @staticmethod
    def _build_log_bands(sr: int, n_fft: int, num_bands: int) -> list[tuple[int, int]]:
        freqs = np.fft.rfftfreq(n_fft, d=1.0 / sr)
        edges = np.geomspace(45.0, min(14000.0, sr * 0.45), num_bands + 1)
        bins: list[tuple[int, int]] = []
        for i in range(num_bands):
            lo = int(np.searchsorted(freqs, edges[i], side="left"))
            hi = int(np.searchsorted(freqs, edges[i + 1], side="right"))
            if hi <= lo:
                hi = lo + 1
            bins.append((max(1, lo), min(len(freqs), hi)))
        return bins

    def process_pcm(self, mono_samples: np.ndarray, dt: float = 0.02) -> AudioState:
        """Process a 1D float32 mono chunk and update balanced CAVA bars."""
        if len(mono_samples) < self.fft_size:
            padded = np.zeros(self.fft_size, dtype=np.float32)
            padded[-len(mono_samples):] = mono_samples
            chunk = padded
        else:
            chunk = mono_samples[-self.fft_size:].astype(np.float32, copy=False)

        rms = float(np.sqrt(np.mean(chunk * chunk)))
        if rms < 6e-5:
            # Silence: CAVA gravity drops bars cleanly to 0.0
            self._fall_vel += dt * 8.0
            self._cava_bars = np.maximum(0.0, self._cava_bars - self._fall_vel * dt)
            self._cava_bars[self._cava_bars < 0.04] = 0.0
            self._smooth_bands[:] = self._cava_bars
            self._beat_pulse *= math.exp(-dt * 10.0)
            self._agc_peak = max(0.02, self._agc_peak * 0.996)
            self._band_peaks = np.maximum(0.015, self._band_peaks * 0.996)
            return self._snapshot(bass=0.0, mid=0.0, treble=0.0, peak=float(np.max(self._cava_bars)))

        spec = np.abs(np.fft.rfft(chunk * self._window)) / (self.fft_size * 0.25)
        raw = np.zeros(CAVA_BANDS, dtype=np.float32)
        for i, (lo, hi) in enumerate(self._band_bins):
            seg = spec[lo:hi]
            # Integrated band energy (CAVA-style: avoids diluting high bands that span many FFT bins)
            band_energy = float(np.sqrt(np.sum(seg * seg)))
            tilt = 0.75 + (i / CAVA_BANDS) * 1.4
            raw[i] = band_energy * tilt

        # Hybrid AGC: blend per-band peak with global peak so mids/highs aren't crushed by sub-bass
        frame_max = float(np.max(raw))
        if frame_max > self._agc_peak:
            self._agc_peak = 0.55 * self._agc_peak + 0.45 * frame_max
        else:
            self._agc_peak = max(0.015, self._agc_peak * 0.993)

        up_peak = raw > self._band_peaks
        self._band_peaks[up_peak] = 0.45 * self._band_peaks[up_peak] + 0.55 * raw[up_peak]
        self._band_peaks[~up_peak] = np.maximum(0.012, self._band_peaks[~up_peak] * 0.994)

        # Blend 72% per-band reference + 28% global reference to preserve musical dynamics without bass dominance
        denom = 0.72 * self._band_peaks + 0.28 * self._agc_peak
        denom = np.maximum(denom, 0.012)

        # Gentle power curve gives crisp CAVA bar height dynamics across all 6 keyboard rows
        ratio = np.clip((raw / denom) * self.gain, 0.0, 1.5)
        target = np.clip(np.power(ratio, 0.85), 0.0, 1.0)

        # Light spatial smoothing + strict noise gate so quiet bands go completely black
        padded_t = np.pad(target, (1, 1), mode="edge")
        target = 0.14 * padded_t[:-2] + 0.72 * padded_t[1:-1] + 0.14 * padded_t[2:]
        target[target < 0.08] = 0.0

        # CAVA gravity physics
        rising = target >= self._cava_bars
        self._cava_bars[rising] = 0.18 * self._cava_bars[rising] + 0.82 * target[rising]
        self._fall_vel[rising] = 0.0

        falling = ~rising
        self._fall_vel[falling] += dt * 7.5
        step_down = self._cava_bars[falling] - self._fall_vel[falling] * dt
        self._cava_bars[falling] = np.maximum(target[falling], step_down)
        self._cava_bars[self._cava_bars < 0.06] = 0.0
        self._smooth_bands[:] = self._cava_bars

        bass = float(np.mean(self._cava_bars[:5]))
        mid = float(np.mean(self._cava_bars[5:12]))
        treble = float(np.mean(self._cava_bars[12:]))
        peak = float(np.max(self._cava_bars))

        self._bass_avg = 0.90 * self._bass_avg + 0.10 * bass
        if bass > self._bass_avg * 1.28 and bass > 0.18:
            self._beat_pulse = min(1.0, max(self._beat_pulse, (bass - self._bass_avg) * 2.4 + 0.35))
        else:
            self._beat_pulse *= math.exp(-dt * 9.0)

        return self._snapshot(bass=bass, mid=mid, treble=treble, peak=peak)

    def _snapshot(self, bass: float, mid: float, treble: float, peak: float) -> AudioState:
        with self._lock:
            self._state.bands = [round(float(x), 4) for x in self._smooth_bands]
            self._state.bass = round(bass, 4)
            self._state.mid = round(mid, 4)
            self._state.treble = round(treble, 4)
            self._state.peak = round(peak, 4)
            self._state.beat_pulse = round(float(self._beat_pulse), 4)
            return AudioState(
                bands=list(self._state.bands),
                bass=self._state.bass,
                mid=self._state.mid,
                treble=self._state.treble,
                peak=self._state.peak,
                beat_pulse=self._state.beat_pulse,
                active=self._state.active,
                device_name=self._state.device_name,
                error=self._state.error,
            )

    def get_state(self) -> AudioState:
        with self._lock:
            return AudioState(
                bands=list(self._state.bands),
                bass=self._state.bass,
                mid=self._state.mid,
                treble=self._state.treble,
                peak=self._state.peak,
                beat_pulse=self._state.beat_pulse,
                active=self._state.active,
                device_name=self._state.device_name,
                error=self._state.error,
            )

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run_loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=1.5)

    def _run_loop(self) -> None:
        try:
            import pyaudiowpatch as pyaudio
        except Exception as exc:
            with self._lock:
                self._state.error = f"pyaudiowpatch unavailable: {exc}"
                self._state.active = False
            return

        while not self._stop.is_set():
            pa = pyaudio.PyAudio()
            stream = None
            try:
                wasapi_info = pa.get_host_api_info_by_type(pyaudio.paWASAPI)
                default_out = pa.get_device_info_by_index(wasapi_info["defaultOutputDevice"])
                loopback = None
                if not default_out.get("isLoopbackDevice", False):
                    for dev in pa.get_loopback_device_info_generator():
                        if default_out["name"] in dev["name"]:
                            loopback = dev
                            break
                else:
                    loopback = default_out

                if loopback is None:
                    raise RuntimeError("No WASAPI loopback output device found")

                sr = int(loopback["defaultSampleRate"])
                ch = max(1, int(loopback["maxInputChannels"]))
                if sr != self.sample_rate:
                    self.sample_rate = sr
                    self._band_bins = self._build_log_bands(sr, self.fft_size, CAVA_BANDS)

                with self._lock:
                    self._state.device_name = str(loopback["name"])
                    self._state.active = True
                    self._state.error = ""

                frames_per_buf = 1024
                ring = np.zeros(self.fft_size, dtype=np.float32)
                stream = pa.open(
                    format=pyaudio.paFloat32,
                    channels=ch,
                    rate=sr,
                    frames_per_buffer=frames_per_buf,
                    input=True,
                    input_device_index=int(loopback["index"]),
                )
                last_t = time.monotonic()
                while not self._stop.is_set():
                    raw = stream.read(frames_per_buf, exception_on_overflow=False)
                    arr = np.frombuffer(raw, dtype=np.float32)
                    if ch > 1:
                        arr = arr.reshape(-1, ch).mean(axis=1)
                    n = len(arr)
                    if n >= self.fft_size:
                        ring[:] = arr[-self.fft_size:]
                    else:
                        ring = np.roll(ring, -n)
                        ring[-n:] = arr
                    now = time.monotonic()
                    self.process_pcm(ring, dt=max(0.005, now - last_t))
                    last_t = now
            except Exception as exc:
                with self._lock:
                    self._state.active = False
                    self._state.error = str(exc)
                time.sleep(1.5)
            finally:
                try:
                    if stream is not None:
                        stream.stop_stream()
                        stream.close()
                except Exception:
                    pass
                pa.terminate()
