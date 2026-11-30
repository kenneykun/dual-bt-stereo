Any two speakers as one real left/right stereo pair — Bluetooth, USB and 3.5 mm can be
mixed freely. Windows 10/11, single exe, no Python, no virtual audio driver.

## Highlights

- **WASAPI loopback capture** — records from a muted local endpoint, so there is no virtual
  sound card to install
- **Any output endpoint as a channel** — Bluetooth speakers, USB speakers, the 3.5 mm jack,
  HDMI, a USB sound card; up to 8 outputs, freely mixed
- **Fix**: the cable installer did nothing - only the setup exe was unpacked, but it
  needs the .inf/.cat/.sys files beside it; the whole pack is extracted now
- **Calibration no longer loops**: at most two rounds (four passes), with the round number
  shown while it runs -- previously it could play eight passes while the UI said "about 10 s"
- **Matched-filter delay**: the recording is correlated with the melody we played, giving
  the two pass times directly (0.02 ms error on synthetic audio) instead of guessing note
  onsets, which was the source of the "two results disagree" failures
- **Fix**: the Align button did nothing -- a missing measure import raised a NameError
  that Tk swallowed
- **Timing rework**: notes are spaced 0.70 s apart and the second pass is anchored on its
  own first note, so delays up to +/-600 ms are measured instead of silently missed
- **Volume is now an in-app gain**: the endpoint volume turned out to be unreliable as a volume
  control (measured on Realtek: the loopback tap sits before the volume stage, so 5 % was
  *louder* than 100 %). The samples handed to the speakers are now scaled directly; the
  keyboard keys still work because their endpoint change is adopted as an input and reset
- **Fix**: the volume slider started at 0 and wrote that to the endpoint on the first
  touch, silencing everything. It now initialises from the real endpoint volume and
  never writes unless you actually move it
- **Volume is now the system volume**: the tap endpoint volume is no longer pinned to
  100 %, so the keyboard volume keys work; the app bar and Windows stay in sync
- **Global volume bar** outside the pages, visible on both
- **Waterfall spectrogram** on the Monitor page: a scrolling time/frequency heatmap with a
  log frequency axis, instead of three bars
- **Paged main window**: a Monitor page with a three-band live spectrum (peak hold)
  and a Controls page for devices, presets and levels
- **One calibration button**: *Align & level* measures timing and loudness in one
  pass and corrects both
- **Faster calibration**: a single pass of five notes is accepted when its note pairs
  agree, so the usual run is ~11 s instead of three full playbacks
- **Home page simplified**: one master volume slider plus an *Auto level* button
  (it only ever turns the louder speaker down)
- **Calibration plays a melody**: the first phrase of Twinkle Twinkle, once per
  speaker, instead of repeated tones -- and the two passes are separated in time so
  harmonic leakage can no longer make the measurement wrong
