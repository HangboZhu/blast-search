# BLAST 搜索流程与 SIMD / GPU 实验看板

[打开看板](https://hangbozhu.github.io/blast-search/) · [六项默认路径](https://hangbozhu.github.io/blast-search/#defaults) · [全部实验](https://hangbozhu.github.io/blast-search/#bench) · [BLAST-SIMD 源码与报告](https://github.com/HangboZhu/BLAST-SIMD)

在顶部选择任务、数据库和实现，流程图、计时条、计数与加速比会同步更新。打开「全部实验」可按任务、库、线程数和实验组筛选。每张表可独立更换组内对照。点击方案名可展开原始模式名、各轮秒数、计算式和胜次。

| 实验入口 | 主要对比 |
| --- | --- |
| [BLASTP · GPU 版](https://hangbozhu.github.io/blast-search/#gpu) · [七组实测](https://hangbozhu.github.io/blast-search/#bench/gpu/sprot) | 单卡 A100 的扫描、候选补位、对角线处理、有间隙评分，以及 CPU 回溯、组成校正和编译优化 |
| [BLASTP · Xeon](https://hangbozhu.github.io/blast-search/#bench/blastp/sprot) | AVX2、AVX-512、Word + Hit、多候选延伸、Int16 / Int32、混合调度、预延伸、预测、跨序列和评分优化 |
| [BLASTP · 鲲鹏](https://hangbozhu.github.io/blast-search/#bench/arm/sprot) | NEON 固定批次、补位、评分表、Int8 / Int16、有间隙延伸和四路命中扫描 |
| [BLASTP · 小样本调参](https://hangbozhu.github.io/blast-search/#bench/sample/sprot) | 80 条查询与 57,462 条目标序列，比较队列阈值、预测门槛、排序和评分方式 |
| [BLASTN](https://hangbozhu.github.io/blast-search/#bench/blastn/rna) · [MegaBLAST](https://hangbozhu.github.io/blast-search/#bench/megablast/mito) | 初筛、BLASTN 查词步长对照和默认复核 |
| [BLASTX](https://hangbozhu.github.io/blast-search/#bench/blastx/sprot) · [TBLASTN](https://hangbozhu.github.io/blast-search/#bench/tblastn/rna) · [TBLASTX](https://hangbozhu.github.io/blast-search/#bench/tblastx/mito) | 初筛、默认复核、四种分块扫描和四种多候选延伸 |

**加速比 = 对照中位耗时 ÷ 方案中位耗时**。蓝色表示更快，橙色表示更慢。相对重编原版衡量累计收益，组内对照衡量当前实验的增量。不同实验分别使用各自的原始计时。历史单次复核、三轮调参和五轮测试分开标注，无同期对照的单元格显示为「—」。八线程记录单独展示。ARM 的原版列使用鲲鹏本机原版，不能跨平台直接比较。

## BLASTP 的 GPU 版

在 BLASTP 流程图右上角选择 [GPU 版](https://hangbozhu.github.io/blast-search/#gpu)。绿色标出 Triton 执行的第 03–06 步，蓝色标出 CPU 工作。默认仍显示 CPU 版。GPU 目前只有 Swiss-Prot 的八线程测试，切回 CPU 会恢复之前选中的数据库。

| 步骤 | 设备 | 优化内容 |
| --- | --- | --- |
| 01–02 预处理与传输 | CPU | 沿用原版建表，共享查询数据，用双缓冲和异步传输重叠相邻批次的工作 |
| 03–04 扫描和[双命中](https://hangbozhu.github.io/blast-search/#gpu/context) | GPU | 线程束动态领取目标序列，并行筛选独立命中，延后处理同一对角线上的重叠命中 |
| 05 [无间隙延伸](https://hangbozhu.github.io/blast-search/#gpu/extension) | GPU | 每条目标序列最多排队 64 个候选，32 个线程逐步检查 X-drop，每 8 步给空闲线程补位 |
| 06 初步有间隙评分 | GPU + CPU 回退 | 用 128 列窗口计算得分与终点，超出窗口的方向由 CPU 重算 |
| 07–09 组成校正、回溯与输出 | CPU | 用 `-O3` 编译目标频率求解器，动态领取回溯任务，按原顺序提交结果 |

同一台 Xeon Silver 4310 上使用 8 个 CPU 线程和一张 A100 80 GB，500 条查询搜索 Swiss-Prot。五轮端到端耗时中位数从重编原版的 102.64 秒降至 **22.17 秒（4.63×）**，四组共 20 份输出逐字节一致。各项优化分别使用同组对照。点击步骤可查看逐轮数据、计算式并更换对照。

[编译和启用 GPU](https://github.com/HangboZhu/BLAST-SIMD/blob/main/README.md#blastp) · [完整搜索五轮数据](https://hangbozhu.github.io/blast-search/#bench/gpu/sprot/build/8) · [逐轮原始数据](https://github.com/HangboZhu/BLAST-SIMD/blob/main/docs/gpu-blastp/traceback/compiler-timings.tsv)

## 延伸前如何查找 Context

点击任务标题下的「Context」可跳到命中检查。蓝色勾选行随所选版本切换。原版按查询位置二分查找所属上下文，单次为 `O(log N)`，N 是批内上下文数。缓存版在准备阶段为每个位置查找一次并保存结果，候选延伸前按位置查数组，单次为 `O(1)`。

| x86 任务 | 默认路径中的 Context 查找 |
| --- | --- |
| [BLASTP](https://hangbozhu.github.io/blast-search/#context) · [TBLASTN](https://hangbozhu.github.io/blast-search/#tblastn/rna/auto/context) | 双命中筛选后查 32 位表项，读取蛋白查询的上下文编号和起点 |
| [BLASTX](https://hangbozhu.github.io/blast-search/#blastx/sprot/auto/context) · [TBLASTX](https://hangbozhu.github.io/blast-search/#tblastx/rna/auto/context) | 同样查 32 位表项，确认两个命中属于同一条查询的同一读框 |
| [BLASTN](https://hangbozhu.github.io/blast-search/#blastn/rna/auto/context) | 适用的 11 nt 路径在读取延伸阈值时查 16 位编号表，部分边界检查仍做二分查找 |
| [MegaBLAST](https://hangbozhu.github.io/blast-search/#megablast/rna/auto/context) | 默认 28 nt 路径保留二分查找，部分[历史实验](https://hangbozhu.github.io/blast-search/#megablast/rna/full/context)启用了缓存 |

只有 BLASTP 有[单独启用 Context 缓存的记录](https://github.com/HangboZhu/BLAST-SIMD/blob/feat/x86-simd/docs/x86.md#L52-L61)。Swiss-Prot 子集上用 80 条查询，单线程各测一次，22.16 ÷ 20.56 ≈ **1.078×**，省时 7.22%。其他任务的加速比衡量整套方案，无法据此分离查表收益。

## 哪些任务用 score-unroll 做标量即时延伸

在测试机 Xeon Gold 6330 上，BLASTP 和三个翻译任务默认共用[氨基酸评分代码](https://github.com/HangboZhu/BLAST-SIMD/blob/main/c%2B%2B/src/algo/blast/core/aa_ungapped_score.h#L60-L144)。它逐候选延伸，安全时复用种子评分，左延伸循环展开四步，每步检查 X-drop。查询批次、矩阵或 CPU 不满足条件时回退。TBLASTX 在缺少 AVX-512 VBMI 时默认使用普通 Hit-Level 路径。

| 任务 | 切换评分路径的加速比 | 计时对照 |
| --- | ---: | --- |
| [BLASTP](https://hangbozhu.github.io/blast-search/#auto/extension) | 1.030×–1.037× | 切换默认时的旧版 Hit-Level ÷ score-unroll |
| [BLASTX](https://hangbozhu.github.io/blast-search/#blastx/sprot/auto/extension) | 0.972×–0.997× | 初筛 Hit-Level ÷ score-unroll |
| [TBLASTN](https://hangbozhu.github.io/blast-search/#tblastn/rna/auto/extension) | 0.984×–0.994× | 初筛 Hit-Level ÷ score-unroll |
| [TBLASTX](https://hangbozhu.github.io/blast-search/#tblastx/rna/auto/extension) | 0.986×–0.991× | 初筛 Hit-Level ÷ score-unroll |

上表取各库完整搜索的单线程五轮中位耗时。三个翻译任务在七组测试中单独切换评分路径后都略慢，默认组合还包含其他优化。以 [BLASTX 搜 Swiss-Prot](https://hangbozhu.github.io/blast-search/#bench/blastx/sprot/trial/1/avx512-hit) 为例，初筛 334.55 ÷ 335.39 ≈ 0.997×。默认组合相对重编原版的 1.669× 来自另一组复测。

[BLASTN](https://hangbozhu.github.io/blast-search/#blastn/rna/auto/extension) 使用四碱基评分缓存，[MegaBLAST](https://hangbozhu.github.io/blast-search/#megablast/rna/auto/extension) 默认保留原版。两个核酸任务初筛中的同名参数 `score-unroll` 表示四碱基评分缓存。切换实验方案时，看板还会显示翻译搜索中分块查词沿用的即时延伸，以及多候选调度中实际走即时评分的候选比例。

## 翻译搜索的两轮追加实验

七组任务和数据库各使用 500 条查询，每种方案单线程五轮。下表汇总端到端加速比的最小和最大值。两个实验合计 588 次正式计时，包含 98 次八线程复核，均与同一线程配置的官方原始输出逐字节一致。三个任务继续使用当前默认路径。

| 方案 | 相对官方 | 相对重编 | 相对同期 main | 胜 main |
| --- | ---: | ---: | ---: | ---: |
| 分块标量 | 1.366×–1.483× | 1.371×–1.483× | 0.837×–0.909× | 0/35 |
| Word | 1.380×–1.501× | 1.385×–1.501× | 0.845×–0.919× | 0/35 |
| 分块 Hit | 1.408×–1.619× | 1.413×–1.619× | 0.889×–0.961× | 0/35 |
| [Word + Hit](https://hangbozhu.github.io/blast-search/#blastx/sprot/word-hit) | 1.471×–1.701× | 1.477×–1.700× | 0.955×–1.006× | 4/35 |
| 固定批次 | 1.172×–1.283× | 1.176×–1.288× | 0.705×–0.787× | 0/35 |
| [动态补位](https://hangbozhu.github.io/blast-search/#tblastn/mito/refill32) | 1.262×–1.393× | 1.267×–1.392× | 0.774×–0.845× | 0/35 |
| 同序列预测 | 1.401×–1.594× | 1.407×–1.592× | 0.890×–0.938× | 0/35 |
| [跨序列预测](https://hangbozhu.github.io/blast-search/#tblastx/rna/cross32) | 1.324×–1.458× | 1.330×–1.456× | 0.825×–0.886× | 0/35 |

以 BLASTX 在 Swiss-Prot 上的 Word + Hit 为例，官方版 543.77 秒，组合版 330.52 秒，累计加速 1.645×。将组内对照切到分块 Hit，345.43 ÷ 330.52 ≈ 1.045×。切回同期 main，327.06 ÷ 330.52 ≈ 0.990×，组合版多用 1.06% 的时间。

[分块查词报告](https://github.com/HangboZhu/BLAST-SIMD/tree/main/docs/x86-translated-word) · [查词源码](https://github.com/HangboZhu/BLAST-SIMD/tree/feat/x86-translated-word) · [并行延伸报告](https://github.com/HangboZhu/BLAST-SIMD/tree/main/docs/x86-translated-extension) · [延伸源码](https://github.com/HangboZhu/BLAST-SIMD/tree/feat/x86-translated-extension)

## 核酸与翻译搜索

每个任务使用 500 条查询。表中为单线程五轮完整搜索的中位耗时比，范围取不同库的最小和最大加速比。相同线程数下，所有优化版报告与官方版逐字节一致。

| 任务 | 目标库 | 相对官方 | 相对重编 | x86 默认 |
| --- | --- | ---: | ---: | --- |
| [BLASTN](https://hangbozhu.github.io/blast-search/#blastn) | RefSeq Select RNA、mito | 1.099×–1.199× | 1.136×–1.218× | 按查找步长选扫描，复用评分缓存和动态规划 |
| [MegaBLAST](https://hangbozhu.github.io/blast-search/#megablast) | RefSeq Select RNA、mito | 0.988×–0.992× | 1.000×–1.002× | 保留原路径 |
| [BLASTX](https://hangbozhu.github.io/blast-search/#blastx) | Swiss-Prot、nr.148、nr.012 | 1.661×–1.750× | 1.669×–1.750× | 宽坐标命中、即时评分和有间隙优化 |
| [TBLASTN](https://hangbozhu.github.io/blast-search/#tblastn) | RefSeq Select RNA、mito | 1.533×–1.601× | 1.539×–1.585× | 目标端六框 SIMD 翻译和有间隙优化 |
| [TBLASTX](https://hangbozhu.github.io/blast-search/#tblastx) | RefSeq Select RNA、mito | 1.687×–1.788× | 1.690×–1.788× | 目标端六框 SIMD 翻译和无间隙延伸 |

只有在每个库都比官方版和重编版至少省时 5%、至少 4/5 轮同时快于两版、优于旧 main 并通过八线程验证的任务才切换。MegaBLAST 未达到跨库门槛。TBLASTN 在 RefSeq Select RNA 上使用官方默认分线程策略时，八线程比单线程多写了 13 条分批注释。原始文件始终与同一配置下的官方版直接比较。

[完整实验报告与计时数据](https://github.com/HangboZhu/BLAST-SIMD/tree/main/docs/x86-multisearch) · [BLASTN 扫描对照](https://hangbozhu.github.io/blast-search/#blastn/mito/scalar-dp) · [TBLASTX Hit-Level](https://hangbozhu.github.io/blast-search/#tblastx/mito/avx512-hit)

网页离线可用。更新数据时使用含历史实验分支的完整 BLAST-SIMD 仓库，检出最新 main 后运行以下命令。刷新脚本核对核酸与翻译搜索的逐轮记录、结果哈希和中位数，校验 `docs/gpu-blastp` 的五轮数据和输出哈希，并用 Git 读取固定提交中的 BLASTP 历史计时。

```bash
python3 -B refresh.py ../BLAST-SIMD/docs/x86-multisearch
python3 -B refresh.py --check ../BLAST-SIMD/docs/x86-multisearch
```

## BLASTP

[打开交互流程图](https://hangbozhu.github.io/blast-search/) · [查看无间隙延伸](https://hangbozhu.github.io/blast-search/#extension) · [查看实测数据](https://hangbozhu.github.io/blast-search/#results)

从建表到输出，沿九个步骤对比[原版](https://hangbozhu.github.io/blast-search/#base)、[旧版 Hit-Level](https://hangbozhu.github.io/blast-search/#hit)、[当前默认版](https://hangbozhu.github.io/blast-search/#auto)和 [Word + Hit 历史实验](https://hangbozhu.github.io/blast-search/#word)。网页为独立静态文件，下载 [index.html](index.html) 后可以直接用浏览器离线打开。

## 当前默认路径改了什么

- **准备扫描数据**　连续存放命中列表，缓存查询上下文、矩阵行偏移和种子评分状态。
- **双命中筛选**　保留 AVX-512 Hit-Level SIMD，每次并行筛选最多 16 个命中。对角线槽位冲突时按原顺序处理。
- **无间隙延伸**　启用 `score-unroll`，逐个候选即时延伸。复用安全的种子评分，合并记录分数与首次最佳位置，左延伸循环展开四次，每步都检查 X-drop。未向右延伸时跳过重复写入。
- **有间隙阶段**　保留标量动态规划循环展开和 AVX2 组成校正。搜索阈值、命中顺序与输出格式保持不变。

多候选 SIMD、动态补位和跨 Subject 调度等实验的结论可在流程图底部展开查看。

## 完整 BLASTP 搜索实测

双路 Xeon Gold 6330，GCC 11.5，BLAST+ 2.17.0+，500 条查询。表中时间为单线程五轮墙钟时间中位数，包含有间隙延伸和组成校正。

下表沿用 BLASTP 切换到 `score-unroll` 时的五轮数据。本次为翻译搜索扩展坐标范围，将共享评分编码的倍率从 32768 调整到 65536。BLASTP 在三个蛋白库的完整输出已重新核对，本轮没有重测其五轮性能。

| 数据库 | 重编原版 | 旧版 Hit-Level | 当前默认 | 累计加速 | 累计省时 | 本次省时 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Swiss-Prot | 809.72 s | 536.43 s | **517.52 s** | 1.565× | 36.09% | 3.53% |
| nr.148 | 808.14 s | 521.63 s | **506.33 s** | 1.596× | 37.35% | 2.93% |
| nr.012 | 832.26 s | 542.12 s | **524.79 s** | 1.586× | 36.94% | 3.20% |

**累计加速比**用同编译器重编的 NCBI 原版耗时除以当前默认耗时。以 Swiss-Prot 为例，809.72 ÷ 517.52 ≈ 1.565，省时比例为 1 − 517.52 ÷ 809.72 ≈ 36.09%。重编原版来自独立测试组。

**本次省时**只比较同一程序中的两种评分路径。旧版设置 `BLASTP_SCAN_BACKEND=avx512`，当前默认版不设置后端变量。三库合计 15 轮，当前默认版每轮都更快，完整输出与官方原版逐字节一致。

## 切换版本查看加速比

点击顶部的版本按钮，耗时图、加速比和计算式会同时切换。原版为 1.000×。选择[旧版 Hit-Level](https://hangbozhu.github.io/blast-search/#hit)时，用上表的重编原版耗时除以旧版耗时。选择 [Word + Hit 实验](https://hangbozhu.github.io/blast-search/#word)时，页面使用该次历史实验的原版和 Hit-Level 数据。

| 数据库 | 旧版 Hit-Level 相对重编原版 | Word + Hit 相对同期重编原版 | Word + Hit 相对同期 Hit-Level |
| --- | ---: | ---: | ---: |
| Swiss-Prot | 1.509× | 1.507× | 0.998× |
| nr.148 | 1.549× | 1.547× | 0.996× |
| nr.012 | 1.535× | 1.531× | 0.984× |

加速比小于 1 表示耗时增加。例如 nr.148 上，Word + Hit 用时 519.67 秒，同期 Hit-Level 用时 517.84 秒，组合版多用 0.35%。两个版本与重编原版分组计时，比较查表方式时以同期 Hit-Level 为准。

展开计算过程可查看逐轮秒数和八线程单次验证。Word + Hit 历史实验的 nr.012 仅有单线程单次记录。NR 两卷独立搜索，耗时仅代表对应分卷。
