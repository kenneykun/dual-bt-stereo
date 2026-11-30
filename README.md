**English** &#183; [简体中文](README.zh-CN.md)

# Dual Bluetooth Stereo

Turn two speakers into a real left/right stereo pair on Windows 10 / 11.
**Bluetooth, USB and 3.5 mm outputs can be mixed freely. One exe, no Python, no virtual audio driver.**

![Main window](docs/screenshots/main-en.png)

---

## Why this exists

Windows has **no** way to send independent audio to two output devices at once —
it does not matter whether they are Bluetooth, USB, 3.5 mm or HDMI:

- only one default playback device can be active at a time;
- the LE Audio "shared audio" feature in Win11 24H2 broadcasts **the same mix** to several
  devices — it does not split left and right;
- the Bluetooth profile itself (A2DP) has no notion of "left to A, right to B".

So every possible approach comes down to the same thing: **split left and right in software,
then push each side to a separate output endpoint**. This program does exactly that, and
exposes the parameters it uses along the way.

```
 Windows apps / browser / player
            │
            ▼
 ┌──────────────────────────┐
 │ default output = tap dev │  ← a local output (HDMI / onboard), muted
 │ (WASAPI loopback)        │     so nothing is heard locally
 └────────────┬─────────────┘
              │  48 kHz / float32 / stereo
              ▼
        ┌───────────┐
        │  splitter │  one ring buffer + drift controller per sink
        └──┬─────┬──┘
           │     │
     ┌─────▼─┐ ┌─▼─────┐
     │ left  │ │ right │   preset → polarity → EQ → gain → delay → soft clip
     └───┬───┘ └───┬───┘
         ▼         ▼
    speaker A   speaker B
```

---

## Quick start

1. Grab `DualBTStereo.exe` from **Releases** and double-click it.
   (You can also build it yourself with `build.bat`. Windows may warn about an unknown
   publisher on first run — click *More info → Run anyway*.)
2. The **setup wizard** opens on first launch: pick the tap device, pick the two speakers,
   confirm each one plays. Takes about three minutes.
3. Back in the main window, click **Set as default output** — every application's audio has
   to flow into the tap device first.
4. Click **Start**, then close the window if you like — it keeps running in the tray.

---

## First-run wizard

![Setup wizard](docs/screenshots/wizard-en.png)

Opens automatically on first launch. Six steps:

| Step | What it does |
|---|---|
| **Welcome** | Lists the prerequisites: speakers already paired, nothing else playing, one local output available |
| **Tap device** | Pick a local output (onboard / monitor HDMI); the app mutes it and captures from it |
| **Two speakers** | Choose which one is left and which is right, with a one-click swap |
| **Level check** | Plays each side (different pitch, so you can tell them apart). *Alternate* helps you balance loudness; swap if the sides are reversed |
| **Latency** | Align the two speakers by ear, with an optional automatic estimate (see below) |
| **Done** | Optionally minimise to tray on start; finishing starts the bridge |

Closing the wizard early does **not** mark setup complete — `setup_complete` stays `false`
and you'll be asked again next launch. To redo it: **Advanced → Run wizard again**.

### The tap device has to be a spare output

The app captures the system mix, and that source cannot be the endpoint it is
playing to — otherwise it feeds back into itself. So it needs an endpoint that
can be muted, captured, and is not used for playback.

If there is no spare output, two options:

| Option | Cost |
|---|---|
| **Virtual cable** (VB-Cable / VoiceMeeter / VAC) | one driver install; it is then detected as `[Virtual]` and preferred |
| **Process loopback** (no driver) | needs **Windows build 20348+**; on Win10 22H2 (19045) it returns `E_ILLEGAL_METHOD_CALL` |

> Measured here: on build 19045, activating `VAD\Process_Loopback` through
> `ActivateAudioInterfaceAsync` returns `0x8000000E`. The same call works on
> Win11 / Server 2022, so that route waits for an OS upgrade.

