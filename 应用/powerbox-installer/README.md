# PowerBox 助手（轻量 USB 客户端）

面向 Sony ILCE-6700（固件 2.00）的一次性 USB 基座写入与 Powerful6700 迁移工具（支持 macOS Apple Silicon 13+ 与 Windows 10/11 x64）。

## 桌面助手 1.0.5（内置 PowerBox 核心 1.0.22）

桌面端只提供连接、新装、旧版迁移与 Windows 读卡驱动恢复。已安装时直接跳转线上功能市场 `https://pb.susukele.com/`，后续全部功能装卸、LUT / 快门声管理与核心升级均在浏览器无线完成。刷新载体、重置核心槽位与完整卸载基座保留在维护 CLI，图形界面的执行接口仅接受 `install`、`migrate` 与 `restore_storage_driver`。

### 1.0.5 关键基线能力

1. **新用户一键安装（原厂 2.00 / Wildcard 卸载残留 / 外版刷中文）**：通过专用 13 扇区 Stage-0 载荷写入 PowerBox 基座（13 个常驻扇区 + `/setting/fl23` 内置 `1.0.22` 载体），0 CP / 0 Backup 写入，写后独立回读；已兼容 Wildcard 卸载后的残留与非冲突语言补丁，仍严格拦截 Pilot 与结构损坏固件。
2. **老用户一键迁移（Powerful6700）**：识别历史修改，自动兼容派生 FTP 运行态字段（`ftp_current_connecting_method` / `ftp_disconnecting_state`）与英文菜单当前非中文界面，仅对自定义键绑定、存储调用、FL23 选中等真实风险项拦截；安全复原旧版修改并独立回读核验后写入 PowerBox 1.0.22 核心。
3. **写后自动安全冷重启（`pb_cold_reboot.elf`）**：在全部闪存写入与独立回读验证通过后，逐项校验 9 项 A6700 2.00 代码/运行态守卫（`0x1ff`），通过匿名页位置无关跳板与 `libpthread` 分离线程预约 3 秒后调用索尼原生 UPM 冷重启接口 `set_off_factor(44, 3, 1)`，紧接着完成 `/tmp/jiritsu` 逐字节回读恢复与 `STOP_SENSER` 退出。无需手动关机等待 10 秒；若任一守卫未满足则自动降级提示手动重启。
4. **Windows 完整适配**：
   - 写入/迁移验证完成后自动卸载本工具安装的 `VID_054C&PID_0E76` WinUSB OEM INF 并恢复原生 `USBSTOR`（精确单设备匹配，绝不误删多设备驱动包、手柄或 `0x0336` 驱动），解决调试后无法访问 SD 卡、相机提示“请检查所连接的设备”问题；首页与完成页亦提供「恢复 Windows 正常读卡驱动」一键入口。
   - 预置独立 Edge 配置抑制微软账号隐式登录/同步弹窗；本地服务改为 SSE `/api/lifecycle` + `/api/bye` + 在途 RPC 保护，修复 Edge 首次双击触发 `--edge-skip-compat-layer-relaunch` 导致的 `127.0.0.1 拒绝连接` 竞态，并加 `--no-proxy-server` 避免系统代理干扰。
   - 管理员运行时自动按当前用户 SID 补齐 `sony-a6700-ftp` 锁目录权限，避免普通启动遇到 `device.lock: Access is denied`。
5. **衔接线上欢迎页**：写入完成后自动打开 `https://pb.susukele.com/welcome/`（老用户迁移打开 `?from=migrate`），欢迎页自动多轮持续扫描 60 秒等待相机冷重启上线。

## 构建与离线验证（0 相机访问）

在项目根目录执行：

```sh
# 1. 从仓库已校验资产重新生成嵌入式 bundle.tar.gz（含 PowerBox 1.0.22 载体与 pb_cold_reboot.elf）
scripts/run-python -B release/powerbox-installer/scripts/stage_assets.py

# 2. 离线打包 macOS arm64 (.app + .zip) 与 Windows x64 (.zip)
scripts/run-python -B release/powerbox-installer/scripts/build_packages.py

# 3. 运行 Go 单元/模拟机迁移回归 + Python↔Go 加密与清单对拍
scripts/run-python -B release/powerbox-installer/scripts/parity_test.py
```

1.0.5 打包与对拍默认输出到 `output/运行/PowerBox/轻量迁移器/1.0.5/`，成组发行基线归档在 `release/dist/powerbox-1.0.5/`。

## 共享调试台实机调用（CLI 模式）

本应用与 Powerful6700、共享调试台共用同一把设备锁（`.assistant.lock` + `device.lock`）及未闭合 `write-intent.json` 守卫。在装有共享调试台的开发机上请通过队列入口调用：

```sh
scripts/a6700-bench run --expect-last <最新任务号> -- \
  "output/运行/PowerBox/轻量迁移器/1.0.5/PowerBox 助手.app/Contents/MacOS/PowerBoxInstaller" --cli inspect
```
