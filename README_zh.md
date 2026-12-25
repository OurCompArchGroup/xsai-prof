# XSAI-Prof

[English](README.md) | [简体中文](README_zh.md)

面向 XSAI 的性能分析工具。在 XSAI RTL 上测量工作负载，通过离线网页查看 CPU、RVV、CUTE、访存和 HPM 活动，也可导出 JSON 或 CSV 指标。当前开发版本为 **0.9.0a1**（首个 0.9 alpha 版）。[版本记录](CHANGELOG.md)

## 先看一份真实报告

三份示例均采自 XSAI 的单核 `DefaultMatrixConfig` 构建。[平台支持范围](docs/reference/platforms.md)

只想看结果，下载网页 ZIP，将两个文件解压到同一目录。打开 `<名称>.html` 查看 **Operator**，打开 `<名称>-system.html` 查看 **System**。两个页面可以互跳。要用命令行查询同一次采集的数据，下载 SQLite 报告，用 `xsai-prof view` 查询，也可以用 `xsai-prof open` 导出网页。

| 负载 | 浏览器查看（HTML ZIP） | 命令行分析（.xsai-rep） | 从哪里看 |
| --- | --- | --- | --- |
| 矩阵乘法 GEMM | [165.6 KB](examples/gemm/gemm.zip) | [3.9 MB](examples/gemm/gemm.xsai-rep) | 打开 Timeline → Matrix Read / Write Requests，对照矩阵读写请求。 |
| 向量加法（RVV） | [164.1 KB](examples/vector-add/vector-add.zip) | [2.5 MB](examples/vector-add/vector-add.xsai-rep) | 在 Timeline 对照 CPU Pipeline 和 Vector Unit (RVV)。 |
| 向量加法 + ReLU | [183.2 KB](examples/vector-add-relu/vector-add-relu.zip) | [2.5 MB](examples/vector-add-relu/vector-add-relu.xsai-rep) | 打开 System → Call Tree，查看两次 pipeline 调用及各自的 vector_add 和 relu。 |

Summary 显示计时函数、周期和仿真耗时。在已校准的 RTL 上，还会显示计算与访存吞吐百分比。每条通路以它在同一 RTL 校准测试中跑出的速度为 100%。

## 查看整段程序或单个算子

在仓库根目录执行以下命令即可离线查看真实采集的 System 报告，无需模拟器。

```sh
bin/xsai-prof sys view examples/vector-add-relu/vector-add-relu.xsai-rep -o calls.html
```

`sys` 默认采集程序测量范围内的调用追踪，`op` 默认测量算子性能。打开 `calls.html` 查看 System，保留同目录的 `calls-operator.html`。选中一次调用，点击 **Context** 或 **Timeline** 跳到 Operator。向量加法 + ReLU 示例中，Summary 测得整段流水线每次 490 周期，子调用区间来自单独的追踪运行。

向量加示例中的两次调用重叠了一个周期。**Union** 只计算一次重叠部分，共 590 个周期。选择调用不会改变 Summary 中整段负载的性能测量结果。

**Details → PM Sampling** 可导出计数器、添加时间线轨道。**Timeline → Hardware events** 按类型或原始轨道筛选逐条任务与访存事件。

三份示例均保留有退休记录的指令序号对应的全部微操作。采集默认保留完整追踪。[System 和算子命令](docs/reference/cli.md#system-and-operator-profiling)

## 在自己的机器上跑

在 Linux 上准备 Python 3.10 或以上版本，从克隆的仓库根目录安装：

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
```

如果服务器已经配好 `xsai-env`，在当前终端加载它即可。如果从零搭建，先克隆 `https://github.com/OurCompArchGroup/xsai-env`，在该仓库运行 `make init-force` 初始化子模块。需要自行编译配套 LLVM 时，再运行 `make llvm`。编译内置工作负载还需要能从 PATH 调用 `make` 和 `riscv64-linux-gnu-gcc`。

```bash
source /path/to/xsai-env/env.sh
xsai-prof init --rtl "$NOOP_HOME"
```

`xsai-env` 设置的 `$NOOP_HOME` 指向 RTL 仓库。这个用法要求仓库中已有可执行的 `build/emu`。如果模拟器在别处，也可以把它的路径直接传给 `--rtl`。配套的 `rtl-config.json` 放在 `emu` 同目录或上一级。校验成功后，`init` 自动把 RTL 和工具链路径写入当前用户的平台配置，并打印文件位置，默认是 `~/.config/xsai-prof/platform.json`。后续采集自动读取这份配置。

如果构建记录单独存放，初始化时加 `--rtl-config /path/to/rtl-config.json`。团队可以用 `--platform` 共享同一个平台文件。[平台配置](platforms/README.md)

```sh
xsai-prof doctor --workload vector-add
xsai-prof op vector-add --backend rtl --implementation rvv --dry-run -o operator-run
xsai-prof sys gemm --backend rtl --trace-policy committed --dry-run -o system-run
xsai-prof collect --workload vector-add --diagnostics trace -o run
xsai-prof view run/report.xsai-rep --metrics cycles_per_call --format json
xsai-prof open run/report.xsai-rep --no-browser -o rvv-add.zip
```

服务器保留 `run/report.xsai-rep`，可随时用 CLI 查询。把 `rvv-add.zip` 下载到本地，解压后双击 HTML 即可查看。如果直接要单个网页，把输出文件名改为 `rvv-add.html`。

`collect` 会调用平台的 `emu`。内置负载默认做两次独立的性能测量；加上 `--diagnostics trace` 会额外运行一次诊断仿真来生成时间线。可在同一条命令末尾加 `--dry-run` 预览执行计划。

## 运行自己的负载

内置的 `gemm`、`vector-add` 和 `vector-add-relu` 可以直接按名称运行。自己的程序可以留在原仓库，传入包含 `workload.json` 的目录即可。

```sh
xsai-prof collect --workload /path/to/my-kernel --diagnostics trace -o my-run
```

也可以直接传入描述文件的路径。首次接入时，在文件里写明构建命令、输入输出和测量范围；程序侧提供正确性检查和测量事件。[向量加法示例](workloads/vector-add/workload.json) | [自定义负载指南](docs/reference/workloads.md)

## 参与开发

`src/xsai_prof/common/` 下的 `events.py` 和 `metrics.py` 定义共享事件与指标。程序级和算子级分析分别位于 `analysis/system/` 和 `analysis/operator/`。详见[源码目录](CONTRIBUTING.md#source-organization)与[提交规范](CONTRIBUTING.md#commit-messages)。

[使用手册](docs/README.md) | [贡献指南](CONTRIBUTING.md) | [许可证](LICENSE)
