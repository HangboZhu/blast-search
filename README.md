# BLASTP 搜索流程与 x86 优化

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

| 数据库 | 重编原版 | 旧版 Hit-Level | 当前默认 | 累计加速 | 累计省时 | 本次省时 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Swiss-Prot | 809.72 s | 536.43 s | **517.52 s** | 1.565× | 36.09% | 3.53% |
| nr.148 | 808.14 s | 521.63 s | **506.33 s** | 1.596× | 37.35% | 2.93% |
| nr.012 | 832.26 s | 542.12 s | **524.79 s** | 1.586× | 36.94% | 3.20% |

**累计加速比**用同编译器重编的 NCBI 原版耗时除以当前默认耗时。以 Swiss-Prot 为例，809.72 ÷ 517.52 ≈ 1.565，省时比例为 1 − 517.52 ÷ 809.72 ≈ 36.09%。重编原版来自独立测试组。

**本次省时**只比较同一程序中的两种评分路径。旧版设置 `BLASTP_SCAN_BACKEND=avx512`，当前默认版不设置后端变量。三库合计 15 轮，当前默认版每轮都更快，完整输出与官方原版逐字节一致。

在网页的“完整搜索耗时”中切换数据库，展开计算过程可查看逐轮秒数和八线程单次验证。NR 两卷独立搜索，耗时仅代表对应分卷。
