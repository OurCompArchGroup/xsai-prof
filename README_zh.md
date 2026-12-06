# XSAI-Prof

[English](README.md) | [简体中文](README_zh.md)

面向 XSAI 的性能分析工具。在 XSAI RTL 上测量工作负载，通过离线网页查看 CPU、RVV、CUTE 和访存活动，也可导出 JSON 或 CSV 指标。当前开发版本为 **0.9.0a1**（首个 0.9 alpha 版）。[版本记录](CHANGELOG.md)

## 先看一份真实报告

两份示例均采自 XSAI 的单核 `DefaultMatrixConfig` 构建。[平台支持范围](docs/reference/platforms.md)

只想看结果，下载网页 ZIP，解压后双击 HTML 即可。要用命令行查询同一次采集的数据，下载 SQLite 报告，用 `xsai-prof view` 查询，也可以用 `xsai-prof open` 导出网页。

| 负载 | 浏览器查看（HTML ZIP） | 命令行分析（.xsai-rep） | 从哪里看 |
| --- | --- | --- | --- |
| 矩阵乘法 GEMM | [115.4 KB](examples/gemm/gemm.zip) | [23.0 MB](examples/gemm/gemm.xsai-rep) | 点击写回提示，查看 CUTE 写回任务及其依赖。 |
| 向量加法（RVV） | [118.9 KB](examples/vector-add/vector-add.zip) | [17.2 MB](examples/vector-add/vector-add.xsai-rep) | 点击向量循环提示，在 Source 查看设置向量长度的指令。 |

Summary 显示计时函数、周期和仿真耗时。在已校准的 RTL 上，还会显示计算与访存吞吐百分比。每条通路以它在同一 RTL 校准测试中跑出的速度为 100%。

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
xsai-prof collect --workload vector-add --diagnostics trace -o run
xsai-prof view run/report.xsai-rep --metrics cycles_per_call --format json
xsai-prof open run/report.xsai-rep --no-browser -o rvv-add.zip
```

服务器保留 `run/report.xsai-rep`，可随时用 CLI 查询。把 `rvv-add.zip` 下载到本地，解压后双击 HTML 即可查看。如果直接要单个网页，把输出文件名改为 `rvv-add.html`。

`collect` 会调用平台的 `emu`。内置负载默认做两次独立的性能测量；加上 `--diagnostics trace` 会额外运行一次诊断仿真来生成时间线。可在同一条命令末尾加 `--dry-run` 预览执行计划。

## 运行自己的负载

内置的 `gemm` 和 `vector-add` 可以直接按名称运行。自己的程序可以留在原仓库，传入包含 `workload.json` 的目录即可。

```sh
xsai-prof collect --workload /path/to/my-kernel --diagnostics trace -o my-run
```

也可以直接传入描述文件的路径。首次接入时，在文件里写明构建命令、输入输出和测量范围；程序侧提供正确性检查和测量事件。[向量加法示例](workloads/vector-add/workload.json) · [自定义负载指南](docs/reference/workloads.md)

[使用手册](docs/README.md) · [贡献指南](CONTRIBUTING.md) · [许可证](LICENSE)
