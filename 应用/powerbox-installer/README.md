# PowerBox 助手（轻量 USB 客户端）

面向 Sony ILCE-6700（固件 2.00）的一次性 USB 基座写入与 Powerful6700 迁移工具（支持 macOS Apple Silicon 13+ 与 Windows 10/11 x64）。

## 桌面助手 1.0.7（内置 PowerBox 核心 1.0.24）

桌面端提供连接、新装、旧版迁移、1.0.22 和 1.0.23 USB 一键升级、L1 启动保护一键恢复与 Windows 读卡驱动恢复。其他已安装版本通常直接跳转线上功能市场 `https://pb.susukele.com/`，后续全部功能装卸、LUT / 快门声管理与核心升级均在浏览器无线完成。刷新载体、重置核心槽位与完整卸载基座保留在维护 CLI，图形界面的执行接口仅接受 `install`、`migrate`、`upgrade_1022`、`repair_upgrade`、`recover_l1` 与 `restore_storage_driver`。

### 1.0.7 兼容性与恢复修复

[官网发行版](https://pb.susukele.com/)内置 1.0.24，与无线升级包的核心内容一致。1.0.23 用户可在菜单和无线均不可用时通过 USB 直接升级。配套市场 2026.12.21.3 已上线。

新核心可在开发者模式下导入个人签名 .pb。首次登记需在机身高级设置核对构建报告指纹，再次导入才会安装。仅手动启动，请仅使用自己审阅过的原生代码。私钥只保留在个人电脑。关闭模式或撤销后，已运行的实例请重启退出。

个人 LUT 由配套网页在本地转换 sRGB .cube 后导入，机内离线页支持 v2 .pblook。个人 LUT 无需开发者模式。三个功能插件均单独安装。

1. **L1 启动保护检测与一键恢复（`recover_l1`）**：当已安装 PowerBox 的相机因连续两次异常开机触发 L1 硬件看门狗旁路（`/setting/pb/l1_streak` `streak >= 2`，实机表现为无 PowerBox 菜单且无法 Wi-Fi 连接）时，助手不再误判为正常已安装并引导打开网页市场，而是提示「PowerBox 已暂停启动」，通过离线验证过的固定路径载荷 `pb_l1_tool.elf`（`PBL1TX01`）仅复位 `l1_streak` 为 `0`、独立回读校验并自动冷重启，保留全部已装功能与设置；同时 `pb_observer.elf` 采集 `boot.log` 摘要与 `/setting/pb/pending.log` 中断模块记录落盘至 `result.json`。
2. **Wildcard / 缺失 `/tmp/jiritsu` 服务文件兼容**：当相机 `/tmp/jiritsu/libJit.so`（或 `tmmc.jit`）原态不存在（`GET_FILE 0x4008` 双读稳定返回 `0x10000006` / `status=06000010`，常见于 Wildcard 清理删除 `libJit.so` 后）时，不再在会话打开阶段报错中止；退出会话时改为调用固件原生 `JIRITSU_FILE_DELETE`（`0x4009`，不触发 `dlopen`）删回原态，并独立回读确认重新返回 `0x10000006`。
3. **Pilot 卸载残留 ext2 空闲块/位图兼容**：兼容 `/dev/nflasha15` 上原厂空闲块与对应位图（Group 34 / 42 / 43）的卸载残留差异，仍严格守卫已分配系统块与活动目录结构。
4. **Windows `0x0336` `libusb0` 驱动升级与 ZLP 诊断**：不再把旧 `libusb0` 视为就绪驱动，自动识别单设备 `VID_054C&PID_0336` `libusb0` INF 并切换至 WinUSB，同时补充 Backup / CP 读取及 512 字节对齐 ZLP 超时的中文诊断信息。

### USB 一键升级

在固件 2.00 上连接 USB，助手识别已发布的 1.0.22 或 1.0.23 后选择「一键升级」。请保持供电和连接直到操作结束。界面显示已写入后，按提示重启，核对相机菜单、管理页版本和插件配置。恢复启动可能暂缓加载插件一次，待启动完成后再正常重启一次复核。已是目标内置核心且仅触发启动保护时，助手只提供「恢复 PowerBox」。

助手在同一设备锁和会话内重新核对身份、启动入口、载体与核心槽位。先独立回读临时文件，原子提交后再核对完整哈希。对于已确认的 1.0.23 无线核心，仅在状态和核心摘要均与发行版匹配、没有待试运行包且备份名未占用时，将状态文件原子改名为 `state.1023.bak` 并回读，原 `confirmed.a1` 保留。随后按需复核并清零触发旁路的计数。全过程不卸载插件、不清空配置、不执行整槽重置，不写固件扇区。写入未确认时保留日志并阻止重发。

核心在上一次启动中断后优先恢复内置菜单，跳过异常插件或暂缓业务插件。旧菜单隔离只尝试一次安全挂载，挂载再次中断后保持隔离。两次连续异常仍触发原有保护。完成写入和菜单实机验收分别记录。

### 旧版升级与市场连接

核心 1.0.23 在首次启动或读取到空的市场地址时使用 `https://pb.susukele.com`，保留已有非空地址。手动选择离线模式仍然有效。

通过助手 1.0.5 首次安装 1.0.22 的用户，用 USB 连接后点击「一键升级」。无需联网或卸载。助手仅内置 1.0.24，核对旧版文件指纹、机身身份和核心槽位后，校验临时文件、原子替换并独立回读，再请求冷重启。若已有可核实的 1.0.23 无线槽位，按上一节处理。其他未知或待确认的升级记录会阻止写入。重启后请在相机管理页面确认实际版本。

### 关键基线能力

1. **新用户一键安装（原厂 2.00 / Wildcard 卸载残留 / 外版刷中文）**：通过专用 13 扇区 Stage-0 载荷写入 PowerBox 基座（13 个常驻扇区 + `/setting/fl23` 内置 `1.0.24` 载体），0 CP / 0 Backup 写入，写后独立回读；已兼容 Wildcard 卸载后的残留与非冲突语言补丁，仍严格拦截 Pilot 与结构损坏固件。
2. **老用户一键迁移（Powerful6700）**：识别历史修改，自动兼容派生 FTP 运行态字段（`ftp_current_connecting_method` / `ftp_disconnecting_state`）与英文菜单当前非中文界面，仅对自定义键绑定、存储调用、FL23 选中等真实风险项拦截；安全复原旧版修改并独立回读核验后写入 PowerBox 1.0.24 核心。
3. **写后自动安全冷重启（`pb_cold_reboot.elf`）**：在全部闪存写入与独立回读验证通过后，逐项校验 9 项 A6700 2.00 代码/运行态守卫（`0x1ff`），通过匿名页位置无关跳板与 `libpthread` 分离线程预约 3 秒后调用索尼原生 UPM 冷重启接口 `set_off_factor(44, 3, 1)`，紧接着完成 `/tmp/jiritsu` 逐字节回读恢复与 `STOP_SENSER` 退出。无需手动关机等待 10 秒；若任一守卫未满足则自动降级提示手动重启。
4. **Windows 完整适配**：
   - 写入/迁移验证完成后自动卸载本工具安装的 `VID_054C&PID_0E76` WinUSB OEM INF 并恢复原生 `USBSTOR`（精确单设备匹配，绝不误删多设备驱动包、手柄或 `0x0336` 驱动），解决调试后无法访问 SD 卡、相机提示“请检查所连接的设备”问题；首页与完成页亦提供「恢复 Windows 正常读卡驱动」一键入口。
   - 预置独立 Edge 配置抑制微软账号隐式登录/同步弹窗；本地服务改为 SSE `/api/lifecycle` + `/api/bye` + 在途 RPC 保护，修复 Edge 首次双击触发 `--edge-skip-compat-layer-relaunch` 导致的 `127.0.0.1 拒绝连接` 竞态，并加 `--no-proxy-server` 避免系统代理干扰。
   - 管理员运行时自动按当前用户 SID 补齐 `sony-a6700-ftp` 锁目录权限，避免普通启动遇到 `device.lock: Access is denied`。
5. **衔接线上欢迎页**：写入完成后自动打开 `https://pb.susukele.com/welcome/`（老用户迁移打开 `?from=migrate`），欢迎页自动多轮持续扫描 60 秒等待相机冷重启上线。

## 构建与离线验证（0 相机访问）

在项目根目录执行：

```sh
# 1. 从仓库已校验资产重新生成嵌入式 bundle.tar.gz（含 PowerBox 1.0.24 载体与 pb_cold_reboot.elf）
scripts/run-python -B release/powerbox-installer/scripts/stage_assets.py

# 2. 离线打包 macOS arm64 (.app + .zip) 与 Windows x64 (.zip)
scripts/run-python -B release/powerbox-installer/scripts/build_packages.py

# 3. 运行 Go 单元/模拟机迁移回归 + Python↔Go 加密与清单对拍
scripts/run-python -B release/powerbox-installer/scripts/parity_test.py
```

1.0.7 打包与对拍默认输出到 `output/运行/PowerBox/助手107核心1024一键升级-20261221/`（1.0.6 发行基线保留在 `release/dist/powerbox-1.0.6/`）。

## 共享调试台实机调用（CLI 模式）

本应用与 Powerful6700、共享调试台共用同一把设备锁（`.assistant.lock` + `device.lock`）及未闭合 `write-intent.json` 守卫。在装有共享调试台的开发机上请通过队列入口调用：

```sh
scripts/a6700-bench run --expect-last <最新任务号> -- \
  "output/运行/PowerBox/助手107核心1024一键升级-20261221/PowerBox 助手.app/Contents/MacOS/PowerBoxInstaller" --cli inspect
```