- **Pleasant calibration sound** — synthesised piano notes (A4 / F#6) instead of
  bare sine bursts, with the pitches chosen so the two speakers stay separable
- **Mic calibration works with an independent microphone** — with a mic that is not
  attached to a speaker, the dual-tone measurement now returns a stable value
  (measured 155-176 ms between USB and Bluetooth, agreeing within 4 ms)
- **Virtual cable is the default tap** and is excluded from the speaker list
- **Fix**: uninstalling the cable hung the panel — the worker thread had no COM
  initialisation, so the device scan raised and the callback never fired (the
  uninstaller itself never even ran). Workers now init COM, report exceptions, and a
  watchdog releases the button after 150 s
- **In-app virtual cable** — install and uninstall VB-CABLE from the app
  (official download, vendor switches, UAC each time, fully reversible),
  so a spare output is no longer required
- **Virtual cable support** — a loopback cable (VB-Cable etc.) is now tagged
  `[Virtual]` and preferred as the tap device; the wizard explains what to do
  when no spare output exists
- **Fix**: the calibration step went silent — starting a measurement muted both
  channels before playing into them
- **Same-device mic -> hint, not a failed measurement** — a mic that sits on one of
  the speakers cannot hear it (echo cancellation), so that case now says so and
  sends you to the listening test instead of measuring into a wall
- **Waveform debug view** — the calibration step draws what the mic actually recorded,
  split into raw / speaker A / speaker B, with the detected onsets marked
- **Minimal calibration** — when a microphone exists the step collapses to one big
  button; the mic measurement is verified by running it twice and explaining any failure
- **Alignment range ±500 ms** — enough for a Bluetooth + USB/3.5 mm mix, with the absolute
  per-speaker delay shown under the slider
- **Independent drift control per sink** — ring buffer + PI-controlled resampling; measured
  ±100 ppm, 0 underruns, 0 dropped blocks
- **Six one-click presets** — Flat / Bass / Vocal / Treble / Clarity / Night, with the fine
  controls kept in the advanced panel
- **Room layout** — drag speakers on a floor plan, automatic alignment at 343 m/s,
  equal-power panning, surround matrix, up to 8 outputs
- **First-run wizard** — tap device → two speakers → level check (synthesised music) →
  latency calibration, 6 steps
- **Latency calibration** — manual by design: align by ear with live sliders, or use the
  optional tap-based estimate as a starting point
- **Tray** — closing the window leaves the bridge running
- **Bilingual UI** — Chinese and English; *Auto* follows the Windows display language,
  switch under Advanced → 🌐

## Usage

1. Double-click `DualBTStereo.exe`
2. In the wizard, pick the tap device and the two speakers, then align them
3. Back in the main window, click *Set as default output*, then *Start*

## Notes

- Windows may warn about an unknown publisher on first run: *More info → Run anyway*
- The single-file exe unpacks on start, about 2–3 s
- Bluetooth's inherent latency cannot be removed; video needs a player-side delay
- Calibration measures the **difference** between the two speakers, not absolute latency

Full documentation: [README](README.md) · [简体中文](README.zh-CN.md)

---

把任意两只音箱拼成一对真正的左右声道——蓝牙、USB、3.5mm 可以自由组合。
Windows 10/11，单文件 exe，无需 Python，也不需要虚拟声卡驱动。

## 亮点

- **WASAPI loopback 抓音**：从被静音的本地端点采集，不需要装虚拟声卡
- **任何输出端点都能当一路**：蓝牙音箱、USB 音箱、3.5mm 接口、HDMI、USB 声卡，
  最多 8 路、可自由混合
- **修复**：虚拟声卡安装没有反应——之前只解压了 setup.exe，而它需要同目录的
  .inf/.cat/.sys；现在整包解压，实测 5 秒安装成功、自测通过
- **校准不再无限循环**：最多两轮（四遍），过程中显示第几轮；之前界面写「约 10 秒」
  实际可能放八遍
- **匹配滤波测延迟**：把录音和播放的旋律做互相关，直接得到两遍的起始时刻
  （合成音频误差 0.02 ms），取代容易失败的逐音符起音判定
- **修复**：「对齐校准」点了没反应——measure 模块没导入，NameError 被 Tk 吞掉了
- **时序重做**：音符间隔 0.70 秒，第二遍用自己的第一个音独立锚定，
  能覆盖 ±600 ms 的延迟而不是漏掉
- **音量改为程序内增益**：端点音量当音量控制并不可靠（实测 Realtek 的环回抓取点在音量之前，
  5% 反而比 100% 更大）。现在直接缩放送给音箱的样本；键盘音量键仍然可用，
  程序把端点变化当作输入读取后立即复位
- **修复**：音量滑块初始值是 0，一碰就把端点音量写成 0、整个设备静音。
  现在启动时读取真实音量作为初始值，只有真的拖动才写入
- **音量就是系统音量**：不再把监听源音量钉死在 100%，键盘音量键恢复生效，
  程序里的滑块和 Windows 完全同步
- **音量条移到分页之外**，两个页面都能用
- **监听页换成瀑布频谱图**：时间 × 频率的热力图，对数频率轴，取代原来的三根柱子
- **主界面分页**：默认「监听」页是三频实时频谱（带峰值保持），「控制」页放设备、音色、音量
- **校准合并成一个按钮**：「对齐校准」一次同时测量时间差和响度差并都补偿掉
- **校准更快**：一遍 5 个音就能采信（音符之间自洽即可），常见情况约 11 秒，不再放三遍
- **首页简化**：只保留总音量滑块和「音量自动校准」按钮（只会把响的一侧调小）
- **校准音改成《小星星》**：两只音箱各播一遍，取代重复的单音；
  两遍在时间上分开，谐波泄漏再也不会把测量带偏
- **校准音换成钢琴音**：A4 / F#6 两个音符合成，取代刺耳的正弦波；
  频率特意挑过，两只音箱仍能按频段分开
- **独立麦克风下校准可用**：用不属于音箱的麦克风时，双音测量能稳定给出结果
  （实测 USB 与蓝牙相差 155–176 ms，重复测量离散 ≤4 ms）
- **虚拟声卡成为默认监听源**，并从音箱候选中移除（它本身不发声）
- **修复**：点卸载会卡住——工作线程没有初始化 COM，枚举设备时抛异常、回调不触发，
  卸载程序根本没被执行。现在线程会初始化 COM、上报异常，并有 150 秒看门狗兜底
- **内置虚拟声卡安装/卸载**：在程序里装 VB-CABLE（官网下载、厂商参数、每次 UAC 确认、
  完全可逆），从此不再需要空闲输出
- **支持虚拟声卡**：回环线（VB-Cable 等）会被标记为 `[虚拟]` 并优先作为监听源；
  没有空闲输出时向导会说明怎么办
- **修复**：校准页没声音——开始测量时先把两路静音了，再往静音的输出里播放
- **麦克风属于音箱时改为提示**：这种麦克风听不到音箱自己（回声消除），
  现在直接说明并引导到听感校准，而不是硬测一堵墙
- **波形调试视图**：校准页画出麦克风实际录到的内容，分「原始 / A 段 / B 段」三条轨，
  并标出检测到的起点，测不准时一眼看出是哪一侧没收到
- **极简校准**：检测到麦克风时，校准页收成一个按钮；测量跑两次互相验证，失败会说明原因
- **对齐范围 ±500 ms**：蓝牙 + USB/3.5mm 混用也够用，滑块下方直接显示左右绝对延迟
- **每路独立漂移控制**：环形缓冲 + PI 重采样，实测 ±100 ppm、0 欠载、0 丢块
- **六种一键音色预设**：原声 / 低音 / 人声 / 高音 / 清晰 / 夜间，精细参数收在高级面板
- **声场布局**：拖动房间图摆位，按 343 m/s 自动对齐，等功率声像，环绕矩阵，最多 8 路输出
- **首次使用向导**：监听源 → 两只音箱 → 试音（合成音乐）→ 延迟校准，共 6 步
- **延迟校准**：手动优先——边听边拖滑块对齐；敲击法测量作为可选的起点
- **系统托盘**：关窗口只是缩到托盘，音频桥继续跑
- **中英双语界面**：可选「自动」跟随系统语言，高级设置右上角 🌐 切换

## 使用

1. 双击 `DualBTStereo.exe`
2. 向导里选监听源和两只音箱，把它们对齐
3. 回到主界面点「设为默认输出」，再点「启动」

## 注意

- 首次运行 Windows 会提示未知发布者：更多信息 → 仍要运行
- 单文件 exe 每次启动要解包，约 2–3 秒
- 蓝牙的固有延迟无法消除，看视频需要播放器侧做补偿
- 延迟校准测的是**两只音箱之间的差值**，不是绝对延迟

完整说明见 [README](README.md) · [简体中文](README.zh-CN.md)