A virtual cable also has a practical edge: it cannot be unplugged and does not
vanish when the monitor sleeps (HDMI endpoints do).

### Installing / removing the cable from inside the app

![Virtual cable](docs/screenshots/虚拟声卡.png)

**Virtual cable** in the Advanced header opens this panel, so there is no need
to hunt for the download page:

- **Install** downloads the official package from vb-audio.com (~1 MB), **extracts the
  whole pack** (the setup needs the .inf/.cat/.sys files beside it; unpacking only the
  exe fails silently), then runs it with the vendor's `-i -h` switch; Windows prompts
  once when UAC is enabled, and runs elevated directly when UAC is off;
- **Uninstall** uses `-u -h`; one more confirmation, nothing left behind;
- once installed it appears as `CABLE Input`, tagged `[Virtual]`, and is the
  **default tap** whenever none is chosen; it is never offered as a speaker
  (a cable produces no sound)

Measured: the install takes about 5 s, and an end-to-end selftest with the cable
as the tap reports cap=OK with 0 underruns on both sinks.

Three commitments:

1. the driver is **never bundled or redistributed** -- free for personal use,
   but redistribution needs a VB-Audio licence, so the package is always
   fetched from the vendor at run time;
2. **every step is confirmed**, and the dialog says exactly what is downloaded
   and that UAC will appear;
3. **fully reversible** -- uninstalling is the button in the same panel.

Compared with a physical endpoint, the cable cannot be unplugged and does not
disappear when the monitor sleeps (HDMI endpoints do, which is the most common
way a long-running setup breaks).

### Latency calibration: manual first

![Latency calibration](docs/screenshots/wizard-en.png)

Two Bluetooth speakers rarely have the same latency, and a few tens of milliseconds of
mismatch is enough to pull the stereo image apart. The point of this step is that **you
listen and you adjust** — not that a measurement decides for you. A measurement is affected
by your reaction time, your attention and whatever the system is doing right then, and when
it lands wrong you have no way to correct it.

There are two sliders, both live while audio is playing:

| Slider | What it fixes | How to use it |
|---|---|---|
| **Visual delay** | Beat marker vs. what you hear | Hit *Single speaker*, and the marker should reach the line exactly when you hear the click. Too early → raise it; too late → lower it |
| **Left/right align** | The two speakers relative to each other | Hit *Both speakers*; they play the same click together. Misalignment sounds like a double click (flam) — drag until it collapses into one |

*Both speakers* pushes **one source into both outputs at the same instant**. There is no
"left, then right" reference here — only the phase difference between the two, which is why
listening for "two clicks becoming one" is far more reliable than reading a number.
Negative values delay A, positive ones delay B, and the slider labels it directly
("B late 30 ms").

**Automatic estimate is an optional starting point, not a required step.** It fills in both
sliders; you then fine-tune by ear. You can skip it entirely and still calibrate.

### Waveform view

![Calibration waveform](docs/screenshots/校准波形.png)

Three lanes under the calibration controls: **raw mic / band A / band B**, plus the
onsets the app detected as vertical lines. When a measurement fails there is nothing
to guess — a flat lane means that speaker was never heard:

- B shows five even bursts but A only one at the start -> the speaker's own
  microphone had its echo cancellation remove A;
- both flat -> the mic is not pointing at the speakers, or they are silent;
- both bursty but the markers offset -> that offset *is* the latency difference.

### The calibration sound

The latency step plays the opening phrase of **Twinkle Twinkle Little Star**
(C C G G A A G) on a synthesised piano: first the whole phrase on the left
channel, then again on the right.

The two passes are separated in time, so there is no "which speaker made this
sound" ambiguity -- the app pairs the same note from each pass, and the arrival
difference minus the scheduled gap is the real latency difference.

