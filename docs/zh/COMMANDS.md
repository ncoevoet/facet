# 命令参考

> 🌐 [English](../COMMANDS.md) · [Français](../fr/COMMANDS.md) · [Deutsch](../de/COMMANDS.md) · [Italiano](../it/COMMANDS.md) · [Español](../es/COMMANDS.md) · [Português](../pt/COMMANDS.md) · **简体中文**

[退出码](#退出码) · [扫描](#扫描) · [预览与导出](#预览与导出) · [重新计算操作](#重新计算操作) · [人脸识别](#人脸识别) · [缩略图管理](#缩略图管理) · [诊断](#诊断) · [模型信息](#模型信息) · [权重优化](#权重优化成对比较) · [配置](#配置) · [标签标注](#标签标注) · [数据库校验](#数据库校验) · [数据库维护](#数据库维护) · [网页图库](#网页图库) · [常用工作流](#常用工作流)

> 下文使用的需求标签：`[GPU]` · `[8gb/12gb/16gb/24gb]` / `[12gb/16gb/24gb]` / `[24gb]`（VRAM 档位）。参见[功能需求对照表](INSTALLATION.md#各功能的要求)。

> **在 Docker 中运行？** 下文每条 `python facet.py …` 和 `python database.py …` 命令都要改成 `docker compose exec -u facet facet python facet.py …`。路径请写容器内看到的路径（`/data/photos/...`），不要写宿主机路径。参见[日常命令](INSTALLATION.md#日常命令)。

## 退出码

监控程序应结合所运行的命令来解读退出状态。

| 退出码 | 含义 |
|------|---------|
| `0` | 成功，包括没有新内容需要处理的扫描。 |
| `1` | 前置条件或运行时失败，包括锁文件无法使用。 |
| `2` | 命令行解析器拒绝了无效参数，或重试计划无效。对于 `validate_db.py --auto-fix`，表示某项修复失败。 |
| `3` | 使用 `--copy-keepers` 时，复制失败或所有保留照片都被跳过（预览中同样如此）。对于 `validate_db.py`，表示仍有问题未解决。 |
| `4` | 扫描有照片需要处理，但一张也没有保存：每个文件都失败，或必需的模型始终未能加载。GPU 线程已终止的扫描，或被商业许可拒绝的 `--pass`，则以 `1` 退出。 |
| `5` | 扫描无法读取所给的任何根目录。 |
| `75` | 另一个任务持有照片库锁。请稍后重试。 |
| `130` | 扫描、缩略图刷新或 Immich 堆叠同步被中断。 |

## 扫描

| 命令 | 说明 |
|---------|-------------|
| `python facet.py /path` | 扫描目录（多阶段模式，自动检测 VRAM） |
| `python facet.py /path --force` | 重新为所有文件评分，包括没有变化的文件，以及在旁边出现同名 JPEG 或 HEIF 之前已扫描过的 RAW 文件 |
| `python facet.py <file> --ai-edit` | 只为这些新文件评分并写入说明：导入的 AI 编辑版本放入其原图的连拍组，附加组件由其他照片制作的照片则单独保留；跳过整个照片库的处理步骤（AI 编辑导入和 `link_made_from` 会使用） |
| `python facet.py /path --single-pass` | 一次性加载全部模型；仅限 `legacy`/`8gb`（参见[处理模式](#处理模式)） |
| `python facet.py /path --pass quality` | 仅运行 TOPIQ 画质评分 |
| `python facet.py /path --pass quality-iaa` | 仅运行 TOPIQ IAA 美学价值评分 |
| `python facet.py /path --pass quality-face` | 仅运行 TOPIQ NR-Face 人脸画质评分 |
| `python facet.py /path --pass quality-liqe` | 仅运行 LIQE 画质评分与失真诊断 |
| `python facet.py /path --pass tags` | 仅运行标签标注（模型取决于 VRAM 档位） |
| `python facet.py /path --pass composition` | 仅运行 SAMP-Net 构图模式检测 |
| `python facet.py /path --pass faces` | 仅运行 InsightFace 人脸检测 |
| `python facet.py /path --pass embeddings` | 仅运行 CLIP/SigLIP 特征向量提取（不写入标签） |
| `python facet.py /path --pass saliency` | 仅运行 BiRefNet 主体显著性检测 |
| `python facet.py /path --db custom.db` | 使用自定义数据库文件 |
| `python facet.py /path --config my.json` | 使用自定义评分配置 |
| `python facet.py --resume` | 续跑上一次中断、失败或崩溃的扫描 |
| `python facet.py --retry-failed` | 重新处理上一次扫描中失败的文件（`--retry-failed all` 处理所有运行的失败文件） |
| `python facet.py /path --force-since 2026-01-01` | 与 `--force` 类似，但只处理最后一次扫描时间早于该日期的照片 |
| `python facet.py /path --watch` | 出现新照片并安静 30 秒后重新扫描（`--watch-debounce N`）。另外每 600 秒列出一次文件夹，以找到其他机器写入的照片（`--watch-poll N`，`0` = 关闭）。安装 `pip install watchdog` 可立即发现本机的更改 |
| `python facet.py /path --force-low-space` | 跳过扫描前的可用空间检查 |
| `python facet.py /path --force-library-lock` | 即使另一个任务持有照片库锁也照常运行。不安全：两个任务同时写入可能丢失结果 |

持续导入时，已经安静了一个完整防抖间隔的路径可在四个间隔后触发扫描（默认 120 秒）。文件变更触发的扫描失败后，无需等新事件，分别在一倍和两倍防抖间隔后重试，仍以连续失败三次为上限。任何扫描开始时仍在等待的照片都会被跳过，稍后再扫描；初始扫描及其重试也是如此。初始扫描失败时也会以同样方式重试，并保留包括 `--force` 在内的初始参数。

**编辑过和被替换的照片。** 扫描会把每个已知文件的大小与已存储的大小比较。如果不同，Facet 会打开该文件，把画面与已存储的缩略图比较。如果只有元数据变了（Lightroom、digiKam 或 Facet 写入的评分或关键词），分数保持不变，只存储新的大小。如果画面变了，照片会重新评分；星级、收藏、相册、手动标签、说明文字、手动设置的地点和日期以及类别覆盖都会保留。无法读取的文件，或最近 10 秒内有改动的文件，留到下一次扫描。如果某个程序向数千个文件写入了元数据，下一次扫描会把每个文件打开一次；您可以停止它，以后再扫描。以下情况不会被发现：字节大小完全相同的另一个画面，以及没有存储大小的照片（`--backfill-exif-meta` 会存储大小，但之后只能发现新的编辑；对于在此之前编辑过的照片，请用 `--force` 扫描其所在文件夹）。RAW 文件只有在显示另一个场景，或增大超过 32 KB（例如扫描时遇到尚未复制完的文件）时才算有变化。丢失超过 8 KB 但仍显示同一场景的 RAW 文件属于被截断：它保留原有分数，每次扫描都会重新检查。如果是某个程序把完整的文件变小了，请用 `--force` 扫描它所在的文件夹。`--pass`、`--force-since` 和 `--retry-failed` 不做此检查；`--dry-run` 只统计文件数量。在响应缓慢的驱动器上（例如网络文件夹，或在 Linux 或 Docker 中使用的 Windows 驱动器），扫描可能会对所有文件跳过此检查，并给出提示；编辑后请用 `--force` 扫描该文件夹。

**`--resume`** 还能恢复因崩溃、内存耗尽或断电而被终止的扫描：即状态仍为 `running`、且心跳早于 `processing.scan_stale_seconds`（默认 120）的运行。它沿用该次运行的目录。配合 `--force` 时，会跳过自该次运行开始后已重新评分的文件（配合 `--pass` 时，仅跳过该次运行新增的照片）。若另一次扫描看起来仍在运行，则拒绝启动。

未明确指定路径时，`--resume` 会跳过没有可复用扫描目录的运行，包括按文件清单重试的运行。若没有可续跑的目录扫描，请明确指定目录，或用 `--retry-failed` 重试单个失败文件。

**睡眠。** 扫描或其他持有照片库锁的命令运行期间，Facet 会阻止 Windows 电脑或 Mac 自动进入睡眠；显示器仍可关闭。只有命令启动时电脑已接通电源，才会这样做。`--watch` 等待新照片期间，电脑可以睡眠。在 Linux 和 Docker 中，Facet 不改变睡眠设置。

**供监控程序使用的退出码。** `0` 表示扫描已运行（或没有发现新内容）；`4` 表示有照片需要处理但一张也没有保存；`5` 表示它根本没有看到照片库——每个扫描根目录都缺失或无法读取（例如失效的网络挂载），因此定时扫描会明确失败，而不是报告“没有新文件”；`1` 也涵盖打分线程（scoring worker）中途崩溃——它未处理到的照片已记入扫描失败，用 `--retry-failed` 即可补完；`75` 表示照片库锁被另一个任务持有。`--watch` 既不把 `4` 视为成功，也不视为失败，除 `75` 外的其他所有非零退出码都会计入其连续失败后放弃的次数。 由文件变更触发的扫描若超过宽限的 6 小时超时，会被终止并计为一次失败，挂死的子进程不会让 watch 永远不放弃；初始扫描不受此限，因为首次监视大型图库（或初始 `--force`）本就可能耗时更久。`--watch` 会把 `--force-since`、`--single-pass` 和 `--pass` 转发给它启动的每一次扫描，而 `--force` 只转发给初始扫描（对每次由变更触发的扫描都强制执行，会每次都重新评分整个照片库）；一次性的工作清单 `--retry-failed` 和 `--retry-plan` 与 `--watch` 一起使用时会被拒绝，并且 `--watch` 还至少需要一个要监视的路径。 路径解析或权限错误只会将受影响的根目录标记为不可用。watch 的初次扫描遇到照片库忙锁时，会在 debounce 间隔后重试，无需等待文件事件，并保留包括 `--force` 在内的初始参数；后续文件事件触发的扫描仍为增量扫描。

监视模式通过两种方式发现新照片。装有可选包 `watchdog` 时，系统会在更改发生时立即通知。网络驱动器（SMB、NFS，或 WSL 中的 Windows 驱动器）不会通知其他机器写入的内容，因此监视模式还会每 10 分钟列出一次文件夹：这类照片会在该时间内被发现。每张新照片都要等文件大小和日期在安静期内不再变化后才会扫描。`--watch-poll SECONDS` 可更改间隔；`0` 关闭列出，此时必须安装 `watchdog`。间隔越短，对服务器的请求越频繁，也可能让休眠的硬盘无法休眠。完成一次完整扫描后，后续每次扫描只查看包含新照片或已更改照片的文件夹；扫描后的步骤仍覆盖整个照片库。以下情况下，新照片或已更改的照片会再次触发对所有文件夹的扫描：上一次完整扫描已超过一天、某次扫描失败或没有保存任何照片，以及被监视的文件夹或包含已知照片的文件夹曾无法读取。因此，在其他机器上编辑过的照片，如果其文件夹中没有新照片，可能要等到那次扫描。使用 `--watch-poll 0` 时，每次扫描都会查看所有文件夹。

没有 `watchdog` 时（例如在 Docker 镜像中），监视模式只靠列出文件夹工作，并在启动时说明。如果某个文件夹无法监视（例如达到系统的 inotify 上限），或监视后来停止，会报告其路径，并改由列出文件夹来发现照片；使用 `--watch-poll 0` 时，需重新启动监视模式才能再次监视该文件夹。文件夹消失后又恢复时，列出文件夹也会将其重新纳入，其中的旧照片不会被当作新照片；其间漏掉的新照片会由下一次启动的扫描读取。启动监视模式时仍在复制的照片视为已存在，因此第一次扫描可能读到不完整的文件。网络驱动器失去响应时，所有文件夹都要等到它恢复响应。启动时如果没有任何文件夹可读，监视模式以退出码 `1` 结束；使用 `--watch-poll 0` 时，不再有受监视的文件夹也会如此。

### 扫描记录

Facet 会记录每次扫描（状态、模式、目录、计数器）以及每个文件的错误。Ctrl+C 会把该次运行标记为 `interrupted`，以便 `--resume` 接续。被中断的扫描以退出码 130 结束。失败的文件会被列出，且只有 `--retry-failed` 才会重试。如果之后的完整扫描保存了其中某张照片，该照片会在扫描结束时从列表中移除。查看器根据命令行的 `@FACET_PROGRESS` 行显示扫描进度。若一次扫描没有保存任何照片，则以退出码 4 结束（所有文件均失败，例如必需的模型未能加载）；无事可做的扫描以 0 结束，除非每个扫描根目录都缺失或无法读取（退出码 5，见上文），`--watch` 在退出码 4 之后仍会继续监视。若另一个任务持有照片库锁，扫描会被跳过并以退出码 75 结束；`--watch` 不将其计为失败，并在下一个静默期后重试该批文件。连续 3 次扫描失败（含初始扫描）后，`--watch` 停止并以退出码 1 结束。

**扫描在照片保存之后停止时。** 针对整个照片库的步骤（连拍、包围曝光与全景、标签、时刻、废片、向量）在最后一张照片之后运行。如果扫描在这些步骤完成之前被停止或崩溃，下一次扫描会运行它们，即使没有发现新照片，或者一张新照片也无法保存（此时仍以退出码 `4` 结束）。该次运行在查看器的扫描记录中显示为 `post-scan`。如果该次运行本身失败（退出码 1）或崩溃，之后没有保存任何新照片的扫描只会记录一条警告：请先排除原因，然后运行一次 `python facet.py <文件夹> --resume`。保存了新照片的扫描也会运行这些步骤。`--dry-run`、`--ai-edit` 以及查看器中对失败文件的重试从不运行它们。

**扫描时间很长时。** 图库不必等到最后一张照片才把连拍和包围曝光显示为一组：Facet 也会在两个分块之间进行分组，第一次在 2 小时之后，此后最多每 2 小时一次。上一次分组用时越长，间隔就越长，因此分组约占扫描时间的 1 % 以下；每次分组会在日志中留下一行。结束时的步骤仍会运行并确定最终结果；在此之前，一个组可能还会增加照片，最佳照片也可能改变。全景要到最后才会标记：在此之前请不要筛选其中的照片。内存不足时、照片库中已有全景时、单阶段扫描时以及在 Mac 上，Facet 会把所有分组留到最后进行。

### 处理模式

**多阶段（默认）：** 检测 VRAM 并按顺序加载模型。每个阶段加载自己的模型、处理全部照片，然后卸载，因此即使 VRAM 有限也能运行高质量模型。在有足够空闲显存的 CUDA GPU 上，InsightFace 等小模型，或只需一个阶段的扫描的所有模型，会在分块之间保持加载（`keep_loaded`，见 [CONFIGURATION.md](CONFIGURATION.md)）。

**单阶段（`--single-pass`）：** 一次性加载全部模型。速度更快，但需要更多 VRAM。

- 它用 CLIP+MLP 评分头为美学评分，因此适用于 `legacy` 和 `8gb` 配置档。
- 在 `12gb`、`16gb` 和 `24gb` 上，美学模型是 TOPIQ，只有多阶段运行才会使用它。单阶段请求（`--single-pass` 或 `processing.mode: "single-pass"`）会记录一条警告并改为多阶段运行。
- `--pass NAME` 和 `--dry-run` 不做此检查。
- 商业模式下保留单阶段，因为那里由原生 Q-ReAlign 为美学评分。

**升级说明：** 旧版本在 `12gb`/`16gb`/`24gb` 上做单阶段扫描时，会为每张照片保存中性的 5.0 美学评分。请用 `--force` 以多阶段重新扫描这些文件夹。找出它们：`SELECT path FROM photos WHERE scoring_model = 'topiq' AND aesthetic = 5.0 AND topiq_score IS NULL`。

**指定阶段（`--pass NAME`）：** 只运行一个阶段，用于更新部分指标而无需完整重新处理。

| 阶段 | 模型 | 输出 | VRAM |
|------|-------|--------|------|
| `quality` | TOPIQ | `aesthetic` 评分（0-10） | 约 3.5 GB |
| `quality-iaa` | TOPIQ IAA | `aesthetic_iaa`（艺术价值，基于 AVA 训练） | 约 1.4 GB |
| `quality-face` | TOPIQ NR-Face | `face_quality_iqa`（人脸画质） | 约 1 GB |
| `quality-liqe` | LIQE | `liqe_score` 加失真诊断（模糊、过曝、噪点） | 约 1.8 GB |
| `tags` | CLIP / Qwen VLM | 来自所配置词表的语义标签 | 0-18 GB |
| `composition` | SAMP-Net | `composition_pattern`（8 种模式）＋ `comp_score` | 约 0.8 GB |
| `faces` | InsightFace buffalo_l | 人脸、关键点、闭眼、识别特征向量 | 约 1 GB |
| `embeddings` | CLIP ViT-L-14 或 SigLIP 2 NaFlex | 用于相似度和标签标注的 `clip_embedding` | 3.5-4.3 GB |
| `saliency` | BiRefNet_dynamic | `subject_sharpness`、`subject_prominence`、`subject_placement`、`bg_separation` | 约 3 GB |

多遍扫描使用单调时钟。EXIF 批处理耗时是 exiftool 的执行秒数，主要在后台线程上，趁当前块处理时读取下一块的 EXIF（第 0 块以及预取遗漏的路径同步读取），因此不属于解码耗时；EXIF 等待是解码被阻塞于获取 EXIF 的时间，属于解码耗时的一部分，同时也计入 EXIF 批处理秒数。回退读取的工作线程累计秒数已包含在解码耗时中；并行回退可能重叠。聚合和保存是扫描线程上分别计时的区间；保存包括结果准备和提交，不仅是 SQL。完整扫描在解码照片的同一处、通过同一次打开文件来生成每张照片的缩略图（RAW 只打开一次），因此缩略图耗时是解码池的 worker 秒数（缩放和 JPEG 编码），不是扫描线程区间，而此前在扫描线程上读取内嵌预览的耗时现在计入解码耗时。受限遍次跳过聚合和照片缩略图。现有解码与模型加载的重叠以及嵌套的图像平面重建计时保持不变：请勿累加所有计时，也不要将 EXIF 工作线程秒数解释为总耗时百分比。单遍扫描不在本次计时范围内。收集基线时，将固定的 500 张 RAW/JPEG 副本扫描到临时数据库，保留最终摘要，并记录版本、配置档、工作线程数、分块大小、存储和缓存条件。在相同条件下重复以进行比较。未提供参考照片集或前后基准测试；不声称速度提升。

扫描摘要还会输出每个模型的耗时（推理，以及未与解码并行的模型加载；与解码重叠的加载单独列出），并输出一个 `Stages` 块：扫描线程一行 `busy / wait / occupancy`（`scan`，为其串行阶段之和，这些阶段已在耗时明细中，外加其唯一的等待，即等待解码），以及解码池每个阶段一行（`decode` 为图像加载，包括读取 RAW 的内嵌预览，`thumbnail` 为已存储缩略图的缩放和 JPEG 编码，`analyze` 为单张照片 worker 其余部分，`exif_fallback` 和 `exif_batch`，后者是与上一块并行运行的批量 exiftool 调用），随后是没有任何计时器覆盖的时间。池阶段以 worker 秒计，因此占用率为 worker 秒除以池大小乘以解码墙钟时间，`exif_batch` 除外，其占用率为 exiftool 秒数除以整个扫描的墙钟时间。`facet.py` 还会为每个完成的扫描后步骤记录一行 `Post-scan <step>: N.Ns`，即使该次运行随后被中断或失败；整个扫描后处理完成后，并在任何 `--auto-cull` 之前，再记录一行 `Process wall:`，把整个进程拆分为启动、评分、扫描后处理和其他。这些只是测量，不会改变扫描的评分。

在 CUDA GPU 上，一个 chunk 解码完成后，同一个解码 worker 会在当前 chunk 的模型运行期间开始解码下一个 chunk 的前几张照片，数量取决于可用内存、Windows commit 余量和内存监视器的增长阈值（第一个 chunk、启用自动调整时短于内存监视器的间隔的 chunk 之后，或 `keep_in_ram: "never"` 时为零；RAM 缓存保留的模型与没有提前解码时相同）。chunk 边界不受影响，其余照片照常解码；自动调整会拿到提前解码所占的字节数，并从其用于判断的读数中扣除，因此在增长阈值附近，一次增长可能晚一个 chunk 发生。提前解码失败的照片（加载失败，含内存不足）会在其 chunk 开始时重新解码一次，只有再次失败才会上报；提前解码时抛出超时错误的照片只上报一次，不再重新解码（加载器因超时放弃的 RAW 解码也算超时）。chunk 的 EXIF 与没有提前解码时一样在该 chunk 开始时读取。摘要中的 `Decode-ahead: X photos in Y chunks (Z re-decoded)`（仅在提交过提前解码时输出）表示以这种方式解码了多少张。它们的解码时间与上一个 chunk 的推理重叠，因此 `Decode wall` 不再是扫描线程等待时间（即 `I/O wait`）的一部分。结果完全相同。

## 预览与导出

| 命令 | 说明 |
|---------|-------------|
| `python facet.py /path --dry-run` | 对 10 张样本照片评分但不保存 |
| `python facet.py /path --dry-run --dry-run-count 20` | 对 20 张样本照片评分 |
| `python facet.py --export-csv` | 把全部评分导出为带时间戳的 CSV |
| `python facet.py --export-csv output.csv` | 导出到指定的 CSV 文件 |
| `python facet.py --export-json` | 把每个已存储的指标导出为带时间戳的 JSON |
| `python facet.py --export-json output.json` | 导出到指定的 JSON 文件 |
| `python facet.py --export-manifest` | 写入 `facet_manifest.json`，供 Lightroom Classic 增效工具等外部工具使用 |
| `python facet.py --export-manifest /path` | 把清单限定为某个路径下的照片 |
| `python facet.py --export-manifest --user alice` | 多用户模式：使用 Alice 的评分（标签和评分仍为全局） |
| `python facet.py --import-lightroom FILE` | 导入增效工具的星级、留用和淘汰；以 Lightroom 为准 |
| `python facet.py --import-lightroom FILE --user alice` | 多用户模式：写入 Alice 的评分；在多用户安装上**必须**指定 |
| `python facet.py --import-sidecars` | 从 XMP 附属文件导入评分、标记、保留/淘汰、手动 GPS 和关键字 |
| `python facet.py --import-sidecars /path` | 仅导入某个路径下照片的附属文件 |
| `python facet.py --import-sidecars /path --dry-run` | 打印变更和冲突的 JSON 计划；不写入任何内容 |
| `python facet.py --import-sidecars /path --sidecar-fields keywords,gps` | 仅导入这些字段组：`review`（星级、收藏、淘汰、保留）、`gps`、`keywords`（默认：全部） |
| `python facet.py --import-sidecars /path --overwrite-sidecar-review` | 即使存在较新的本地编辑（`newer_local_edit`）也应用审核字段；请先用 `--dry-run` 预览 |
| `python facet.py --import-sidecars --user alice` | 多用户模式：把评分和保留/淘汰导入 Alice 的账户，仅限她可见的照片 |
| `python facet.py --import-sidecars --sidecar-naming full` | 读取 `<image.ext>.xmp` / `<image.ext>.facet.xmp`（默认）；较新的文件优先，但如果该 `.facet.xmp` 不含评价，则星级、标签和决定取自 `<image.ext>.xmp` |
| `python facet.py --import-sidecars --sidecar-naming basename` | 读取 `<image>.xmp`（去掉扩展名）；拒绝共享基本名 |
| `python facet.py --import-sidecars --sidecar-naming auto` | 两种命名都接受；两者同时存在的照片会被跳过 |
| `python facet.py --import-sidecars --overwrite-manual-gps` | 用附属文件中的位置替换 Facet 中已设置的手动 GPS |
| `python facet.py --export-sidecars` | 为全部照片写入或合并 `<image>.xmp` 附属文件 |
| `python facet.py --export-sidecars /path --reconcile-keywords` | 同时移除不再存在的 Facet 自有关键字（需要 ExifTool） |
| `python facet.py --export-sidecars /path` | 仅导出某个路径下照片的附属文件 |
| `python facet.py --export-sidecars --user alice` | 多用户模式：导出 Alice 的评分和保留/淘汰，仅限她可见的照片 |
| `python facet.py --export-sidecars --embed-originals` | 同时把元数据写入 JPEG/HEIC/TIFF/PNG/DNG 原始文件**本身** |
| `python facet.py --export-sidecars --score-to-stars` | 对你没有评过分、且文件中没有自带星级的照片，以及你在 Facet 中重置过星级的照片，由评分推导出 `xmp:Rating` |

如果选中的 XMP 附属文件在读取期间消失或发生变化，导入会跳过该照片并继续。请在附属文件稳定后重新导入。

**试运行。** 在 `12gb`/`16gb`/`24gb` 上，美学一列显示 `n/a`，因为 TOPIQ 只在真实扫描中运行（商业模式下显示 Q-ReAlign 评分）。综合评分把它按中性的 5.0 计算。

**CSV 与 JSON。** `tags` 列只含 AI 标签；不包含[手动标签](VIEWER.md#手动标签)。在 JSON 中，每张照片的 `scores` 对象包含每个已存储的指标；NULL、非有限数字与 BLOB 均为 `null`。JSON 导出会拒绝覆盖数据库本身或其 `-wal`/`-shm`/`-journal` 文件。

**清单。**

- 可选参数限定的是*导出哪些照片*。文件始终是工作目录中的 `facet_manifest.json`。
- 它携带 `star_rating`/`is_favorite`/`is_rejected`（全局，或指定 `--user` 的）、`is_burst_lead`、AI 标签加手动标签，以及一个 `pending_corrections` 计数。非零计数会打印一条指向 `--detect-panoramas` 的警告。
- _清单版本 2_ 新增 `burst_group_id`、`sequence_kind`、`sequence_group_id` 和 `score_stars`（评分经 `xmp_export.score_to_rating` 换算）。为此构建的增效工具会拒绝更早的清单：请重新导出。见 [Facet 增效工具](INTEROP.md#facet-增效工具星级留用旗标元数据字段与关键字)。

**`--import-lightroom`** 读取增效工具自己的导出文件 `facet_lightroom_state.json`（`{"format":"facet-lightroom-state","version":1,"photos":[...]}`），而不是清单。格式错误的文件会在任何写入之前被拒绝。文件携带的每个字段都以 Lightroom 的值为准；省略的字段保留 Facet 的值。它会打印 `matched=… unmatched=… changed=…`。见 [Lightroom → Facet](INTEROP.md#lightroom--facet)。

**元数据双向同步。** Facet 会把评分、颜色标记、关键词、照片描述和已命名的人脸区域写入标准的 `<image>.xmp` 附属文件，Lightroom、darktable、digiKam、immich 等都能读取。

- 除非你加上 `--embed-originals`（仅限 JPEG/HEIC/TIFF/PNG/DNG；RAW 绝不会被改动），否则原始文件永远不会被修改。
- 如果文件已包含导出要写入的全部内容，则保持原样（包括文件时间），并计为 `unchanged`，但有[一个例外](INTEROP.md#哪些内容会流转)。使用 `--embed-originals` 时，原始文件也是如此。
- 关键字是 AI 标签加上你的[手动标签](VIEWER.md#手动标签)。它们只会被添加，除非 `--reconcile-keywords` 移除 Facet 之前写入的关键字；外部关键字会保留。参见[手动标签与 XMP 关键字](INTEROP.md#手动标签与-xmp-关键字)。
- 嵌入和关键字合并需要 **exiftool**。没有它时，Facet 会写入纯 XML 附属文件。
- 摘要会统计已写入、未更改、已嵌入、缺失和失败的文件。任何写入错误都会以退出码 1 结束，包括部分成功的导出；已完成的文件仍保持写入。缺失的原始文件会被跳过并计数，单凭这一点不会使命令失败。选择为空时以 0 退出。

**附属文件导入。**

- 导入的关键字会成为[手动标签](INTEROP.md#手动标签与-xmp-关键字)；不需要 `--migrate-tags`。
- Facet 决定（保留、淘汰或未决定）同样采用“较新者优先”检查，即使旁边没有标准评分或标记也是如此。
- 使用 `--user` 时，关键字和 GPS 仍为全局。使用 `--export-sidecars --user` 时，关键字、GPS 和拍摄日期仍为全局。
- 附属文件如何与本地编辑比较：[附属文件导入预览与冲突](INTEROP.md#附属文件导入预览与冲突)。

### Immich 同步

把 Facet 的评分和收藏推送到 [Immich](https://immich.app/) 服务器（单向，Facet → Immich，仅使用 REST API）。资源按 `originalPath` 匹配，使用 `immich` 配置块中的路径前缀映射。

| 命令 | 说明 |
|---------|-------------|
| `python facet.py --immich-test` | 检查连接和 API 密钥（`immich.url` ＋ `immich.api_key`，以 `x-api-key` 发送） |
| `python facet.py --immich-sync` | 推送星级评分（1–5）和收藏；遵循 `--dry-run` 和 `--user` |
| `python facet.py --immich-sync --dry-run` | 报告将会发生的变化，但不写入 |

只发送 1–5 的评分（绝不发送 0/−1）。还可选择用一个精选照片相册收集评分高于阈值的照片。参见[配置 — Immich 同步](CONFIGURATION.md#immich-同步)。

### Immich 堆叠计划

这些命令接受 `--config`、`--db` 和 `--user`；多用户模式须有已存在的所有者。预览不会写入。应用需要已审阅的计划摘要。

| CLI | |
|---|---|
| `python facet.py --immich-stacks-plan import --stack-plan-out NEW_JSON` | 预览远程堆叠的本地导入 |
| `python facet.py --immich-stacks-plan push --stack-id UUID --stack-plan-out NEW_JSON` | 预览本地堆叠的远程创建 |
| `python facet.py --immich-stacks-apply PLAN_JSON --ack-stack-plan SHA256` | 应用已审阅的计划 |

- 重复 `--stack-id UUID` 可选择来源组。
- `--stack-plan-out NEW_JSON` 会写入一个新的私有文件（POSIX `0600`），并且绝不覆盖已有文件。在 Windows 上，请选择访问控制列表（ACL）仅允许你的账户访问的文件夹。
- 上限：1000 组、每组 1000 个成员、总计 20000 个成员、16 MiB。
- 映射不完整和重叠会跳过整组。已有的组绝不会被更新。

参阅[权限、冲突及远程竞争限制](IMMICH.md#手动堆叠导入和推送)。

## 重新计算操作

这些命令用于更新指标或派生新数据，而无需重新运行完整的评分流水线。多数命令复用已存储的缩略图和关键点，对 CPU 负担很轻；涉及 AI 的条目（例如 `--generate-captions`）需要 GPU。

| 命令 | 说明 |
|---------|-------------|
| `python facet.py --recompute-average` | 根据已存储的指标重新计算综合评分和类别（不重新读取任何图像） |
| `python facet.py --recompute-category portrait` | 只重新计算单个类别的评分 |
| `python facet.py --tag-untagged` | 只为尚无标签的照片打标签，使用已存储的特征向量。在 `12gb`/`16gb`/`24gb` 上，还会对 Facet 引入排序之前视觉模型写出的标签进行排序；之后请运行 `--recompute-average` |
| `python facet.py --recompute-tags` | 使用所配置的模型重新标注全部照片 |
| `python facet.py --recompute-tags-vlm` | 使用 VLM 标注器重新标注全部照片 |
| `python facet.py --detect-moments` | 为新照片标注其叙事时刻（每次扫描后运行） |
| `python facet.py --recompute-moments` | 为整个照片库重新标注叙事时刻 |
| `python facet.py --discover-moments` | 根据你的照片描述提出一份时刻词表，写入 `scoring_config.discovered.json` |
| `python facet.py --detect-junk` | 标出截图、文档、收据、表情包和幻灯片（每次扫描后运行） |
| `python facet.py --recompute-junk` | 为整个照片库重新评估 `junk_kind` |
| `python facet.py --recompute-saliency [路径]` | `[GPU]` 从已存储的缩略图重新计算主体显著性；`--force` 全部重做。给出路径（文件或文件夹）时，只重算存放在这些路径下的照片 |
| `python facet.py --recompute-composition-cpu` | 用基于规则的方法，根据已存储的缩略图重新计算每张照片的构图分数、引导线和构图交点（CPU，任意档位）。**会替换 SAMP-Net 的构图分数**；`--recompute-composition-gpu` 可将其恢复 |
| `python facet.py --recompute-composition-gpu` | `[GPU]` 用 SAMP-Net 根据已存储的缩略图重新计算每张照片的构图分数和构图模式；也可在 CPU 上运行，但较慢。引导线和构图交点保持不变 |
| `python facet.py --backfill-composition` | 根据已存储的缩略图补全缺失的构图数值；绝不替换扫描测得的数值。包含在 `--upgrade-db` 中 |
| `python facet.py --recompute-iqa` | `[GPU]` 从已存储的缩略图补齐缺失的 TOPIQ IAA、NR-Face 和 LIQE 评分。所有档位都可运行；在 CPU 上（`legacy`）慢得多。按批次流式处理，因此在大型图库上内存保持平稳；可安全中断并重新运行。当 [`iqa_extended.qrealign` 开启](CONFIGURATION.md#扩展-iqa-层可选)时，也会补齐 Q-ReAlign。 |
| `python facet.py --detect-text` | 把图像中的文字读入 `ocr_text`，使搜索能找到它（需手动开启，见说明） |
| `python facet.py --recompute-text` | 对整个照片库重新运行 OCR |
| `python facet.py --recompute-colors` | 提取主色调与冷暖色温，写入 `dominant_hue` / `color_temp`（CPU，快速） |
| `python facet.py --recompute-form` | 重新计算对称性、平衡感、边缘熵、分形复杂度和色彩和谐度（CPU） |
| `python facet.py --recompute-skin-tone` | 重新计算人像肤色自然度（CPU；仅作为点评中的参考说明） |
| `python facet.py --recompute-distortions` | 标注可能的失真（运动模糊、偏色……），并与 `liqe_score` / `noise_sigma` 做相关性分析（仅供参考） |
| `python facet.py --upgrade-db` | 迁移 schema 并运行完整的回填链（见说明） |
| `python facet.py --recompute-blinks` | 从已存储的关键点重新计算闭眼检测（CPU，快速） |
| `python facet.py --recompute-eyes-expression` | 根据已存储的人脸重新计算照片级的睁眼评分（主要人脸）与表情评分（CPU，快速；只写入有变化的照片） |
| `python facet.py --recompute-face-signals` | 从已存储的关键点回填每张人脸的睁眼与微笑评分（CPU，快速） |
| `python facet.py --recompute-burst` | 重新计算连拍分组（记录 `Burst state: N rows changed`） |
| `python facet.py --detect-sequences` | 检测包围曝光和全景照片组（每次扫描后运行；见说明） |
| `python facet.py --detect-panoramas` | 根据已存储的缩略图检测全景照片组（先运行包围曝光检测；CPU） |
| `python facet.py --detect-duplicates` | 通过 pHash 检测重复照片（记录 `Duplicate state: N rows changed`） |
| `python facet.py --sweep-dedup-thresholds [labels.json]` | 评估近似重复的余弦阈值（有标注时给出精确率/召回率） |
| `python facet.py --generate-captions` | `[GPU]` `[12gb/16gb/24gb]` 使用 VLM 生成 AI 照片描述 |
| `python facet.py --translate-captions` | 把英文照片描述翻译成所配置的语言（CPU，MarianMT） |
| `python facet.py --extract-gps` | 把 EXIF GPS 复制到数据库；跳过在查看器中设置过的位置 |
| `python facet.py --rescan-gps` | 为全部照片重新提取 EXIF GPS（覆盖）；跳过在查看器中设置过的位置 |
| `python facet.py --recompute-embeddings` | 为全部照片重新计算 CLIP/SigLIP 特征向量（更换模型后必须执行） |
| `python facet.py --score-topiq` | `[GPU]` 对每张带缩略图的照片重新计算 `topiq_score`（覆盖） |
| `python facet.py --backfill-exif-meta` | 用 exiftool 为文件大小仍为空的照片重新读取文件大小、曝光补偿、闪光灯、白平衡、测光模式、曝光模式、作者和版权，不重新评分。需要 exiftool；可续跑（每 500 张照片提交一次）；exiftool 无法读取的文件保持为空并被计数（参见 `python database.py --cleanup-missing-photos`） |
| `python facet.py --backfill-focal-35mm` | 为缺少等效 35mm 焦距的照片从 EXIF 回填该值 |
| `python facet.py --backfill-clipping` | 从已存储的直方图推导各通道的溢出百分比（可续跑） |
| `python facet.py --backfill-raw-companions [PATH]` | 记录哪些 JPEG/HEIF 照片旁边有同名 RAW（图库的*有 RAW 配对文件*筛选）。每个文件夹只列一次，不解码任何图像。指定 PATH 时，只处理该文件夹及其下级中的照片（可用相对路径）。已有的图库需要扫描一次或运行此命令后，该筛选才能匹配到照片 |
| `python facet.py --recompute-silhouette` | 用基于人脸的规则重新推导 `is_silhouette`（见说明） |
| `python facet.py --repair-int-columns` | 对外部 EXIF 写入工具存入整数列（例如 ISO）的小数值取整 |
| `python facet.py --repair-neutral-iqa` | 清除 1.20 之前存入的虚假中性 5.0 IQA 评分（见说明） |
| `python facet.py --compute-recommendations` | 分析数据库并显示评分摘要 |
| `python facet.py --compute-recommendations --verbose` | 显示详细统计信息 |
| `python facet.py --compute-recommendations --apply-recommendations` | 自动应用评分修正；仅供参考的内容（例如各类别的平均分）不会应用 |
| `python facet.py --compute-recommendations --simulate` | 预览预计产生的变化 |

**`--dry-run`** 可预览扫描、`--import-sidecars`、`--detect-moments` / `--recompute-moments`、`--detect-junk` / `--recompute-junk`、`--recompute-silhouette` 和 `--immich-sync`。针对已存储数据的预览以只读方式打开现有数据库，不迁移其结构，也不改变其日志模式。其他会写入数据库、配置、导出文件或报告的命令会在执行前以退出码 2 拒绝 `--dry-run`，包括 GPS 提取与重新扫描、模型重新计算与训练、人脸聚类、推荐以及附属文件（sidecar）导出。只有在确实要应用时，才在不带 `--dry-run` 的情况下运行这些命令。`--auto-cull` 有自己默认仅预览的流程，见下文。

**`--recompute-average`** 不保留快照：如需回退，请恢复某个权重快照并重新计算。从 1.20 或更早版本升级后，先运行 `--recompute-silhouette`，再把本命令运行两次。第一遍会存储新的百分位，所以第二遍仍会改动一些行。

**时刻。**

- `--detect-moments` 把每条新描述只编码一次写入 `caption_embedding`。对既有照片库的首次回填最好使用 GPU；可加 `--limit N` 先在样本上试运行。
- 对 `--recompute-moments`（或 `--detect-junk`）加上 `--dry-run --verbose` 可预览而不写入。
- `narrative_moments.vlm_tiebreak`（12gb/16gb/24gb）：设置了 `narrative_moments.vlm_tiebreak.enabled` 时，该档位的 VLM 会重新分类低置信度的帧。
- `--discover-moments` 对已存储的描述向量聚类，并为每个簇命名。它绝不会改写正在使用的配置。请先运行 `--detect-moments`；用 `--discover-min-cluster-size N` 调整。
- 当 `narrative_moments.caption_min_confidence > 0` 时，`--generate-captions` 会跳过未标注、`other` 和低置信度的照片。

**废片。** 干净的照片会被标记为 `not_junk`，因此之后的运行只检查新照片。

**`--detect-text`** 需手动开启：要求 `scoring_config.json` 中的 `ocr.enabled` 并 `pip install easyocr`。参见[配置 — OCR](CONFIGURATION.md#ocr)。

**`--detect-sequences`** 先根据 EXIF 找出包围曝光，再根据缩略图几何关系找出全景，并把每个连拍分组的代表帧移到其基准曝光帧上。它也会在 `--upgrade-db` 中运行。在它运行之前，查看器的**包围曝光**／**全景**／**HDR 全景**选片视图以及 `hide_brackets` / `hide_panoramas` 开关都不起作用。每次运行都会重新标注整个照片库，因此在你剔除旧的代表帧之后，重新运行它（或 `--detect-panoramas`）会选出新的代表帧。

**`--upgrade-db`** 迁移 schema 并运行：extract-gps、recompute-iqa、saliency、backfill-composition、face-signals、blinks、eyes-expression、burst、detect-sequences、average、detect-duplicates。它保留人脸已有的睁眼评分：对于旧版本在没有 MediaPipe 的情况下扫描的照片，请先运行 `--recompute-face-signals --force`；它会重新计算每张人脸，同时也会覆盖 MediaPipe 的评分。它可安全重复运行，绝不替换扫描测得的构图数值，并跳过生成描述等重步骤。它还会把被 pillow-heif 1.6 弄成横置的 HEIF 缩略图（连同其人脸）转回正向，并用简单规则重新计算其构图分数（`--recompute-composition-gpu` 可恢复 SAMP-Net 的分数）；原始文件绝不会被写入。无法读取的 HEIF 文件会在下一次运行时重试。

**`--recompute-composition-cpu`** 会用简单规则取代 SAMP-Net 的评分，而这些规则与人的评价吻合得较差。对于已用 SAMP-Net 评分的图库，请使用 `--recompute-composition-gpu`。该命令和 `--backfill-composition` 每处理 500 张照片保存一次：查看器中的保存不再需要等待整个任务结束，中断的任务也会保留已保存的结果。要完成任务，请再次运行同一命令；`--backfill-composition` 只处理剩余的照片，`--recompute-composition-cpu` 则从头开始。

**`--recompute-silhouette`** 只读取数据库，按批提交，并遵循 `--dry-run`。

- 报告按照片的人脸框与缩略图的对应情况分组：`exact`、`scaled`、`count_mismatch`（匹配方式尚未经过验证）、`other`。
- 没有人脸，或人脸框无法定位的照片会被置为 0。
- `face_count` 为 NULL，或有人脸但没有缩略图的照片保持不变（`skipped_face_count_null` / `skipped_no_thumbnail`）。
- 之后请运行 `--recompute-average`。参见 [SCORING.md](SCORING.md)。

**`--repair-int-columns`** 只读取数据库。没有它时图库也能正确显示这些值，但范围筛选和排序使用的是实际存储的值，因此显示为 ISO 63 的照片可能会被漏掉。无法成为整数的值会置为 NULL。

**`--repair-neutral-iqa`** 把 `aesthetic_iaa`、`face_quality_iqa` 和 `liqe_score` 中所有恰好等于 5.0 的值置为 NULL，并按列打印数量。

- 它不会改动 `aesthetic`、`topiq_score`、`aesthetic_v25` 或 `quality_score`。
- 真实的恰好 5.00 的评分也会被清除；`--recompute-iqa` 会重新填充，数值可能略有不同。
- 之后运行 `--recompute-iqa` 和 `--recompute-average`。
- 与 `--dry-run` 同用会被拒绝（退出码 2）。不属于 `--upgrade-db`。请重新加载已打开的图库页面以查看新的筛选范围。

### 补充画质模型

除主要的 TOPIQ 美学评分外，还有三个 PyIQA 模型参与评分。它们与 TOPIQ 共用 VRAM，并在默认的多阶段扫描中运行。

- **TOPIQ IAA**（`--pass quality-iaa`）：基于 AVA 训练的艺术价值，与技术质量相互独立。存储为 `aesthetic_iaa`。
- **TOPIQ NR-Face**（`--pass quality-face`）：人脸区域的画质。存储为 `face_quality_iqa`。
- **LIQE**（`--pass quality-liqe`）：画质评分外加失真诊断（运动模糊、过曝、噪点）。存储为 `liqe_score`。

当模型无法为照片评分时：

- 它存入 NULL，而不是中性的 5.0。GPU 显存不足错误会先以一半的批大小重试，直至一张图片。
- LIQE 会跳过缩略图短边小于 224 px 的照片（在把长边限制为 1024 px 之后）。
- NR-Face 会跳过 `face_count` 为 0 的照片。它找不到人脸的照片会记入 `iqa_declined`，直到重新扫描（`--force`）、`--refresh-thumbnails` 或 `--fix-thumbnail-rotation` 为止。升级 pyiqa 不会清除它。
- 其他失败不会被存储；下一次 `--recompute-iqa` 会再试。
- 使用 `--pass quality`、`quality-iaa`、`quality-face` 和 `quality-liqe` 时，失败的照片保留其已存储的值。
- 完整扫描会记录 TOPIQ 模型失败的照片，供 `--retry-failed` 使用；`--pass quality` 不会。

`--recompute-iqa` 只填充为 NULL 的列，绝不替换已存储的值，包括旧版本写入的中性 5.0。请用 `--repair-neutral-iqa` 清除这些值，再运行 `--recompute-iqa` 和 `--recompute-average`，或用 `--force` 重新扫描。见[补充 IQA 维度](SCORING.md#补充-iqa-维度)。

### 基准测试与补充评分

| 命令 | 说明 |
|---------|-------------|
| `python scripts/compute_aesthetic_clip.py --db <path>` | 从缓存的特征向量填充 `aesthetic_clip`（不做图像推理；不属于默认的 `aggregate`）。参见 [SCORING.md](SCORING.md#补充信号不计入默认综合评分) |
| `python scripts/benchmark_aesthetic.py --db <path> --ava AVA.txt --photo-dir <dir>` | 针对每个评分列，计算其与 AVA 真值的 SRCC ＋ PLCC |

### 主体显著性

`--pass saliency` 与 `--recompute-saliency` 使用 BiRefNet-dynamic（`ZhengPeng7/BiRefNet_dynamic`，通过 `transformers`，约 3 GB VRAM）找出主体，然后推导四项指标：

- **主体清晰度**：主体是否合焦（拉普拉斯方差，主体对比背景）。
- **主体突出程度**：主体面积／画面面积。主体占据画面时（例如微距）数值较高。
- **主体位置**：主体质心的三分法评分。
- **背景分离度**：主体与背景之间的边缘对比（背景虚化质量）。

所有档位都会运行显著性；`legacy` 在 CPU 上运行，较慢。`--recompute-saliency` 在照片库所在卷离线时也能运行，且可续跑。显卡（CUDA）和 CPU 每次处理一张照片：在 16 GB 显卡上对 96 张照片实测，每次一张时每张耗时 0.21 秒，预留显存峰值 2.32 GiB；每次四张时为 0.20 秒和 8.06 GiB。Apple 电脑一次最多处理两张；如果某一对照片内存不足，则逐张重新处理。

**没有显卡时**，在支持 AVX2 且使用 Python 3.11 或更高版本的 x86-64 Windows 或 Linux 电脑上，该模型通过 OpenVINO 运行（`requirements.cpu.txt`，所有 CPU 安装都会包含）。首次运行会转换一次模型（在下述电脑上最多约 20 秒；此时 Facet 总共最多占用 4.7 GiB 内存），并把副本（每种尺寸 467 MB）保存在 `pretrained_models/openvino`；模型修订版、OpenVINO 或 PyTorch 版本变化时会重新转换。此时扫描以 768 像素而不是 1024 像素读取照片，耗时减半，找到主体的效果同样好（288 张公开照片，与人工制作的蒙版对比）：在 6 核 Ryzen 5 7600X 的 Windows 上，每张照片 2.1 秒，而不是 4.3 秒（14 张照片，同时运行着其他程序）。`--recompute-saliency` 只有已保存的小缩略图可用，768 在这些图上的效果略差，因此它仍使用 1024，并转换自己的副本。`models.saliency.resolution` 中填写的数字对两者都有效。副本旁边的第二个文件（最多 593 MB）保存已为处理器准备好的模型，因此在这台电脑上，之后启动时加载模型只需 2.9 秒，而不是 7.9 秒（1024 像素时）。每次加载都会检查该文件；文件损坏或更换处理器时会重新生成，并且只有磁盘至少有 2 GiB 可用空间时才会写入。如果 OpenVINO 缺失或报错，会有一条警告说明原因，并改由 PyTorch 完成：Windows 下以 768 像素每张照片 3.9 秒（5 张照片），数值相同。Mac 始终使用 PyTorch。

- **失败的照片**会记录一条 ERROR 且不写入任何内容。从未评分的照片保持 NULL，并会被下一次 `--recompute-saliency` 选中；已有显著性的照片保留其值，即使使用 `--recompute-saliency --force`。完整重新扫描（例如 `python facet.py --force`）则会为其存入 NULL。
- **没有主体的照片**存入 NULL 的清晰度、位置和分离度，突出程度为 0.0，`subject_bbox` 为 NULL（构图步骤中的 `power_point_score` 也为 NULL）。这是最终结果，不会再次测量。
- **较旧的行**存的是中性的 5.0。`--recompute-saliency` 会将其重写；构图交点的 5.0 由 `--backfill-composition` 清除，但此后被 `--pass` 运行更新过的照片除外：它会保留到下一次完整重新扫描。`--recompute-saliency` 还会选取 `subject_bbox` 出现之前评分的照片。
- 可选指标为 NULL 时不参与综合评分，其权重重新分配给存在的指标；仅当全部缺失时，综合评分才采用中性值 5.0。见[评分系统](SCORING.md)。

### 标签模型

标签模型取决于 VRAM 档位：

| 档位 | 模型 | 工作方式 |
|---------|-------|-------------|
| `legacy` | CLIP 相似度 | 计算图像特征向量与标签文本特征向量之间的余弦相似度。不额外加载模型。 |
| `8gb` | CLIP 相似度 | 与 legacy 相同，在已存储的 CLIP ViT-L-14 特征向量上进行。 |
| `12gb` | Qwen3.5-2B | 用于场景标注的多模态模型。 |
| `16gb` | Qwen3.5-2B | 用于场景标注的多模态模型。 |
| `24gb` | Qwen3.5-4B | 更大的多模态模型。 |

所有标注器都会把输出映射到所配置的标签词表。VLM 输出的词表外词语，仅当它是某个标签的不同写法（分隔符、单复数）时才会变为该标签；否则按原样保留，若是提示词中的分组标题“weather”或“other”则丢弃。用 `--recompute-tags` 以该档位的模型重新标注，或用 `--recompute-tags-vlm` 使用 VLM。

**标签何时写入。** 在 CLIP 相似度档位（`legacy`/`8gb`，以及未安排 VLM 遍的 `12gb`/`16gb`/`24gb`）上，多阶段扫描在特征向量阶段就完成打标签，因此扫描时的类别和综合评分已经能看到标签。在 `12gb`、`16gb` 和 `24gb` 上，由视觉模型写出标签时，SigLIP 2 会按标签与照片的契合程度排序，由前两个决定类别（见[评分](SCORING.md#标签缺失的陷阱)）；`--pass tags`、`--recompute-tags` 和 `--recompute-tags-vlm` 也会排序。只带其他单个 `--pass` 的运行（例如 `--pass embeddings`）不写入标签。在 CLIP 档位上运行 `--pass tags` 会停止并指向 `--recompute-tags`。已有的行保留其类别，直到运行 `--recompute-average`。

### 特征向量模型

有两个特征向量模型，通过 `clip_config` 按 VRAM 档位选择：

| 配置 | 模型 | 维度 | 使用者 |
|--------|-------|-----------|---------|
| `clip` | SigLIP 2 NaFlex SO400M | 1152 | 12gb、16gb、24gb 档位 |
| `clip_legacy` | CLIP ViT-L-14 | 768 | legacy、8gb 档位 |

特征向量支撑着标签标注、重复检测、相似照片搜索，以及 CLIP+MLP 美学评分（legacy/8gb）。更换模型后必须为全部照片重新计算特征向量（`--force`、`--pass embeddings` 或 `--recompute-embeddings`）。

## 人脸识别

| 命令 | 说明 |
|---------|-------------|
| `python facet.py --extract-faces-gpu-incremental` | 为新照片提取人脸（GPU，并行） |
| `python facet.py --extract-faces-gpu-force` | 重新提取所有照片的人脸；某张照片的人脸只有在其新的检测成功后才会被替换（GPU；已命名人物会保留；商业模式下使用宽松许可的提取器） |
| `python facet.py --cluster-faces-incremental` | HDBSCAN 聚类，保留已有人物（CPU） |
| `python facet.py --cluster-faces-incremental-named` | 聚类，仅保留已命名的人物和拥有手动添加人脸的人物（CPU） |
| `python facet.py --cluster-faces-force` | 完整重新聚类，删除全部人物（拥有手动添加人脸的除外）（CPU） |
| `python facet.py --suggest-person-merges` | 给出可能的人物合并建议 |
| `python facet.py --suggest-person-merges --merge-threshold 0.7` | 使用更严格的阈值 |
| `python facet.py --refill-face-thumbnails-incremental` | 生成缺失的人脸缩略图（CPU，并行） |
| `python facet.py --refill-face-thumbnails-force` | 重新生成全部人脸缩略图（CPU，并行）；照片无法读取的人脸保留现有缩略图 |

## 缩略图管理

| 命令 | 说明 |
|---------|-------------|
| `python facet.py --fix-thumbnail-rotation` | 依据 EXIF 方向旋转已存储的缩略图 |
| `python facet.py --refresh-thumbnails` | 从相机内嵌的预览重建 RAW 缩略图 |
| `python facet.py --refresh-thumbnails --refresh-thumbnails-workers 16` | 同上，但并行读取更多 |

**`--fix-thumbnail-rotation`** 适用于在处理 EXIF 方向之前处理过的照片。它只读取 EXIF 头和已存储的缩略图。

**`--refresh-thumbnails`** 会让每张 RAW 照片的已存储缩略图通过显示配置重新渲染（优先使用相机预览，去马赛克作为兜底；参见 [CONFIGURATION.md](CONFIGURATION.md#raw-解码)）。请在该配置出现之前扫描的照片库上使用它：旧的缩略图会抹平包围曝光各帧之间的曝光差异。它不加载任何模型，也不改动任何评分。

- **速度**取决于磁盘或网络吞吐，而不是 CPU。`--refresh-thumbnails-workers`（默认 8）设定同时读取多少个文件：在高速网络挂载上可以调高，在低速本地磁盘上则应调低。过高的取值会占用大量内存。
- **可续跑。** 用 Ctrl-C 中止后，下一次运行会从中断处继续。完整跑完的运行，下次会从头开始。
- **全黑的渲染结果**（例如来自被截断的 RAW）会被丢弃：照片保留其旧缩略图，按文件名记入日志，并在下次运行时重试。
- **包围曝光的帧**在不使用相机预览和曝光增益的情况下渲染，因此每个图块显示的是传感器记录到的内容（参见 [CONFIGURATION.md](CONFIGURATION.md#包围曝光照片按未校正方式渲染)）。请在 `--detect-sequences` 之后运行。

### 哪些操作会更新已存储的缩略图

缩略图是在扫描时生成的，因此在显示配置出现之前扫描过的照片库，在图库网格中仍会保留旧的渲染结果。有两种途径可以更新它们：

| 途径 | 覆盖范围 | 代价 |
|------|--------|------|
| 重新扫描（`python facet.py <dir>`） | 它扫描到的一切，包括缩略图和直方图 | 一次完整的评分运行 |
| `--refresh-thumbnails` | 每一行 RAW 照片的缩略图 | 受存储速度限制，大型照片库需数小时 |

**什么都不会自动发生。** 详情视图始终实时渲染，但图库网格显示的是已存储的缩略图。一条可关闭的横幅会统计还有多少行在等待。其计数在重新扫描之后最多可能滞后一小时；`--refresh-thumbnails` 和 `python database.py --refresh-stats` 会更新它。

## 诊断

| 命令 | 说明 |
|---------|-------------|
| `python facet.py --doctor` | 运行诊断检查（Python、SQLite、GPU、ONNX Runtime、依赖、配置、数据库） |
| `python facet.py --doctor --simulate-gpu "RTX 5070 Ti" --simulate-vram 16` | 为诊断模拟 GPU 硬件 |

`--doctor` 会报告 Python 和 SQLite 版本、PyTorch/CUDA 构建、GPU 与驱动、ONNX Runtime 构建与执行提供程序、建议的 VRAM 档位、可选依赖，以及配置/数据库状态。在 CUDA 上，它还会在 GPU 上试加载 ONNX Runtime。当 PyTorch 或 ONNX Runtime 的构建不对时，它会打印用于修复的 `pip install` 命令（参见[用于人脸检测的 ONNX Runtime](INSTALLATION.md#用于人脸检测的-onnx-runtime)）。

SQLite 3.7.0 至 3.51.2 有一个[罕见的缺陷](https://www.sqlite.org/wal.html#walresetbug)：两个程序在同一瞬间写入数据库时，可能损坏数据库。该缺陷已在 3.51.3、3.50.7 和 3.44.6 中修复。对于更旧的版本，`--doctor` 会给出提示和获取新版本的方法：conda、uv 提供的 Python 3.12，或 Linux 发行版的更新（发行版可能修复了缺陷而不改变版本号）。使用 Homebrew 时，请运行 `brew upgrade`。在 Docker 中，SQLite 随镜像提供。

`--simulate-gpu NAME` 与 `--simulate-vram GB` 需要配合 `--doctor`；`--simulate-vram` 还需要配合 `--simulate-gpu`。

| 命令 | 说明 |
|---------|-------------|
| `python facet.py --check-raw-rendering` | 用旧的和当前的解码设置渲染 20 张抽样 RAW 照片 |
| `python facet.py --check-raw-rendering 50` | 改为抽样 50 张照片 |

只读。它会打印每种渲染方式得到的平均亮度：LibRaw 自动亮度、固定增益的去马赛克，以及相机预览。可以用它在扫描或 `--refresh-thumbnails` 之前，在自己的文件上检验 `raw_decode.bright`。固定增益列和预览列会保留包围曝光的曝光阶梯；自动亮度会把它压平。

## 模型信息

| 命令 | 说明 |
|---------|-------------|
| `python facet.py --list-models` | 显示可用模型及其 VRAM 需求 |

## 权重优化（成对比较）

| 命令 | 说明 |
|---------|-------------|
| `python facet.py --comparison-stats` | 显示成对比较的统计信息 |
| `python facet.py --optimize-weights` | 根据你的比较优化权重；仅当通过留出检验时才应用（见说明） |
| `python facet.py --optimize-weights --optimize-force` | 即使权重未通过检验也应用 |
| `python facet.py --optimize-weights --optimize-sources vote,culling` | 只在这些比较来源上训练 |
| `python facet.py --optimize-weights --optimize-category portrait` | 只在一个类别上训练，并写入其 v4 `categories[].weights` 块 |
| `python facet.py --auto-tune-categories` | **仅限超级管理员**（多用户模式下需传入 `--user`）：报告各类别的标注就绪程度（仅报告） |
| `python facet.py --sync-label-comparisons` | 从星级、收藏和淘汰重建由评分派生的比较对（source=rating） |
| `python facet.py --train-ranker` | 训练个人排序模型，若胜过综合评分则写入 learned_scores |
| `python facet.py --train-ranker --ranker-category portrait` | 只在一个类别上训练排序模型 |
| `python facet.py --train-ranker --train-ranker-force` | 即使未通过准确率门槛也写入 learned_scores |
| `python facet.py --train-ranker --user alice` | 基于该用户的比较进行训练并写入其 learned_scores（多用户模式） |
| `python facet.py --train-keeper` | 基于你的选片决定训练**保留照片排序头**（见说明） |
| `python facet.py --train-keeper --train-keeper-force` | 即使未通过门槛也保存该排序头（同样支持 `--ranker-category` 和 `--user`） |
| `python facet.py --report-unreviewed-bursts` | 统计尚未复核的连拍分组数量（只读） |
| `python facet.py --eval-iqa-srcc` | 报告各 IQA／美学指标与你的星级评分的吻合程度（SRCC；只读） |
| `python facet.py --evaluate-models SLOT` | 按与你的选择的一致程度，对某个槽位的候选模型排序（只读；见说明） |
| `python facet.py --mine-insights` | 报告标注、指标相关性、类别、百分位漂移和比较数据 |
| `python facet.py --mine-insights report.json` | 同上，并把完整报告另存为 JSON |
| `python calibrate.py --db <path> --ava-annotations AVA.txt` | 针对 [AVA 数据集](https://github.com/imfing/ava_downloader)校准各类别的权重（只读；打印建议） |
| `python calibrate.py --db <path> --ava-annotations AVA.txt --categories landscape,portrait --apply` | 限定为指定类别，并把权重写入 `scoring_config.json` |
| `python calibrate.py --db <path> --ava-annotations AVA.txt --method nelder-mead` | 选择优化算法（`de` ＝ 差分进化，默认；`nelder-mead` ＝ 局部单纯形） |
| `python calibrate.py --db <path> --ava-annotations AVA.txt --ava-tags` | 同时使用 AVA 标签（`--ava-tags-only` 表示只用标签；`--apply-filters` 用于调优筛选阈值） |

**`--optimize-weights`** 在所有比较来源上训练，并按可靠性加权。只有当新权重在留出比较上优于当前权重时才会应用（5 折交叉验证，单侧 McNemar 检验，p < 0.05，至少高 2 个百分点）。应用时还会重新居中该类别的 `modifiers.bonus`，因此其照片只是重新排序，而不是整体升高或降低。参见 [SCORING.md](SCORING.md)。

**`--train-keeper`** 从 `source='culling'` 的比较对中学习，只有当它在留出数据上胜过自动选片的启发式选择时才会保存。它为自动选片的挑选以及“这一组里还有更好的一张”标记提供支持。在积累到足够的选片比较对之前，使用启发式方法。它与 `--train-ranker` 由同一触发条件重新训练。`--train-ranker` 与 `--train-keeper` 都只在未参与训练的照片和连拍上检验。如果你的选择涉及的独立照片组少于五个，或可供检验的比较对少于 30 对，它们会以“not enough choices yet”停止；此前保存的分数和排序头会保留。从 150 对起，如果涉及的独立照片足以检验，每次运行 `--train-ranker` 还会自行选择以多大力度贴合你的选择，以及照片外观相对于各项评分占多大分量。

**`--evaluate-models SLOT`** 可用槽位：`aesthetic`、`quality`、`faces-detect`、`faces-recognize`、`faces-centroid`、`blink`、`face-quality`、`end-to-end`、`weights`。

- `--candidates a,b` 指定候选（`stored:<列名>` 或已注册名称）。
- `--eval-out PATH` 设置输出路径（默认 `.facet_cache/eval/<slot>-<时间戳>.json`）。
- 人脸槽位改为与已存储的 InsightFace 人脸比较，而不是与你的选择比较，因此仅适用于默认模式的照片库：`faces-detect`（默认 `yunet`、`yunet@<conf>`、`blazeface`；使用 `--face-labels` 时还包括 `insightface@640`, `insightface@1024`, `insightface@1280`, `insightface-tiled`, `insightface-tiled-cond`, `yunet-tiled`；`insightface-tiled-cond` 仅在整帧检测发现短边小于 80 px 的人脸时才分块，`insightface-tiled-cond@<px>` 还会对长边超过 `<px>` 的图像分块）、`faces-recognize`（`sface`、`sface@<阈值>`）、`faces-centroid`（调节 SFace 的 `merge_threshold` / 自动合并）、`blink`（扫描宽松的闭眼阈值）。
- `--face-labels PATH`（仅 `faces-detect`）以 `python -m optimization.face_labels import` 导入的手工标注框作为基准，而不是已存储的人脸，因此适用于任何图库。报告额外给出按人脸大小划分的召回率（面积分档 `<0.1% / 0.1-0.5% / 0.5-1% / 1-5% / >5%`，短边分档 `<20 / 20-40 / >40 px`）及 bootstrap 置信区间、每张无人脸照片的误检数、每张照片耗时的均值和中位数（每个候选先做一次不计时的预热调用；`detector_time_ratio` 使用中位数）、峰值显存（整块设备）以及下游 cannot-link 检查部分。不带 `--candidates` 时运行上述完整参考集；只有候选中包含 `insightface@640` 时才会出现 `vs_baseline` 差值和采用规则检查。`--limit` 被忽略。默认 `min_face_size` 为 20 时，`<20 px` 分档仍会报告，但其召回率约为 0，因为此类检测全部被过滤；传入将 `face_detection.min_face_size` 设为 0 的 `--config` 即可测量未过滤的检测器。只读，不修改数据库。标注流程见 [testdb/README.md](../../testdb/README.md)。
- `weights` 用基线（`--config`）和每个候选重新给所有照片打分；候选是配置覆盖 JSON 文件，必须包含完整的 `categories` 列表（列表整体替换，因此无法单独携带某一类别的权重；只有各类别的 `weights` 和 `modifiers` 可以不同）：`python facet.py --evaluate-models weights --candidates a.json,b.json`。`--candidates` 为必填，`--limit` 被忽略。始终同时报告两种许可模式及各自不可用的指标（在 `commercial` 下，不可用指标的权重会被丢弃并重新分配给其余指标）。报告按类别和整体给出与你的明确选择的一致率（置信区间、`n_pairs`、`coverage`；汇总所有用户的投票，同一配对上重复的投票每次都计入 30 对的下限和自助法；跨两个类别的投票归入 `mixed`）、候选减基线一致率的配对自助法置信区间、所有照片的分数分布偏移，以及仅供参考的 `ship_check`。决定性配对少于 30 的分组标记为 `insufficient_pairs`。若基线配置本身是 commercial，`default` 块会标记为 `meaningful: false`，并被 `ship_check` 忽略。只读：不会应用任何内容，也不会更改默认权重。
- `--limit N` 限制照片数（默认 600）或参考人脸数（默认 1200）。

## 配置

`scoring_config.json` 是一份**覆盖配置**：它只保存你改动过的设置，并叠加在 `config/scoring_config.default.json` 之上。没有配置文件时，Facet 运行在默认值上。参见[配置](CONFIGURATION.md#默认值与你的覆盖配置)。

读取哪个文件：

1. `--config` 始终优先。
2. 否则使用 `FACET_CONFIG`（如已设置）。它适用于 `facet.py`、`database.py`、`tag_existing.py`、`diagnostics.py`、`calibrate.py` 和 `viewer.py`。`viewer.py` 没有 `--config`，因此这是它唯一的覆盖方式。
3. 否则，对命令行工具（不含 `viewer.py`），使用**工作目录**中的 `scoring_config.json`，因此照片库可以自带配置。
4. 否则使用安装目录旁边的文件。如果那里也没有，则采用随程序分发的默认值。

`--config` 或 `FACET_CONFIG` 指定的路径若不存在，是一个错误，而不是“使用默认值”。查看器会记录缺失的路径，并拒绝以开放模式启动。

相关环境变量：

- `FACET_MODELS_DIR`：自动下载的模型权重的存放位置。默认 `<install>/pretrained_models`；当安装目录只读时请设置它。
- `FACET_PLUGINS_DIR`：扫描插件模块的文件夹。默认 `<install>/plugins`。
- `FACET_HOME`：macOS 应用的启动器把数据、配置、缓存和日志都放在这一个文件夹中，而不是 `~/Library/Application Support/Facet`, `~/Library/Caches/Facet`, `~/Library/Logs/Facet`（用于测试和 CI）。
- `FACET_ACCESS_KEY`：由 macOS 应用的启动器设置。设置后，查看器会拒绝除 `/mcp` 以外、既不带 `facet_access` Cookie 也不带含此密钥的 `X-Facet-Access-Key` 请求头的所有请求；打开一次 `/api/access?access_key=<key>` 即可设置该 Cookie。

> **警告：** `viewer.py` 从不读取你启动它时所在目录中的 `scoring_config.json`。如果你从某个照片库目录启动它，而安装根目录里没有配置，它就会运行在默认值上：`viewer.edition_password` 为空且没有查看器密码，因此任何人都可以浏览。

```bash
# 1. --config 优先于一切。文件缺失是一个错误。
python facet.py --config /srv/facet/wedding.json /photos/wedding

# 2. 省略 --config 时，由 $FACET_CONFIG 提供默认路径（Docker 会设置它）。
export FACET_CONFIG=/config/scoring_config.json
python facet.py /photos            # 读取 /config/scoring_config.json
python facet.py --config other.json /photos   # --config 仍然优先

# 3. 两者都未设置：对命令行工具而言，工作目录中的配置优先。
cd /photos/client-shoot          # 目录中有自己的 scoring_config.json
python /opt/facet/facet.py .     # 按 /photos/client-shoot/scoring_config.json 评分

# 4. 两者都未设置，这里也没有：退回到安装目录旁边的配置。
cd /tmp
python /opt/facet/facet.py /photos   # 读取 /opt/facet/scoring_config.json
                                     # 那里也没有 ＝ 运行在随程序分发的默认值上

# 5. viewer.py 从不走工作目录这一步。
cd /photos/client-shoot          # 目录中有自己的 scoring_config.json——此处无关
python /opt/facet/viewer.py      # 仍然读取 /opt/facet/scoring_config.json（或 $FACET_CONFIG）
```

| 命令 | 说明 |
|---------|-------------|
| `python facet.py --validate-categories` | 校验类别配置 |

## 标签标注

| 命令 | 说明 |
|---------|-------------|
| `python tag_existing.py` | 使用已存储的 CLIP 特征向量，为尚无标签的照片添加标签 |
| `python tag_existing.py --dry-run` | 预览标签但不保存 |
| `python tag_existing.py --threshold 0.25` | 自定义相似度阈值（默认：当前档位的 `tag_threshold_percent`，出厂值为 8，即 0.08） |
| `python tag_existing.py --max-tags 3` | 限制每张照片的标签数量（默认：5） |
| `python tag_existing.py --force` | 重新标注全部照片 |
| `python tag_existing.py --db custom.db` | 使用自定义数据库 |
| `python tag_existing.py --config my.json` | 使用自定义配置 |

在 CUDA 上，SigLIP 档位（`12gb`、`16gb`、`24gb`）现在以 fp16 编码标签词表，这会改变少数照片的标签。请运行 `python tag_existing.py --force` 重新标注之前打过标签的照片。CPU 以及 `legacy`/`8gb` 档位不受影响。

当 `tagging.enabled` 为 `false`，或没有任何照片在等待标签时，扫描结束时的标注步骤会被跳过。

此步骤、`python facet.py --tag-untagged` 和 `python tag_existing.py` 会读取已存储的嵌入向量，并分批保存标签。若中途中断，已完成的批次会保留。运行 `python facet.py --tag-untagged` 可处理仍缺少标签的照片。如果你当时在用 `python tag_existing.py --force` 替换现有标签，请重新运行该命令，为所有带嵌入向量的照片重新打标签。

## 数据库校验

| 命令 | 说明 |
|---------|-------------|
| `python validate_db.py` | 校验数据库一致性（交互式） |
| `python validate_db.py --auto-fix` | 自动修复所有问题 |
| `python validate_db.py --report-only` | 只报告，不询问确认 |
| `python validate_db.py --db custom.db` | 校验自定义数据库 |

检查项：评分范围、人脸指标、BLOB 损坏、特征向量长度、孤立人脸、外键指向不存在行的记录、统计离群值。查看器数据库导出会拒绝含有此类记录的数据库。此检查逐行列出这些记录，不删除任何一行；只有孤立人脸（孤立人脸检查同样涵盖）会被 `--auto-fix` 删除。其中多数表保存评分、比较或相册，修正路径即可重新关联，删除则会丢失。

交互式修复和 `--auto-fix` 都会获取照片库锁，并在写入前重新检查问题。交互模式会先等待你的初次确认，再获取锁。照片库被占用时以 75 退出；锁无法使用时以 1 退出。`--report-only` 和拒绝修复不需要修复锁。否则，只有在没有发现需要处理的问题或所有问题都已修复时，`validate_db.py` 才以 0 退出；仍有问题需要人工处理（仅报告、拒绝或跳过修复、无法修复的问题）时以 3 退出；`--auto-fix` 修复失败时以 2 退出。 退出码 1 仍保留给运行时错误。 一批修复成功完成后，会在仍持有照片库锁的情况下重新校验。新的检查结果决定退出 0 或 3，包括修复后暴露的新问题，以及被其他修复一并消除的问题。

## 数据库维护

| 命令 | 说明 |
|---------|-------------|
| `python database.py` | 初始化或升级 schema，并构建缺失的索引（见说明） |
| `python database.py --info` | 显示 schema 信息 |
| `python database.py --migrate-tags` | 一次性建立标签查找表（标签筛选快 10-50 倍） |
| `python database.py --rebuild-fts` | 根据照片描述和标签重建全文搜索索引 |
| `python database.py --populate-vec` | 根据特征向量填充 sqlite-vec 向量搜索表 |
| `python database.py --refresh-stats` | 刷新统计缓存 |
| `python database.py --compact-config` | 从 `scoring_config.json` 中删除所有等于随程序分发的默认值的值（先做一份 `0600` 备份） |
| `python database.py --stats-info` | 显示缓存状态和时效 |
| `python database.py --vacuum` | 回收空间、整理碎片。数据库所在磁盘需要有约为数据大小 2.2 倍的可用空间 |
| `python database.py --analyze` | 更新查询规划器统计信息 |
| `python database.py --optimize` | 运行 VACUUM 和 ANALYZE（所需可用空间与 `--vacuum` 相同） |
| `python database.py --backup` | 写入带时间戳、WAL 安全的快照（保留 `--keep N` 份，默认 3） |
| `python database.py --export-viewer-db` | 导出轻量的查看器数据库（无 BLOB、缩略图更小；增量） |
| `python database.py --export-viewer-db --force-export` | 强制完整重新导出 |
| `python database.py --shrink-face-thumbnails` | 缩小旧版扫描放大过的人脸裁剪图（可先用 `--dry-run` 统计） |
| `python database.py --cleanup-orphaned-persons` | 删除没有关联人脸的人物 |
| `python database.py --cleanup-missing-photos` | 将磁盘上已不存在的照片标记为已消失：它们不再出现在图库和计数中，但其记录和决定会保留给 My Taste |
| `python database.py --cleanup-missing-photos --purge` | 改为删除这些照片，连同其标签、人脸、决定和相册条目 |
| `python database.py --cleanup-missing-photos --dry-run` | 列出缺失的文件但不做任何更改 |
| `python database.py --cleanup-missing-photos --force` | 即使全部照片看起来都缺失也继续执行（见警告） |
| `python database.py --relink-photos` | 更新你自行移动的照片的路径（默认仅预览）。参见[重新关联已移动的照片](#重新关联已移动的照片) |
| `python database.py --migrate-storage-fs` | 把缩略图和特征向量从数据库移到文件系统 |
| `python database.py --migrate-storage-db` | 把缩略图和特征向量从文件系统移回数据库 |
| `python database.py --add-user alice --role admin` | 添加用户（会提示输入密码） |
| `python database.py --add-user alice --role user --display-name "Alice"` | 添加带显示名称的用户 |
| `python database.py --migrate-user-preferences --user alice` | 把评分从 photos 复制到 user_preferences（`user_preferences` 表缺失时以 1 退出） |

每次调用只选择一个 `database.py` 主命令；命令冲突或附加选项没有对应主命令时，会在初始化和锁检查之前以状态码 2 退出。`--dry-run` 属于 `--cleanup-missing-photos` 和 `--shrink-face-thumbnails`，`--force` 和 `--purge` 属于 `--cleanup-missing-photos`，`--force-export` 属于 `--export-viewer-db`，`--role` / `--display-name` 属于 `--add-user`，`--user` 属于 `--migrate-user-preferences`，`--keep` 属于 `--backup`。选项名称须完整拼写。不带主命令时，仍会执行常规的架构初始化。

备份把 `--db` 当作字面的文件系统路径处理，在操作系统支持的情况下，路径中可以包含空格、Unicode 以及 `#`、`?`、`%` 等 URI 保留字符。旧版比较表的升级是事务性的：重建失败或中断时，原有投票会保留。如果初始化报告存在 `comparisons_new` 恢复表，请停止查看器、做一份备份，并在恢复前检查两张比较表；初始化会有意保留它们，而不是删除可能还能恢复的投票。

**`python database.py`** 还会构建缺失的图库索引（参见 [VIEWER.md](VIEWER.md#图库索引与计数缓存)）。在大型照片库上，请在启动查看器之前运行一次；可能需要约一分钟。否则查看器会在后台构建它们，并在此期间拒绝保存。

**`--backup`** 会先以唯一的带时间戳名称发布一份完整的快照，再轮换旧快照。同一秒内的多次运行各自保留独立快照；复制失败不会影响之前的备份。目标文件系统必须支持硬链接。新快照始终占用一个保留名额。写入时间重叠时，可能暂时多保留几份副本，直到下一次备份。已不存在的备份留下的 `-wal` 和 `-shm` 文件会被删除。你自己命名的副本绝不会被删除。进程被强制结束的备份会留下一个隐藏文件夹 `.<database>.backup-<time>.pending-<id>`，其大小可能与整个图库相当；下一次备份会删除它，但绝不会删除同一系统上仍在运行的备份的文件夹。请不要同时从 Windows 和 WSL2，或从两台电脑备份同一个图库：其中一个备份可能会失败。早期版本的 Facet 留下的文件夹只会在输出中列出名称：请在没有备份运行时自行删除。可用空间不足时，命令会说明需要多少、还剩多少，并且不复制任何内容。备份完成后，它会显示所有备份共占用多少空间；`--keep N` 用于设置保留份数。

**`--export-viewer-db`** 在增量同步时保留在查看器中做的这些编辑：评分、收藏、保留和拒绝决定、相册、堆叠、手动标签、手绘的人脸和物体标记、手动设置的位置和日期，以及私有地点。以下内容会被评分数据库覆盖，请在那里修改：人物（姓名、隐藏的人物、合并、检测到的人脸属于谁）、评分数据库中也有的照片描述、手动设置的类别、在**废片清理**中保留的照片，以及哪些筛选组已审阅。增量导出通常会丢弃在查看器中拒绝的合并，也不会复制在评分数据库中拒绝的合并。照片与其源照片之间的链接只会添加：在评分数据库中移除的链接仍会保留在查看器中。在任一端被标记为已移到废纸篓、已移动或已消失的照片，在查看器中仍保持隐藏。完整导出会省略源端已保存/最近使用的地点。有关发布、架构升级以及出错后的恢复，请参见[导出完成与重试](DEPLOYMENT.md#导出轻量数据库)。 导出会复制文件状态及其时间戳。移动目的地和操作人只保留在源端，增量导出会保留查看器自己记录的状态。 源端标记随扫描数据库同步。扫描或重新链接在源端找回文件后，下次增量导出会清除查看器中的源端标记。查看器自己设置的标记会保留。

**`--shrink-face-thumbnails`** 在不需要原始照片的情况下转换数据库中已有的人脸裁剪图。被放大过的裁剪图会根据保存的人脸框恢复到原始尺寸，并以 `face_thumbnail_quality` 重新编码，人物缩略图同样处理。手动标注的人脸，或形状与人脸框不符的裁剪图，保持原像素尺寸。裁剪图绝不会被更大的数据替换，人脸框、关键点和识别数据不会改动。裁剪图不记录其留白比例，因此按 0.3 计算，若 `crop_padding` 更大则按它计算：如果有裁剪图是用比当前更大的 `crop_padding`（例如 0.5）生成的，请在运行前把该值改回去，否则它们会比原始尺寸小（0.5 对 0.3 时只有 80%）。`--dry-run` 报告将改变多少裁剪图以及节省的空间。处理按批次提交，可以中断后重新运行，第二次运行不做任何改动。查看器可以保持打开。之后运行 `--vacuum` 将空间归还磁盘；数据库所在磁盘需要约为数据大小 2.2 倍的可用空间。开始之前，日志会写明数据库旁边最新的 `--backup` 副本，或说明没有副本。

**`--migrate-tags`** 只需运行一次。此后，扫描、`--recompute-tags`、`--recompute-tags-vlm` 和 `tag_existing.py` 会使该表保持最新。在它被填充之前，标签筛选使用较慢的 `LIKE` 搜索。

**`--cleanup-missing-photos`** 会跳过已记录为已移到废纸篓、已移动或已消失的照片；扫描或重新链接再次找到文件时会清除该标记。加上 `--purge` 时还会清除向量索引，并重置自动重新训练的比较计数。训练好的模型、Immich 同步状态和百分位快照等照片库状态会保留。

> **警告：** 不加 `--force` 时，当全部照片看起来都缺失时，`--cleanup-missing-photos` 会停止，这通常意味着某个卷未挂载。请在加上 `--force` 之前检查挂载。

**性能提示：** 对于大型数据库（5 万张以上照片），请运行一次 `--migrate-tags`、`--rebuild-fts` 和 `--populate-vec`，之后不时运行 `--optimize`。

## 网页图库

| 命令 | 说明 |
|---------|-------------|
| `python viewer.py` | 在 http://localhost:5000 启动服务器（API ＋ Angular SPA） |
| `python viewer.py --port 5001` | 绑定其他端口（或设置 `PORT` 环境变量；默认 5000） |
| `python viewer.py --host 127.0.0.1` | 绑定指定网络接口（默认 `0.0.0.0`） |
| `python viewer.py --workers 4` | 用 N 个进程提供服务（默认 1） |
| `python viewer.py --reload` | 供开发者使用：`.py` 文件变化时重启服务器。它会不停检查 Facet 文件夹中的每个 `.py` 文件，可能一直占用一个处理器核心。不能与 `--workers` 同时使用 |
| `python viewer.py --production` | 与 `python viewer.py` 相同；为已有的服务文件保留 |

## 命令行选片

无界面的自动选片：即查看器[自动选片](VIEWER.md#自动选片)的终端版本。淘汰结果会写入数据库。原始文件绝不会被移动或删除；`--copy-keepers` 会把保留下来的照片复制到一个文件夹。

| 命令 | 说明 |
|---------|-------------|
| `python facet.py --auto-cull [PATH]` | 对数据库中 `PATH`（文件夹或文件；省略或 `all` ＝ 整个照片库）下的照片选片。**默认是试运行** |
| `python facet.py /path --auto-cull` | 扫描 `/path`，然后对其下的照片选片 |
| `--apply` | 写入选片结果：淘汰、已复核分组标记和 `source='culling'` 比较对 |
| `--copy-keepers DIR` | 把范围内每张未被淘汰的照片，连同同名 RAW / `.xmp` / `.acr` / `.dtdata`，复制到 `DIR` |
| `--cull-strictness N` | 保留配额 0–100，越高每组保留得越少（默认：`auto_cull.default_strictness`） |
| `--cull-min-keep N` | 每组至少保留的照片数（默认 `1`） |
| `--cull-reconsider-existing` | 重新评估已有评分、收藏、保留或淘汰决定的照片（默认保留原决定）。 |
| `--cull-group-by {all,burst,similar,scene}` | 对哪些分组选片（默认 `all`） |
| `--cull-min-score X` | 同时淘汰综合评分低于 `X` 的独立照片 |
| `--cull-trim-brackets` | 同时淘汰多余的包围曝光帧（即查看器的 `trim_brackets`） |
| `--user NAME` | 使用谁的评分和淘汰；在多用户安装上**必须**指定 |

- **试运行。** 不加 `--apply` 时不会写入任何内容，也不会创建 `--copy-keepers` 文件夹。摘要会列出 `groups`、`kept`、`rejected_by_groups`、`rejected_by_score`、`spanning_skipped`，以及配合 `--copy-keepers` 时的 `keepers`、`copied`、`already_present`、`skipped`、`errors`（试运行中为 `would_reject_*` / `would_copy`）。`--dry-run` 本身会被拒绝。如果已训练的保留照片模型需要校正其权重，加载它时仍可能改写 `scoring_config.json`。
- **先扫描再选片**总是真实扫描；只有扫描完成后才会选片。它不能与 `--auto-cull PATH`、`--resume`、`--retry-failed` 或 `--watch` 组合使用。
- **规则。** 与[查看器的自动选片](VIEWER.md#自动选片)相同：每组保留最佳照片，外加严格程度容差范围内的所有照片，至少 `--cull-min-keep` 张。包围曝光、全景和 HDR 全景整组保留。`--apply` 会把保留的照片标记为**已保留**，并像 `POST /api/culling/auto` 一样记录比较对；不会填充精选相册。
- **配置。** [`auto_cull`](CONFIGURATION.md#自动选片)、`burst_scoring` 和 `similarity_groups` 设置来自**服务器**配置（`FACET_CONFIG` 或默认路径），而不是 `--config`。如果两者在多用户模式上不一致，命令会以退出码 1 退出。
- **范围**按本地真实路径匹配，因此在设置 `path_mapping` 之前存储的行无法按文件夹限定范围：请使用 `all` 或重新扫描。部分位于范围之外的连拍、包围曝光或全景会整组跳过（`spanning_skipped`）。相似和场景分组在范围之内计算。
- **`--cull-min-score`**（仅限命令行）绝不淘汰包围曝光或全景帧、未评分照片、收藏、已评星级或**已保留**的照片，也不会淘汰先前选片已判定过的照片，因此第二次运行不会再淘汰新的照片。它始终放过连拍成员。当分组找到相似分组的成员时，它会放过这些成员（它读取范围内最新的 `similarity_groups.max_photos` 张照片，默认 `10000`，并把超过 `similarity_groups.max_group_size`（默认 `50`）的分组以更严格的阈值拆成若干部分，每部分作为独立分组选片，因此长场景不再逃过选片）。只有在 `--cull-group-by scene` 下才会放过场景分组的成员。
- **复制。** 被淘汰的照片及其配套文件绝不会被复制。来自不同文件夹的同名文件会加 `_1` 后缀；重新运行时，如果一张照片及其所有配套文件都已原样存在，就会跳过（`already_present`）；只要其中一个有变化，就会以新的编号重新复制全部文件。`DIR` 不能是、不能包含，也不能位于范围、照片库或 Facet 扫描过的任何文件夹之内（退出码 1，试运行中同样检查）。文件必须位于扫描目录白名单之内（`users.*.directories` / `viewer.scan_directories`）；如果因此跳过了所有照片，命令以退出码 3 退出。
- **用户。** 在多用户安装上必须指定 `--user`（缺少它或用户未知则退出码 1）。在单用户安装上 `--user` 会被忽略并给出警告，即使设置了查看器密码，命令也能看到所有照片。`--apply` 会获取照片库锁；试运行不会。
- **用法错误（退出码 2）。** 没有 `--auto-cull` 而使用 `--apply`、`--copy-keepers` 或任何 `--cull-*`；`--auto-cull` 与 `--dry-run`、`--resume`、`--retry-failed` 或 `--watch` 同用；`--auto-cull PATH` 同时带有位置参数文件夹；严格程度超出 0–100；`--cull-min-keep` 小于 1。`--apply` 必须完整输入（它不再缩写 `--apply-recommendations`）。
- **退出码。** `0` 成功（包括试运行或零个分组）；`1` 前置条件、配置或数据库失败；`2` 用法错误；`75` 照片库锁被另一个任务持有；`3` 选片成功但复制出错或什么都没复制（所有保留照片都会被跳过的试运行同样以 `3` 退出）。
- **重新训练**不在命令行内运行。比较计数会保留，重新训练会在下一次查看器操作或 `--train-*` 命令时运行。首次运行可能会创建 `.facet_secret`。

## 常用工作流

### 初始设置
```bash
python facet.py /path/to/photos     # 为所有照片评分（自动多阶段）
python facet.py --cluster-faces-incremental # 人脸聚类
python database.py --migrate-tags    # 启用快速标签查询
python viewer.py                    # 查看结果
```

### 修改配置之后
```bash
python facet.py --recompute-average                # 用新权重更新所有评分
python facet.py --recompute-category portrait      # 只更新一个类别（更快）
```

### 人脸识别设置
```bash
python facet.py /path               # 扫描时提取人脸
python facet.py --cluster-faces-incremental     # 归并为人物
python facet.py --suggest-person-merges         # 查找重复
# 在网页图库中使用 /persons 进行合并／重命名
```

### 在终端中对一次拍摄选片
```bash
python facet.py --auto-cull /photos/wedding                     # 预览方案，不写入任何内容
python facet.py --auto-cull /photos/wedding --apply \
    --copy-keepers ~/wedding-keepers                             # 淘汰，然后复制保留下来的照片
python facet.py /photos/new-shoot --auto-cull --apply --cull-min-score 5   # 先扫描，再选片
```

### 多用户设置
```bash
# 添加用户（会提示输入密码）
python database.py --add-user alice --role superadmin --display-name "Alice"
python database.py --add-user bob --role user --display-name "Bob"
# 编辑 scoring_config.json 以设置 directories 和 shared_directories
# 把已有评分迁移给某个用户
python database.py --migrate-user-preferences --user alice
```

### 切换标签模型
```bash
# 编辑 scoring_config.json："tagging": {"model": "clip"}
python facet.py --recompute-tags     # 用新模型重新标注
```

### 切换 VRAM 档位
```bash
# 编辑 scoring_config.json："vram_profile": "auto"
# 或指定具体档位："vram_profile": "8gb"
python facet.py --compute-recommendations  # 检查分布
python facet.py --recompute-average        # 应用新权重
```

## 重新关联已移动的照片

自行移动文件后，`python database.py --relink-photos` 会预览旧路径 → 新路径的映射，并保留每张照片的数据库数据。默认只预览。

- **应用**需要已保存计划的 ID 和 `--acknowledge-unverified-identity`，因为 Facet 无法证明新文件就是原文件。请先停止查看器和扫描器，并审核计划。
- **会被拒绝的情况：**超出所配置根目录或用户可见范围的路径、副本、歧义名称、过期计划和路径映射。
- **配套文件**必须明确列出；类型包括用于 `photo.ext.facet.xmp` 的 `sidecar_facet`。手动画出的矩形需在编辑器中重新审核。Immich 状态保持不变。
- **计划**以私有方式保存（POSIX 上为 0600）。
- **挂载：**可读取的文件夹并不能证明卷已挂载，因此 `source_mount_status` 保持为 `not_verified`。请确认原文件是被移动了，而不是离线了。
- **退出码：**75 表示另一个任务持有照片库锁；1 表示锁不可用。预览不获取锁。

完整约定与示例参见[重新关联缺失的照片](RELINK.md)。
