# BLAST 搜索流程与 x86 优化

在顶部选择任务、数据库和实现。流程图、计时条和加速比会随选择同步更新。展开计算方式可查看五轮秒数，每个任务另有八线程复核。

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

网页离线可用。维护者可用 `python3 refresh.py /path/to/BLAST-SIMD/docs/x86-multisearch` 更新内嵌数据，保留 BLASTP 历史实验。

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
