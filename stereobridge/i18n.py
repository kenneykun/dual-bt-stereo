"""Bilingual UI strings.

Chinese is the source language: the Chinese text *is* the lookup key, so any
string missing from ``EN`` simply falls through untranslated instead of
showing a raw key to the user.  Call sites wrap literals in :func:`T`; an
AST pass did that mechanically, so the diff stays mechanical too.

Config/preset/mode identifiers are never translated -- only what is shown.
"""
from __future__ import annotations


_ZH = "zh"
_EN = "en"
_lang = _ZH


def system_language() -> str:
    """Best-effort Windows UI language: 'zh' or 'en'."""
    try:
        import ctypes
        lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
        # 0x04 is Chinese (any sublanguage)
        return _ZH if (lang_id & 0x3FF) == 0x04 else _EN
    except Exception:
        return _ZH


def resolve(setting: str) -> str:
    if setting in (_ZH, _EN):
        return setting
    return system_language()


def set_language(lang: str) -> None:
    global _lang
    _lang = lang if lang in (_ZH, _EN) else _ZH


def T(text: str) -> str:
    """Translate one UI string (identity when the language is Chinese)."""
    if _lang == _EN:
        return EN.get(text, text)
    return text


EN: dict[str, str] = {
    "音量键也能用": "keys work too",
    "程序内音量": "in-app volume",
    "已静音": "MUTED",
    "跟随系统音量": "follows system",
    "无法读取": "unavailable",
    "监听": "Monitor",
    "控制": "Controls",
    "采集频谱": "Input spectrum",
    "对齐校准": "Align & level",
    "一次校准左右声道的时间差和响度差：会播两遍小星星，然后自动补偿。只往安静的一侧看齐，不会突然变响。": "One pass fixes both the timing and the loudness difference. It plays two passes of a short melody and compensates automatically, always targeting the quieter side.",
    "先把监听源和两只音箱选好": "Pick a tap device and both speakers first",
    "没有麦克风，改用耳朵听：两只音箱会各响一下，听到两声就拖延迟。": "No microphone: falling back to the click test - if you hear two clicks, adjust the delay.",
    "正在播放两遍小星星并录音，约 10 秒…": "Playing two passes and recording, about 10 s…",
    "已完成：": "Done: ",
    "响度修正 ": "level corrected by ",
    "没测准：": "Not measured: ",
    "两次结果对不上，环境噪声可能太大，可以重试": "Two runs disagreed - the room may be noisy, try again",
    "没听到拍点，确认两只音箱在响、麦克风能收到": "No notes heard; check both speakers play and the mic picks them up",
    "未知原因": "unknown reason",
    "右声道慢 ": "right is late by ",
    "左声道慢 ": "left is late by ",
    "总音量": "Master volume",
    "音量自动校准": "Auto level",
    "两只音箱灵敏度不同时，点一下自动调平；它会往安静的一侧看齐，不会突然变响": "One click evens out speakers of different sensitivity; it targets the quieter side, so it never gets louder.",
    "先启动音频桥": "Start the bridge first",
    "需要麦克风才能测": "A microphone is needed",
    "正在比较两只音箱的响度…": "Comparing the two speakers…",
    "测不出来：": "Could not measure: ",
    "两侧已经一致": "Both sides already match",
    "已平衡，修正 ": "Balanced, corrected by ",
    "第一遍 A": "Pass 1 (A)",
    "第二遍 B": "Pass 2 (B)",
    "波形：上=麦克风原始，中=第一遍 A，下=第二遍 B": "Waveform: top = raw mic, middle = pass 1 (A), bottom = pass 2 (B)",
    "进入向导并启用": "Open the wizard",
    "已取消。": "Cancelled.",
    "完成。回到向导里选它作为监听源即可。": "Done. Pick it as the tap device in the wizard.",
    "安装包从 vb-audio.com 官方下载（约 1 MB），使用 VB-CABLE 自带的 -i/-u 参数以管理员权限执行，过程中会弹 UAC。个人使用免费；本程序不打包、不分发该驱动。": "The package is downloaded from vb-audio.com (~1 MB) and run with VB-CABLE's own -i/-u flags as administrator, so a UAC prompt appears. Free for personal use; this app neither bundles nor redistributes the driver.",
    "装一次虚拟声卡，就再也不需要占用一个真实输出当监听源；它不会被拔掉，也不会因为显示器休眠而消失。": "Install the cable once and the tap no longer costs a real output. It cannot be unplugged and does not vanish when the monitor sleeps.",
    "卸载虚拟声卡": "Uninstall virtual cable",
    "安装虚拟声卡…": "Install virtual cable…",
    "已卸载。": "Uninstalled.",
    "卸载未完成：": "Uninstall did not finish: ",
    "安装未完成：": "Install did not finish: ",
    "已安装。向导里选它作为监听源即可。": "Installed. Pick it as the tap device in the wizard.",
    "正在卸载…（请在 UAC 窗口确认）": "Uninstalling… (confirm the UAC prompt)",
    "正在下载并安装…（请在 UAC 窗口确认）": "Downloading and installing… (confirm the UAC prompt)",
    "装一次虚拟声卡，就再也不需要占用一个真实输出当监听源；从 vb-audio.com 下载，可随时卸载。": "Install the cable once and the tap no longer costs a physical output. Downloaded from vb-audio.com; removable at any time.",
    "未安装": "Not installed",
    "已安装": "Installed",
    "卸载": "Uninstall",
    "安装虚拟声卡": "Install virtual cable",
    "没有空闲的输出可以当监听源。装一个虚拟声卡（如 VB-Cable）最省事：它会以「CABLE Input」出现在上面的列表里，选它即可，也不会占用真实接口。": "No spare output is available as a tap device. A virtual cable (e.g. VB-Cable) is the least intrusive fix: it shows up as \"CABLE Input\" in the list above, costs no physical port, and can never be unplugged.",
    "虚拟": "Virtual",
    "另一只用下面的「双箱同步」对齐。": "align the other with \"Both speakers\" below.",
    "」上，回声消除听不到它。同一设备没有传输延迟，这一侧不用补偿；": "\"; its echo cancellation cannot hear it. Same device, no transport delay, so this side needs no correction; ",
    "麦克风在「": "The microphone is on \"",
    "麦克风属于 ": "The microphone belongs to ",
    "，它的回声消除听不到这只音箱。": ", and its echo cancellation cannot hear that speaker.",
    "同一设备的麦克风和音箱之间没有传输延迟，这一侧不需要补偿；": "A mic and speaker on the same device have no transport delay, so that side needs no correction; ",
    "另一只请用下面的「双箱同步」听感对齐。": "align the other one with the listening test below.",
    "波形：上=麦克风原始，中=A，下=B": "Waveform: top = raw mic, middle = A, bottom = B",
    "测一次后这里会显示麦克风实际录到的内容": "Run a measurement to see what the microphone actually recorded",
    "麦克风": "Microphone",
    "无数据": "no data",
    "几乎无声": "nearly silent",
    "这个麦克风属于音箱本身，回声消除可能让它测不准；有独立麦克风的话优先用那个。": "This mic belongs to a speaker; its echo cancellation may spoil the measurement. A separate mic is better.",
    "这只麦克风属于其中一只音箱，回声消除把它自己的声音滤掉了。换一个独立的麦克风，或者改用听感校准。": "This microphone belongs to one of the speakers, and its echo cancellation removes that speaker's own sound. Use a separate microphone, or calibrate by ear instead.",
    "两次测量结果对不上，环境噪声可能太大。可以重测，或改用听感校准。": "Two runs disagreed — the room may be too noisy. Try again, or calibrate by ear.",
    "录不到清晰的拍点。确认两只音箱都在响，麦克风能听到它们。": "Could not hear clean bursts. Make sure both speakers play, and that the mic can hear them.",
    "自动测量延迟": "Auto-measure latency",
    "用麦克风听两只音箱各自的拍点，自动算出差值。不用敲击，也不用靠耳朵判断。": "The mic hears each speaker's click and computes the difference. No tapping, no listening test.",
    "开始自动测量": "Start measurement",
    "麦克风：": "Microphone: ",
    "改用听感手动校准": "Calibrate by ear instead",
    "用麦克风自动测量": "Use the microphone instead",
    "重新测量": "Measure again",
    "已自动补偿。": "Correction applied.",
    "离散 ±": "spread ±",
    "，建议重测": ", consider re-running",
    "麦克风": "Microphone",
    "自动测量": "Auto measure",
    "测量中…": "Measuring…",
    "用麦克风听两只音箱各自的拍点，自动算出延迟差——不用敲击。": "The mic hears each speaker's click and works out the gap — no tapping.",
    "正在播放拍点并录音，约 10 秒…": "Playing clicks and recording, about 10 seconds…",
    "测量失败：": "Measurement failed: ",
    "测得 ": "Measured ",
    "，已自动补偿。离散 ±": ", corrected automatically. Spread ±",
    "没有可用的麦克风": "No microphone available",
    "\n画面延迟已预置为 ": "\nVisual delay pre-set to ",
    "   丢块 ": "   dropped ",
    "   输入峰值 ": "   input peak ",
    "   （未配对）": "   (not paired)",
    " dB\n混合 L ": " dB\nmix L ",
    " m    延迟 ": " m    delay ",
    " ms    补偿 ": " ms    trim ",
    " ms   ·   漂移 ": " ms   ·   drift ",
    " ms → 把右 B 延后 ": " ms → delay B by ",
    " ms → 把左 A 延后 ": " ms → delay A by ",
    " ms 对齐": " ms to align",
    " ms，如果对不上再手动拖。": " ms. Fine-tune by hand if it still looks off.",
    " ppm   ·   欠载 ": " ppm   ·   underruns ",
    " —— 连接蓝牙必须有它": " — required to connect anything",
    " 个 · bthserv ": " · bthserv ",
    " 个同时可用，多适配器容易互相抢占设备":
        " active at once; multiple adapters fight over devices",
    " 个可用输出": " usable output(s) found",
    " 失败": " failed",
    " 已配对": " paired",
    " 未完成配对 —— 请先在系统设置里配对":
        " is not paired — pair it in Windows Settings first",
    " 未连接": " not connected",
    " 正在打拍子 —— 跟着敲空格": " is playing — tap along with the space bar",
    " 的配对": "'s pairing",
    " 的配对。之后需要在系统蓝牙设置里重新配对。":
        "'s pairing. You'll need to pair it again in Windows Settings.",
    " 还没配对 —— 先在系统设置里配对它":
        " is not paired — pair it in Windows Settings first",
    "(未命名)": "(unnamed)",
    "A 晚 ": "A late ",
    "A2DP 音频": "A2DP audio",
    "AVRCP 控制": "AVRCP control",
    "B 晚 ": "B late ",
    "Win32 错误 ": "Win32 error ",
    "▶  试听 右 B": "▶  Audition B",
    "▶  试听 左 A": "▶  Audition A",
    "▶ 单箱节拍": "▶ Single speaker",
    "▶ 双箱同步": "▶ Both speakers",
    "三分钟把两只音箱配成左右声道":
        "Pair two speakers as left/right in three minutes",
    "上一步": "Back",
    "下一步": "Next",
    "不做任何修饰，忠实还原": "No processing, faithful to the source",
    "两只音箱": "Two speakers",
    "蓝牙和 USB / 3.5mm 混用时差值可能超过 200 ms，滑块范围是 ±500 ms。":
        "Mixing Bluetooth with USB / 3.5 mm can need more than 200 ms; the slider goes to ±500 ms.",
    "两只音箱同时响时，没对齐会听到「嗒嗒」两声。拖「左右对齐」直到合成一声——不需要敲击。":
        "When both play together, misalignment sounds like a double click. "
        "Drag \"L/R align\" until it collapses into one — no tapping needed.",
    "延迟差 ": "Gap of ",
    " ms 超出上限，只能补 ": " ms exceeds the limit; correcting ",
    " 仍差 ": " still off by ",
    "两只音箱延迟几乎一致，不需要补偿":
        "Latency already matches; no correction needed",
    "两只音箱灵敏度不同时，用这里把响度调平":
        "Use these to balance speakers of different sensitivity",
    "两只音箱都已经被这台电脑识别（蓝牙设备需先在系统设置里配对）":
        "Both speakers are already visible to this PC (pair Bluetooth ones in Settings first)",
    "中置": "Centre",
    "中音": "Mid",
    "中频 +5 dB，人声更靠前": "Mids +5 dB, brings voices forward",
    "交替试听": "Alternate",
    "人声": "Vocal",
    "低音": "Bass",
    "低频 +6 dB，鼓点更有下潜": "Bass +6 dB, deeper kick",
    "保存为…": "Save as…",
    "保存失败：": "Save failed: ",
    "保存配置": "Save profile",
    "停止": "Stop",
    "停止中": "Stopping",
    "停止音频桥": "Stop bridge",
    "先听，再调。拍点滑到竖线的那一刻，应该正好听到「嗒」。对不上就拖「画面延迟」，直到眼睛和耳朵一致。":
        "Listen first, then adjust. The marker should reach the line exactly "
        "when you hear the click. If it doesn't, drag \"Visual delay\" until "
        "your eyes and ears agree.",
    "先选好监听源和两只音箱": "Pick the tap device and both speakers first",
    "先选监听源": "Pick a tap device first",
    "免提": "Hands-free",
    "全局": "Global",
    "全屋同播": "Everywhere",
    "全频": "Full range",
    "关": "Off",
    "再点一次就会解除 ": "Click again to unpair ",
    "再点一次确认": "Click again to confirm",
    "初次设置": "Setup",
    "删除": "Delete",
    "删除失败：": "Delete failed: ",
    "删除这只音箱": "Remove this speaker",
    "刷新": "Refresh",
    "前（屏幕/舞台）": "Front (screen/stage)",
    "单箱节拍：现在调「画面延迟」": "Single speaker: adjust \"Visual delay\" now",
    "原声": "Flat",
    "参数无效": "Invalid parameter",
    "双箱同步中": "Both speakers: syncing",
    "双箱同步：现在调「左右对齐」": "Both speakers: adjust \"L/R align\" now",
    "双蓝牙立体声": "Dual Bluetooth Stereo",
    "反相": "Invert",
    "右": "R",
    "右 B": "B",
    "右 B 比左 A 慢 ": "B is slower than A by ",
    "右 B 音量": "B volume",
    "右前": "Front R",
    "右后": "Rear R",
    "右声道": "Right",
    "右声道   ": "Right   ",
    "右声道 B": "Right B",
    "后": "Rear",
    "听音点": "Listening point",
    "量出两只音箱的延迟差并补偿":
        "Measure the gap between the two speakers and correct it",
    "启动": "Start",
    "启动中": "Starting",
    "启动后最小化到托盘": "Minimise to tray on start",
    "启动失败：\n": "Start failed:\n",
    "启动音频桥": "Start bridge",
    "咔哒对齐测试": "Click alignment test",
    "块大小": "Block size",
    "声场布局": "Room layout",
    "声源": "Source",
    "声源自动环绕": "Orbit the source",
    "声音先进入监听源（会被静音），再由程序按声道分发":
        "Audio flows into the tap device (muted), then the app routes it per channel",
    "声音反了？左右互换": "Swapped? Exchange L/R",
    "夜间": "Night",
    "它们现在没有在播放别的音频": "Nothing else is playing to them right now",
    "完成": "Done",
    "完成并启动": "Finish and start",
    "就绪": "Ready",
    "左": "L",
    "左 A": "A",
    "左 A 比右 B 慢 ": "A is slower than B by ",
    "左 A 音量": "A volume",
    "左前": "Front L",
    "左右互换": "Exchange L/R",
    "左右分声道": "Stereo split",
    "左右声道不能是同一个设备": "Left and right cannot be the same device",
    "左右声道都要选设备": "Select a device for both left and right",
    "左右对齐": "L/R align",
    "左右联动": "Link L/R",
    "左后": "Rear L",
    "左声道": "Left",
    "左声道   ": "Left   ",
    "左声道 A": "Left A",
    "左声道完成，稍等换右声道…": "Left done, switching to right…",
    "已保存为「": "Saved as \"",
    "已停止": "Stopped",
    "已切换": "switched",
    "已删除「": "Deleted \"",
    "已删除配对记录（注册表）": "Pairing record deleted (registry)",
    "已对齐": "Aligned",
    "已暂停": "Paused",
    "已最小化到托盘，音频桥继续运行。右键图标可以退出。":
        "Minimised to tray; the bridge keeps running. Right-click the icon to quit.",
    "已检测到 ": "Detected ",
    "已解除 ": "Unpaired ",
    "已载入配置「": "Loaded profile \"",
    "应用配置失败: ": "Failed to apply config: ",
    "延迟": "Delay",
    "延迟校准": "Latency",
    "建议选板载声卡或显示器 HDMI。程序运行时会把它静音，所以不会真的从那里发出声音。":
        "Pick the onboard sound card or the monitor HDMI. The app mutes it "
        "while running, so nothing actually comes out of it.",
    "开始之前请确认：": "Before you start, make sure:",
    "恢复默认": "Reset",
    "成功": "Success",
    "房间": "Room",
    "托盘不可用：": "Tray unavailable: ",
    "托盘初始化失败：": "Tray init failed: ",
    "找不到服务 ": "Service not found: ",
    "找不到设备——通常意味着它已不在配对列表里，或不在范围内":
        "Device not found — usually means it is no longer paired or out of range",
    "把两只音箱变成一对真正的左右声道（蓝牙 / USB / 3.5mm）":
        "Two speakers as one real stereo pair (Bluetooth / USB / 3.5 mm)",
    "把两只音箱的响度调平（交替播放更容易听出差别）。这里调的就是主界面上那两路音量，会保存下来：":
        "Balance the two speakers (alternating makes the difference easier to "
        "hear). These are the same two volumes as the main window, and they are saved:",
    "拒绝访问（可能需要管理员权限，或设备被其它程序占用）":
        "Access denied (may need administrator rights, or the device is in use)",
    "拒绝访问（组策略限制）": "Access denied (group policy)",
    "拖动音箱摆位，拖动十字标记设定听音点":
        "Drag speakers to place them; drag the crosshair to set the listening point",
    "指定哪只是左、哪只是右": "Choose which speaker is left and which is right",
    "按距离自动对齐": "Align by distance",
    "提亮临场感，压掉浑浊的中低频": "Adds presence, clears muddiness",
    "播放失败：": "Playback failed: ",
    "操作未完成——设备没有响应":
        "Operation incomplete — device did not respond",
    "收低频、降高频，不扰邻": "Tames lows and highs for late hours",
    "断开": "Disconnect",
    "无法访问服务管理器（错误 ": "Cannot open the service manager (error ",
    "显示主界面": "Show window",
    "暂停挂起": "Pause pending",
    "最多 8 路输出。": "Up to 8 outputs.",
    "最大漂移": "Max drift",
    "有两只音箱选了同一个设备": "Two speakers are assigned the same device",
    "有效敲击太少，可以直接手动调，或者重来一次":
        "Too few valid taps — adjust by hand, or try again",
    "未启动": "Not started",
    "未选": "none",
    "未选择": "Not selected",
    "未选择设备": "No device",
    "本地": "Local",
    "本来就没有配对记录": "there was no pairing record",
    "枚举失败：": "Enumeration failed: ",
    "枚举设备失败: ": "Device enumeration failed: ",
    "枚举音频端点失败：": "Endpoint enumeration failed: ",
    "查询 ": "Query ",
    "模式": "Mode",
    "欢迎": "Welcome",
    "正在": "",
    "正在连接 ": "Connecting ",
    "正在断开 ": "Disconnecting ",
    "正在启动音频桥…": "Starting the audio bridge…",
    "没有可用的蓝牙适配器": "No Bluetooth adapter available",
    "没有可用的蓝牙适配器（USB 适配器被拔出，或驱动异常）":
        "No Bluetooth adapter (dongle unplugged or driver fault)",
    "没有已配对的设备。\n先在「系统蓝牙设置」里配对，再回来连接。":
        "No paired devices.\nPair one in Windows Bluetooth settings, then come back.",
    "没有更多项目": "No more items",
    "清晰": "Clarity",
    "漂移补偿上限越大越不容易断音，但变调越明显；输入增益用于修正监听源的采集电平差异":
        "A higher drift limit means fewer dropouts but more audible pitch shift; "
        "input gain corrects capture level differences",
    "点「单箱节拍」开始": "Click \"Single speaker\" to begin",
    "点「单箱节拍」或「双箱同步」开始":
        "Click \"Single speaker\" or \"Both speakers\" to begin",
    "点「完成并启动」后音频桥会立刻开始工作。别忘了在主界面点一次「设为默认输出」。":
        "The bridge starts as soon as you click \"Finish and start\". Don't "
        "forget to click \"Set as default\" once in the main window.",
    "点一下就应用": "One click to apply",
    "点一下，对应那只音箱会放一段音乐。听声音是从哪只音箱出来的。":
        "Click to play a clip through that speaker — listen to which one it comes out of.",
    "状态 ": "State ",
    "环绕矩阵": "Surround matrix",
    "电脑上有一个本地输出可以当「监听源」（板载声卡或显示器 HDMI）":
        "The PC has a local output usable as the tap device (onboard or monitor HDMI)",
    "画面延迟": "Visual delay",
    "监听源": "Tap device",
    "监听源   ": "Tap   ",
    "确认两边都出声，并把响度调平": "Confirm both play, and balance their loudness",
    "程序不能直接抓某个音箱的声音，只能抓某个输出设备的混音。所以需要一个「监听源」：所有应用的声音先流进它，程序从那里取。":
        "The app cannot capture a Bluetooth device directly; it captures the mix "
        "of an output device. That is what the tap device is for: everything "
        "plays into it and the app reads from there.",
    "空间定位": "Spatial",
    "系统报告：仍处于连接": "Windows reports: still connected",
    "系统报告：已断开": "Windows reports: disconnected",
    "系统报告：已连接": "Windows reports: connected",
    "系统报告：未连接 —— 可以点「连接」试试":
        "Windows reports: not connected — try \"Connect\"",
    "系统蓝牙设置": "Bluetooth settings",
    "系统里没有对应的音频端点 —— 蓝牙连上了但 A2DP 服务没起来":
        "No matching audio endpoint — Bluetooth is up but A2DP never started",
    "给这套配置起个名字（例如：客厅双箱）：":
        "Name this profile (e.g. \"Living room pair\"):",
    "继续挂起": "Continue pending",
    "缓冲": "Buffer",
    "缓冲 ": "Buffer ",
    "网络不可用": "Network unavailable",
    "自动估算": "Auto estimate",
    "自动估算完成，可继续手动微调": "Estimate done — fine-tune by hand if needed",
    "自动估算未完成": "Estimate incomplete",
    "自定义": "Custom",
    "至少要保留两只音箱——想换掉就改选上面那台设备。\n此处只从布局移除，不会解绑 Windows 配对。":
        "At least two speakers must remain — change the device above to swap one "
        "out.\nThis only removes it from the layout; the Windows pairing is untouched.",
    "蓝牙": "Bluetooth",
    "蓝牙免提": "BT hands-free",
    "蓝牙支持服务 bthserv：": "Bluetooth service bthserv: ",
    "蓝牙支持服务 bthserv：运行中": "Bluetooth service bthserv: running",
    "蓝牙支持服务：": "Bluetooth service: ",
    "蓝牙设备": "Bluetooth devices",
    "蓝牙设备…": "Bluetooth devices…",
    "蓝牙适配器：": "Bluetooth adapters: ",
    "蓝牙适配器：1 个可用": "Bluetooth adapters: 1 available",
    "角色": "Role",
    "解除配对": "Unpair",
    "让声音先流进一个本地输出，程序才能抓到":
        "Route audio into a local output so the app can capture it",
    "设为默认输出": "Set as default",
    "设备": "Devices",
    "设备不支持该服务": "Device does not support that service",
    "设备未连接": "Device not connected",
    "设备未连接，重试中…": "Device not connected, retrying…",
    "诊断": "Diagnosis",
    "诊断原因": "Diagnose",
    "试音校准": "Level check",
    "请先选择一个监听源": "Select a tap device first",
    "请先选择监听源设备": "Select the tap device first",
    "读不到「": "Cannot read \"",
    "调用失败：": "Call failed: ",
    "距离 ": "Distance ",
    "距离远近音量补偿": "Distance level compensation",
    "载入": "Load",
    "输入增益": "Input gain",
    "运行中": "Running",
    "还没有可载入的配置": "No profiles to load yet",
    "还没检测到可用输出": "No usable outputs detected yet",
    "这个程序把两只音箱拆成真正的左右声道：左声道只给 A，右声道只给 B。":
        "This app splits audio into real left/right: left goes to A only, right to B only.",
    "这只音箱还没选设备": "This speaker has no device selected",
    "这里才是混音台；主界面日常用不着":
        "This is the mixer; the main window is all you need day to day",
    "连接": "Connect",
    "退出": "Quit",
    "适配器 ": "Adapter ",
    "选 Bluetooth 的「Stereo」端点，别选 Hands-Free —— 那是免提单声道。":
        "Pick the \"Stereo\" endpoint, not Hands-Free — that one is mono.",
    "选两只音箱。左右可以随时互换，不影响其它设置。":
        "Pick the two speakers. You can swap L/R at any time without touching anything else.",
    "选中音箱": "Selected speaker",
    "选好之后，主界面右上角有个「设为默认输出」按钮，点一下才会把系统默认设备切过来。":
        "Once that's done, click \"Set as default\" in the main window to switch "
        "the system default device.",
    "配置存档": "Profiles",
    "配置完成": "All set",
    "采样率": "Sample rate",
    "采集  ": "Capture  ",
    "采集  —": "Capture  —",
    "采集  未连接，重试中…": "Capture  not connected, retrying…",
    "重新引导": "Run wizard again",
    "随时可以按窗口右上角关闭，之后从「高级设置 → 重新引导」再打开。":
        "You can close this any time; reopen it from Advanced → Run wizard again.",
    "需要管理员权限才能删除": "Administrator rights are required to delete this",
    "静音": "Mute",
    "音箱": "Speaker",
    "音色预设": "Presets",
    "音量": "Volume",
    "音量与对齐": "Level & alignment",
    "音频端点仍未出现 —— 试试把音箱关机再开机":
        "Audio endpoint still missing — try power-cycling the speaker",
    "音频端点已出现：": "Audio endpoint present: ",
    "音频端点已激活": "Audio endpoint active",
    "音频端点已经是活动状态": "Audio endpoint already active",
    "高级设置": "Advanced",
    "高通": "High-pass",
    "高音": "Treble",
    "高频 +6 dB，更通透": "Treble +6 dB, more air",
    "（无）": "(none)",
    "＋ 添加音箱": "+ Add speaker",
    "：已切换": ": switched",
    "：本来就是这个状态": ": already in that state",
    "：本来就没连上": ": was not connected",
    "：这只设备没有该服务（忽略）": ": device has no such service (ignored)",
    "语言已切换，主界面重启后生效": "Language switched — restart for the main window",
}
