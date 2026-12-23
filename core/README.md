# PowerBox Core 1.1.2

ILCE-6700 固件 2.00，版本码 10102。可单独复制本目录构建，无需相机、插件目录、个人备份、旧版脚本或签名私钥。源码为本版实际参与编译的 C 文件及头文件。

## 离线构建

准备 Python 3.10+、支持 AArch64 的 Clang、GNU aarch64-elf-ld 或 ld.lld。在本目录执行以下命令。每次选择新的输出目录。

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -B build.py --out ../build/core
```

`CC` 和 `AARCH64_LD` 可分别指定工具路径。生成 ELF、未签名 A1 和 JSON 报告。需要精确比对时追加 `--check`。参考构建使用 Python 3.14.5、zlib 1.2.12、Apple clang 21.0.0 (clang-2100.1.1.101)、GNU ld 2.47.20260726、pyelftools 0.33。其他工具链和压缩库可能产生不同字节，遇到 DIFF 应先核对环境与源码。

## 从入口读起

- [构建清单](build.json)记录入口、版本、编译宏与 A1 参考摘要。[脚本](build.py)在临时目录中由[四项公开验签值](verification-keys.json)和[机身网页](web/index.html)生成头文件，随后编译、链接、封装和计算摘要。
- [主入口](src/pb_loader_core.c)组织核心启动和服务。[插件接口](src/pb_app.h)定义宿主与插件的数据结构。[事务](src/pb_flash_tx.h)和[生命周期](src/pb_guarded_lifecycle.h)体现安装与故障处理约束。
- 同时持有插件工程时，可传入 `--plugins ../plugins`。这个工程不签发官方安装包，不连接或写入设备。不要把 A1 文件改名为 .pb 安装。

本项目自有代码按 [GPL-3.0-only](LICENSE) 提供。`src/pb_ed25519.h` 的曲线运算源自公有领域的 TweetNaCl。pyelftools 为独立安装的构建依赖。独立社区项目，与 Sony 无关。

`tools/fl23_container.py` 沿用 A6700 Unlock 的容器工具，原始归属见 [NOTICE](tools/NOTICE)。该文件中提及的 USB 依赖属于原应用，独立核心构建不使用这些依赖。
