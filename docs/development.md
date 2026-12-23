# 本地开发与复核

下面的命令从仓库根目录运行。默认流程仅使用本地文件和合成数据，安装依赖时需要访问软件源。无需相机、个人备份、云账号或官方签名材料。

| 目标 | 入口与检查 |
|---|---|
| 编译核心 | 按 [PBC 工具链](../core/)安装依赖。`python3 -B core/build.py --out build/pbc` |
| 同时编译插件 | `python3 -B core/build.py --plugins plugins --out build/all`。参考环境下追加 `--check`，13 个模块必须全部匹配。 |
| 核对公开资源 | `python3 -B tools/check_sources.py` 核对归档、公开接口、清单和只读引导文件。 |
| 开发第三方插件 | 按 [Skill 与示例](../skills/) 运行宿主测试、构建、复编与模拟生命周期。 |
| 测试安装器 | `(cd installer && go test ./... && python3 -B scripts/test_component_refresh.py)`，需要 Go 1.24+ 和 Python cryptography。 |
| 测试云服务 | `(cd services/cloud && npm ci && npm run check && npm test && npm run build)`，使用 Node 22.15+。构建仅 dry-run。 |
| 检查传统应用 | 参照[旧版工程](../legacy/powerful6700/)安装依赖后，进入该目录执行 `python3 -B scripts/check.py --strict`。 |

## 怎样解释结果

构建验证源码与依赖是否齐全。参考摘要覆盖未签名的模块内容。宿主测试与模拟器验证有限的接口行为。修改代码后请保留发行参考值，说明预期差异，勿通过自动刷新期望值掩盖变化。

提交改动时列出影响的组件、版本、依赖、正常与拒绝路径、测试命令和结果。若已有硬件证据，单独注明机型、固件、写入与读回结果、退出服务、冷启动和功能验收情况。保持所有用户原始数据在本地。
