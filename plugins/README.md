# PowerBox 插件

适配 ILCE-6700 固件 2.00、PBC 1.1.2。[版本清单](catalog.json)区分原发行包摘要、主模块摘要及可选辅助模块摘要。

| ID | 版本 | 入口 | 辅助模块 | 阅读重点 |
|---|---|---|---|---|
| [cine_ei](cine_ei/) | 2.1.1 | [C](cine_ei/pb_app_cine_ei_release.c) | [源码](cine_ei/auxiliary/) | Cine EI。机身状态与启动辅助模块一起核对。 |
| [custom_sound](custom_sound/) | 1.0.18 | [C](custom_sound/pb_app_custom_sound.c) | [源码](custom_sound/auxiliary/) | 自定义快门声。主模块和自动加载协调模块配套。 |
| [exposure](exposure/) | 2.1.1 | [C](exposure/pb_app_exposure.c) | 无 | 视频灵活曝光。卸载前核对曝光模式和按键冲突。 |
| [fl23](fl23/) | 1.6.10 | [C](fl23/pb_app_fl23_cleanup.c) | [源码](fl23/auxiliary/) | FL2 / FL3。关注共享资源占用、名称显示及辅助模块。 |
| [ftp](ftp/) | 2.0.0 | [C](shared/pb_app_persistent_native.c) | 无 | FTP 传输。区分传输状态、按键绑定和卸载准备。 |
| [look_names_zh](look_names_zh/) | 2.1.0 | [C](look_names_zh/pb_app_look_names_standalone.c) | 无 | 创意外观中文名称。适合阅读服务发布、刷新与停止流程。 |
| [looks](looks/) | 3.3.3 | [C](looks/pb_app_custom_lut.c) | 无 | 自定义 LUT 和创意外观。关注写入、预览与恢复路径。 |
| [native_english](native_english/) | 2.0.0 | [C](native_english/pb_app_native_english.c) | 无 | 原厂英文。关注机身状态与恢复条件。 |
| [shutter_off](shutter_off/) | 2.0.0 | [C](shared/pb_app_persistent_native.c) | 无 | 关机闭帘。检查静音模式联动与卸载条件。 |

在仓库根执行 `python3 -B core/build.py --plugins plugins --out build/plugins`。依赖与比对方法见[构建说明](../core/)。脚本编译九个主模块、三个辅助模块和核心。[公共实现](shared/)包含宿主接口与卸载准备。各目录的 `build.json` 保存精确编译条件。部分适配表以构建时生成的头文件提供，变更固件版本时需要重新验证。

官方插件包含特定机型的内部能力。开发第三方插件请使用 [SDK 与合成示例](../skills/)。编译通过只能确认源码依赖和模块内容，机身行为还需要独立验证。

## 运行时模拟

安装 Python unicorn 和 pyelftools 后，在仓库根编译到 `build/all`，然后执行 `python3 -B plugins/tests/test_names.py -v`。用 `PBP_BUILD` 可指定其他编译目录。三个测试在 ARM64 模拟器中运行本地编译的中文名称模块，检查十项原厂外观的切换和热停止、失败撤回与重试，以及与 FL2 / FL3 共存时的十二项显示。其余插件在此流程中只做编译和摘要核对。
