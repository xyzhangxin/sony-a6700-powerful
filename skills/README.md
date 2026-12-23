# 插件开发与验收 Skill 0.2.0

适用于 Sony ILCE-6700 固件 2.00、PowerBox 助手 1.1.0、核心 1.1.2。插件版本由各自清单定义。

- [开发 Skill](powerbox-plugin/SKILL.md) 从目标、接口与生命周期开始，提供头文件、设计检查和构建器。
- [验收 Skill](powerbox-acceptance/SKILL.md) 独立检查源码、签名、重新编译结果及模拟执行。可结合脱敏的既有记录进行复核。

可以把对应目录交给支持 Skill 的开发工具，也可从[官网开发入口](https://pb.susukele.com/#plugin-kit)复制指令。以下为本地自检示例。先准备 [核心工具链](../core/)、Python cryptography 和 unicorn。进入 `skills/powerbox-plugin/` 后执行。

```sh
work=$(mktemp -d)
clang -Iassets/include assets/service-check/test_host.c -o "$work/host"
"$work/host"
python3 -I -B scripts/build.py assets/service-check "$work/build" --third-party
python3 -I -B ../powerbox-acceptance/scripts/accept.py assets/service-check "$work/build"
```

第三方构建器按需使用本机开发密钥，保存在工程外的 `~/.powerbox/`，无需向用户分发私钥。妥善保管以便同一作者后续更新。验收结果的 `offline`、历史记录与实机状态需分别阅读。测试示例不代表官方插件的权限范围。
