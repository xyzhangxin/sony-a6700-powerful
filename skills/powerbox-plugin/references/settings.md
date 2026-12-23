# ILCE-6700 2.00 原厂状态观察和安全退场

这些是现有适配包的领域约定。参数号、模型枚举、保存枚举、菜单行 ID 和数据地址是不同的量。本文列出符号与值的语义，供读懂已有插件、写离线测试及诊断。PBC 1.1.2 Host 没有 get_setting、set_setting 或直接调用这些观察器的公共 API。不要从数字推导地址、拼接写入流程或套用其他机型。

## 一次可信观察需要什么

1. 确认插件 ID、版本、目标、实际加载核心和会话代次。观察器内部还验证进程及映射身份。来源变动或未验证的数据一律作为未知。
2. `live/current` 是当下模型，`shadow` 是相邻影子或规则作用后的另一份模型值，`saved` 来自独立保存数据。不能用相邻字代替 saved。界面可见值也不证明跨开机保留。
3. 适配器可采用“模型 A → 保存独立读取 → 模型检查 → 保存再次读取 → 模型 B”。检查读取长度、枚举范围、周边保护、两轮结果和同一代次，必要时将模型枚举转换成保存枚举。读失败或结果变化不应解释为默认值。跨预检、用户设置改变、重启后必须重新观察。
4. 检查录制、调用预设、媒体占用和相关绑定。耗时检查完成后再核对原始状态。稳定快照只证明采样窗口，不表示永久锁定相机。
5. 消费已有 `status` 资源时先确认 schema 和 verified，再看 preflight_rc、idle、对应字段。部分版本只输出聚合判断。HTTP 读成功与允许卸载不同。没有输出的字段不能补成 0。

## 参数和现场解释

| 功能与实现名 | 原厂参数（仅限本目标） | 卸载检查与反例 |
|---|---|---|
| FTP，pb_ftp_observe / pb_ftp_keys_observe | setting_ftp_function `0x5a5`，0 开、1 关 | current、shadow、saved 全为 1，外加 camera_idle、transfer_idle、connection_idle、media_released、io_idle。停传不代表连接或存储已经释放 |
| 关机快门帘，pb_shutter_observe | setting_image_sensor_barrier `0x6b2`，setting_silent_detail_setting_image_sensor_barrier `0x4bb`，setting_silent_mode `0x4b7` | 主项 main_now/shadow/saved 都为 1；静音细项 link_now/shadow/saved 也都为 1。静音规则可能隐藏旧选择。主项未满足为 -34，联动未满足为 -35 |
| 原生英文，pb_lang_observe | setting_language `0x5ea` | 该适配要求切回简体中文枚举 25，前后当前值和两次保存读数均为 25，前后空闲。status 的 language_live、language_saved 还要结合 verified 和 preflight_rc |
| 灵活曝光，pb_exp_observe | setting_movie_exposure_mode_setting `0x497`，0 为 P/A/S/M，1 为灵活曝光 | 三份模式值均为 0，十个视频自定义键无 Av/Tv/ISO 自动手动切换，分别为模型选择 `0x171/0x172/0x173`。不要误用相似名称 setting_movie_exposure_mode `0x492` |
| Cine EI，pb_cine_observe_close | setting_log_shooting `0x467`，0 关、1 灵活 ISO、2 EI 快速、3 Cine EI | 三份值必须相等且属于 {0,1}，十个视频键无 Base ISO 切换 `0x46b`。拍照挡同样可能保留视频 Log 选择 |

### 录制、调用和快捷键

- 两个录制观察是 `movie_recording_status` 与 `movie_recording_status_2nd`。不要只看一个。与保存有关的四个调用状态为 `expand_mr_recall_state`、`shoot_set_registration_recall_status`、`shoot_set_registration_recall_execution_status`、`is_operating_shoot_set_registration_recall`。现有曝光与 EI 观察器分别给出 idle、recall_inactive。快门帘把这六项合并检查。
- FTP 观察 50 个已登记的自定义键描述符。两个录制观察不属于这 50 项，不应去读其保存值。两轮检查合计 100 次键值读取，结束后复核 FTP 与键值状态。已核对的模型选择 `0x4a8` 与 `0x4c7` 分别对应保存枚举 855、881，来自 2081 项转换表，不能做常数偏移推算。无需读取账号、服务器或传输内容。
- 灵活曝光与 EI 只检查各自相关的十个视频键。`keys_bound` 反映冲突数量。支持 `conflict_mask` 的版本可标识冲突位置，不能推断具体用户原始偏好。不要擅自替用户重绑。`prepare_mode` 表示准备条件信息，不能证明设置已恢复。

