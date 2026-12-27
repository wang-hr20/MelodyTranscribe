# MelodyTranscriber · Phase 1

本地命令行单旋律转谱。适合节奏较稳定的清唱、哼唱、口哨或独奏。输入中应当同一时刻仅有一个主要音高。程序不会分离伴奏或识别和弦。

## 快速开始

在项目根目录的 PowerShell 中执行。所有路径均相对于当前工作目录。

```powershell
python src/transcribe.py examples/calibration.wav --debug
python src/transcribe.py "D:\Music\个人练习.mp4" -o output
python src/transcribe.py --help
```

需要 Python 3.12 和 NumPy。若当前解释器没有 NumPy，可用自己的 Python 创建项目内环境，无需激活。

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r src/requirements.txt
.\.venv\Scripts\python.exe src/transcribe.py examples/calibration.wav
```

本机另有一套已通过测试的运行环境。若默认 Python 缺少依赖，可直接调用它，无需往 Inkscape 内安装任何包。

```powershell
& "C:\Program Files\Inkscape\bin\python.exe" src/transcribe.py examples/calibration.wav --debug
```

- 整型 PCM WAV 直接读取，支持 8、16、24 和 32 位，多个声道取均值。
- 其他格式优先使用环境变量 `FFMPEG_BINARY` 或 PATH 中的完整版 FFmpeg，也可安装可选的 `imageio-ffmpeg`。Windows 上另有系统媒体解码路径，已验证 H.264/AAC MP4。Windows 脚本仅对该 PowerShell 子进程指定 RemoteSigned，不改系统设置。其他格式取决于本机编解码器。FFmpeg 选择文件的第一条音频流。
- PDF 导出依赖 PATH 中的 Inkscape，已用 1.4.4 测试。没有 Inkscape 仍可用浏览器打开 SVG，或用 MuseScore 编辑 MusicXML。
- 示例为本地合成的音高和节奏测试信号。预期 16 个音、四小节、4/4、100 BPM。生成器在 `tests/test_pipeline.py`。

## 控制转谱

```powershell
python src/transcribe.py take.wav --bpm 96 --meter 3/4 --key D --debug
python src/transcribe.py take.mp4 --start 20 --end 40 --downbeat 20.75 --meter 4/4
python src/transcribe.py take.wav --fmin 100 --fmax 950 -o output/take2
```

| 参数 | 说明 |
|---|---|
| `--bpm` | 固定速度，单位为每分钟四分音符数。6/8 拍若附点四分音符为 80，传入 120。自动估计范围约 45–210，手动范围 20–400。 |
| `--meter` | 强制 2/4、3/4、4/4 或 6/8。自动只比较前三种，证据不足用 4/4 并提示。 |
| `--downbeat` | 选区内任一已知小节第一拍在原文件中的时间，单位秒。早于该参考点的音符仍会保留，可表示弱起。 |
| `--key` | 大调如 C、Bb、F#，小调如 Am、F#m。小调简谱的 1 对应关系大调主音。 |
| `--start`、`--end` | 原文件中的绝对秒数。先解码，再截取选区。 |
| `--fmin`、`--fmax` | 目标音域，默认 65–1800 Hz。缩小音域有助于减少部分八度错误。 |
| `-o`、`--output` | 输出目录，默认 output。同名结果会被覆盖，比较参数时用不同目录。 |
| `--debug` | 另存逐帧数据和诊断图。 |

## 从人工校正的音符 CSV 重新出谱

在项目根目录执行以下命令。工具直接读取音符表，不会重新分析录音，也不会改动输入 CSV。

```powershell
python src/from_csv.py examples/result/calibration.csv
python src/from_csv.py "examples/take_corrected.csv" --bpm 100 --meter 4/4 --key C
```

请使用音符 CSV，逐帧的 `*_frames.csv` 不适用。文件采用 UTF-8 编码、逗号分隔，可含 BOM。必需列为 `midi_pitch`、`start_s`、`end_s`。可直接编辑 `midi_pitch`，也可添加 `corrected_pitch`，填整数时优先使用它，留空时沿用原音高。八度修正对应 MIDI 编号加减 12。音符按时间顺序排列且不可重叠，以起止秒数为准，忽略 `duration_s`。

默认结果放在 `output/review/`，可用 `-o` 更改。同名校对结果会被覆盖。

- `*_review.wav` 是固定音量的合成纯音，保留每行起止时间、音符之间的空隙及开头静音，方便与录音对齐。若只校对从录音中间截取的片段，加 `--trim-leading` 可跳过首音前的静音。
- `*_review.mid`、`*_review.musicxml`、五线谱及简谱 SVG/PDF 使用量化后的时值。PDF 需要 Inkscape。可沿用原转录的 `--bpm`、`--meter`、`--key` 和 `--downbeat`，其中小节线时间仍按原文件秒数填写。若同一十六分音符格内有多个起音，终端会提示合并，WAV 中仍保留所有起音。

## 如何检查结果

- `*.svg`、`*.pdf` 是五线谱，带 `_jianpu` 的是简谱。跨小节长音拆分并加延音线。最后一个不完整小节用休止符补齐。
- `*.musicxml` 可编辑，`*.mid` 可试听量化后的结果。回放从乐谱开头开始，略去整小节的前导静音。
- `*.csv` 列出量化前的 MIDI 音高、原文件起止时间（秒）、实际发声时长、周期性分数和力度。69 对应 A4，440 Hz。周期性分数不是识别正确的概率。
- `*.json` 保存 BPM、拍号、调性、弱起长度、警告和乐谱事件。每四分音符 4 tick，每 tick 是一个十六分音符，pitch 为 null 表示休止。谱面第 0 tick 在原文件的时间为 `downbeat - pickup_ticks * 15 / bpm` 秒。网格 RMS 只表示起音到最近十六分音符格点的偏差，不能证明拍号或速度正确。
- `*_debug.svg` 以 12 秒分行。灰色为基频，蓝色为实际音符，橙色为量化后音符，粗竖线为小节线，下方为 RMS 包络。`*_frames.csv` 保存相同时间坐标下的逐帧结果。

若音高正确但时值普遍翻倍或减半，优先指定 `--bpm`。若整首小节线偏移，指定 `--meter` 和 `--downbeat`。若只在后半段逐渐错位，可能存在速度漂移，可分段处理。

## 实现与边界

`audio_io.py` 负责解码。 `pitch.py` 使用 FFT 加速的 YIN 差分函数，每约 6 ms 估计一次基频，再用平滑、滞回和能量谷分割起音。低于约 60 ms 的短音、没有明显能量变化的连续同音和较大滑音容易误判。

`rhythm.py` 按多种起音间隔拟合固定速度，用重复力度重音估计小节周期和相位。统一量化到十六分音符网格，发生碰撞时保留时长与周期性乘积较高的音并发出警告。缺少重音时默认从第一个音开始。当前不支持变速、变拍、三连音或复音。

`score.py` 按音级时长分布估计调性，生成 MusicXML 与 MIDI。`notation.py` 排版 SVG。短片段的调性和拍号有歧义，必要时手工指定。

## 回归测试

```powershell
python -B -m unittest discover -s src/tests -t src -v
```

Windows 视频测试用系统编码器临时生成带画面的 MP4，测试文件在运行后清理。所有自动化测试均使用合成信号或构造事件，无需下载音频。