> Why not play both at once: any two simultaneous pitches leak into each other
> (A4's third harmonic sits at 1320 Hz, only 160 Hz from 1480 Hz), and when one
> speaker is quieter the leak wins -- the result was right sometimes and wrong
> others. Separating the passes removes the problem, and it sounds like music.

### Microphone measurement (optional)

With a microphone on the machine, the app can **measure** the difference
instead of asking you to tap:

1. Pick a microphone and click *Auto measure* (~10 s)
2. The app plays 4 alternating clicks per channel and records them
3. It reports the difference and writes it straight into the alignment slider

The reasoning is simple: the **scheduled gap between clicks is known**, so the
arrival gap measured in the recording minus that gap is the real latency
difference — the engine and buffers are common to both sides and cancel out.
Outliers are rejected with median + MAD, and a run whose spread exceeds 20 ms
is retried, up to three times.

Measured here (USB Redmi vs Bluetooth Xiaomi): **140–176 ms**, repeat runs
agreeing within 4 ms.

Four caveats:

- the mic has to hear both speakers; somewhere between them is best;
- any path-length difference to the mic ends up in the result (~3 ms per metre);
- some USB conference speakers run **echo cancellation** and suppress their own
  playback in the recording, leaving that side very weak — use a separate mic;
- you can still fine-tune by hand afterwards; the two do not conflict.

<details>
<summary>How the automatic estimate works</summary>

With no loopback microphone there is no absolute reference, so the only available reference
is **you**:

1. one speaker plays 6 beats at **60 BPM** after a 1.2 s count-in; a marker slides toward a
   fixed line on screen, and reaching the line marks the beat;
2. you tap space (or the big button) along with it;
3. each tap is matched to the nearest beat, giving "latency + your reaction bias";
4. repeat for the other speaker.

> Why 60 BPM: the beat interval has to be more than **twice** the total latency, otherwise
> "the nearest beat" can snap to the wrong one and the result wraps around. Measured
> software latency on this path is about **79 ms** (buffer, engine, routing), plus
> 100–250 ms of Bluetooth radio, so roughly 180–330 ms end to end. A 1 s interval leaves
> plenty of margin.

A single result is **not** the speaker's absolute latency — it includes your own tapping
habit. But that bias belongs to **you**, is nearly identical across both passes, and cancels
when the two are subtracted. What's left is the real difference between the speakers, which
is exactly why it works as a starting point.

Outliers are discarded (median + MAD), and fewer than 3 valid taps asks you to retry. The
resulting difference goes into the *Left/right align* slider and the average latency is
pre-filled into *Visual delay*.

</details>

### Test audio

The test sound is not a bare sine — it's a **runtime-synthesised** Am–F–C–G chord loop
(arpeggio + bass + light percussion, ~4.8 s). Nothing binary goes into the repo, there are
no licensing questions, and the stereo content makes channel problems audible. The metronome
uses a short woodblock-style click rather than a sine tone.

To use your own material, drop `test_music.wav` next to the exe (or into `assets/`).
16-bit PCM, any sample rate; it is converted to 48 kHz stereo automatically.

---

## Tray

The X in the top-right **minimises to the tray — it does not quit**. The bridge keeps
running; this is the normal state for this app.

Tray menu (right-click):

- **Show window** (left-click also works)
- **Start / stop the bridge**
- **Room layout** / **Advanced settings** (opens them directly)
- **Quit** — a real quit: restores the default device, the tap device volume and its mute state

The first time it minimises to tray a notification explains this. New tray icons land in the
Windows overflow area (`^`) by default; drag it onto the taskbar to keep it visible.

> If the tray is unavailable (very stripped-down Windows installs), X falls back to a normal
> close so the app can never "vanish".

---

Anything playing now comes out of A on the left and B on the right. Quitting restores the
default device and mute state automatically.

---

## How many Bluetooth speakers?

It depends which layer you ask about:

| Layer | Limit | What binds |
|---|---|---|
| Bluetooth itself | **7** | one piconet supports at most 7 active slaves ([BT 4.2 spec](https://android.googlesource.com/platform/compatibility/cdd/+/870886abbd243df54d8188de401b8a6b0114328f)) |
| Bandwidth | **3–4** | SBC is ~328 kbps per stream; five streams need 1.64 Mbps, right at the EDR ceiling |
| Windows in practice (Bluetooth) | **2–3** | Microsoft's stack makes no promises about concurrent A2DP streams and it depends heavily on the adapter; on this machine a CSR8510 handles 2 and that's it |
| USB / 3.5 mm / HDMI | **no practical limit** | these are plain audio endpoints, not radio links |

Measured here: two streams are stable (8 s continuous, 0 underruns, 0 dropped blocks).
A third is not something I'd promise.

**Any output endpoint can be a channel** — Bluetooth speakers, USB speakers, the 3.5 mm jack,
HDMI, a USB sound card. The app supports up to 8 outputs and does not care what is behind them.
A **mixed setup** is often the best one: two Bluetooth plus a USB speaker plus HDMI, so you get
the count without saturating the Bluetooth link.

The only way past the Bluetooth limit is **LE Audio / Auracast**, which is broadcast — the
official line is "an unlimited number of receivers"
([Bluetooth SIG](https://www.bluetooth.com/learn-about-bluetooth/feature-enhancements/le-audio/)).
The cost is Win11 24H2, an LE-Audio-capable adapter and LE-Audio-capable speakers.

---

## Main window

After startup you land on the **Monitor** page: a large **three-band live spectrum**
(low / mid / high with peak hold) so you can see at a glance that audio is reaching the
tap device and nothing is being squashed. The **Controls** page holds devices, presets
and levels.

![Controls page](docs/screenshots/控制页.png)

![Spectrum](docs/screenshots/频谱.png)

Day to day you only need this screen:

- **Devices** — one dropdown each for tap device, left and right; Bluetooth devices are tagged `[BT]`.
- **Presets** — a row of six buttons, applied to the selected channel.
- **Volume** — outside the pages, shared by both. It is an **in-app digital gain**: the samples handed to the two speakers are scaled directly, so it works whatever the audio driver does. The keyboard volume keys also work: the tap endpoint's volume is read as an input, adopted, then reset so the capture level stays stable.
- **Align & level** (Controls page): one click measures the timing difference and the loudness difference and corrects both.
- **Status bar** — capture level, per-sink buffer fill and drift correction, underrun counts.

### Sound presets

A preset is a **whole EQ snapshot**; switching never stacks. Volume is owned by the main
sliders and is untouched by presets.

| Preset | What it does | Good for |
|---|---|---|
| **Flat** | No processing | Default, faithful |
| **Bass** | +6 dB low shelf at 100 Hz, +0.5 high | Drums, electronic, film |
| **Vocal** | +5 dB mid at 1.6 kHz, −2 low, +1.5 high | Podcasts, lectures, voice-led music |
| **Treble** | +6 dB high at 6.5 kHz, −1 low | Strings, female vocals, "airiness" |
| **Clarity** | +2.5 mid at 3 kHz, +3 high, −2.5 low | Muffled dialogue you can't follow |
| **Night** | −6 low, −3 high, 90 Hz high-pass | Late-night listening |

With **link L/R** on, changing one side mirrors to the other; turn it off to give each side
its own preset (bass on the main speaker, vocal on the secondary, for instance).

---

## Advanced settings

**Advanced settings** in the bottom-right opens a separate panel — this is the mixer:

![Advanced settings](docs/screenshots/advanced-en.png)

Per channel: volume, delay, target buffer, high-pass, three-band EQ, mute, polarity. Global:
sample rate, block size, max drift correction, **input gain**. After a manual EQ change the
preset buttons show as unselected.

> The tap device volume is pinned to **100 %** while running and restored on exit.
> Windows' volume curve is a per-device, non-linear curve — measured here, loopback at 100 %
> gives **+7 dB** while 50 % gives **−7 dB**, a 14 dB swing that is not predictable. Pinning
> it makes the capture level repeatable, and *input gain* trims the last bit per device.

**Delay** (0–500 ms) aligns the two speakers' differing Bluetooth latency.
Use **Click alignment test** in the main window: each side clicks once; if you hear
"click…click" adjust delay until it merges into a single click (normally the faster speaker
needs the delay).

---

## Room layout: 2 to 8 speakers

![Room layout](docs/screenshots/layout-en.png)

**Room layout** opens a floor plan. **Drag the speakers around**; the app decides what each
one plays and when:

- **Align by distance** — speed of sound is 343 m/s, so speakers closer to the listening
  position are delayed so every wavefront arrives together. In a 4 m room that's ~12 ms of
  difference, and arrival order is something the ear is extremely sensitive to.
- **Distance level compensation** — distant speakers are boosted, up to ±12 dB, tracked
  separately so it never touches your volume slider.
- **Four modes**:

  | Mode | Behaviour |
  |---|---|
  | Stereo split | Classic 2.0; extra speakers muted |
  | Everywhere | All speakers play the same stereo mix |
  | Surround matrix | Centre = L+R, rears = L−R (difference signal behind you) |
  | Spatial | Place the source anywhere in the room; angle drives the distribution. Tick *orbit* and it rotates |

Panning is **equal-power** (weights are squared-normalised), so the level doesn't sag as the
source moves between speakers. Changing the azimuth mid-stream cross-fades the mix
coefficients rather than jumping, so there's no click.

---

## Bluetooth devices and diagnostics

![Bluetooth devices](docs/screenshots/bluetooth-en.png)

**Bluetooth devices…** in the bottom-right of the Devices card opens this panel. It does
three things:

- **Lists paired devices**, ● connected / ○ disconnected;
- **Connect / disconnect** — for a paired-but-idle speaker it calls
  `BluetoothSetServiceState`, the same path as clicking *Connect* in Windows Settings;
- **Diagnose** — a checklist that tells you which link in the chain is broken.

> The connection order is **AVRCP first, then A2DP**, and that matters. Enabling A2DP on its
> own returns success but leaves the audio endpoint `Unplugged`, so no application can play
> to it; only once the control channel is up does Windows actually negotiate A2DP.
> Success is also not judged by the return code but by **whether the audio endpoint really
> appears** — polled every 0.5 s for up to 4 s.

The diagnosis checks five things:

| Check | If it fails |
|---|---|
| `bthserv` service | Bluetooth support service isn't running; nothing will connect |
| Bluetooth adapter count | 0 → unplugged adapter or driver fault; several → they fight over devices |
| Device paired | Without pairing there is nothing to connect; pair in Settings first |
| Reported connection state | Disconnected → out of range, powered off, or needs a manual connect |
| Audio endpoint present | **The easiest one to misread**: Bluetooth says connected but A2DP never came up, so there is no speaker to select |

One thing worth stating plainly: **pairing is not done here**. Pairing a new device involves
SSP confirmation prompts, passkeys, and half-paired leftovers when it fails — Windows' own
flow is far more reliable than a reimplementation. The panel therefore links to
*Windows Bluetooth settings*.

> One implementation trap: `BluetoothSetServiceState` returns
> `ERROR_INVALID_PARAMETER (87)` when the service is *already* in the requested state, not
> success. So the program never trusts the return code — it re-reads the device state and
> reports what the system actually says.

## Profiles

At the bottom of Advanced settings:

- **Save as…** — store the current settings under a name ("Living room pair", "Study 5.1");
- **Load** — switch back instantly; the audio chain does not need a restart;
- **Delete** — remove a profile you no longer need.

A profile is `%APPDATA%\DualBTStereo\<name>.json` (`configs/` when running from source), and
each file is a complete `BridgeConfig`: devices, channel assignment, per-channel delay and
volume, EQ, room layout, calibration results.

Independent of profiles, the app **saves the current state on every exit** to `last.json` and
restores it next launch. So profiles are not about "not losing settings" — they're for
**switching between fixed setups**, e.g. moving the speakers to the living room without
redoing the wizard.

> Loading updates the in-memory config object **in place** rather than replacing it: widgets
> and per-sink engine state hold references to the original objects, and swapping them out
> would leave everyone pointing at data nobody reads.

---

## Why it doesn't drop out

Two Bluetooth speakers have independent crystals and their playback rates differ by tens to
hundreds of ppm. Push audio through "as it arrives" and within minutes the buffer is either
starved (glitches) or growing without bound (runaway latency).

Each sink therefore gets its own **PI drift controller**:

- reads that sink's buffer fill every 10 ms and applies a 0.75 s exponential smoothing (raw
  values jitter by a whole block);
- inside a ±5 % dead band the controller does not move at all, so scheduling jitter never
  becomes pitch wobble;
- outside it, it trims that sink's **resample ratio** (linear interpolation, continuous phase,
  no accumulated error);
- clamped to ±0.6 % — an extremely slow, essentially inaudible detune in exchange for never
  underrunning;
- at start-up the backlog from opening the device is discarded and the gap is waited out,
  **snapping exactly to the target fill** instead of slowly drifting toward it;
- a dropped Bluetooth link reconnects automatically.

Measured (48 kHz, block 480, device buffer 300 ms, target 120 ms): both sinks reach the
target fill within 1 s, then hold ±6 ms, with drift correction settling at
**±100 ppm (0.01 %, ~0.2 cents)**, 0 underruns, 0 dropped blocks.

## Technical notes

- **Capture**: WASAPI loopback (`soundcard`) on an **output** device's mix. Loopback is
  sampled before endpoint volume, so a muted tap device still yields the full signal — that
  is the whole trick behind needing no virtual driver.
- **Output**: one WASAPI render stream per speaker (shared mode + `AUTOCONVERTPCM`).
- **DSP**: cascaded SOS biquads (`scipy.signal`), fractional delay line, linear-interpolation
  varispeed resampler.
- **Enumeration / mute / default device**: `pycaw` (Core Audio COM). `comtypes` wants STA
  while `soundcard` wants MTA, so the import order is pinned in `devices.py`; worker threads
  each call `CoInitializeEx(MTA)`.
- **UI**: CustomTkinter, packaged as a single file with PyInstaller.

---

## Run from source (development)

```bat
安装环境.bat        :: create .venv and install dependencies
启动.bat            :: launch the GUI with pythonw
```

Command line:

```bat
.venv\Scripts\python.exe run.py --devices    :: list all output endpoints
.venv\Scripts\python.exe run.py --selftest   :: end-to-end audio test (really streams to both speakers)
.venv\Scripts\python.exe dsp_selftest.py     :: DSP unit tests (no sound card involved)
```

## Rebuilding

```bat
build.bat
```

Regenerates the icon, runs PyInstaller, and produces `dist\双蓝牙立体声.exe`
(~60 MB, 2–3 s to unpack on first launch).

Publishing to GitHub:

```bat
.venv\Scripts\python.exe release.py
```

Creates the release and tag for the version in `stereobridge/__init__.py`, uploads the exe and
attaches it under a localised label. Two traps the script already handles:

- GitHub **silently ignores** non-ASCII asset names — uploading with the Chinese name produces
  `default.exe` — so the file is uploaded as `DualBTStereo.exe` with the Chinese name in the label;
- a 60 MB POST through urllib dies with `SSLEOF`, so the script uses
  `curl --http1.1` with `Expect:` disabled.

## Config and logs

Packaged builds write to **`%APPDATA%\DualBTStereo\`**; source runs use `configs\`.

| File | Contents |
|---|---|
| `last.json` | Last device selection, presets, volume, advanced parameters |
| `crash.log` | Uncaught exceptions (`pythonw` swallows them silently; this is the only place to look) |
| `selftest.log` / `cli.log` | Command-line test output |

## FAQ

**No sound**
- Is the system default output still pointing somewhere else? Click *Set as default output*.
- Is the capture peak in the status bar 0? Then nothing is reaching the tap device.
- Did you pick the same device for left and right? The app blocks that and tells you.

**Echo, or the image wanders**
- Not aligned. Run *Click alignment test* and use the delay sliders in Advanced settings.
- A large distance difference between speakers also causes phase trouble; try inverting polarity.

**Occasional stutter**
- Raise the target buffer from 120 ms to 200–300 ms in Advanced settings.
- The Bluetooth dongle may be bandwidth-starved (especially cheap adapters like the CSR8510
  running two A2DP streams at once). A USB Bluetooth 5.x adapter helps noticeably.

**Pitch seems slightly off**
- That's drift correction working, at most ±0.6 %. Lower *max drift* for less detune, at the
  cost of being closer to underruns.

**A speaker shows up twice**
- Pick the `Stereo` endpoint, not `Hands-Free AG Audio` — the latter is mono and sounds poor.
- USB speakers often expose several endpoints (analogue, S/PDIF); pick the one that actually plays.

**The exe won't open / flashes and closes**
- Check `%APPDATA%\DualBTStereo\crash.log`.

**I clicked X and the app disappeared**
- Normally X only minimises to tray and the process keeps running. If the tray is unavailable
  it really does close — check `app.log` for a `tray {...}` line; `shell_visible: false` means
  the icon never registered.

**The wizard doesn't appear any more**
- `setup_complete` is already true in `last.json`. Use **Advanced → Run wizard again**, or
  delete the file.

## Layout

```
run.py                    entry point (--devices / --selftest / --autostart / --layout)
build.py build.bat        build script (output in dist/, not committed; ships via Releases)
release.py                publish: create tag, upload exe, attach localised label
RELEASE_NOTES.md          release notes for the current version
setup.bat start.bat       install/launch for source runs (安装环境.bat / 启动.bat are aliases)
make_icon.py              generate assets/icon.*
stereobridge/
  gui.py                  main window + advanced panel + room layout (CustomTkinter)
  wizard.py               first-run wizard (6 steps)
  latency.py              tap-based latency estimate + alignment maths
  bt.py                   Bluetooth enumeration / connect / diagnostics
  testaudio.py            synthesised test music / woodblock clicks / user WAV override
  tray.py                 system tray
  theme.py                colours and fonts
  layout.py               room coordinates, distance alignment, equal-power pan, surround matrix
  presets.py              sound presets
  engine.py               capture thread + per-sink threads + drift control
  devices.py              Core Audio enumeration, mute, default device, streams
  dsp.py                  EQ / delay / varispeed resampling / channel routing
  ring.py                 thread-safe ring buffer
  config.py               config load/save
  paths.py                paths for source vs. frozen builds
  selftest.py             end-to-end self test
layout_selftest.py        layout maths tests (azimuth / delay / pan / matrix)
latency_selftest.py       calibration tests (synthetic taps / outlier rejection / alignment)
dsp_selftest.py           DSP unit tests (no sound card)
assets/                   icons
```

> Batch files are **ASCII with CRLF** line endings, so they display correctly whether the
> console code page is 936 or 65001.

## Language

The interface speaks **Chinese and English**. Pick the language under
**Advanced → 🌐** (top right): *Auto* follows the Windows display language,
or force 中文 / English.

Switching rebuilds the window you are in immediately; the main window picks the
new language up the next time the app starts.

## Known limitations

- Per-stream Bluetooth **inherent latency** (150–300 ms) cannot be removed. Video will be
  out of lip-sync; the player needs to apply an audio delay.
- The latency *difference* between the two speakers is aligned by ear — the program does not
  measure it automatically (no loopback microphone means no absolute reference).
- Two A2DP streams on one adapter share bandwidth, so SBC quality drops.
- Audio must pass through the "tap device", so the system default output has to keep pointing
  at it.

---

## License

MIT, see [LICENSE](LICENSE). Use it for anything, commercial included; just keep the copyright
notice.