### 根据 conflict_mask 找到视频自定义键

按当前两份 2.1.1 适配的 VIDEO_KEY_IDS 顺序，最低位为第 0 位。仅用于提供此字段且 verified 有效的曝光和 EI 状态。不能用于 FTP 的 50 键。先检查范围 0–1023，再检查置位数与 keys_bound 是否一致。未验证、超出范围或冲突数不一致时重新观察，不能替用户改键。

| 位 | 位值 | 原生参数 ID | 视频键 |
|---:|---:|---|---|
| 0 | 1 | 0x614 | C1 |
| 1 | 2 | 0x615 | C2 |
| 2 | 4 | 0x616 | C3 |
| 3 | 8 | 0x61d | 控制拨轮中央键 |
| 4 | 16 | 0x61e | 左键 |
| 5 | 32 | 0x61f | 右键 |
| 6 | 64 | 0x620 | 下键 |
| 7 | 128 | 0x622 | AF-ON |
| 8 | 256 | 0x623 | MOVIE 键 |
| 9 | 512 | 0x625 | 对焦保持键 |

例如已验证的 EI 观察结果 `{"preflight_rc":-35,"keys_bound":2,"conflict_mask":129}` 表示第 0 和第 7 位，即 C1 与 AF-ON。此为离线解释样例，界面可见名称以机身语言和镜头为准。

### 关机时快门的两个不同入口

主项从「设置 → 设置选项 → 防尘功能 → 关机时快门」查，联动从「拍摄 → 快门/静音 → 静音模式设置 → 目标功能设置 → 关机时快门」查。即使外层静音模式为关，内层仍可为“非目标”。回归覆盖“非目标”触发 -35，主项开启触发 -34。两处均恢复“关”才通过。不能只凭静音模式总开关判断。

当时停在菜单约 40 秒后切电丢失选择，另一次退出菜单约 70 秒后重启保留。退出菜单和等待时长同时改变，不能推断固定等待秒数。以保存读回为准。插座断电也不能证明正常关机闭帘。

### 资源返回如何判断

| 应用 | 典型 status 字段 | 常见分歧 |
|---|---|---|
| ftp、shutter_off 持久化包 | schema=2、persistent_native=1、preflight_rc | 内部观察更丰富，外部可能只见聚合码；不要把其他运行时包返回格式套用过来 |
| native_english | verified、idle、language_live、language_saved | 切换显示语言后立即观察，保存读数可能尚未同步 |
| exposure | idle、recall_inactive、mode_live、mode_saved、keys_bound | 退回 0 仍被拒时再查原厂键分配 |
| cine_ei | idle、recall_inactive、log_live、log_saved、keys_bound | 可能先返回 -16，停用并重新观察后才露出 -34 或 -35 |

## 按现行插件设计回归

- FTP、关机快门帘与英文 2.0.0 分别验证设置、保存、卸载预检和冷启。菜单检查不能代替机械动作、传输或真实语言切换。
- 灵活曝光及 Cine EI 2.1.1 分开验证模式、视频快捷键、停用状态与退出条件。照片模式下仍须核对视频 Log 保存值。`prepare-ei-off`、`prepare-pasm` 是特定包的实现，不能作为公开设置 API。分别记录模拟调用、独立读回和实拍结果。

离线最小反例集：三份值任一不同、读数中途变化、第一次读取短读、代次切换、录制非空闲、调用预设中、只有最后一个键冲突、切回安全模式但保留键、FTP 已关但媒体未释放、英文显示已切换但保存未变。每例预先定义拒绝原因，多个问题同时存在时按实际守卫顺序解释。

实现索引：pb_app_persistent_native.c、pb_ftp_state.h、pb_ftp_keys.h、pb_shutter_state.h、pb_native_english_state.h、pb_language_state.h、pb_exposure_state.h、pb_cine_ei_state.h、pb_prepare_remove.h 和对应 build_powerbox_* 适配清单。
