# 验证记录

## 0.5.4 发行验收（2026-12-01）

Mac 源码严格原生回归 756 项通过，维护者确认 Mac 实机验收通过。Windows 从同一冻结核心构建，严格原生回归 747 项、源码及成品各 32 项自检通过；GUI／后台各 402 个运行文件同源。新包在维护者 Windows 机身完成连接、基础与 FL23 联合识别、声音加载检测、正常断开及后台退出，未进行功能／设置／音频写入，退出后确认 MSC。

Mac 发行 ZIP 与已验收应用的全部文件及符号链接内容相同，移除归档附带的 Finder 元数据后，解压深度签名再次通过。正式 Mac 安装签名、双平台更新索引和完整附件校验通过。发行工具补齐 Python 3.10 流式摘要兼容，与应用运行代码无关；19 项更新专项通过。GitHub 检查及发行说明见公开仓库。以下章节保留开发阶段证据和对应边界，不作为当前版本是否已发布的判断依据。

## 0.5.4 ELF 守卫已安装态修正（2026-12-01）

维护者运行 guard-diagnostics-testing 包时，两次只读检查均被普通 profile 守卫 29（`/dev/nflasha15:156667904`）拒绝，未发送功能写入器，服务退出确认 MSC。该扇区是 App ELF 头，FL23 已有配方目标 42 仅在偏移 160 修改 `20f1→a0f2`。对固定原厂镜像独立应用这条补丁，原始摘要为 `63d709340fbdea19515d5560a8daeaffc21108b455b9b1b412c923b19d82ef9f`，与现场完全一致。旧兼容表的 `b7f6f65c…` 是错误 inode 时间戳规则下的归一摘要；上轮删除错误规则时遗漏重算该已登记变体，导致本次误拦。

兼容表现改为完整原始扇区摘要，保留原厂完整摘要基线及 guard 只读属性；没有恢复错误归一、增加掩码或扩大写入范围。已登记状态的进度提示改为中性文案，不将本项目 FL23 状态标成第三方回放补丁。23 项守卫专项通过，覆盖精确已安装态、旧归一区域任意额外字节拒绝、全操作保持原始守卫和旧兼容范围。独立推导与回归证据：`output/运行/应用/054ELF守卫误拦排查/`。

## 0.5.4 Mac 守卫诊断验收包（2026-12-01）

按维护者要求将最新公用源码冻结为 `dist/v0.5.4-guard-diagnostics-testing/`：源码 SHA-256 `e9943304c334cd45286159ce60202aa30b7ff63c67de098050c2750d50ea55bf`，含下述目录守卫、结构化诊断、设置复位冲突及声音宿主映射修正。此前 754 项严格原生回归通过；本次 Mac 成品签名、模拟完整流程及物理模式环境检查通过，402 个运行文件及 worker 与冻结源码逐字节一致。应用已安装至 `/Users/morris/Applications/Powerful6700-0.5.4-guard-diagnostics-testing.app` 供维护者验收。

构建从配套源码包解压后进行，签名完成后的外置卷冗余拷贝因小文件延迟而取消，已签名暂存应用转存本机后独立验证、打包；不存在相机任务中断。此次未访问或写入相机，Windows 新增修复包未重建，反馈机 Pilot 兼容、新版设置复位写入、英文／FTP 及 FL3 实体快拨仍须分别验收，GitHub 未更新。维护侧证据：`output/运行/应用/054Mac守卫诊断验收包/verification.json`。下述“未打包”描述保留为各源码阶段的历史状态，以本节为当前 Mac 包状态。

## Pilot／历史 FTP 工具相关守卫研究（2026-12-01，源码候选未打包）

用户提供 `713−68=645`、`685−40=645` 已对上同一物理扇区 `243794432`。`5bd695fc…` 为用户提供的部分摘要，未收到完整扇区或确认到对应反馈，不能将其直接登记为合法变体。将守卫 645 别名到 644 会漏查原扇区，未采用。

原厂加密镜像独立解密及 ext2 组描述符解析确认：该片为 `/usr/lib` 目录 inode 24385 的第 6 个数据块 238080 的后半扇区；末个有效目录项从扇区内 324 开始，记录长 188，最小有效范围 36，余下 360–511 共 152 字节为未使用填充。只有这段填充可变。inode 号、rec_len、类型、名称、其余有效目录项均通过原 SHA-256 校验。旧“9 项 inode 时间戳”表仅核实过归一摘要，元数据类型标错：156667904 是 ELF 头，228248576／228249088 是 App 间接块表，243794432 是目录。现保留 5 个真实 inode 表规则，加 1 个明确的目录尾部规则；错误类型的字节豁免已移除。

FL23 保持 68 个目标与 1415 个守卫，仅第 645 条使用同一目录填充规则，不改其地址、原始期望摘要或其他守卫。全部载体与版本身份保持，修改的是安装组件。读写器增加可选 `F67D` 失败摘要尾部（flags bit 1）：明确校验阶段及比较口径，成功回包不变；nonce、长度、序号、固定物理范围及期望摘要均校验。旧回包可以解码序号，未返回实际摘要时显示未知。原生失败摘要和 GUI 文案不再包含扇区矩阵；附件按同一白名单提供结构化数据。构建器拒绝重复守卫别名，维护者离线重绑定保持原基线／物理地址及全部已审查变体，不自动信任任意用户 SHA。

验证：全量严格原生回归 754 项通过；主检查归一化 9 项、FL23 52 项（含真实 ARM64 读写器诊断）、反馈 21 项、兼容与重绑定 12 项、旧 FTP 迁移 8 项通过。原厂目录的 16 个原生场景确认空闲填充可过、修改有效 inode／新增活动 pilot.so 条目拒绝、目录扇区不被写入；4 个固定迁移审计场景确认旧时间戳豁免不会继续放过 ELF／块表／目录有效字段。独立重建 8 项安装组件产物逐字节一致。没有相机操作，尚未在反馈机验证；当前打开的 Mac 包不包含本项。

Pilot 上游安装配方确实向 `/usr/lib/pilot.so` 放置文件，并修改 AP 启动指令／ELF 段字段，另有可选 CP 修改；本项不等于完整 Pilot 共存验收。新增活动目录项或文件重分配需单独核对，不能由空闲填充规则放行。维护侧证据：`output/运行/应用/Pilot守卫兼容核对/`；上游参考：[Pilot 配方](https://github.com/Himpq/Pilot/blob/main/patch.a6700.json)。

## 用户设置复位补件分析（2026-12-01，源码增量未打包）

17:08 补充邮件含 40 字节请求、1068 字节回复及两个服务前态文件。请求／回复 nonce、kind=76、动作／前态均匹配；原生状态 5，双读完成，调用进入／返回标记均为 0，因此失败发生在 setter 前的校验，不能再归为缺回复或 setter 卡死。缺少失败守卫序号，不能断言具体差异。

源码另查得确定冲突：0x2d1b0bc 的原厂模型包装构造函数为 16 字节，随后 0x2d1b0cc 的单条 RET 是 FL23 固定启动入口。旧组件把 20 字节一起守卫并调用后一个空函数，已装 FL23 时会被拒绝。修改不再调用无资源包装的空析构函数，守卫覆盖实际调用的完整构造函数；setter、模型锁、运行与保存值、机身空闲状态等检查保留。真实 ARM64 旧／新离线对照：同一已接管入口，旧 native=5、setter 0 次，新 native=0、setter 1 次、析构／启动入口 0 次。全量严格原生回归 746 项通过；6 项原生、13 项应用专项测试通过，包内原生载荷与研究构建一致，公开独立重建一致。未进行实机设置写入，也未解除用户旧 pending 门禁；后续须单独核对服务恢复与历史记录。这次源码增量未进入此前 Mac 包。

证据在主工程 `output/运行/应用/054日志英文菜单与发布核对/mail-setting-followup/`，服务前态和原始请求／回复只保留本地，不纳入发行或上传。

## 0.5.4 声音观察器状态 8 根因修复（2026-12-01）

当前 flags=5／7 回执在 Python 选择 Pin 宿主，但原生表错误标为旧布局；原生检查的 999,424 字节与真实 1,007,616 字节不一致，直接返回状态 8。两条表项修正，其他回执、代码守卫和成功条件不变。真实 ARM64 观察器对照中相同准备数据旧版为 8、新版为 0；17 个当前／历史回执的完整原生读取及 Python 解码通过，公开源码逐字节重建通过。严格回归 745 项通过；随后补齐本地请求／回复留存，绑定专项 8 项通过。

共享台任务 `20261201T104241.880Z-cf90232e` 实机检查通过：同次开机，无固件／设置／音频修改，自定义声 runtime=verified；服务退出并确认 MSC。前一任务仅因本地日志辅助函数导入错误在探针执行前退出，已修正并补入口回归；两个任务均无功能写入。此前应用现场仅保留了脱敏状态，修复后本地保存 nonce 对应请求／回复，上传继续沿用白名单。经 GitHub 当前 v0.5.3 发布源码附件核对（SHA-256 `5cb2c61d80841ebbf131f8ee0ec3d2e5a3da37d0118d0db124693a843555f1ed`），flags=5／7 也错误标为 profile0；本地旧 v0.5.3 目录中较早的 4e955d89 包映射正确，不能用它代表已上传的 3f804275 版。两位远端用户尚未确认是否同一根因，不称其个案全部解决。证据位于主工程 `output/运行/应用/自定义快门声状态8排查/`。

## 0.5.4 状态 8 与 GitHub issue 增量（2026-12-01，Mac 测试包已构建）

- 状态 8 增加启动完成但探针拒绝、未知加载版本和已有回执时的线程错误分类。记录版本、阶段、状态及发布项数量，允许反馈保留无损恢复／收集诊断建议；不输出地址或机身标识，不放宽原生成功条件。全量严格原生回归 744 项通过；宿主绑定测试 7 项通过，包含完成标记仍不能把原生拒绝改成成功。
- #34 可复现的一条诱因：暂停启动入口后，用户取消通过进度回调抛出 KeyboardInterrupt，打断载体提交。修复将修改开始后的进度取消延后，离线生命周期验证写入前取消零修改、暂停后取消仍完整提交并独立回读、真实提交失败继续标为 uncertain。功能包测试 48 项通过；桌面核心 60 项通过。
- #33 修正整份扇区字节被展开到错误提示的问题；保留有界状态字段，原始请求／回复保留于本地日志。没有自动修复未知半安装，也没有声称全量 AP 恢复原厂。
- #31 不放宽结构守卫；#29 声音切换与真实加载失败仍需现场证据；#32 FTP 完整矩阵已在先前候选，实际上传未验收。近期 50 条反馈中下载了 27 份 inspect 附件，未找到可匹配本次用户的状态 8 标量诊断，不能据此指定其故障原因。
- 以上已纳入新的 Mac 包组 `dist/v0.5.4-status8-testing/`，冻结源码 `ca04cc4e74dcb0f95399774b9d9b9343a0a32d0a642e4eb3e62106bbdf8197ce`；成品签名／模拟及物理环境检查通过，402 个运行文件匹配源码。已安装并启动 `/Users/morris/Applications/Powerful6700-0.5.4-status8-testing.app` 供维护者测试；Windows 增量未重打包，无相机读写、无 GitHub 更新。维护侧证据：`output/运行/应用/自定义快门声状态8排查/`。


## 0.5.4 英文菜单与完整 FTP 按键矩阵集成（2026-12-01）

- 共用源码严格回归 `check.py --native --strict`：738 项全部通过。新增英文功能的界面选择、关闭手动归位与模拟备份恢复纳入验证。
- 冻结源码 `ce485809eee41e50913e8452bc73ab1c59c28e004cd4eda0f02ec15ed3e50fca`：Mac 738 项、Windows 729 项严格回归通过；Mac 16 页界面检查和成品搬移自检、Windows 源码及成品各 32 项自检通过，双端包内 402 个共用运行文件与源码一致。此阶段包未包含随后发现的 Windows 关闭弹窗小屏滚动修正，不能直接发布。
- FTP 修订 3 的 14 项测试覆盖新装、修订 1／2 更新、部分矩阵补齐、未知字节拒绝、关闭保留英文功能及冻结旧迁移包的兼容性。
- 扩大适配集后，易变守卫按物理设备／扇区重新索引，原有掩码与基线不变；冻结旧 FTP 迁移包继续沿用自身适配集。
- 选择读取组件公开重建得到相同 SHA-256：`1f86e545fa7bcc78a52fcccb5432bd26a66a7e1c29d0998e0421a33115968e45`。
- 实机只读探针证实语言主键保存值与运行值均为 25；相邻模型槽不是独立保存值，不能用两者相等判定持久化。FTP 50 个按键的 Backup 值经原厂转换表全部匹配当前模型值。已核实原厂 enum-key 集合、2081 项保存编号转换表及恢复调用，新增读取载荷 SHA-256 `538d633c3b9a59f195741d1e80cf2b40c01127f588b9e82898a2171a91591d31`；11 项宿主测试、4 项原生测试和公开源码逐字节重建通过，新载荷经共享调试台任务 `20261201T094017.183Z-a66da265` 实机复验通过，确认中文当前／保存值一致、FTP 关闭且资源空闲，并正确识别仍有按键绑定 FTP；正常退出后确认 MSC，未改固件或设置。
- 最终冻结源码 `95d18ad91a697d608fc7570e436ac514fae9be5190285e410bd10070bbce01d5` 已构建双平台候选：Mac 739 项、Windows 730 项严格原生回归通过；Mac 成品搬移自检通过，Windows 源码及成品各 32 项自检通过。Mac 与 Windows 前后台各 402 个运行文件与冻结源码一致；包含枚举转换、设置诊断及 Windows 小屏确认弹窗修正。包组见 `dist/v0.5.4-capabilities-testing/`。尚未安装新增英文／FTP 能力，菜单、重启持久化、实际上传及新包实机联合验收未完成，未发布。
- [维护侧证据](../../output/运行/应用/054日志英文菜单与发布核对/)；公开发行范围见 [变更记录](../CHANGELOG.md)。

## 0.5.4 设置复位事务诊断增量（2026-12-01，已纳入上述最终候选）

新增诊断 4 项、设置复位 13 项、应用反馈 20 项、反馈上传 38 项，共 75 项通过。覆盖原生错误码、错 nonce、缺失／超限／坏格式／不可读／符号链接记录、附件与主报告一致、脱敏、收集失败不解除门禁，以及回复拒绝但服务恢复成功的区别。没有 USB、相机写入或邮件回复；本轮未执行 Windows 原机测试，之前候选包的成品测试不能代替这一增量。

用户补发的 intent/result 确认声音信号从 except-shutter 复位至 on 时回复头校验失败。缺 request.bin/reply.bin，不能确认原生错误码或解除旧事务。旧版 service_restore_verified=false 还可能是异常跳过成功赋值，不能单独认定实际恢复失败。日志补齐不等于已修复这台用户相机。

## 0.5.4 应用修复与签名更新候选（2026-12-01，未发布）

两端由同一冻结源码构建。Mac 独立源码严格原生回归 **718 项**、Windows **709 项**全部通过，零失败、零跳过；Mac 独立包不包含研究工程专用的两项 FTP 证据测试，不能将计数差解释为回归丢失。Windows 成品 Qt／实际后台离线自检 **32 项**通过，包含断开假忙、迟到事件保护、声音导入异常、服务退出和功能管理交互。Mac 成品模拟流程及物理模式的环境检查通过，无 USB／相机访问。

Mac 和 Windows GUI／后台各 **393 个运行文件**与冻结源码逐字节一致。相对 0.5.3 的 **313 份 data 资源**保持相同。更新专项 **19 项**覆盖签名篡改、过期与损坏缓存、限流间隔、官网故障切换 GitHub 静态文件、镜像损坏、重放旧索引拒绝、索引发布前双平台附件完整性；实际 Mac 内置运行时对项目正式密钥签署的候选索引及两个完整 ZIP 校验通过。Mac ZIP 解压后深度严格代码签名检查通过，原生更新安装签名独立验证通过。

生产更新索引及 GitHub／官网尚未发布；线上端到端更新检查应在审批后同步发布时完成。此前 Mac／Windows 相机连接实测不代替本次新包实机验收；本轮不改相机载荷、不操作相机，也不放宽结构守卫。具体更新／上线契约见 [更新发行](UPDATE-RELEASE.md)。


## 2026-12-01 Windows 连接／关闭状态与线上反馈诊断（未发布）

在已发布 0.5.3 源码基础上合并本地修复。Mac `check.py --native --strict` 708 项、Windows 同命令 697 项全部通过，无跳过；Windows 源码 Qt＋实际 worker 离线自检 32 项通过。最后补充的功能包异常位置记录由核心回归覆盖，未重复执行无关 UI 测试。Windows 特有用例在真实 Windows 临时目录复现只读锁文件 errno 13，确认新代码读取句柄仍与新旧客户端跨进程互斥，不更换 inode。

GUI 用例覆盖断开只有空闲终态、已确认／未确认退出、旧状态／后台更新消息、音频请求拒绝、服务死亡和传输异常；相机未连接不作为允许中止写入的证据。USB 回归覆盖 NotImplementedError 描述符回退、Windows 初次接口就绪重开、超时保留原异常及权限拒绝不重试。关闭观察状态码仍拒绝；脱敏诊断保留原因而不导出原始异常文本、路径、机身内存或 FTP 凭据。

线上只读核对 20 条近期报告、19 份附件，另 1 份返回 404。关闭前检查簇的旧附件缺少原因，本轮只补齐可定位的诊断缺口，不声称已修复该簇。未改结构守卫、未接触相机、未打包发布。内部证据位于主工程 `output/运行/应用/053看板反馈排查/`；目录检查仍仅有既存 `.codex-attachments` 告警，未移动或删除用户附件。

2026-12-01：0.5.3 转为公开测试版准备。完整组合 flags=7 合入载体3f804275，含启动完成态代次与普通Backup恢复保护；flags=1/3/5仅含完成态代次修正，flags=2/4/6载体不变。完整组合已实机独立文件及内存回读、远程重启恢复FL3、Mac麦克风首次金币声对照通过。实体快速OFF→ON按维护者决定暂缓，不宣称通过。声音端点native status8与Windows断开后busy关闭问题仍未修复。以下旧候选验收按其版本保留，不能代替本次双平台成品检查。

2026-11-30，Windows 成品在 ILCE-6700 2.00 完成五项功能关闭、直接安装和独立回读。随后使用正式 0.5.2 安装相同组合，复现新版将正常旧版 FL23 判为部分安装。原因是三个共用 CP 扇区中的 11 处新版字段参与了旧版完整性分类。修复增加字段归属标记和同扇区回归，重新绑定并构建安装组件。各发行件的最终验证以随包验收摘要为准。[本轮记录](../../output/运行/应用/053发布验收/验收记录.md)

正式环境合成反馈上传、维护端 JSON／ZIP 逐字节回读及测试记录删除已于 2026-11-30 22:01 完成。之前的本地 Worker 验证继续保留。[生产回执](../../output/运行/应用/053反馈诊断验收/生产合成回读.json)

2026-11-30，0.5.3 本地候选的失败反馈新增系统与 libusb 枚举对照、当前与历史驱动类别、主机异常位置和系统错误编号。已通过桌面自动上报到本地 Worker，再从维护端下载主报告和 ZIP 验收。 [反馈验收与可读样例](../../output/运行/应用/053反馈诊断验收/README.md)

2026-11-30，0.5.3 本地候选修复 INZONE Buds 共存、Windows 旧端口和插线枚举延迟，以及 Mac 本地接管组件退出后反复误报缺少相机。本地严格回归复跑 685 项通过，Windows 11 原生驱动测试 14 项通过，无相机时 4.01 秒给出提示。最近 50 份反馈中 16 份停在连接阶段，28 份停在读取后的兼容性检查。 [反馈、审核补丁与实机记录](../../output/运行/应用/053连接反馈回归/README.md)

## 0.5.3 修订 8 应用集成（2026-11-30，本地候选）

应用由共用核心根据新鲜检查结果生成迁移范围。旧版 FL23、中文名称、自定义快门声与基础电子快门声音组合，先展示确认，再关闭原组合、安装最新版；保留原先启用的功能选择。关闭自定义快门声会清空 10 个槽位及设置，弹窗与结果页明确提示重新导入。新用户走直接安装。确认摘要绑定检查结果和操作范围，状态变化要求重新确认；关闭失败不继续安装，未知部分安装仍拒绝写入。

离线严格回归 675 项全部通过，包含清单登记的 23 条历史载体记录、当前 7 种组合、新用户、已知部分安装、确认失效和关闭失败停止。另核对 15 份历史源码包中的 49 个载体摘要，均可识别。Windows Qt 离屏烟测通过，确认取消／状态变化不执行写入；本轮未在 Windows 主机进行 USB 实测。macOS 独立应用已构建。历史迁移使用其内置运行时和正常桌面协议入口；完整关闭及新用户安装进一步通过图形窗口点击实测，均复用应用核心，未另写 USB 写入器。

实机历史流程首轮通过：原机身为修订 8／组合 7，但两组 CP 参数仍为原始态，应用将其显示为可重装的部分安装。确认关闭再安装后，FL23、中文名称、自定义快门声和基础电子快门声音均独立回读为 enabled；三秒供电重启后再次由应用检查，四项仍为 enabled、自定义声音加载校验通过、十个槽位为空。新用户直接安装也已通过真实窗口操作：关闭旧组合并重启后，应用显示已解锁 0／7；选择上述四项，直接安装且无重装确认，四项独立回读 enabled、退出 MSC 确认。重新导入后的声音验收受阻于 macOS 管理员授权超时，本轮未开始音频写入。应用已正常退出且 MSC 在线，随后 Wi-Fi 建连也在 InitCommandAck 超时；本轮新安装后的菜单与声音完整功能验收尚未通过。

联合启动文案改为开机约 15 秒首次查看菜单；单独声音／中文名称以对应菜单出现为准，不强制等待原先 40／90 秒。断开所有供电后等待 10 秒的重启步骤保持。此前修订 8 已通过三秒供电重启恢复 FL3 与 Mac 麦克风首拍金币声验收；机身 OFF 后立即 ON 的现场快速拨动尚未复测。未提交、推送或发布。

## 0.5.3 原生联合启动加速 `rev=7`（2026-11-28，本地候选待审核）

- **离线仿真与核心回归**：
  - 全量 `release/scripts/check.py --native --strict` **669 项全部通过（0 失败、0 跳过）**，涵盖 `rev=7` 全 7 种载体组合（`flags=1..7`）源码哈希校验与独立复现构建（`rebuild_fl23_runtime.py`）、68 扇区 `recipe.json` 事务与 1415 项守卫、`guard-compatibility.json` 守卫 `#29`（`fl23-native-startup-inode`）、ARM64 Unicorn 实跑 `files.elf` `op=7/8`（`/setting/fl23gen` 创建／保代际不回退／拒未知文件／清理）、`Backup_write` 返回正字节数（`>= 0`）落盘与实机 `record_set` 同步持久化单测、`v0.5.2 (rev=6) -> rev=7` 原位升级与单独关闭 FL2／FL3 完整撤回、`recover-custom-sound` 无损恢复升级，以及双宿主（`999,424 B` + `1,007,616 B` Pin-first）`custom-sound-binding` 与 `probe.elf` 同字节复现校验。
  - `release/` 实编 `flags=7` 载体（`62d2200b...`，`1,305,716 B`）与 `core.c` 均通过 ARM64 Unicorn 回归：冷启动／WBI2／重复 WBI2 `3/3` 通过；针对真机先后定位的三处持久化缺陷（`core.c` 漏绑 `FL23_STATE_BIND_EXTENSION`、`main-slot-ram-save.c` 按 `!result` 而非索尼 `Backup_write >= 0` 约定判成功、以及 `main-slot-setters.c` 修改 8 项微调／基础外观／重置后未同步 `shadow[]` 并落盘 `/setting/fl23nbk`），已全部修复并在 `main-slot-file-state.c` 加入 AArch64 `ldaxr`/`stlxr` 原子自旋锁，经 ARM64 Unicorn 持久化闭环回放验证（`SAVE(18)` 写入 8,192 B `/setting/fl23nbk` → 次次开机恢复 `selector=18`、`dispatch_armed=true` 及全部 8 组 FL2/FL3 调整值；`SAVE(0)` 更新为 `0` 且保留调整值）。
- **真机实测与研究基线验证（ILCE-6700 2.00，共享调试台）**：
  - 连续 3 次 3 秒受守卫断电冷启动／WBI2 解冻实测（`gen=60/61/62`，证据位于主工程 `output/运行/FL2-FL3/原生启动实机验收-20261127/cold-boot-timing-gen60-62.json`）：0 次异常重启、总耗时离散 `45.6 ms`；阶段 1 CP `~4.3–4.4 s`、阶段 2 自定义快门声 Pin-first 音频 `~4.5–4.6 s`、阶段 3 FL23 菜单/图标/OSD `10.99–11.17 s`（终次停顿 `10.6–12.1 ms`）、阶段 4 自定义快门声菜单 `12.89–13.06 s`（3/3 首试 `rc=0`、Wi-Fi 3/3 恢复）。
  - 维护者实机确认：插卡拍照、槽 1 自定义快门声（`起跳吃金币.wav`，`generation=268435457`，证据见 `output/运行/FL2-FL3/原生启动实机验收-20261127/slot1-coin-import.json`）加载发声、以及更新首版 `rev=7` 载荷（`9993e9f3...`，`20261128T020005.814Z-dbd5679e`）后的不断电快速开关机均正常；冷启动回退 `ST` 实机只读诊断（`20261128T022351.633Z-4196bac3`）结合固件 `/lib/libbkdmn.so` 与 `/lib/libBackupManager.so` 反汇编定位并修复了上述 `Backup_write >= 0` 与微调同步落盘问题。
- **已知边界与待测项**：
  - 修复 `Backup_write >= 0` 与微调即时落盘后的 `rev=7` `flags=7` 载体（`54f2931b...`）待相机接入 USB MSC 后更新至 `/setting/fl23` 并复验断电冷启动持久化；由 `v0.5.2` 经本 `0.5.3` 应用直连相机原位升级／关闭回退、以及 `.77` Windows 11 x64 原机构建与实机测试待完成。未提交或推送 GitHub。

## 0.5.2 防永久死锁与无损恢复（2026-11-22）

- **离线仿真与核心回归**：Unicorn 仿真复核 `custom_sound_autoload`（`output/运行/快门声音/消除永久死锁与无损恢复/stage/autoload-validation.json`，24 项用例通过，覆盖首启正常、阶段 12 单次隔离并自动放行、下次正常开机回收并恢复、阶段 13 连续两次异常隔离）；Mac Python 3.14.5 下 `scripts/check.py --native --strict` 全部 **662 项**通过（0 失败、0 跳过），覆盖 `rev=6` 统一载体、`op=5` 无损清锁命令、状态 8 分型诊断、`probe.elf` 双版本收据兼容、`protocol.py` 命令白名单、`recover_custom_sound` 控制器与售后门禁、Mac / Windows UI 契约与双平台构建资产检查。
- **ILCE-6700 2.00 真机调试闭环（共享调试台）**：
  - `rev=5 -> rev=6` 无损升级验证：`rev=5` 前态识别（`legacy_receipts` `1287`）→ 槽 3 写入内置「嘟嘟」（`generation: 805306369`）→ 执行 `recover_custom_sound`（原位升级 `/setting/fl23` 至 `rev=6`、64 KB 回读通过、执行原生 `custom-sound-writer.elf` `version=5` 清锁入口）→ 新只读会话确认 `fl23.installed_revision == 6` 且槽 3「嘟嘟」完好保留。
  - 冷启动与加载校验闭环：`rev=6` 冷启动实测 `autoload_step == 6`、`autoload_status == 0`、`receipt_matched == true`、`wrapper_primary_rc == 0`、`wrapper_custom_started == 1`、`wrapper_custom_rc == 0`；修复 `probe.elf` 内置收据同步支持 `rev=6`（`4..7`）与 `rev=5`（`1284..1287`）后，真机 `inspect` 校验 `custom_sound.state == "enabled"`。
  - 单独关闭与重新解锁闭环：真机单独关闭 `custom_shutter_sound` 并冷启动复验为 `disabled`（保留 `FL2/FL3`、中文名称与基础电子快门声音，清除 `/setting/csnd`）；随后从禁用态重新完整解锁 `custom_shutter_sound` `rev=6` 并冷启动（实测早期 `fl23_worker_state == 5` 准确报告 `startup-in-progress` 与 `recoverable=false`，静置完成后同一启动过程进入 `enabled` 且 10 槽为 `[空]`）；最后再次向槽 3 写入内置「嘟嘟」并独立回读、MSC 正常退出通过。
- **已知边界**：连续两次异常中断触发阶段 `13` 隔离保护锁并经 `op=5` 现场清锁的实际相机注入测试未在真机刻意破坏写入／断电触发，该路径由 Unicorn 24 项仿真、控制器状态 8 模拟测试与真机 `op=5` 实机执行共同覆盖；双端成组发布前在 `.77` Windows 11 x64 完成同一份冻结源码包全检与冻结成品离线自检。

## 0.5.1 自定义快门声修订（2026-11-21）

- 对照冻结的 0.5.0 源码包，原「嘟嘟」为 4800 帧，本地版本为 8400 帧，原始音频经过共用规范化后与本地内置文件逐字节一致。242 份冻结的核心数据资源逐字节一致。
- 严格测试覆盖本地及市场音频计划、短音填充、原生状态 8 的回包、会话复用及关闭时清除遗留启动标记。Windows Qt 离线自检覆盖写后指引、功能页校验失败提示、市场导入门禁以及 MSC 退出确认和退出未确认。Mac SwiftUI 采用编译和既有页面渲染检查。
- 维护者在 A6700 2.00 上确认，Mac 候选将槽 3 覆盖为「嘟嘟」后，冷启动读回、菜单回显、选择及电子快门发声正常。单独关闭与重新解锁均通过写后独立回读和冷启动复检。该轮实机未复现原生状态 8，异常前态的恢复覆盖为离线测试。

## 0.5.0 双平台对齐与 Cloud Worker 发布候选（2026-11-20）

- **统一构建来源与包组**：归档早期未合并的功能版 `dist/v0.5.0/` 至 `dist/历史版本/v0.5.0-早期功能候选/`；冻结统一源码包 `Powerful6700-0.5.0-source.zip` 后，从该同一份解压源码分别构建并验证 macOS arm64（`Powerful6700-0.5.0-macOS-arm64.zip` + `.ed25519`）与 Windows x64（`Powerful6700-0.5.0-Windows-x64.zip`）正式发行包，成组汇总于 `dist/v0.5.0/` 与主工程 `output/运行/应用/050双平台发布/`。
- **双端与云端验证口径**：最终树与冻结源码包同时在 Mac、`.77` Windows 11 x64（含顶部「相机／快门声市场」导航对齐与卡片禁用逻辑核对后的复验）及 `services/cloud` 上通过全量离线检查、SwiftUI 渲染、成品自检及本地 `0.4.3 -> 0.5.0` 更新源回放；详细校验日志、GitHub 差异清单与 Cloudflare Worker 线上部署前审核清单留存在 `output/运行/应用/050双平台发布/`。
- **已知实测边界**：维护者已验收通过当前可测功能并同意按现有实测范围准备双端发布及 Worker 上线审核；真实 `rev=1..4` 旧版从最终统一包直接原位升级、最终统一包「关闭→冷启动→重开」实机闭环及 Windows 真实机身 USB 直连写入尚未另行补测，不超出现有实测口径对外宣称。

## Windows 0.5.0 本地同步与离线验收（2026-11-20，`.77` 测试机）

- **同步范围与构建来源**：同步共用核心（含 `doctor.py` `win32` 平台允许标记与 `fl23_package.save_bytes` 经 `host_io.open_exclusive`/`sync_directory` 的 Windows 独占写入修复）及 Windows PySide6 桌面端（`desktop/windows/audio_market.py`、`market_views.py`、7 项功能行对齐与「去快门声市场」按钮、4 份默认 WAV 收录、`MFCreateSourceReaderFromURL` 多格式音频解码、`list_audio`/`check_updates` 启动串行化防竞态、市场卡片 `#soundCard` 与布局及时 detach 防重影修复）。成品、`a6700-unlock-0.5.0-source.zip`、截图、日志与校验清单归档于主工程 `output/运行/应用/050Windows实机测试/`。
- **全量核心与原生仿真（`.77` Win11 x64 + LLVM clang/ld.lld + Unicorn）**：基于独立打包的 `a6700-unlock-0.5.0-source.zip` 解压目录运行 `scripts/check.py --native --strict`，**643 项全部通过（0 失败、0 跳过）**；测试过程中实际发现并修复了 `fl23_package.save_bytes` 目录 `PermissionError`、`backend.py` 无 `os.getuid()` 报错、`test_fl23_state.py` 工具链硬编码、Windows `venvlauncher` 子进程锁释放延迟（`test_connection_takeover.py` 使用 `sys._base_executable`）以及 `signal.raise_signal(SIGTERM)` 兼容。
- **冻结应用构建与离线 UI 自检**：通过 `scripts/build_windows_app.py` 生成独立目录 `Powerful6700-0.5.0-Windows-x64` 并确认 `_internal/默认音频/{coin,slap,duck,beep}.wav` 完整收录；运行 `Powerful6700.exe --offline-self-test` 通过全部 **26 项**离线集成验收（含 `feature-status-right-aligned-and-market-button-left` 右对齐坐标断言、`custom-shutter-sound-market-seven-defaults-trim-dedup-and-demo-install`、`physical-environment-only-no-usb`、`device_access: false`、`write_attempted: false`），并经人工目检 `Windows-features.png` 与 `Windows-market.png` 确认布局、对齐及无重影；已在 `.77` RDP 交互桌面（Session `2`）部署并启动 `Powerful6700.exe` 与 `Powerful6700.Service.exe --physical`。
- **尚未覆盖项目**：Windows 实机连接、应用内更新下载、异常日志上传、真实相机的功能解锁／更新／关闭及自定义声音槽位写入／回读，仍待维护者在 `.77` 接相机实机测试后记录结果。

## Mac 0.5.0 RC1 统一合并候选（2026-11-20）

- **合并基线与功能范围**：以 `0.4.3／050 反馈诊断` 源码（应用内更新、`usage.py` 默认开启统计、默认开启自动故障上传、503 附件同编号重试、`guard 0`／第三方 FTP 指纹与 Windows 可移植基线）为起点，合入 `rev=5` 统一启动底座（缺失 `/setting/csnd` 首启自建目录）、FL2／FL3 与创意外观中文名称、十槽自定义快门声、四份默认 WAV 音频（新用户 7 项声音＋市场按 ID 去重）与结构化 `close-preparation-required` 阻断；本地交付件位于主工程 `output/运行/应用/050合并测试候选/`。
- **全量核心与原生仿真**：`check.py --native --strict` 653 项全部通过、无跳过（覆盖原有功能与原生 ARM64 仿真，以及 `test_app_updates`、`test_usage`、`test_portability`、`test_windows_driver`、`test_windows_host`、`test_update_packaging` 对 `libwdi` 双哈希校验的回归）。
- **独立应用与界面回归**：离屏 SwiftUI + Vision OCR 16/16 页通过；Apple Silicon 独立 `Powerful6700.app` 构建与 `codesign --verify --deep --strict`、`.ed25519` 签名验签、`check_macos_app.py`（含 `usage.enabled=true` 与 `automatic_failure_feedback=true` 校验）、四份默认 WAV 收录与干净／预填充音频库去重验收、本地测试更新源 `0.4.3 -> 0.5.0` 升级回读与本地测试反馈接收端端到端验证详见 `output/运行/应用/050合并测试候选/验收摘要.md`。
- **实机与未覆盖项**：此前测试机已完成 `flags=7 rev=4 -> rev=5` 原位升级、3 秒断电冷启动、`csnd_open_errno: 2 -> 0`、10 槽全空绑定校验及用户现场确认 FL23／自定义快门声可用；本次离线验收期间 `a6700-validator` 未见相机 MSC 连接（`msc: false`），故面向本 RC1 最终包的受支持旧版 `FL2／FL3`（`legacy-carriers.json` `rev=1..4 -> rev=5`）应用内原位升级、最终包关闭→冷启动→重开循环、Windows 同步与 GitHub 发布／云端 Worker 部署待维护者实机验收及审核后推进。

## FTP 一次性迁移修复（2026-11-13）

- 以历史实机读前窗口构造六处第三方修改的 64 种组合。FTP 基础已完成时，迁移改动为 134～141 字节；全部目标通过原通用适配检查。包含全部第三方差异的样本另用未修改的公开 0.4.2 源码复验，`compatible=true`、`issues=[]`。
- 测试覆盖 FTP 基础补齐、部分矩阵补齐、已迁移无需写入、保留非 FTP 功能、未知字段和未管理字节拒绝、写入失联不重发、原生写前漂移拒绝及回滚。共用核心 526 项严格检查、最终迁移专项 8 项、Windows 326 项含原生仿真的严格检查通过。冻结 Windows 程序资源验证及 libusb 加载成功，未访问相机。
- [使用说明](FTP-MIGRATION.md)；主工程运行目录 `output/运行/应用/第三方FTP迁移修复/` 保留对应 Windows ZIP、源码、校验值和验收记录。反馈机身重启后实际连接、菜单两项和 FTP 传输仍待验收。无 GitHub 提交或发布。

## 有界 USB 脚本会话（2026-11-12，本地开发）

复用固定 profile／原生载荷和唯一事务核心，通过调试台任务 `20261112T153331.587Z-9ee760b9` 在同一次约2.10秒认证后连续读取10次完整263扇区；10个 nonce 不同、快照哈希一致，含IPC与审计落盘的中位延迟81.27ms、P95 119.68ms，底层读取中位72.39ms。STOP回复在重枚举期间未确认，独立实际MSC观察通过，bench退出码0，未执行固件／参数写入。该证据不证明小于50ms、长时常驻、断电回滚或Windows实机。

全量含原生仿真的严格检查529项通过；最终会话／USB／生命周期／事务相关回归见研究工程[核验摘要](../../output/运行/USB会话/标准会话实现/核验摘要.md)。会话合成测试覆盖新鲜计划拒写、前置审计失败、独立回读、回滚、丢回复不重发、信号排空、期限、序号保护、受配对IPC和端点恢复。接口与限制见[MSC会话](MSC-SESSION.md)。未提交／发布GitHub。

## 第三方 FTP 回放筛选兼容定制测试（2026-11-12）

- 静态核对 SonyCameraTool 1.0.0 发布包的六处回放筛选修改定义，使用原始 App 推导三个固定守卫的 17 个额外完整扇区哈希。
- 六处修改全部 64 个组合分别通过 inspect／unlock／close 规划，共 192 份计划；再注入 192 个额外单字节差异均阻断。真实打包 ARM64 writer 与独立 reader 仿真通过，写前守卫漂移会在写入前拒绝。
- 共用核心全量 497 项严格检查通过；加入兼容规则适配集摘要后，52 项相关严格回归通过。独立 0.4.2.dev1 回移源码全量 335 项严格检查通过，包含桌面从连接检查进入功能管理及事务保留第三方字节的回归。
- Windows .77 原机构建完成，326 项含原生仿真的严格检查和冻结 GUI 22 项自检均通过。冻结 physical worker 仅执行环境检查，适配集摘要与源码一致，主程序与 service 两份兼容资源逐字节一致；`device_access=false`、`write_attempted=false`。测试使用进程内 LLVM PATH，公钥登录已按 TOPO 信息修复。
- 全部为离线、合成数据和历史采集对照，反馈机身的实际连接与功能验收待完成。运行证据位于主工程 `output/运行/应用/第三方FTP兼容排查/`。

## 中文菜单与选项功能验证（2026-11-11）

- 无设备严格检查 469 项通过；含 ARM64 原生仿真的严格检查 487 项通过，均无跳过。
- 独立 App 构建后完成模拟备份恢复和物理环境检查，两者 `device_access=false`、`write_attempted=false`。
- 自动化覆盖全部 8 个功能选项和 37 个桌面协议命令；`select`、`select_feature`、`update_fl23` 等通过对应控制器方法测试覆盖。
- 本轮未访问相机或执行真实 USB 写入。屏幕录制权限不可用，因此新增 `release/scripts/render_macos_ui.py`：用 `NSHostingView` 离屏渲染真实 SwiftUI 视图，再用 Vision OCR 校验中文文案，13 个页面全部通过。
- 逐项覆盖矩阵见主工程 [ui-option-coverage.json](../output/运行/应用/中文菜单与选项功能验证/ui-option-coverage.json)，摘要见[验证摘要](../output/运行/应用/中文菜单与选项功能验证/验证摘要.md)，离屏渲染证据见[README](../output/运行/应用/中文菜单与选项功能验证/离屏渲染/README.md)。人工验收清单仍保留为实机窗口抽查入口，不再阻塞自动化视觉回归。

## FTP 0.0839 正确修订与工作区源码（2026-11-10）

- 在全部功能关闭基线上，通过共享调试台执行完整 FTP 解锁：241 字节／83 个扇区，相机内执行成功并独立回读为 enabled／revision 2／current。
- 按已授权 ON／off 3 秒／ON 循环重启后，同机身 MSC 与 Wi-Fi 均恢复。该轮菜单截图中的 `发送` 与 `发送（这个影像)` 属于手机 App 传输项，不是 FTP 选项；此误读已在 2026-11-10 由 134 字节自定义键矩阵研究修正。截图与 OCR 保留于 `output/运行/FTP/正确解锁候选/实机验收/`，仅作为基础解锁过程证据。
- FTP 专项回归通过，包含完整解锁 241 字节、旧版用户单字节更新、已更新零写入、旧两字节不写入和原生 payload 身份检查；完整 release 全量测试尚未结束。
- 尚未验收实际 FTP 服务器上传；需要绑定回放自定义键后用卡内样片测试。Mac／Windows 成组发行包尚未构建，不称发布候选。

## Mac 0.4.2 自动化验收（2026-11-09）

- 独立 App 烟测：模拟备份恢复和物理环境检查均通过，未访问相机。
- 真实相机只读检查经共享调试台完成：读取 263 个固定扇区，`compatible=true`、`changed_bytes=0`、`write_attempted=false`；FTP 已是修订 2 当前版，快门帘／灵活曝光／Pixel Shift／动态增强防抖为关闭，电子快门声音为开启。服务退出确认 MSC 恢复。
- 在线更新检查通过：生产 stable 索引验签并激活，`sequence=1 / cache_status=active`。该结果验证更新链路；sequence=2 候选仍未部署。

## Windows 0.4.2 真实主机构建与验收（2026-11-09）

- 在 `.77` Windows x64 主机完成独立应用构建；`Powerful6700-0.4.2-Windows-x64.zip` SHA-256 `d81c8123266ac705db83e908e90f471148bb8c589894cba223e14ff25270a9e7`，对应源码包 SHA-256 `09d823a960a989cc32010bbbae6d6c934ec5dea337ac0dd8b11f5844ec1e3fe6`。
- Windows `check.py --native --strict`：318 项通过、无跳过；包含 ARM64 原生仿真、FTP 修订 2、PySide6、WinUSB 驱动边界和签名依赖。
- Mac 主工程 `check.py --native --strict`：421 项通过、无跳过；共享核心修改未破坏 Mac 回归。
- 冻结 `Powerful6700.Service.exe` 生产更新检查通过：`activated / sequence=1 / cache_status=active`，协议 v1 和 0.4.2 内置适配集均正常。
- 修复 Windows 平台差异：备份目录同步、UTF-8 读取、完整链接器路径、共享锁并发语义，并补 PyInstaller `plistlib` 收集。
- 未访问相机；驱动准备、真实 USB 只读和功能写入仍待实机验收。构建与验收摘要见 `output/运行/应用/Windows0.4.2核心归一/验收摘要.md`。

## Windows 0.4.2 共用核心首切片（2026-11-08）

- 版本定位 0.4.2。`release/` 作为唯一核心来源，`scripts/sync_windows_core.py` 同步 38 个共享模块和适配资源并生成 `shared-core-manifest.json`；Windows 仅保留 PySide6、WinUSB 驱动、权限助手和打包差异。
- Windows 核心 `scripts/check.py --strict`：308 项通过、无跳过；PySide6 offscreen UI 烟测通过，包含 FTP 独立更新按钮和现有 Mac 对齐布局。
- `build_windows_app.py` 与 `desktop/windows/requirements.txt` 已加入 cryptography／cffi／pycparser 收集和许可证版本记录；`update-result` 事件接入 Windows UI。
- Windows x64 原机构建主机 `192.168.0.66` 当前 SSH 连接超时；备用 `192.168.0.77` 与 PVE 候选主机均未接受现有 SSH 凭据，尚未完成原生安装包构建或实机验收；Mac 测试不能替代 Windows 结果。已生成 321 文件源码候选包 `output/运行/应用/Windows0.4.2核心归一/a6700-unlock-0.4.2-source.zip`，SHA-256 `dcd9d69ee00145742b8294ce70ba77b89912554b783397cdf12938e0f8d07c03`。

## 最新意见反馈与 FTP 修订整合版（2026-11-08）

- 当前源码已包含顶部“意见反馈”入口、多行问题描述、图片附件、错误日志采集、重新录制、报告恢复及有界同身份重试；与 FTP 修订 2 共用同一独立 App，无额外平台分支。
- 全量 `--native --strict`：421 项通过、无跳过；独立 App 构建、模拟备份恢复和物理仅环境检查通过。
- 包内 Python 验签并激活 FTP 修订 2 的 sequence=2 候选成功；线上 stable sequence=1 不变，未上传或部署。
- 测试应用 `/tmp/a6700-feedback-app.m7x1nS/Powerful6700-latest.app` 已启动，未访问相机。

## FTP 修订 2 独立更新与候选（2026-11-08）

- 采用既有 FT-101 两字节候选，FTP 修订 2 只包含 Playback 自定义键修复字段及 263 扇区适配集；旧版缺字段显示“更新 FTP”，未安装走普通解锁，字段齐全不重复写。
- 全量 `--native --strict`：421 项通过、无跳过，包含 FTP 修订识别、两字节更新计划和原生仿真。
- 独立 App 构建、模拟备份恢复和物理仅环境检查通过；Worker 离线签名后，包内 Python 验签并激活 sequence=2 成功。
- 候选位于 `output/运行/应用/FTP修订2更新候选/`，未上传或部署；线上 stable sequence=1 不变。Windows 在线更新客户端尚未接入。

## FL2／FL3多字段状态日志（2026-11-08）

- 用户指出仅记录 `0x02cf036f` 可能漏掉FL2／FL3。核查确认该键是Backup保存值；当前FL2／FL3保存策略会把17／18回退为ST(0)，因此仅看该键无法证明用户实际选择。
- 记录器新增四字段状态快照：`REC`（appFw requested record）、`LIVE`（appFw live selection）、`SEL`（Backup保存的普通主选择）、`MR`（13字节MR聚合）。每次任一字段变化都追加一行并fsync，保留完整中间态。
- 历史解析新增多字段状态行，同时兼容旧 `SEL` 行；报告中保留 `ready_state` 和每条记录的 `record/live/saved/mr`。原生5项、诊断18项、反馈35项通过，完整 `--native --strict` 416项通过。
- 新 `operation_control.elf` SHA-256 `12a15767491b26271a3efcc3abe6a6736595422ad1e510760cdc3a4f6702bf5d`，release 源码与包内载荷一致。新版 App `/tmp/a6700-multistate-log.NxTnmt/Powerful6700.app` 已构建并烟测通过。
- 新载荷同时读取 appFw 的 `record_get/live_get` 与 Backup 的普通/MR键；均为只读。真实FL2／FL3链待下一轮实机验收。

## stable 上传部署与生产激活（2026-11-08）

- 用户明确授权“可以部署上传”。GitHub v0.4.1 新增 `adapter-set-a6700-2.00.json`，回读 SHA-256 `b64fd4bb8df7b77ba06143b2c83825b808f42f1e834110667e11ec4b488547e2`，与候选一致；既有附件未修改。
- Worker `powerful6700-cloud` 部署版本 `4889388c-4323-42ab-ac76-c382fd8ae80f`，stable sequence=1，testing 未配置。
- 生产 stable 索引验签通过；独立测试 App 真实在线下载和缓存激活通过，桌面 `update-result` 为 `activated / sequence=1 / cache_status=active`。
- 候选与内置适配集 digest 完全一致，不影响其他用户下载或功能行为；未执行相机写入。本次在线更新入口仅 Mac，Windows 尚未接入。

## 断电重开后的STOP前自动重连（2026-11-08）

- 用户完整执行开始录制→操作→关机断电→通电开机→接USB→停止录制。前两次取回失败均未写 `operation-stop.request`，第三次成功；说明相机重枚举需要多次连接窗口，但失败发生在STOP前，自动重试安全。
- 取回流程改为一次点击最多三轮：等待稳定MSC→建立服务→认证；若失败且STOP尚未发起，释放会话并继续等待重枚举。每轮显示“第 N/3 次连接”。一旦STOP已发起或第三轮仍失败，立即停止，不重复停止。
- 新增两处回归：前两轮pre-STOP incomplete、第三轮collected；以及STOP已发起时只尝试一次。反馈35项及完整 `--native --strict` 415项通过。真实断电重开的一次点击闭环待新版验收。

## 上传传输错误的有界同身份重试（2026-11-08）

## 上传传输错误的有界同身份重试（2026-11-08）

- 最新失败仍为TLS handshake timeout，待发送报告本地为verified，不是云端拒绝内容。实测同IP连续4次有1次超时，旧实现单次失败即返回unknown。
- JSON和ZIP请求改为网络错误最多3次、每次15秒，HTTP错误不重试；重试始终使用同一feedback_id、删除密钥和原始请求字节，幂等覆盖“服务端已接收但响应丢失”的场景，不重复建单。
- 新增前两次超时第三次成功、连续失败保留pending及429不重试回归；反馈33项和完整 `--native --strict` 413项通过。未自动上传真实报告。

## 上传重试只保留底部主按钮（2026-11-08）

- 移除错误结果中的“重试上传”小按钮，避免与底部“上传意见反馈”重复。底部按钮继续复用原pending记录、feedback_id和删除密钥，重试ZIP／图片而不新建反馈。当前待重试ID为 `4af3fa5c-db8a-4c30-8ff9-d7360f368e96`。
- DNS为Cloudflare公网地址；`172.67.219.128` TLS握手超时，另一地址 `104.21.43.48` 验证通过。未修改客户端TLS或DNS，未自动重发上传。

## 报告状态重置与重新录制入口（2026-11-08）

- “诊断报告已生成”卡片新增“重新录制”按钮；连接正常时直接开始新录制，旧ZIP不受影响。
- 按用户要求，将活动 `feedback-sent／feedback-pending` 和Downloads中的FL23报告移动到可恢复归档 `archive/feedback-reset-20261108-191930`，未删除原始run、固件备份或恢复材料。活动 `load_unfinished_recorder()` 与 `recover_diagnostic()` 均返回 `None`，应用恢复为无日志状态。

## 过期共享历史不再误报待取回（2026-11-08）

- 用户在最近CLEANUP成功后仍看到“相机内有未取回日志”，且重新录制无法开始。实际触发的是13:24的 `dd951c09…` 过期启动元数据；最近多轮启动和CLEANUP已替换或删除共享history，旧START已不存在。
- 旧恢复逻辑在最新会话已尝试STOP后仍会回退到更早的未停止会话，导致反复取回不存在的START并阻止新录制。由于 `/tmp/jiritsu/history.txt` 是单一共享文件，任何更新的启动都会使旧会话失效。
- 恢复规则改为只检查最新启动；最新已有STOP尝试时直接返回无待恢复记录，不再回退到更老会话。新增“最新已停止时旧共享历史不得复活”回归，诊断17项及完整 `--native --strict` 411项通过。本机恢复检查已由误报变为 `None`。

## 意见反馈唯一入口（2026-11-08）

- 移除功能管理页的FL23诊断横条和右上角菜单中的重复诊断入口，仅保留顶部“意见反馈”按钮。弹窗标题及底部上传按钮统一为“意见反馈”，恢复提示同步更名。
- Swift编译通过（仅既有图片API弃用警告）；独立App构建、开发签名和模拟／物理仅环境烟测通过。新App `/tmp/a6700-feedback-entry.XqrK5k/Powerful6700.app` 已启动，采集、取回和上传后端未改变。

## 关机重开后的MSC发现与取回修复（2026-11-08）

- 用户在录制中关机再开机，operation `9149d152-3dd1-44a1-b9af-f2c17677696e` 多次取回失败。各失败run均在首次认证前结束，未生成 `operation-stop.request`，因此STOP未发起，不涉及重复停止或历史清除。
- 现场表现为helper capture／surrender后短暂重枚举，旧认证路径仅等待12秒；超时后外部新进程又能看到MSC。等待期间worker内枚举也可能为空，因此不能只依赖一次性fresh context或让用户反复拔插。
- 认证初始MSC发现等待改为45秒，每次未命中后等待1秒并创建新的libusb上下文再扫描。该变化只延长设备发现等待，不重复认证、STOP或任何载荷写入；服务模式身份转换继续单独fresh。
- 新增“首次未发现→刷新上下文→发现MSC”回归，USB专项29项及完整 `--native --strict` 409项通过。未访问相机；真实关机重开取回仍待新版验收。
- 首次45秒版本取回虽然显示collected，但进一步发现恢复会话缺少嵌套recorder，导致绕过STOP并生成无operation-history的空报告。该结果不视为有效取回；当时STOP／CLEANUP仍未执行，原历史仍可恢复。
- 已将恢复的nonce／mapping／boot_id／operation_id完整放入 `guided_session.recorder`，并增加身份缺失时拒绝空成功报告的守卫。新增真实恢复结构回归，反馈31项及完整 `--native --strict` 410项通过。
- 修复版实机取回已成功：run `fl23-diagnostic-d05eb3094d334554966a73816e795bf3` 的operation `9149d152-3dd1-44a1-b9af-f2c17677696e` 含真实operation-history、STOP和CLEANUP请求／回复；`recovered_after_reboot=true`、`native_status=0`、`history_cleanup_verified=true`，服务恢复通过。旧空报告未上传。

## 用户上传 8b6c93cd：真实SEL路径已取得（2026-11-08）

- 云端JSON和ZIP均完整，ZIP 4073字节，SHA-256 `e50dd3774aa4609f53f65cc57de61ecae59b64b9e6c79488bc3de21deea26e67`，与本机一致。operation `211392f2-b8f4-4e4e-922c-b5330d1791f6`，结构化状态verified，服务恢复通过。
- 首次取得真实操作路径：`T3607 READY SEL=0`、`T3622 SEL=5`、`T3625 SEL=4`，无采样ERR。按官方编号映射为 ST→FL→VV2；FL2／FL3应为17／18，本包没有出现。初始FL记录与后续两次变化满足通用日志服务预期，但FL／FL2／FL3全链路不完整。
- `stop_observed=false`、`recovered_after_reboot=true` 是重启前未终止现场；最后成功保存的选择是VV2。若用户随后选择FL2／FL3，可能未跨过100ms采样与fsync窗口，不能把未出现17／18断言为未操作。取回时 `main_selection=4` 与最后记录一致。
- boot log有WARMBOOT及305／307秒附近无线HANG／chip crash行，CP exception为空。SEL的T3607等相对时间与内核日志当前不能证明共用同一时间基准，且日志可能早于故障，不能据此断言VV2或无线错误是重启原因。
- STOP为 `recovered／stop_rc=-22`，旧RAM映射不存在；CLEANUP为 `cleaned／native_status=0／cleanup_status=0`，历史删除和服务恢复均确认。**日志服务达到预期，FL23完整选择链及根因归因仍需下一次保留17／18的样本。**

## 发布前源码包与 Worker dry-run（2026-11-08）

- `build_source.py`：335 个文件，源码包 SHA-256 `36f5c6bb3b63bb5059dfe3d169ba6ca015ef94a92185bfb6b341e0ba98c482f1`。
- `build_wheel.py --offline`：wheel SHA-256 `9981b540bbe50919a2ba936dbace1a2300839c2a7eefa05e9177fecda85ed6c9`；在临时目录安装后，能力包、更新模块及真实公钥资源导入通过。
- Worker `npm run check` 和 `npm run build` dry-run 通过；未执行 deploy，未上传任何文件。
- 本机最初缺少 `setuptools.build_meta`，已使用临时 `setuptools>=77` 环境完成 wheel 构建，未修改系统 Python 环境。临时构建物和依赖已清理。

## 日志服务与可选探针解耦（2026-11-08）

- 最新真实上传只有START／STOP而无SEL，不能用于FL23根因分析。按用户要求，日志服务不再以创意外观探针作为启动门槛：首次读取成功记录READY，失败记录带符号返回码 `ERR=...`，初始化中、READY和降级均允许用户继续操作。未来其他操作路径／错误探针复用同一生命周期。
- 主选择 `0x02cf036f` 实际宽度为1字节，`Backup_nread` 返回实际字节数；读取严格使用1／1，不再误用4／4。可选探针错误不设置致命线程错误，降级线程持续等待用户停止；只有日志写盘、线程创建或生命周期失败才阻止启动。正常结束仍join后unmap并清理。
- 两次真实启动失败均为 `ERR=1`，与上述4／4误用一致；`mapping_released=true`、服务恢复 `msc-observed`，没有遗留启动映射或USB故障。
- 控制载荷在启动回复中返回探针状态，ABI按 `reserved[0]=库基址、reserved[1]=状态、reserved[2]=返回码` 解析，支持pending／ready／degraded。后续采样错误与READY、初始及后续SEL一起进入ZIP。
- 解析保留无READY的旧历史兼容，新增 `ready_observed／ready_selection／sampling_errors`。READY计为初始选择记录；重复或乱序READY、非法SEL／ERR拒绝。新载荷 `operation_control.elf` SHA-256 `e84ca5309f13dd830bef08ee1e0079ff83c9250bfc174f5415a5ea1a4b94f5d9`，release与规范源逐字节一致。
- 原生5项通过：READY＋SEL＋STOP、探针ERR降级仍持续服务、start-retain-stop-download、断电恢复、cleanup及停止后unmap。客户端诊断16项、反馈30项通过；完整 `--native --strict` 408项通过。均为原生仿真／合成数据，未访问相机，真实首个SEL和FL23操作链待新版实机验收。
- 独立App构建、开发签名和两项无设备烟测通过，包内 `operation_control.elf` 与上述SHA-256一致。新版 `/tmp/a6700-general-logging.6ST9q9/Powerful6700.app` 已启动，共享锁空闲，相机保持 `0x0e76` MSC连接；等待用户验证启动及真实操作路径。

## 用户上传 21c65e92 的分析充分性（2026-11-08）

- 云端JSON和ZIP均已接收；ZIP 3703字节，SHA-256 `9adfbf3a4e1607e9d7e92e4fff571c7a124d8c2a8e016d6331c84fba98a34f31`，与本机报告一致。operation为 `e5ba336d-8503-4466-a867-2ce1a295d9fc`，结构化结果 `verified／none`。
- 操作历史仍只有START／STOP，`records=[]`，没有任何SEL选择值。STOP回执为 `recovered`、`recovered_after_reboot=true`、`stop_rc=-22`：取回时旧RAM映射已不存在，不是在线join／unmap成功。CLEANUP为 `cleaned／native_status=0／cleanup_status=0`，持久历史删除已确认，服务恢复通过。
- boot log有WARMBOOT，CP exception指针为空、无异常记录；取回时 `main_selection=0` 仅是重启后的当前值。上述证据不能关联FL／FL2／FL3选择与重启，**不满足FL23根因分析需求**。
- START后没有一条初始SEL，说明至少没有成功的选择值采样被保存；不能据此断言用户未操作，也不能区分采样函数失败、线程提前停止或实际操作未被观测。重启后线程report已丢失，本包没有错误码可进一步判别。
- 下一次复现前需先补持久化可观测性：首次读取成功写READY和初始SEL，失败写ERR及返回码，客户端READY后才允许用户开始操作。保留原始SEL时间序列，避免继续让用户重复得到只有START／STOP的包。本轮只读核查，未改代码或访问相机。

## 反馈动线分离、附件幂等重试与报告恢复（2026-11-08）

- 用户新版取回已成功：run `fl23-diagnostic-b000699ec46d4f43999a1d2def2e4135` 为 `collected`，服务恢复确认，STOP／CLEANUP请求和回复齐全，`native_status=0`、`history_cleanup_verified=true`。本次为重启后恢复，旧RAM映射不存在；持久历史已删除。历史只有START／STOP，没有SEL变化，不能据此验证FL→FL2→FL3操作链。
- 上传未完成发生在云端TLS握手，不是日志取回失败。首次JSON已使用 `a5cfef48-9029-4f8a-a448-fded9231277c` 接收，后续重试却另建pending `c45143cd-3f47-4850-81f9-b230beb4eb0a`，确认客户端身份分叉。修复为相同表单内容优先复用sent记录，只重试ZIP／图片，即使同时存在旧pending也不另发JSON。
- 反馈页改为日志卡片只负责开始录制／结束录制／取回日志；底部固定大尺寸“上传问题反馈”。无日志时直接提交文字和图片，JSON使用 `not_started／none／not_requested`；有collected报告时附ZIP。录制或待取回期间先提示完成日志，不再把结束录制和上传合并为一个按钮。
- 新增有界启动恢复：优先未完成机内记录；否则从最近8条verified反馈元数据和最多20份FL23 ZIP中匹配operation，恢复已采集报告的待上传状态。当前operation `c7f4e63e-67e9-4e17-ae71-801726df2889` 已实际匹配到本机collected ZIP。
- 反馈专项最终29项通过，覆盖无日志上传、sent+pending分叉下原ID附件重试、启动报告恢复；完整 `--native --strict` 403项通过。Swift编译仅既有图片API弃用警告；未访问相机。
- 独立App构建、开发签名和两项无烟测相机访问烟测通过。旧实例已结束，新版 `/tmp/a6700-feedback-flow.r6K6jR/Powerful6700.app` 已启动；原collected ZIP恢复成功，等待用户通过底部统一按钮重试上传。云端TLS可达性与附件接收结果需以本次重试为准。

## STOP前USB失败的MSC取回修复（2026-11-08）

- 用户连续两次“取回并上传”均只得到partial，定位为 `diagnostics.export()` 将USB异常作为 `incomplete` 返回，旧桥接只在抛异常时关闭会话，导致后续点击反复复用失效backend，永不进入MSC兜底。
- 本地结果新增 `recorder_stop_attempted`，并在 `operation-stop.request` 持久化后、USB invoke前同步标记调用方recorder。该标记仅用于本机安全判断，不进入反馈白名单。 incomplete或后续异常都按同一标记区分：STOP前失败关闭旧会话并等待稳定MSC后取回；STOP已发起但结果未确认时不自动重连、不重发，提示保留现场。
- 统一“取回并上传”只在 `status=collected` 且ZIP存在时自动上传；不完整结果或MSC等待结束不再自动生成partial上传，也不会留下永久pending状态。手动明确选择上传既有报告的能力保留。
- 新增3项桥接回归：STOP前incomplete切换MSC并完成上传、STOP已发起incomplete不重连、持久标记后的异常不重发；另覆盖原生交换标记及无STOP元数据。反馈24项、诊断14项通过；完整 `--native --strict` 400项通过。
- Swift编译通过（仅既有图片API弃用警告），目录与diff检查通过。以上均为合成数据／离线验证，未访问相机；真实MSC恢复、FL历史、join／unmap／cleanup需用户在新App中取回验收。
- 独立App构建、开发签名、模拟backup→restore及物理仅环境检查通过，16个原生资源完成打包。旧实例已结束且共享锁释放；新App `/tmp/a6700-msc-retrieval.EUViAK/Powerful6700.app` 已启动，恢复检查仍指向原operation，未重新录制或清理历史。

## 用户上传诊断 5677e927 的内容与清理核查（2026-11-08）

- 从维护者接口读取 `5677e927-95d0-4b3f-be03-a6329d8ebea0` 的 JSON 和 ZIP；ZIP 为1438字节，SHA-256 `acc25b4aff339d1e11fcc0b0bd766b8f9d10386b329c3313b34ad66aa07dee94`，与本机 `FL23-故障报告-20261108-135913-a7894bc0.zip` 完全一致。
- ZIP 只有 `report.json` 和说明文件，没有 `operation-history.txt`，因此没有任何本次 `START／SEL／STOP` 行，不能验证 FL→FL2→FL3 的选择顺序或故障节点。结构化结果为 `partial / service_exit_unconfirmed`，机内结果为 `incomplete / USBTimeoutError`。
- 启动 run `fl23-diagnostic-5c010fa4047d4d318e318997b7637a2c` 的独立离线解析为 `native_status=0`、加载和线程创建返回0、映射 `0x7faa381000`／204800字节、服务恢复已确认。这只证明 RAM 加载及线程创建成功；启动协议不等待首条START落盘，不能据此证明后续持续记录正常。
- 结束 run `fl23-diagnostic-cf34c39335b44c1a996f3bee84f8133a` 只有超时结果，没有 `operation-stop.request/reply` 或 `operation-cleanup.request/reply`。停止请求尚未发出，故START落盘、选择历史、线程join、worker完成、RAM unmap及历史文件删除均未验收；不能报告为已正常清空。若中途重启，旧映射可能已随进程消失，但本次没有实机映射回读，不能据此宣称清理成功。
- 本次仅读取本机记录和云端维护者接口，未操作相机。恢复检查仍返回 operation `1c08cd9a-2702-484c-808c-a13f20939635` 待取回；下一步应保持现场，MSC稳定后直接取回上传，不通过“重新录制”清除可能仍存在的历史。

## 诊断重新采集的进度与取消（2026-11-08）

- 用户点击“重新采集”后长期显示“采集中”且无法取消，定位到两个独立原因：旧桥接在主 JSON 线程同步执行重连 `inspect`，无法处理后续取消；录制已经成功并进入 `waiting_user` 后，SwiftUI 又把该用户操作阶段视为 busy，永久隐藏“结束录制”和取回操作。
- 重连、旧日志取回及新记录启动改在后台执行，逐步发送连接、停止旧记录、清理和启动进度。取消只设置协作标志：等待当前 USB 请求安全返回，阻止后续步骤；已经启动的新记录通过正常 stop／取回／清理路径收尾，不强制 reset、杀线程或自动重发载荷。旧日志未完整取回时不开始新录制。
- SwiftUI 只在 `starting／restarting／collecting／cancelling` 显示忙碌，持续录制期间恢复“结束录制并上传”；重新采集和启动阶段提供取消入口，取消后保留原日志及取回／重录选择。
- 21 项反馈专项测试通过，包括人为阻塞重连时主循环仍处理取消、取消后不清旧日志且不启动新记录，以及旧日志 incomplete 不启动新记录。完整 `--native --strict` 最终复跑 397 项通过；首轮有 1 项既有模拟器取消测试在并行构建负载下超时，单独复跑及完整复跑均通过。
- Swift 编译通过（仅既有 `allowedFileTypes` 弃用警告）；独立 App 构建、开发签名、模拟 backup→restore 和物理仅环境检查通过。上述检查均未访问相机；旧实例的现场保留及新界面实机操作验收另行记录。
- 经用户明确授权，已结束拒绝退出的旧 App／worker／helper 并确认共享锁释放。新版 App 已启动；离线恢复检查仍识别原 `dd951c09-b87c-4e57-9a8e-5d860b3dd187` 为未取回记录，没有自动开始新录制或清理机内历史。新进度／取消按钮的真实相机操作仍待用户验收。

## 独立 App 签名依赖与成品验收（2026-11-08）

- `desktop/runtime-dependencies.json` 固定 cryptography 46.0.3、cffi 2.1.1（cp313 arm64）和 pycparser 3.12，URL／SHA-256 与 PyPI 一致；通用 stager 保留许可证并包含顶层 `_cffi_backend`，universal2 原生库裁剪为 arm64。
- 应用全量 `--native --strict`：394 项通过、无跳过，包含 4 项更新打包测试。
- 真正独立 `Powerful6700.app` 构建成功，16 个原生资源通过 arm64 与开发签名检查；`check_macos_app.py` 的模拟 backup→restore 和物理仅环境检查均通过，未访问相机。
- 使用包内隔离 Python（`-I -S -B`）完成真实公钥验签和 stable 候选激活，证明不依赖外部 site-packages。未上传 App、索引或 GitHub 发布内容。

## 正式签名密钥与首份 stable 候选（2026-11-08）

- 生成 `a6700-update-2026-01` Ed25519 信任根，公钥指纹 `060c9e7657f0b34b44d685d5125dda6ab5b5da79702d4eb4ed016cf8ea0dc083`；私钥仅在仓库外受限目录，未入库或输出。
- 应用全量 `--native --strict`：390 项通过、无跳过；Worker `npm test`：35 项通过。
- Worker 离线签名→真实应用公钥验签→附件 SHA-256 校验→缓存激活通过；预览包内资源重复同一信任链通过。
- 候选及公开摘要位于 `output/运行/应用/更新发布候选/`，私钥路径、备份责任、发布顺序和撤回边界见[更新签名与发布运维](UPDATE-RELEASE.md)。未上传 GitHub、未部署索引、未执行相机写入。

## 桌面主动更新入口（2026-11-08）

- 新增 `desktop/update_service.py`、`data/update-trust.json` 和 `check_updates` 命令；默认空公钥时返回 `unconfigured`，不会调用网络传输。`update-result` 独立于相机事务结果，检查与相机操作互斥。
- SwiftUI“帮助与版本”加入主动检查按钮和状态文案；不后台轮询，不自动激活相机修订，不把适配集下载成功写成相机更新成功。
- 新增 3 项桌面测试；桌面入口、在线检查和签名缓存组合的 19 项测试通过。预览包内信任配置检查及 `check_updates` 返回 unconfigured 通过，未联网或访问相机。
- 全量 `--native --strict` 共 389 项，其中并行反馈用例 `test_manual_guided_collection_then_structured_upload` 一项失败（期望 `end_session` 3 次、当前会话策略实际 2 次），其余通过。另对并行任务未闭合的 `try` 做了仅删除无效标记的编译修复，未改其会话执行路径；不将本轮全量回归称为全部通过。

## 只读在线更新检查（2026-11-08）

- 新增 `online_updates.py` 与 `test_online_updates.py`：索引和适配附件使用 HTTPS、有界响应、15／20 秒超时、ETag 和审查重定向；不自动重试，不发送实例 ID 或相机数据。
- 200 验签下载激活；304 必须匹配已验证缓存；404／503 为 unavailable，不声称当前最新；断网保留缓存；附件失败不激活索引。
- 新增 7 项合成 HTTP 测试通过；能力包、签名缓存和在线更新组合的 23 项测试全部通过。未请求生产 API 或 GitHub，未配置正式公钥，未执行相机写入或发布。
- 全量 `--native --strict` 共 386 项，其中并行任务的 `test_cancel_uses_joined_collection_instead_of_leaving_camera_worker` 一项失败（`export.call_args=None`）；该用例单独运行约 126 秒复现相同失败，其余测试通过。未修改该无关模块，不能将本轮全量回归称为全部通过。

## 签名索引与本地更新缓存（2026-11-08）

- 新增 `package_updates.py` 与 `test_package_updates.py`，与 Worker 使用同一 `payload/signature/key_id` 封装和 payload v1；客户端独立 Ed25519 验签，激活时再次验证精确 envelope。
- 序号回放、同序号不同内容、未知签名、重复字段、非有限数值、深度 JSON、未审查 URL、附件篡改、缓存符号链接均在写入前拒绝。过期缓存可离线使用，撤回阻止新写入但保留诊断。
- `scripts/check.py --native --strict`：378 项通过、无跳过；新增 9 项临时密钥端到端测试。
- 额外完成跨运行时检查：Worker `scripts/sign-index.mjs` 离线签出的真实 envelope 经 Python 验签、附件校验和缓存激活通过。未配置正式公钥、未联网下载、未部署或执行相机写入。

## 内置能力包与精确适配集（2026-11-08）

- 新增 `capability_packages.py` 与 `test_capability_packages.py`，现有普通功能、FL23／中文名称统一编译为版本化能力包和 `a6700.adapter-set/v1`；操作快照固定适配摘要和包版本，执行结果保存选择解析。
- 依赖、核心 API、可用性、共享 startup-loader 保留策略及同字节目标冲突均有合成测试；未知／循环依赖、篡改摘要和未开放功能在执行前拒绝。
- 最终当前代码 `scripts/check.py --native --strict`：369 项通过、无跳过，包含混合功能物理服务、USB 事务及 ARM64 原生仿真。
- Mac 预览完成 Swift 编译和签名；包内适配集快照、模拟 inspect→unlock→独立回读和物理仅环境检查通过。未实现网络包、缓存、签名索引或自动激活，未执行相机写入或发布。

## 真实断电流程修复（2026-11-08）

用户完整执行“开始→拔线操作→关机断电→通电开机→重接→结束录制”。启动成功且历史已落盘；自动重接触发结束采集时在后台线程调用`signal`，Python主线程限制导致`signal only works in the main thread`，停止请求未发出。已改为非主线程不设置SIGALRM，沿用USB协议自身超时。实机复盘还发现该机身`boot_id`跨多次断电保持不变，不能作为重启判据；停止载荷改为先检查当前进程maps中是否存在启动时的精确RX映射，存在才调用旧线程，不存在则直接取回持久历史。App重启时识别最新未尝试停止的录制会话并进入等待取回状态，防止误开始新录制清掉旧历史。362项完整严格检查全部通过；真实断电后取回待用户在新App中完成。

续报：用户重试时再次在重新接线后遇到`no Sony MSC device found`。核查当前IORegistry随后已恢复`054c:0e76`，判定为枚举竞态。已取消“重接后立即自动采集”：watch需连续4次观察到唯一MSC才提示用户；点击结束后再连续4次确认MSC并等待2秒才认证。采集顺序改为先取机内历史再做其它探针；partial结果不再丢弃recorder，点上传会先重试取回。369项完整严格检查、Swift编译、App构建和烟测通过。

续报：用户反馈partial后不知道下一步。UI在`awaiting_retrieval`状态显示“重试取回日志”和“取回并上传”两个明确按钮；开始录制按钮改为“先取回未完成日志”并禁用，提示新录制会清理旧记录。录制遮罩在该状态自动关闭，避免用户被困在弹窗中。新增桥接测试覆盖partial后保留recorder、手动重试复用同一身份并成功上传。379项完整严格检查、Swift编译、App构建和烟测通过。

续报：用户指出当前服务连接已建立且屏幕可操作时不应再次要求MSC。Start不再主动关闭已认证inspection会话；录制期间保留该服务连接，用户可直接操作相机。End优先通过`PhysicalService.collect_operation_log`复用同一backend和锁，直接停止记录、取回历史并清理；仅当该连接因拔线/重启失效时才退回持久日志的MSC路径。Partial时保留当前服务连接供直接重试。当前全量390项严格检查、Swift编译、App构建和烟测通过。

续报：用户仍从功能页进入诊断后点“相机已有日志”导致失败。该入口会绕过guided recorder并新建诊断后端，正是重复卡片/重复入口造成的误操作。反馈页已收敛为单个“相机日志”卡片：无日志只有“开始录制”；有未取回日志只有“取回并上传”与“重新录制（清空旧日志）”；已生成报告只有“上传问题反馈”。移除访达/邮件和直接采集入口。重新录制会先在同一服务连接上停止并清理旧日志，成功后才开始新录制。395项完整严格检查、Swift编译、App构建和烟测通过。

## 新架构设备访问接口（2026-11-08）

- 新增 `device_access.py` 与 `test_device_access.py`，桌面真实会话统一为 `prepare_access → open_transport → release_access`；CLI 继续通过 `UsbBackend.__enter__` 复用同一实现。
- `scripts/check.py --native --strict`：362 项通过、无跳过，覆盖 USB 认证、桌面事务、原生仿真及新增生命周期顺序／失败释放测试。
- Mac 预览完成 Swift 编译和签名；包内模拟 inspect→unlock→独立回读、物理 worker 仅环境检查通过。最终回归使用合成后端，不发送相机写入、不生成发行包、未更新 GitHub。
- Windows 设备访问实现和真实 Mac 接管仍需各自实机验收；本轮只完成核心接口归一。

## 新架构 A 阶段首个 Mac 切片（2026-11-08）

- 最终代码 `scripts/check.py --native --strict`：355 项通过、无跳过，包含全部无设备检查及 ARM64 原生仿真。
- 新增 host_io／协议／流程证据测试覆盖：独占记录和锁释放、固定命令字段与重复字段拒绝、协议关联 ID、按模式声明能力、FL23 实际更新与 no-op／关闭的不同等待语义、服务退出与人工验收独立；FL23 菜单与拍摄／回放分别记录。
- macOS 预览完成 Swift 编译和 ad-hoc 签名；使用包内 Python 资源完成模拟 inspect→unlock→独立回读、协议关联与 workflow/evidence 检查，以及物理 worker 仅环境检查。未发送相机命令，未请求 USB 授权。
- 未做 Windows 实机验证、签名能力包、通用计划合成、在线激活或统一界面；未生成发行包、更新 GitHub 或访问真实相机。

## 云端附件部署与上传修复（2026-11-08）

用户DNS恢复后上传仍失败。定位为两层问题：Cloudflare 1010拦截Python默认User-Agent；客户端`operation_recorder`事件使用契约外`phase:start`导致400 invalid_schema。已改为应用User-Agent并把该事件映射为`connect`，旧pending自动修复后复用同一feedback_id重试。生产D1应用0002／0003迁移并部署Worker`837e2e83-472e-496a-8ad6-d5192455e8af`；35项云端测试通过。真实JSON与1431字节ZIP上传成功，ZIP SHA-256为`c6cf8cd25f28a090fefa90342b0379d47d6eadc3351cf0e0d7db7b5f0f3efcc1`。客户端339项严格检查和App烟测通过。

## 相机内日志清理（2026-11-08）

用户不希望操作记录长期留在相机内。核对官方`mount.conf`：`/tmp/jiritsu`由`/dev/nflasha6`挂载，分区总大小25MiB，不是RAM。操作记录协议新增cleanup动作：开始新录制前删除旧`history.txt`并同步目录；停止／重启恢复取回当前记录后立即再次删除并同步目录。记录器新增120KiB上限，避免单次录制无限增长。典型一条选择记录仅十几字节，120KiB远小于25MiB分区；清理失败会阻止报告称成功。

SD卡暂不作为日志位置：SD可能被拔出、写保护、满盘或被相机／主机占用，且写用户可见存储有污染照片区与文件系统一致性风险。保留既有Jiritsu系统分区并在取回后删除是当前更稳的有界方案。338项完整严格检查全部通过；原生记录器、启动/停止/重启恢复/清理链和诊断测试均通过。

## 结束录制进度与失败详情（2026-11-08）

用户开始后立即结束，结果为“诊断报告已保留，但部分信息未取回”。核对run记录：启动会话成功，RAM映射、boot ID和服务恢复均正常；结束run为 `incomplete / DeviceError / device_access=false`，且没有operation-stop请求，失败发生在重新建立USB采集会话之前。旧版未保存具体错误文本，不能进一步区分接口接管或USB认证阶段。现已把可操作错误文本保存在本地run和界面结果中，但不导出到report.json；MSC恢复后增加1秒稳定等待和阶段进度。

UI同步修复：采集期间即使guidedState存在也显示进度面板；结束录制显示ProgressView动画、“正在停止机内记录、读取日志…”及最近进度行，不再出现按钮变灰但无提示。等待取回/超时状态也显示明确状态卡。337项完整严格检查、Swift编译、独立App构建签名和两项烟测通过。真实失败原因需用新版复测确认。

## 录制连接与授权复用（2026-11-08）

用户复现 `PermissionError [Errno 13]`。根因是root helper bind后socket属主为root且模式0600，调用者连接被拒绝。已改为socket0666，但目录仍为调用者0700，helper继续用getpeereid校验UID。持共享设备锁做只读实测：`HANDSHAKE_OK`、`CAPTURE_OK`、`CLOSED`，未上传相机载荷或修改固件。336项完整严格检查、原生helper编译、App构建签名和两项烟测通过。Touch ID未启用：macOS 27 SIP拒绝写入PAM文件；系统提供sudo_local.template但不能创建sudo_local，项目不绕过SIP。

用户输入密码后助手仍未留下进程／socket，定位为 shell 后台 `&` 启动方式被退出清理。现改为helper自行 `fork + setsid` 并关闭继承的标准IO，移除shell后台符号，继续由worker socket生命周期控制退出。诊断启动失败现记录error_type。原生helper编译、335项完整严格检查、App构建签名和烟测通过；真实授权握手待用户验收。本机 `/etc/pam.d/sudo` 未启用 `pam_tid.so`，当前不能承诺指纹；不把管理员密码保存到钥匙串。

用户实测开始录制会再次断开MSC并反复输入密码。定位为旧流程先关闭已认证会话再新建后端，同时每次macOS接口接管都单独授权。现开始录制直接复用连接检查的已认证后端和设备锁，完成新鲜预检与启动后才为拔线操作关闭会话。macOS接管改为每次App worker一个受限broker，首次管理员授权后，后续重连通过同一Unix socket执行固定capture，不重复弹窗；不写sudoers、不永久驻留，worker退出关闭。

新增实际socket协议、两次接管一次授权、现有后端复用、启动失败释放锁并允许下次重连等回归。335项 `--native --strict` 全部通过，原生helper编译、AppleScript语法、独立App构建签名和两项烟测通过。物理拔插仍需要重新枚举与相机认证，不宣称USB会话跨拔插保持；真实授权次数和录制仍待用户实机验收。

## 机内连续操作记录（2026-11-07）

2026-11-08用户实测纠正：服务文件恢复和MSC在线不等于LCD可操作，插线仍显示USB模式。录制动线已改为“启动RAM记录器→明确提示拔下USB→检测拔线后允许机身操作→重新接线自动停止并下载”，不再宣称插线自动恢复可操作页面。状态机覆盖正常拔线、启动前已拔线、重新连接和手动结束；331项完整严格检查、App构建签名及烟测通过。RAM载荷、固定地址读取和落盘机制不变，真机拔线后的持续记录仍待验收。

反馈弹窗布局修正：标题栏与上传底栏固定，中间问题描述、图片、采集和结果区域使用ScrollView，避免图片或结果增多后底部按钮被挤出。关闭不再因采集忙碌禁用；录制中关闭与“结束并关闭”均调用同一安全停止／取回路径，结果保留在共享model中。Swift编译、独立App构建签名和两项烟测通过。已结束3个历史实例，仅保留 `/tmp/a6700-feedback-layout.9MPMSM/Powerful6700.app` 一个进程。

错误日志采集已从“结束后才读已有日志”改为机内后台持续记录：启动前重新检查2.00固件兼容，读取创意外观当前选择，变化时追加 `/tmp/jiritsu/history.txt` 并逐条 `fsync`，直到用户停止或相机关机。每次录制有独立nonce；正常停止使用受守卫的阻塞 `pthread_join`，确认线程退出后才卸载映射。停止请求携带启动映射和boot ID；若boot ID变化，不调用旧地址，只读取重启前已落盘且可能没有STOP的现场。ZIP增加本次 `operation-history.txt`，已有系统／CP日志直接采集仍保留。

- ARM64原生仿真通过记录器START／SEL变化／STOP，以及正常start-retain-stop-join-download和重启后恢复未终止历史两条完整控制链；记录器不再20秒自动退出，也不会二次加载新实例冒充停止旧实例。
- `scripts/check.py --native --strict`：330项全部通过、无跳过；新增启动服务恢复、后续探针失败仍保留机内日志、关机后等待取回、取消也安全停止等测试。
- 独立App构建、签名、模拟与物理环境烟测通过；包内16个诊断资源及本机ZIP导出通过。源码包和wheel包含新增固定ELF与对应源码／解析器。
- 真机命令行和App运行组件两次启动尝试均在macOS USB授权阶段结束：一次需要sudo密码，一次图形授权120秒超时。均未上传采集载荷、未启动记录器、未修改固件或参数；真实启动／切换／停止／下载仍待用户在App中授权验收。
- 云端ZIP／图片附件接口仍未部署，GitHub未提交或发布。

## 录制式反馈交互（2026-11-07）

界面改为紧凑窗口，图片附件使用虚线添加框、缩略图和悬浮删除按钮；错误日志采集采用录音式开始／结束交互，录制前必须已经通过相机连接检查，开始录制时不切回 USB 服务；结束录制后若关机，先提示重新开机并等待 MSC 恢复，再读取。页面未连接时也提示先连接检查。统一“上传问题反馈”按钮提交描述、ZIP 和所选图片，不再在录制完成后自动上传。新增未连接时拒绝录制的桥接测试；应用构建和烟测通过。真实相机录制和上传仍待验收。

## 多图流式附件（2026-11-07）

新增可选图片入口及云端图片附件接口。支持多张 JPEG／ARW 等格式，单张最大200MiB；客户端分块计算SHA-256并流式发送，云端直接写R2，避免大文件进入内存。云端图片类型、大小和凭据校验、重复上传、维护者列表／下载及删除清理测试通过；OpenAPI／TypeScript和dry-run通过。客户端大文件分块内容与源文件一致，不支持格式在联网前拒绝。未部署生产或上传真实照片。

## ZIP 附件与通用反馈简化（2026-11-07）

云端新增 `POST /v1/feedback/{id}/artifact` 私有 ZIP 附件：与 JSON 使用同一 feedback_id 和删除密钥，最大 5MiB，检查 ZIP 结构和 report.json，记录 SHA-256、独立附件表及每日字节预算；维护者认证下载，删除时与 JSON 一起清理。`services/cloud` 33 项测试通过，覆盖附件上传、幂等、冲突、错误令牌、非法内容、下载和删除。OpenAPI／类型检查通过，未部署生产。

客户端按 JSON→ZIP 顺序上传，附件接口 404 时返回 partial，保留本地 ZIP 而不影响 JSON 成功。界面改为通用“问题反馈”：多行自定义描述、单个引导复现开关、完成后默认上传；直接采集折叠到次级入口。客户端附件与降级测试通过，未向正式云端写入测试数据。

## 引导复现与结构化云端反馈（2026-11-07）

在既有直接采集之上新增引导复现：只读观察 USB 断开及 MSC 恢复，随后调用同一诊断采集；用户也可手动结束监测并采集。本地 ZIP 继续保留。云端按 `services/cloud/docs/客户端接入.md` 接入 `POST /v1/feedback`，只发送 `diagnose` 操作、状态、错误码和阶段事件，不上传 ZIP、原始日志、路径或密钥。每份反馈有独立 ID 和删除密钥，失败保留同 ID／同密钥／同字节待发送记录，不自动重试。

- `scripts/check.py --native --strict`：320 项全部通过，含 ARM64 原生仿真，无跳过。
- 新增反馈与引导测试：结构化白名单、失败重试字节一致、429 保留待发送、断开／MSC 恢复、用户取消、手动引导采集后上传。
- 独立 App 构建及模拟／物理环境烟测通过；未向正式云端写入测试反馈，未做真实相机引导复现和真实上传验收。
- 生产 API 仅按已部署文档接入，不修改云端服务、数据库或 R2；GitHub 未提交或发布。

## 本地 FL23 诊断导出（2026-11-07）

Mac 客户端新增“导出 FL23 诊断”面板：本机安装记录可独立导出；相机采集前结束当前认证会话，再复用设备锁和固定只读载荷。导出 ZIP 仅含允许字段与筛选异常行，支持访达定位和系统邮件附件，收件人预填 `xyzhangxin@live.com`，不自动上传。

- 新增 `test_diagnostics.py` 6 项通过：资源哈希、脱敏导出、日志筛选、非法资源在 API／相机访问前阻断、相机采集先关闭会话、本机导出不触碰会话。
- 项目临时 venv 安装 PyUSB 1.2.1、Unicorn 2.1.4、pyelftools 0.33、setuptools 84.2.1、wheel 0.48.0；`scripts/check.py --native --strict`：314 项全部通过，含 ARM64 原生仿真，无跳过。
- `scripts/build_macos_preview.py`：Swift 原生界面编译通过。
- `scripts/build_macos_app.py`：独立 Apple Silicon App 构建、签名及 14 项内置原生资源检查通过。
- `scripts/check_macos_app.py`：模拟备份恢复和真实模式仅环境检查均 `ready=true`、`device_access=false`、`write_attempted=false`。
- 成品包内使用捆绑 Python 校验 12 个诊断资源并完成一次本机 ZIP 导出，报告为 `fl23-error-report`，不含相机字段。
- `scripts/build_source.py`：源码 ZIP 309 个文件，含 16 个诊断源码／资源／测试条目，无 AppleDouble 元数据；仅将三个已校验诊断 ELF 加入许可列表，其他二进制规则不变。
- `scripts/build_wheel.py --offline`：wheel 构建通过，包含诊断 manifest 及三个固定 ELF。
- 修正过一次清单问题：macOS `._*` 附属文件不能进入诊断 manifest；最终清单只跟踪 12 个实际资源，包内校验通过。
- 本轮未连接真实相机执行采集，未实测系统邮件弹窗及附件发送；这两项需用户最终验收。未提交或发布 GitHub。

## 0.4.1 发布候选（2026-11-06）

沿用DEV6已验收代码及修复载荷，正式版本号为0.4.1。用户通过DEV6从公开0.4.0的FL23＋中文旧包直接升级，独立解析实际请求确认仅临时停用／恢复AP及WBI两处启动指令，完整外部包回读匹配修复版，未写CP参数或发送SAVE，中文保持。用户确认更新后完全断电重启，再次只读确认revision2/current、不再提示更新，修复挂钩与1400B代码双读一致，服务恢复及MSC通过。精确同包此前的预览、连续切换、拍摄保存及回放验收复用，未为应用升级重复拍照。

四项关闭流程的原生复位、固件关闭与冷启动独立核对见下方dev4／dev5记录；无在途FTP上传的边界保持。发布准备不操作相机，GitHub更新待维护者审核，第三方反馈机仍需复验。

## 0.4.0.dev6 FL23选择通知修复及原包更新（2026-11-06）

独立修复包在维护者机身完成旧FL23＋中文原包升级、完整文件回读和两处启动入口恢复。用户完全断电重启后，修复回调及1400B代码双读一致；随后用户确认ST→FL→FL2→FL3→FL2连续切换、两项停留、预览、拍摄保存及回放放大均正常，无黑屏或重启。未改CP、驻留器主体或设置。该结果不是第三方两台反馈机已修好的证明。

切换回调192场景、原OSD回归、11组主发布／显示失败撤回及6组报告解析通过；两种修复包从公开冻结源码重建，与实机验收载荷一致。应用290项严格检查无跳过，新增覆盖旧版实际ELF识别及原子升级、旧／新混合包完整清理、版本ID与功能位分离、更新仅暂停两启动分支且保留CP和中文、失败不启启动入口、当前版本no-op、单独更新按钮的选择范围及更新后断电指引。独立Mac应用的签名及包内检查结果随本地交付保存；应用内完整升级／卸载及第三方机身继续验收，未公开发布。

## 0.4.0.dev5 单一关闭流程界面修正（2026-11-06）

用户反馈应用内测试容易把“设置恢复”理解为整个关闭操作结束。dev5保持一次点击，按钮直接标明“恢复设置并关闭”；共用事务仍在固件原本启用时依次执行设置复位、重新读取固件守卫、固件关闭和独立回读。结果页分别展示机身设置与固件功能，强调完全断电重启后菜单才更新。固件原本已关闭时保持只恢复设置、不重复写入。

原生载荷及核心事务未变更。内置环境严格检查282项全部通过、无跳过；应用签名、183份运行源码一致性及模拟／物理环境检查通过，未访问相机。最终应用内实机复测待用户执行，不能仅凭界面修正宣称新的实机验收通过。

## 0.4.0.dev4 四项原生复位（2026-11-06）

真实开启态已读取，四项原生复位和运行／保存独立回读通过：FTP Off、声音“开”、关机快门帘Off、曝光控制类型P/A/S/M。之后重新读取固件目标及结构守卫，关闭333字节／138扇区并独立回读，FL23与中文名称保持enabled。

FTP本次没有在途文件上传，但网络退出等待没有及时清除。应用停止后续固件修改，提示重启；原生设置不重发。确认原生调用已返回、服务恢复和新鲜FTP IO空闲后重启，再只读复核并继续其余三项。未把网络等待超时当成空闲，未测试所有在途上传场景。

四项关闭后已再次冷重启并恢复MSC；40秒后首次读取仅被macOS存储驱动占用阻止，未重新写入。重新接管后的最终独立只读复核已通过：四项固件状态均为disabled，FTP传输／连接／介质均空闲，声音“开”、快门帘“关”、曝光P/A/S/M的运行与保存值一致，FL23与中文名称保持enabled，USB服务恢复并观察到MSC。该轮结果属于固定接口与共用事务的同机身验收，应用内完整操作可继续复测；固定恢复工具保持原样。

全量应用检查及新增待重启回归通过；固定读取器13项、复位载荷5项ARM64执行检查通过。复位载荷测试中的模型API为明确边界，实际调用与持久结果由本机记录验证。两份载荷均从公开配套源码重建，字节完全一致；应用内置环境和模拟检查通过。


## 0.4.0.dev3 FTP关闭前实机读取（2026-11-06）

固定只读组件通过12项AArch64执行检查、两组原生停止语义对照及应用263项严格检查。它验证原生代码指纹、双读运行状态和保存开关，核对实际传输通道的状态／传输线程指针，以及读请求队列；不以常驻资源管理器存在与否判断占用。原生源码可独立重建得到相同二进制。

本机已实际执行FTP关闭：前置状态safe（FTP运行及保存均Off、网络等待结束、两通道空闲、读队列空），原共用事务恢复240字节／82扇区并独立回读成功。关闭前后FL23及中文名称均为enabled；没有设置写入。服务恢复及MSC退出通过。随后一次3.33秒断电重启，同机MSC约9.10秒恢复，Wi-Fi连接、拍摄界面及网络菜单检查通过，新增FTP入口已消失。重启后最终独立读取确认FTP字段disabled，运行／保存均Off，两个传输通道空闲且读请求队列为空；临时服务文件恢复、MSC退出正常。

本轮只验证“FTP已手动停止→应用真实核验→撤回固件”的场景；尚未实现自动停止仍在运行的FTP，也未声称完成声音／快门帘／曝光实机自动设置。未知或未停止状态继续拒绝。新Mac包与当前运行源码匹配，GitHub未更新。

## 0.4.0.dev2关闭前准备（2026-11-06，仅离线）

共用规则、状态读取契约、设置调整／回读及重新规划已接入普通关闭和会导致关闭的备份恢复；混选在任何设置／固件写入前检查全部安装器，FL23的no-op也检查外观引用。声音新增选项目标“开”、快门帘“关”、曝光控制类型P/A/S/M；FTP要求运行停止及资源释放。演示适配支持这四项自动调整，生产USB适配未提供，未知时拒绝关闭；没有新增实际参数写入或替换用户当前应用。

默认严格检查248项通过，无跳过，其中31项新增关闭前检查覆盖：全组阻断、两个声音新增选项、已有合法值保持、FTP关但介质仍占用、录像忙碌／存储调用、保存值不一致、过期nonce、响应成功但未生效、设置后失联不重发、部分调整后取消、日志失败、重规划期间设置／固件守卫变化、无固件增量／备份恢复防绕过及失败释放连接、混选FL23预检及已关闭FL23残留引用。Swift编译通过；成功与阻断页使用真实控制器的合成状态离线渲染检查。未连接相机、未验证真实停止FTP或参数持久化，原生C／ELF未修改。

## 0.4.0.dev1关闭FL23并保留中文（2026-11-06，本地验收）

用户通过应用关闭FL2／FL3，组合从flags3变为2；写入／独立回读、服务恢复及MSC退出通过，38项原AP／MR设置未变。随后按用户要求完成一次三秒断电重启，再使用既有固定读取器核对：FL23为disabled，CP代码及两份参数恢复原值，保留仅中文功能包和所需启动入口；原六项功能仍为此前的disabled。重启后同机身MSC、Wi-Fi身份及拍摄界面已观察，读取完成后服务恢复及MSC退出正常。

该结果仅证明此组合关闭路径的启动与存储状态。读取后机身处于MSC，一次MENU仍停在MSC，未验收菜单显示、传感器取景、拍摄保存或回放；再次开启及其他组合仍待继续测试。助手未代用户重新开启FL23。后续GitHub更新仍需用户审核，本次未发布。

## FTP 增量更新候选（2026-11-06，实机写入与回退通过）

- 应用默认严格检查 217 项通过；修订识别覆盖旧版完整功能、未解锁、最新版、单侧更新、基础不完整、未知字段／守卫、后续修订和非更新功能的兼容。更新事务覆盖新鲜状态检查、独立回读、回退到旧版与失联不重发。
- 本地 0.2.0、0.3.0 发行源码包通过各自校验清单验证，242 个 FTP 字段与升级基线一致。候选只增加 App／WBI 各 1 字节；旧版规划修改 2 字节，单侧更新补 1 字节，最新版零写入。原镜像中的 9 项候选检查通过，包括 inode 时间戳漂移兼容。
- 候选沿用现有 C 扇区事务，在独立目录构建 263 扇区适配的 reader/writer。10 项实际 ARM64 代码仿真通过：读取、增量成功、短写、写入／fsync／回读失败回退、回退失败明确报告、适配摘要不符、伪造守卫写入拒绝及已更新零写入。系统调用和设备内容为模拟，不访问 USB。
- 私有共享调试台已在旧版 FTP 基础上实际更新 App／WBI 各 1 字节，独立双读一致、修订 2／current，服务恢复及 MSC 退出通过。首次重启初始网络检查失败且未切电；正常重启调试台后已实际断电 3.308 秒／通电，同机 MSC 恢复，重启后双读、全部守卫通过，仍为修订 2／current、零字节更新计划；263 扇区与旧版重启基线比较仅本次 2 字节不同。
- 为排查 FL3 重启反馈，另经共享调试台任务将同一 App／WBI 字段 `01→00` 回退；写前新鲜双读、守卫、原生事务、写后独立双读、服务恢复和 MSC 退出通过。回退后只读复核为 FTP enabled／revision1／available、更新计划 2 字节，263 个固定读取扇区与旧版重启基线逐字节完全一致。该操作只撤回增量，不关闭旧版 FTP 基线，也不修改 FL23。
- 发行清单、内置 reader/writer、FL23 载荷均未替换，更新按钮未开放。本机回放自定义键绑定／真实传输、服务器配置的功能回归及最终应用端到端更新尚待实机验收。

## 0.3.1完整卸载（2026-11-06）

按用户要求，后续GitHub内容先审核；0.3.0草稿未继续发布。本地候选将关闭改为恢复FL23专属CP代码／参数、AP／WBI入口，并删除已校验的live／new／off文件。原有其他功能保持。随后用户通过应用同时完整卸载FL23和电子快门声音，并重启连接；独立只读核对通过。

- 应用210项原生严格检查通过，其中22项包检查覆盖完整卸载顺序、旧版保留CP与off副本的清理、未知文件及非原厂引用写前停止、SAVE失联不重发、清理失败不报成功、安装／卸载往返及幂等；真实AArch64文件事务覆盖三路径audit／unlink、未知内容零删除与fsync错误。
- 原固定40目标写入器、reader及功能载荷摘要均保持；实际原生扇区模型9项通过，新增两阶段卸载核对：先撤回启动入口、再只还原27个CP扇区，未知守卫零写入、失败精确逆向亦通过。旧证据未覆盖，新增摘要位于主工程`output/运行/应用/FL23完整卸载/`。
- CP代码拥有3119字节，两个参数单元差分共1845字节；只还原登记字段，非整分区清零。电子快门声音的CP扇区不在这27个扇区中。全部原值、两参数原摘要及三个文件均不存在才显示已关闭；旧“入口关闭但留CP”现在显示部分状态。
- 实机组合关闭`combined-0eee192b66b34adcb5a3ea3160598f99`完成并独立回读，FL23子事务`fl23-2ea2dc0d1b0e4f42b3717647320dcb01`恢复两CP参数并SAVE，原38个AP／MR值未变；电子快门声音亦回原值。用户重启后，`fl23-internal-ba08b228f96548ceb95216c036fbed40`以固定reader独立核对：原六项全disabled，FL23 CP及启动代码原值，两参数SHA均等于原摘要，live/new/off均不存在；服务文件恢复、MSC通过，无固件／参数写入。范围是已登记修改，不是全盘逐字节对比。卸载后拍摄回放、关闭时保留其他开启功能及再安装仍待扩展验收。维护者已审核本版发布内容并授权同步GitHub与发布附件。

## 0.3.0发布验收（2026-11-06）

维护者使用dev7后反馈“我测试没有问题”，明确授权准备发布并更新GitHub。本版以已验收dev7运行代码为基础，仅调整正式版本号、发行说明及独立构建／CI工具兼容；FL23载荷、原生事务、地址、守卫保持不变。不把这次笼统验收扩写成多机身、长时间或断电故障注入全部通过。

此前记录中的“混选／冷启动待验收”为当时交付状态，本轮总体应用验收已收到；关闭／重装和更多机身仍继续扩大样本。

0.3.0最终201项原生严格检查通过；对应运行文件与dev7仅版本号不同，固件载荷不变。应用签名、内置环境／模拟流程及源码包与二进制一致性在发行打包时核对。

## 0.3.0.dev7：一次选择、顺序执行（2026-11-06）

- 修复dev6勾选FL23时静默取消其他功能的问题。混选在同一锁／认证连接中调用两套既有安装器，各自读前及回读，最后复查原有功能保持；中途失败停止，报告已确认／未完成范围，不重发。
- 201项原生严格检查通过。新增回归覆盖单选／批量勾选保留、同锁两阶段成功与最终保持、首阶段失败不启动FL23、第二阶段失败报告部分完成、保持检查失败不报成功、关闭与无需修改。固件载荷及原生读写器保持dev6版本。
- 用户dev6实机记录：FL23文件安装`fl23-385bd94b622f4b8fb493e2663daaec6e`完成且独立回读通过；随后`20261105T171245Z-e80bc70225`开通FTP、快门帘、灵活曝光、电子快门声音并回读通过，两次服务退出均MSC。用户确认第二遍已全部开启；不能把它称为一次混选验收或新文件载荷冷启动验收。
- dev7混选写入待用户验收，本次不重复操作相机。

## 0.3.0.dev6：FL2／FL3安装测试版（2026-11-06）

- FL2／FL3简称、图标、完整说明、成像和自主加载已有机身验收；本版不重做这些功能。中文名称延期，应用隐藏该选项。
- 应用195项原生严格检查通过。独立源码重建的载荷与应用内951800B文件逐字节一致。新的文件安装路径及安装后冷启动仍待用户测试，不能用旧研究入口的验收替代。
- 本机内部应用后端预检通过；旧名称测试的12个AP及1个WBI启动扇区已撤回、独立回读一致，服务恢复且MSC正常；未改CP或参数、未发送SAVE。CP依赖保留，未重复备份。
- 新测试应用与对应源码见 `dist/v0.3.0.dev6/`；未公开发布。

## PR #7：inode 时间戳守卫修复（2026-11-05）

- 已合入 [PR #7](https://github.com/xyzhangxin/sony-a6700-powerful/pull/7)，同步当前应用源码和 Windows 工作分支。`data/guard-volatile.json`严格绑定既有 profile 摘要；仅比较九处守卫的 inode 时间字段归一化副本，原始扇区、写入目标、profile 与原生载荷均不变。
- `scripts/check.py --native --strict`：当前应用182项、Windows工作分支165项、公开仓库合并版本160项通过，无跳过；均在macOS执行，Windows分支结果不代表Windows主机实测。六项新增回归覆盖漂移、非时间字段、摘要／记录不匹配，以及归一化不进入写入目标。
- 本轮未访问相机，未重新发布或覆盖既有安装包；机身重启后的真实预检待随下一版验收。

## 0.3.0.dev5 强制接管（2026-11-05）

- 167 项严格离线检查通过，无跳过。使用临时锁与专门创建的子进程验证 TERM 退出和忽略 TERM 后的 KILL，核对锁 inode 保留、意图与结果记录；没有结束用户相机工具。
- 覆盖仅检测不发信号、必须明确确认、一次性／超时确认、进程身份变化、锁 inode 替换、多占用者拒绝、已知设备任务拒绝、可选调试台配置缺失／损坏、禁止向非本机地址发送注册凭据，以及 IPC 正确标记锁冲突为尚未访问相机。
- 接管后旧准备／兼容结论失效，必须重新连接；没有新增固件写入范围、USB reset 或自动重发。普通用户不需要共享调试台；此功能只针对可唯一定位的同用户共享锁占用者，不是所有第三方 USB 客户端的通用接管器。
- 仅被动检查当前本机占用：可定位到调试台进程，尚未执行接管。真实占用者终止由用户在应用中确认；不能把临时子进程测试称为相机实机接管验收。构建与交付记录见 `dist/v0.3.0.dev5/`。

## 0.3.0.dev4 创意外观独立选项准备（2026-11-05）

- `scripts/check.py --strict`：152 项通过，无跳过，不访问相机。新增四组合部分选择、名称单独启用不触及 CP、关闭名称保留 FL23 完整帮助、关闭 FL23 先规划 ST、未知／矛盾前态拒绝、实机请求在认证前拒绝、桌面独立切换流程。
- 原有真实 catalog、profile、原生 C 和 reader/writer ELF 未因新选项改变；新增字段只在合成演示数据中使用，不能当作实际固件偏移或修改字节数。
- 独立模块和四组合实机安装包尚未完成。真实模式两项不可选且状态未知；没有使用旧稀疏检查假定外部包状态，也没有导入研究机固件、校准、身份或私人备份。
- 内置环境应用与对应源码按版本保存在 `dist/v0.3.0.dev4/`；具体构建、签名及模拟检查结果以该目录说明和校验清单为准。开发包不覆盖 0.2.0，不称已实机验收的新安装器，未公开发布。

## 0.2.0 GitHub 发布（2026-10-23）

2026-10-23 Powerful6700 **0.2.0 已发布**：[GitHub v0.2.0](https://github.com/xyzhangxin/sony-a6700-powerful/releases/tag/v0.2.0)。重点修复 USB 上下文／原生设备释放顺序与重连问题，新增独立结果页、六步断电验收、功能菜单检查路径和继续操作入口。145 项无设备基础检查、内置环境／模拟流程、签名和解压后校验通过；[GitHub 五项 CI](https://github.com/xyzhangxin/sony-a6700-powerful/actions/runs/39947864806) 全部通过。四份附件服务器摘要与本地一致，公开提交 `d5bb948`。本次发布未操作相机、未替换当前安装版；继续扩大实机样本，不宣称跨机身或长期稳定性已全面验证。

- 基于 dev36 整理；除版本与旧须知文案外，运行逻辑与已准备的候选一致；未更改固件 C／ELF、profile 或功能范围。
- 公开应用的 39 份运行文件与 117 份源码包文件逐字节对应；ZIP 解压后签名通过，四份附件服务器 SHA-256 和大小相同。
- 公开根 README 的线上改动与截图保留，公开目录已快进到发布提交，工作树干净。
- 本地记录：主工程 `output/运行/开源/v0-2发布/`；对外附件不含私人报告、备份、机身身份或绝对工作路径。

日期：2026-10-20。区分当前版本测试、上一轮实机只读证据和历史固件材料核对；未执行的测试不标记为通过。

目录整理提示（2026-10-21）：下文 `.local-validation/` 是记录产生时的位置，现存于主工程 `归档/本机验证/2026-10-21/根目录/` 或 `发布工程/`；旧发布目录成组位于 `dist/历史版本/`。早期验证脚本仅作历史证据，当前验证统一运行 `scripts/check.py`。原始报告未改写。

## dev36 释放顺序与六步断电指引（2026-10-23）

- 用户最终重新检查确认功能正常，最初将相机退出 MSC 提示误判为故障；随后要求把“断开 USB”从拔电池附注拆成独立一步。结果页统一为关机 → 断开 USB → 拔出电池 → 至少等待 10 秒 → 插入电池 → 开机检查，解锁与关闭共用。
- 另行发现本机 19:00:27 的 dev35 崩溃位于 `libusb_unref_device / usbi_log`，与早期传输崩溃不同。之前用户的 `20261023T110022Z-9181c57bc5` 关闭 sound 已写入与独立回读通过，退出记录 msc-observed；`20261023T110041Z-0d77639fc0` 再次 inspect 通过。此次研究不重放用户操作，不修改其相机状态，也不以出现崩溃为由否定已确认的回读。
- PyUSB 1.2.1 底层 `_Device`／`_DevIterator` 不保留上下文；ResourceManager 销毁字段时，即使不手动 exit，仍可能先丢 backend 再 unref native device。两项真实原生包装对象＋合成 C 函数回归在旧实现失败；新 `_OwnedLibUSB` 让枚举及父设备包装持有 owner，验证 unref 在 context exit 前完成、最终释放一次。失败日志保留；全程不初始化实际 USB。
- 145 项无设备检查通过、无跳过，含更新后的六步稳定 ID。应用编译及开发签名通过；本候选尚无实机复验，原生固件载荷／清单未变。当前安装的 dev35 与共享锁内会话保持不动，无相机认证、探针或写入。用户当前的“MSC 退出但应用功能正常”与独立发现的清理崩溃是两个结论，不能混为同一症状。

证据在 `output/运行/应用/USB释放顺序修复/`；dev35 原交付不覆盖，当前候选与交付见 `dist/README.md`。

安装验收准备（2026-10-23）：按用户要求，将冻结 dev36 ZIP 校验、解压并验证深度签名后安装至 `/Applications/Powerful6700.app`；替换前原应用／worker 已退出，共享锁空闲，旧 dev35 安装保留为可恢复副本。启动后界面版本确认 `0.1.0.dev36`，相机模式的本机组件检查通过，停留在未勾选的“操作前须知”，未连接、认证或写入相机。由用户接下来进行实机测试；测试结论尚未收到，GitHub 发布需等用户确认通过。内部安装记录在 `output/运行/应用/dev36安装实机验收/安装记录.json`。

## dev35 授权后服务崩溃与重新连接（2026-10-23）

- 本机 00:18、00:21、00:22、08:41 四份 Python 3.13 崩溃报告均为 `EXC_BAD_ACCESS / SIGSEGV`，故障线程位于 libusb `do_sync_bulk_transfer`。08:41 为 dev34 新候选的服务进程。没有形成新的有效 inspect 结果；不能把这类进程崩溃表述为用户 MSC 设置错误或密码错误。
- 代码审计发现 `get_libusb_backend(fresh=True)` 与 `reset_libusb_backend()` 直接释放仍由 PyUSB 引用的上下文，也未解除其终结器；存在使用已释放对象及重复释放风险。使用固定 PyUSB 1.2.1 的实际对象／终结器及合成 C 函数复现：旧代码两项测试失败，修复后不提前释放、最终每个上下文仅释放一次。测试不初始化真实 libusb，不枚举设备。该缺陷与崩溃位置相符，修复后的真实相机连接仍需重新验证。
- 143 项无设备基础检查通过、无跳过；SwiftUI 编译、签名、内置环境与模拟流程检查通过。实际窗口对本任务演示 worker 发出请求后模拟进程终止，确认退出假繁忙状态、显示中断页、点击重新启动只回到未勾选须知，不自动重放检查。未终止真实设备服务、未访问相机。
- 新 dev35 本地候选不更改原生载荷、固件清单或机型范围；不新增 USB reset、强制驱动恢复或整套自动重试。保留已分发 dev34、dev33 文件；本轮未上传 GitHub。已请用户清理崩溃遗留 USB 状态后准备一次 inspect；在用户确认之前不认证或重连相机。

内部证据：`output/运行/应用/授权后MSC连接修复/`，保留脱敏崩溃摘要、修复前失败及修复后日志、服务中断页与构建位置。

后续实机预检（2026-10-23）：用户确认拔 USB、正常关机重开后按 MSC 重连，并完成 macOS 系统授权。dev35 会话 `20261023T012225Z-32eb37a300` 为 `inspect / inspected`，260 扇区／133,120 字节、compatible=true、0 issues、write_attempted=false，实际窗口进入功能管理页。四项开放功能均识别为 enabled；pixel_shift 为 disabled，dynamic_active 已有 enabled 但仍禁用选择，均未修改。已认证会话保留供用户继续操作，由原共享锁保护；没有另开 USB 探针、复位、重复认证或发送功能写入器。此次通过只证明一次授权后的连接与读取成功，反复拔插和本版写入／关闭仍未验收。已分发 dev35 组内文件冻结不覆盖，其说明中的“待复验”是打包时状态；最新结果以本记录为准。

## dev34 操作结果与验收引导（2026-10-23）

- 解锁／关闭的成功及无需修改结果保留在独立页面，展示断电五步、至少等待 10 秒、本次功能的检查路径和不同目标的成功标准；演示与机身实际验收分别表述。
- “继续操作，重新连接”清除旧准备及兼容结论；不能从结果页直接重复写入或借 home 绕过新的 inspect。物理事务完成后先结束服务并释放锁；退出异常保留已通过独立回读的结果并单独提示。
- 141 项无设备基础检查通过、无跳过，包括模拟关闭／重新解锁／no-op、仅所选项目提示、失败不显示成功指引，以及锁覆盖读前／写入／回读／退出、异常释放锁测试。SwiftUI 编译、开发签名、移动后内置环境与模拟备份恢复检查通过；真实模式仅运行本机环境检查，未枚举相机。
- 实际窗口已完成四项模拟关闭 → 结果页 → 重新准备并检查 → 再次模拟解锁，确认底栏固定、长内容可滚动。随后修正关闭后提示与卡片顺序，并用新页面身份重置滚动位置，防止再次进入结果页时标题被旧滚动位置遮住；最终构建通过、运行源码 39 份文件与当前源码逐字节对应。最终候选已打开，用户切至相机模式后停止自动界面操作；不将本轮结果写成实机验收。
- 未更改固件清单、profile 或原生载荷，未新增固件功能、未重跑原生 ARM64 仿真；本轮助手没有真实相机访问／写入，也没有上传 GitHub，已发布 dev33 附件未覆盖。

内部证据在主工程 `output/运行/应用/操作结果与验收引导/`；首次向外置卷复制大量应用文件耗时，主动停止复制并清理未完成副本，改为系统临时目录完成构建，保留中止日志。当前交付路径以 `dist/README.md` 为准。

## dev33 MSC 发现简化（2026-10-22）

- 先发现 Sony MSC，不用驱动／磁盘卷／bulk 端点可打开作为发现门槛；支持已知 MSC 身份和 MSC 接口描述符，充电／PTP／无关厂商不会被当成目标，多台 MSC 相机仍停止选择。
- 接管前默认 reset-only、重复全盘卸载和整套自动重试已移除；一次必要接管后执行协议认证。macOS 在接管后和身份切换后更新 libusb 上下文，避免长期使用旧枚举缓存；扫描不会设置 USB configuration。
- 连接会话保留复用，共享锁覆盖接管／认证、读前、写入／回读和退出，未嵌套加锁。物理模式的隐藏备份目录不再随启动／连接状态刷新扫描，显式开发者备份恢复仍保留。
- 137 项无设备基础检查全部通过，无跳过；签名、运行环境、资源对应、模拟备份恢复及真实模式环境检查通过。未更改原生固件读写 C／ELF 或清单／profile，因此未重跑原生写入仿真。
- 本机编译错误来自 CLT 27 SDK 与 Xcode 链接器混用，现统一使用 xcrun 的编译器与 SDK。无相机访问的打包日志和首次隐藏备份扫描超时记录保留。
- 新应用完成系统授权后，实际连接预检成功：会话 `20261022T004134Z-09b30a40d9`，status=inspected、260 扇区／133,120 字节、compatible=true、0 issues、write_attempted=false。界面进入功能管理页，已认证会话继续持共享锁供用户测试；未重置 USB 或自动重发连接。不能将历史 dev25／dev32 的写入验收视为 dev33 已完成新的写入闭环；多次拔插、开关机和其他机身仍需继续验证。

内部证据：主工程 `output/运行/应用/MSC识别简化/`。安装包仍是本地临时签名、未公证；未发布 GitHub。

## dev32 接管阶段重试

2026-10-22，刷入 FTP（`20261021T161604Z-8db9080850`，completed，240 字节／82 扇区）后拔线、关机重开、再插入；随后 unlock 报 `USB 会话中断`，相机 `0e76` 无 mass-storage 驱动。

- dev31 的重试只覆盖 `execute` 结果错误；如果 `UsbBackend.__enter__` 的 reset/capture 失败，unlock 会直接抛出，不再重试。
- dev32 将接管阶段单独包一层：capture/reset/auth 失败对 unlock／close 也重试一次，因为此时尚未发送写入器；`execute` 内部异常仍只对读操作重试。
- 重试前等待 1 秒，给 USB 重新枚举时间。
- 基础／模拟测试 123 项（109 通过、14 项跳过），原生仿真 9 项通过。
- 实机复验：从 `0e76` 无 mass-storage 驱动状态启动 dev32，reset-only → 免密 capture → inspect 成功；无管理员密码，`device_access=true`、`write_attempted=false`。相机当前 FTP enabled，其余三项 disabled。
- 未完整复现“拔线/关机重开”的物理过程；接管阶段重试与 2 秒等待已加入，需在下次拔插后继续验收。

## dev31 撤回强制 reset，改为安全重试

2026-10-22，dev30 在真实测试中出现相机从 USB 树完全消失：

- dev30 在成功操作后执行 `close_session()` + reset-only，连续第二次检查前已无任何 Sony USB 设备（idVendor 054c 不存在），因此无法继续认证。
- 该行为可能是 USB STOP／reset 时相机重新枚举失败，不能作为默认自动动作。
- dev31 撤回成功后的强制 close/reset；保留会话复用。
- 新增重试：inspect／backup 在会话异常时自动重连一次；unlock／close／restore 只有在结果明确 `write_attempted=false` 时才重试，避免写后重发。
- 每次新接管前仍先 reset-only；“重新检查环境”仍释放旧会话。
- 实机复验：相机重新枚举为 `054c:0e76` 且无 mass-storage 驱动后，dev31 运行 `reset-only` → `capture` → `inspect` 成功；第二次 inspect 直接复用会话，没有管理员密码。
- 两次结果均为 `inspected`、`device_access=true`、`write_attempted=false`；六项功能状态读取成功（四项已关闭、Pixel Shift disabled、动态增强 enabled）。
- 基础／模拟测试 123 项（109 通过、14 项跳过），原生仿真 9 项通过；本轮未执行固件写入。

## dev30 每次操作后恢复 MSC

2026-10-22，用户关闭全部功能后拔电池重插，USB 认证失败。

- 最近写入 `20261021T160443Z-0a4bbff8f8` 为 `close`，`completed`、333 字节／138 扇区，选中 FTP／快门帘／灵活曝光／声音。
- 重插后相机为 `054c:0e76`，但无 `IOUSBMassStorageDriver`/`IOMedia`；应用 worker 仍持有旧会话，下一次认证复用了断电前的 backend。
- 本机已安装免密 helper 时，`PhysicalService` 在成功操作后自动 `close_session()`，再执行 reset-only 恢复 MSC；下次操作重新 reset + capture。
- 无免密 helper 的机器保持原会话复用，不增加授权次数。
- 基础／模拟测试 123 项（109 通过、14 项跳过），原生仿真 9 项通过；**待 dev30 实机复验**。

## dev29 一次安装、后续免密接管

2026-10-21，安装并使用本机已有的 `/usr/local/sbin/a6700-capture` 免密路径：

- 该路径由 root 所有、非组／其他可写；应用只在满足该条件时使用。
- 已用 dev28 helper 覆盖安装一次；`sudo -n /usr/local/sbin/a6700-capture` 输出 `capture: OK`，无密码提示；随后 `--reset-only` 恢复 MSC。
- 应用优先走该 helper；没有该路径或未配置免密时回退到原有的 `osascript` 一次授权。
- 仍保留每次新接管前的 reset-only，避免“0e76 无 mass-storage 驱动”状态。
- 基础／模拟测试 123 项（109 通过、14 项跳过），原生仿真 9 项通过；本轮未执行固件写入。
- 已用 dev29 应用运行时做真实只读检查：输出“正在确认相机 MSC 驱动…”“正在使用本机已授权的接管组件…”，没有管理员密码提示；结果 `inspected`、`device_access=true`、`write_attempted=false`，六项功能状态均读取成功。
- **未执行**：dev29 完整窗口点击与写入；本次只读检查没有修改固件。

## dev28 每次接管前主动恢复 MSC

2026-10-21，用户再次反馈相机物理连接但应用无法连接。检查：应用 worker 仍在，相机为 `054c:0e76` 但无 `IOUSBMassStorageDriver`/`IOMedia`。

- 根因仍是持久化会话留下的“已接管”状态；应用没有在每次新接管前主动恢复驱动。
- 新增 helper `--reset-only`：普通用户权限即可执行 `IOUSBHostDevice.resetWithError`，等待 mass-storage 驱动恢复；不接管接口、不写固件。
- `UsbBackend` 在请求管理员 capture 之前先运行 reset-only；如果相机不在 0e76 或没有可恢复接口，给出明确 MSC 提示。
- “重新检查环境”先 `close_session()`，避免旧 backend 干扰。
- 实测：退出应用后对当前无驱动状态运行 `--reset-only`，输出 `reset: OK`、`mass-storage driver recovered`，IORegistry 恢复 mass-storage 和 IOMedia。
- 基础／模拟测试 123 项（109 通过、14 项跳过），原生仿真 9 项通过；本轮没有执行新的固件写入。
- **待验收**：dev28 应用内首次接管前主动 reset 的实机流程。

## dev27 移除声音对灵活曝光的依赖

2026-10-21，核对电子快门声音与灵活曝光字段：

- 声音 9 个字段（App 2／WBI 6／CP 1），灵活曝光 56 个字段；逐字段比较无任何字节重叠。
- 正式清单原先的 `sound.requires = ["exposure"]` 来自 `sound-after-exposure` 验证基线，不是相机运行时依赖；`sound-current` 与正式声音增量使用同一组声音字段。
- 已从 catalog、桌面模拟和测试中移除该前置；新增“只选声音、不选灵活曝光”通过测试，声音状态变为 enabled，灵活曝光保持 disabled。
- profile 的 `catalog_sha256` 更新为 `b1707023…`，profile 重新校验并按新 digest 重建 reader/writer；字段偏移、掩码和 260 扇区范围未变。
- 基础／模拟测试 123 项（109 通过、14 项可选 USB mock 跳过），另 9 项原生 ELF 仿真通过；应用搬移、模拟备份／恢复检查通过。
- **未执行**：实机只选声音、不选灵活曝光的写入验收；本轮未连接或写入相机。`sound-after-exposure` 仍是历史验证基线说明。

## dev26 USB 会话掉线恢复

2026-10-21，用户单独关闭电子快门声后无法重连。检查确认：

- 关闭声音的写入在 `20261021T153107Z-8f3c77989c` 完成，状态 `completed`、`write_attempted=true`，计划 7 字节／4 扇区，选中 `sound`。
- 紧接着的 unlock 在 `20261021T153235Z-920c55a8a4` 报 `USB 会话中断；[Errno 19] No such device`，`write_attempted=false`。
- 相机仍在 `054c:0e76`，但没有 `IOUSBMassStorageDriver`/`IOMedia`，即停在已接管状态。
- 退出应用后使用一次 USB reset 恢复了 mass-storage 驱动；这是恢复动作，不是新的固件写入。

修复：

- `PhysicalService.perform` 在任何异常时调用 `close_session()`，避免缓存失效 backend。
- helper 的 `findCamera` 按 `locationID` 去重同端口残留节点并优先选择已有 mass-storage 驱动的节点；不同端口仍拒绝。
- 真实服务异常显示实际原因，不再只显示“重新检查环境”。
- 基础／模拟测试 123 项（109 通过、14 项可选 USB mock 跳过），另 9 项原生仿真通过。
- **未执行**：修复后的实机重连、再次检查和新写入；需要在相机重新连接后验收。

## 0.1 测试候选分享检查（2026-10-21，dev25）

**最新结论：维护者已确认完成 dev25 安装包实机验收，进入扩大样本的公开测试阶段。** 2026-10-21 用户补充：已完成此 dev25 安装包的实机验收，当前目的是扩大测试样本。该结论来自维护者本次确认；未另行提供逐项记录，不据此补写故障注入、跨机身或长期稳定性已通过。 本轮助手未连接或操作相机。

| 检查 | 结果 |
|---|---|
| 功能范围 | 仅 FTP、关机快门帘／静音联动、灵活曝光、电子快门声音开放；位移多帧与动态增强禁用 |
| 禁用边界 | UI／服务端选择、全选与 missing、显式 CLI、离线规划、恢复、主机请求、原生 ELF 写入掩码均限制；已有实验值保留，未知值和守卫差异仍阻断 |
| 自动化 | `scripts/check.py --native --strict`：129 项通过、无跳过，含 9 项真实 ARM64 ELF 仿真；不访问相机 |
| 适配与产物 | v7 profile、catalog 和 reader/writer 配套；260 扇区识别不变，139 扇区有开放字段写入权限；相对原始内容四项合计改变 App 117＋WBI 215＋CP 1 字节 |
| 桌面验收 | dev25 实际窗口演示：两项灰置不可选，全选只选四项；模拟关闭→独立回读→重新解锁成功，备份恢复无入口 |
| 内置环境 | 从固定哈希缓存源码构建，14 个 Mach-O 通过架构／最低系统／依赖路径与签名检查；应用搬移后自检通过：模拟备份／解锁／恢复，以及真实模式环境检查均通过，device_access=false、write_attempted=false |
| 许可与来源 | 自有 GPL-3.0-only、包内法律资源一致；Sony-PMCA-RE 与 python-sha1 MIT 保留；11 份 verified 原件哈希一致；CPython／PyUSB／libusb 许可随包，libusb 固定对应源包随包 |
| 隐私初检 | 源码允许列表无整机镜像／私人报告；扫描未发现维护者绝对路径、典型局域网地址或令牌格式；固定公开协议常量保留，不等于私人凭据 |
| 签名与平台 | 临时开发签名，未公证；仅 Apple Silicon macOS 13+，Windows／Intel 安装包未提供 |
| 远端交付 | 未上传此次应用或源码，GitHub CI 未运行，不能称为正式 0.1 发布 |

以下是用户补充验收结论前的检查清单，保留供核对及后续测试，不再把“尚未进行本包实机验收”作为当前发布阻塞：

1. 用最终 ZIP 解压的应用，在已知兼容 A6700 2.00 上完成新鲜预检、四项功能关闭／解锁、独立回读和正常重启后的菜单／实际功能验收。关闭声音前先把「音频信号」归位「开」或「关」。
2. 核对当前统一 profile 对原始状态与已有安装状态的实机覆盖。已装新版 Pixel Shift 等研究改动的机身可能被守卫拒绝；不为测试放宽守卫或自动回退实验功能。
3. 明确 USB 授权取消、断连及退出异常的实机处理记录；不为验收故意断开正在写入的相机。失败回退目前只有模拟证据，不能宣称硬件故障注入已通过。
4. 同一发布位置提供应用 ZIP、完全匹配的源码 ZIP、SHA-256、平台与已知问题说明；以测试版招募小范围用户，避免“通用一键安全解锁”的承诺。

构建现场：本机默认 clang 对应的 CLT SDK 27 与链接器不匹配，普通 C 链接失败；改用当前 Xcode 自带 SDK 构建通过，没有修改依赖源码或降低校验。沙箱内 Unicorn 初始化触发非法指令；获准在沙箱外运行相同无设备测试后全部通过。上述环境故障不计为产品实机证据。

## dev23 动态增强防抖集成（无相机）

2026-10-20：将最终列 3 双门控及四字节值支持修复合并为 `dynamic_active`，App 2＋WBI 4 字节；未纳入旧列 6/7/8 候选。统一 profile v6 为 260 条（149 目标／111 守卫），355 字段／6 功能，profile SHA-256 `fb1c352843ff16c18c6970a5960f3014aca0b0171f84de69b8a5b2258eb15d6f`。reader 26,992 字节、writer 27,088 字节，均重建并核对配套哈希。

- `scripts/check.py --native --strict`：126 项全部通过，无跳过，含 9 项真实 ARM64 ELF 仿真；新增六点范围、历史菜单半安装补齐、未知计数与高三字节拒绝、旧菜单列守卫、未选中功能保留及原生安装／关闭往返。
- 历史样本离线合并预检兼容，菜单已安装时补齐四字节；实际载荷仿真执行成功，关闭六字节、再解锁六字节后与解锁态逐字节一致。样本来自不同时刻，只作离线拼接验证，不代表当前相机状态。
- 原生窗口演示显示六项功能；选择动态增强时，关闭预览只影响一项且提示先切回增强／标准。模拟关闭后其余五项仍为 enabled，再次解锁回到六项；备份恢复入口仍隐藏。
- 安装包自包含环境检查与模拟备份恢复通过；真实模式只做环境检查，`device_access=false`、`write_attempted=false`。本轮未连接、认证或写入相机，不增加统一安装包实机验收结论。历史固定包的写入回读、用户确认可选及本轮完成反馈见[动态增强集成](动态增强防抖.md)。

## dev22 准备页常驻右上角预览

2026-10-20，按用户澄清改为“不点开也能看到图”。

- 移除“查看图解”展开按钮；四行准备项右侧常驻显示 214pt 宽的相机界面右上角关键项小卡。
- FTP、USB 连接模式、自动关机只显示目标值和图标；USB 接线显示 Mac—数据线—A6700 与 MSC。
- 小卡明确标注“相机界面 · 右上角”和“示意”，不展示完整菜单或完整截图。
- 行高、菜单路径、人工声明流程保留；准备检查、写入、备份恢复和会话复用逻辑未改。
- SwiftUI 语法检查通过；离屏渲染确认四行小卡布局正常；基础／模拟测试 112 项（98 通过、14 项可选 USB mock 跳过），另 8 项原生仿真通过；本轮未连接或写入相机。

## dev21 右上角菜单图标修复

2026-10-20，只修复应用右上角“帮助与版本”菜单的图标重叠。

- 原因：SwiftUI `Menu` 默认展开箭头叠加在 `ellipsis.circle` 标签上，且外层只给了 24pt 宽度。
- 处理：隐藏 `menuIndicator`，圆形按钮改为 28×28pt 点击区域；菜单内容与位置不变。
- 截图确认右上角只显示一个 `...` 按钮，不再出现箭头与圆圈重叠。
- SwiftUI 语法检查、应用搬移和模拟备份／恢复检查通过；准备页、设备检查、写入、备份恢复和会话复用逻辑未改。
- 基础／模拟测试 112 项（98 通过、14 项可选 USB mock 跳过），另 8 项原生仿真通过；本轮未连接或写入相机。

## dev20 准备页图解简化

2026-10-20，只调整准备页四张图解，不改变准备声明、设备检查、写入、备份恢复或会话复用逻辑。

- FTP、MSC、自动关机图解改为单焦点卡片：图标、菜单标题、一个高亮目标和一句关键提醒；不再列出全部选项。
- USB 图解改为紧凑的 Mac—数据线—A6700 连接图，直接标出 MSC。
- 保留四行高度、按需展开、菜单路径和 Sony 官方说明链接。
- SwiftUI 语法检查通过；基础／模拟测试 112 项（98 通过、14 项可选 USB mock 跳过），另 8 项原生 ELF 仿真通过；应用搬移检查通过。
- 未做实际窗口点击验收，本轮未连接或写入相机。

## dev19 交互优化版（无相机验收）

2026-10-20，本轮只调整桌面呈现与导航，不执行实机连接、备份或写入。SwiftUI 已在 Apple Silicon Mac 上编译；112 项基础／模拟测试通过，无跳过。新增3项覆盖一次准备声明的环境／阅读／阶段门槛、撤销与忙碌阻断，重新连接的前置状态失效，以及可关闭选择和依赖元数据。原有 CLI 逐项确认仍可用。

默认准备路径（不计模式切换及展开帮助）从8次点击减到4次：阅读确认、开始准备、一次准备声明、连接检查。四项人工准备要求没有删除，固件预检没有跳过。检查后没有重复确认弹窗，功能状态、选择和依赖合并到单一列表，右侧显示将修改的项目与数量；快捷选择不直接发起写入。

实际窗口验收使用合成数据，覆盖：

- 默认1060×770窗口的须知、固定底部按钮、集中准备说明；图解展开／收起不改变准备状态。
- 一次准备确认后进入检查，成功直接显示功能页；关闭灵活曝光且未选择声音时明确提示依赖并禁用对应按钮。
- 模拟创建备份→关闭功能→恢复备份完成，结果自动回到工作区并保留回执；备份空状态、日期与目标状态、恢复选择可用。
- 操作中关窗被阻止；写后请求取消保持“结果待核实”，没有显示成功或自动重发；返回准备清除声明和兼容性，保留阅读状态。
- 演示设置中的断连后，新的人工声明不能把设备实际连接伪装为成功，检查失败并给出重新连接入口。

内置环境包复用经发行ZIP哈希与完整签名验证的固定Python／PyUSB／libusb组件，重新编译UI、同步当前源码与资源并重签。模拟备份／解锁／恢复及重新准备检查通过；真实模式只检查本机环境，`device_access=false`、`write_attempted=false`。临时开发签名、尚未公证。

并行进行的声音CP及其他底层适配保留当前工作区版本；本轮UI验收不增加其实机证据，原生仿真和历史实机结果见后续各节。交互优化包与相同版本源码单独放在`dist/历史版本/dev19-交互优化/`，不覆盖其他dev19分发产物。

## 2026-10-20 离线准入复核

- 本机运行环境恢复为 Python 3.11.17，并从 `release` 源码安装 `a6700-unlock[usb,test]`；PyUSB 为 1.2.1。
- 复跑 `release/scripts/check.py --native --strict`：120 项全部通过，含 8 项原生 ARM64 ELF 仿真，无跳过。
- 复跑 `a6700_unlock doctor`：`ready=true`，payload reader/writer 大小分别为 25,056／27,088 字节，`device_access=false`。
- 此前 3 项失败的根因是旧 `.venv` 使用 Python 3.9.6；恢复 3.11 环境后，产品代码未修改即全部通过。
- 仍待实机验收：dev19 应用包桌面窗口点击、整包 dry-run 和一次真实整包写入。

## dev24 关闭声音后的菜单状态说明

- 用户报告：把「音频信号」设为「开：仅电子快门」后，用桌面应用关闭电子快门声音，菜单里上下切换无效并出现异常红色高亮；触摸选择「开」或「关」后恢复。
- 原因：关闭写回 `0xabf/0xac0` 的菜单门控，菜单项被移除，但相机设置库仍保存原选项值；该值不属于工具管理的固定字段，工具不会改写。
- 处理：桌面关闭确认页在选中声音时提示先归位「开」或「关」；文档补充症状与恢复方式。未改清单、profile、原生载荷或任何写入字节。
- 验证：SwiftUI 全量编译通过；基础检查通过；未连接或写入相机。

## dev19 电子快门声音 CP 触发与 4 项菜单

2026-10-20，按用户实机反馈收口电子快门声音：先在研究工程内完成 CP 单字节写入并确认发声，再把同款改动并入正式清单。

- **实机 CP 触发**：`/dev/nflasha8` 扇区 11932、扇区内 256，`00→03`；相机内 `status=0`、独立回读一致。用户确认电子快门有“克哒”声，“开：除快门以外”和“关”静音；其余档位正常。
- **菜单收敛**：选择“开：全部”后相机不保存该值（回落到“开”），A7C II 参考实现同样只放开 4 项。研究工程写入 2 字节（app `0x4b5922a`、WBI `0x245442a`，`01→00`）后，用户确认 4 项菜单与声音正常。
- **正式清单**：349 个字段、5 个功能、3 个镜像；`0xabe` 的两个 gate 作为 neutral 字段固定 `00`（`known_values` 含 `01`，legacy 值在解锁时归一化）。
- **profile**：254 个扇区（143 目标、111 守卫、130,048 字节），SHA-256 `555ce496…`；由 `build_profile_v2.py` 从 4 个 trial 包＋上一版 profile 重跑生成，既有 251 条的映射与前值哈希逐条一致，只新增 CP 的 1 个目标与 2 个守卫。
- **原生载荷**：`transaction.c` 增加 `/dev/nflasha8` 与 `DEVICE_COUNT=3`；reader 25,056 字节、writer 27,088 字节。
- **离线检查**：用原始 `appFw.original.so`＋已知 WBI＋`nflasha8.partition.bin` 运行 `inspect --cpapp`，三镜像身份匹配；把全部字段置为解锁值后重跑，5 个功能均 `enabled`、身份仍匹配。
- **测试**：120 项全部通过（含 8 项原生 ARM64 ELF 仿真）。
- **实机只读预检（dev19 profile）**：在已装有全部改动的相机上读取 254 个扇区、130,048 字节，`compatible=true`、无 issues；FTP／快门帘／灵活曝光／电子快门声音均 `enabled`，位移多帧合成 `disabled`（此前已回退），与相机实际状态一致。含 `/dev/nflasha8` CP 目标与两个邻扇区守卫。
  - 本机 release 自带 helper 因 Command Line Tools SDK 与链接器不匹配无法编译；本轮用项目已安装的 `/usr/local/sbin/a6700-capture` 接管接口后加 `--no-capture` 完成，未修改 helper 代码。
  - 退出时仍有历史一致的 `STOP_SENSER` Pipe error 清理警告，未重发任何写入器。
- **未执行**：dev19 应用包的桌面窗口点击验收、实机“全选缺失”整包 dry-run 和一次真实整包写入；这些不作为本轮结论。

## dev18 位移多帧合成并入统一 profile

2026-10-20，根据用户“刚写入位移多帧合成”的反馈，撤销了 dev17 临时把 4 个字节当作运行时易变字节的处理。这 4 个字节实际是 Pixel Shift 的 App/WBI 字段。

- 正式 catalog 合并 Pixel Shift 12 个字段，共 348 个字段、5 个功能。
- 统一 profile 为 251 个扇区（142 个目标、109 个守卫），profile SHA-256 `437ef838…`；`profile-volatile.json` 已移除。
- 原生 reader/writer 按 251 条重建；8 项原生 ARM64 ELF 仿真通过。
- 用 Pixel Shift 写前／写后样本核对：
  - 写前：前四项 enabled、Pixel Shift disabled，预检兼容；
  - 写后：五项均 enabled，预检兼容；
  - 只选 Pixel Shift close：12 字节／8 扇区；
  - 全部 close：346 字节／141 扇区。
- 基础／模拟测试 109 项：95 通过，14 项可选 USB mock 跳过。
- **未执行**：dev18 应用包实机只读预检、五项选择 dry-run、一次授权会话复用和窗口点击验收；需要在相机连接时完成。

## dev17 交互与会话授权优化

2026-10-20，无相机环境完成桌面交互调整和会话级授权复用。

- 真实模式 `PhysicalService` 首次接管后保持一个已认证的 `UsbBackend` 会话（接口和 channel），后续检查、备份、解锁、关闭、恢复直接复用；错误／不确定结果会关闭会话，下一次操作重新授权。关闭应用或切换模式时发送 `shutdown`，释放接口并退出服务模式。
- 新增测试：首次执行只构造并接管一次 backend，后续 backup/inspect 复用同一 backend；检查摘要生成与清除；检查后默认只勾选未解锁功能；关闭会话后 backend 被释放。
- 相机准备页改为固定底部操作区；检查成功后显示状态弹窗；功能主页改为单一执行面板。SwiftUI 通过语法检查。
- 基础／模拟测试 109 项：95 项通过，14 项可选 USB mock 跳过。8 项原生 ELF 仿真已通过；本轮因 profile digest 变化重建了原生载荷。
- 实机复检曾把 4 个目标扇区差异临时当作运行时字节处理；dev18 确认它们是 Pixel Shift 字段，已撤销该临时 profile，不再使用 `6c1b7528…`。
- **未执行**：携带新界面的应用包窗口点击验收、实机一次授权后连续操作验收；需要在相机连接时完成。

## dev16 macOS 自动重新识别

2026-10-20，在“相机仍有 `054c:0e76` 原始接口、但没有 `IOUSBMassStorageDriver`/`IOMedia`”的已接管状态下验证新 helper：

- helper 输出 `camera has no mass-storage driver; resetting USB device`；
- 调用 `IOUSBHostDevice.resetWithError` 后输出 `reset: OK`；
- 约 1 秒内重新出现 mass-storage 驱动，输出 `mass-storage driver recovered`；
- 随后 `capture: OK`、`surrendered`，不需要拔插数据线。
- helper 现在只匹配唯一 `054c:0e76` MSC 设备；无设备或存在多个设备时拒绝。
- 功能清单、246 扇区 profile、原生 payload 和声音写入范围未改；本轮没有进行新的相机写入。
- 使用 **dev16 应用自带的 bundled helper** 从同一“无 mass-storage 驱动”状态启动：自动 reset、驱动恢复并完成 246 扇区只读预检，`compatible=true`、四项均 enabled、`write_attempted=false`；不需要拔插数据线。

## dev15 电子快门声音并入统一窗口

2026-10-20，先在没有相机连接的环境完成声音字段合并、依赖校验、246 扇区 profile 和原生载荷重建；随后在连接的 A6700 2.00 上完成只读预检、声音 dry-run、当前状态备份以及声音关闭／重新解锁写入测试。

- 正式 catalog 合并 `sound-after-exposure` 8 个字段，共 336 个字段、4 个功能；声音 `requires: ["exposure"]`。
- profile 为 246 个扇区（138 个目标、108 个守卫），profile SHA-256 `05729d4a…`；`scripts/build_profile_v2.py` 从两个 trial 包重跑生成，canonical profile 与随包数据完全一致。
- 原生 reader／writer 按 246 条重建；8 项原生 ARM64 ELF 仿真通过。
- 用 2026-10-19 `sound-after-exposure` 写前／写后样本核对：
  - 写前：FTP／快门帘／灵活曝光 enabled、声音 disabled，预检兼容；
  - 写后：四项均 enabled，预检兼容；
  - 只选声音 close：8 字节／3 扇区；
  - 全部 close：334 字节／137 扇区。
- 基础／模拟测试 107 项：93 项通过，14 项可选 USB mock 跳过；新增“只选声音而灵活曝光未解锁时阻止”的依赖测试。
- **实机只读预检**：dev15 应用包读取 246 扇区、125,952 字节，`compatible=true`，无 issues，`write_attempted=false`；FTP、快门帘、灵活曝光、电子快门声音均为 enabled。
- **实机 sound dry-run**：`close --dry-run --feature sound`，只选声音，`changed_bytes=8`、`changed_sectors=3`，`write_attempted=false`，未发送写入器。
- **创建备份**：在默认目录生成当前四项功能状态的稀疏备份（38 KB，`.a6700backup`），四项均 enabled；备份文件 SHA-256 记录在私有验证记录中，不放入公开包。
- **实际关闭声音**：只选 sound，原生 `status=0`、`touched=3`、`verified=true`；独立回读 `sound=disabled`，FTP／快门帘／灵活曝光保持 enabled；写入 8 字节／3 扇区。
- **重新解锁声音**：只选 sound，原生 `status=0`、`touched=3`、`verified=true`；独立回读 `sound=enabled`，其他三项保持 enabled。
- 两次实际写入后均报告 `cleanup_status=unconfirmed` 与 `Pipe error`；独立 IOKit 观察确认相机回到 MSC。结果文件保存在 `.local-validation/dev15-real-*.json`。
- 仍需用户关机重开，确认声音菜单选项和实际播放；本轮未做关机重开验收，也未对其他三项执行写入。

## dev14 按功能选择与统一 profile v2

2026-10-20，先在没有相机连接的环境完成统一功能清单、profile v2、选择执行和原生载荷重建；当天随后在连接的 A6700 2.00 上完成实机只读预检和 dry-run，未执行任何功能写入。

- 正式 catalog 合并灵活曝光 56 个字段，共 328 个字段、3 个功能；FTP 242、快门帘 30、灵活曝光 56。
- profile v2 为 240 个扇区（135 个目标、105 个守卫），目标行使用“已知字段置零后的未管理字节哈希”；原生 reader／writer 按新 profile 重建，`ENTRY_COUNT=240`。
- 新增 `scripts/build_profile_v2.py`；用同一份 trial profile／preimages 重跑生成，canonical profile 与随包 `device-profile.json` 完全一致，profile SHA-256 `3c3e9105…`。
- 用 2026-10-19 灵活曝光实机的 `preimages.json`／`targets.json` 做离线只读核对：
  - 曝光写入前：FTP／快门帘 enabled、灵活曝光 disabled，预检兼容；
  - 只选灵活曝光 unlock：预计 56 字节／32 扇区；
  - 曝光写入后：三个功能均 enabled，预检兼容；
  - 全部关闭：326 字节／134 扇区。
- 基础／模拟测试 106 项：92 项通过，14 项可选 USB mock 因本机未安装 PyUSB 明确跳过。`--strict` 仍因跳过返回失败。
- 8 项原生 ARM64 ELF 仿真在工作区 Python 3.9 虚拟环境中单独通过，覆盖 reader、writer、短写、fsync、回读失败、回退失败和守卫拒绝；没有把单独通过写成基础套件全通过。
- 新增选择测试：只写所选功能、未选功能保持、`missing` 选择、空选择拒绝、未知未选值仍阻止、选择恢复只改所选字段。
- dev14 应用包由 dev12 固定运行时重建，搬移后 `check_macos_app.py` 通过 `simulation-backup-restore` 与 `physical-environment-only`；脚本还验证了 `select none`／`select missing` 命令。SwiftUI 仅做语法检查，未做窗口点击验收。
- 电子快门声音尚未并入正式清单；它在当前相机上的 App／WBI 修改不在 240 扇区窗口内，不影响本次 v2 预检样本核对。
- 23:53 `sound-after-exposure` 的 243 扇区样本与 23:31 曝光样本共有扇区中，guard 原始字节与哈希完全一致；声音的 3 个目标扇区不在 240 扇区窗口内。v2 守卫选择不依赖声音安装状态。
- **实机只读预检（2026-10-20）**：使用 dev14 应用内置 Python／PyUSB／libusb 和 240 条目 reader，经系统授权接管、两次认证后读取 240 个扇区、122,880 字节。`compatible=true`，无 issues，`write_attempted=false`；FTP、快门帘、灵活曝光均识别为 `enabled`。结果保存于 `.local-validation/dev14-real-readonly-result.json`。
- **实机 dry-run（2026-10-20）**：在真实设备上执行 `close --dry-run --feature exposure`，计划只选灵活曝光，`changed_bytes=56`、`changed_sectors=32`，`write_attempted=false`，未发送写入器。结果保存于 `.local-validation/dev14-real-dryrun-result.json`。
- 两次退出均报告 `cleanup_status=unconfirmed` 和 `Pipe error` 警告；独立 IOKit 观察随后确认相机回到唯一 MSC（`normal_mode_observed=true`，`idProduct=0x0e76`）。因此保留警告，不将其写成“退出已确认”，但相机实际已返回 MSC。
- **仍未执行**：真实功能写入、关闭后重新解锁、失败回退、写入后独立回读、备份创建／恢复和关机重开验收；这些需要维护者另行明确授权。

## dev13 稀疏功能状态备份与恢复

2026-10-19，无相机环境运行 97 项测试：83 项通过，14 项可选 USB mock 因本机未安装 PyUSB 明确跳过；未把跳过计为通过。默认 `python3 scripts/check.py` 结果为 `OK (skipped=14)`；`--strict` 因跳过明确返回失败，符合脚本定义。

新增覆盖：

- `.a6700backup` 容器只含 `manifest.json`、`sectors.bin`、`README.txt`，清单记录适配／清单哈希、逐扇区偏移与 SHA-256；备份结果 `full_backup=false`，不发送写入器。
- 篡改 `sectors.bin` 后 `load_backup` 在设备访问前拒绝；不兼容内容不能创建备份；dry-run 不创建文件。
- 恢复往返只改清单掩码内字节，独立回读逐字节一致；当前状态与备份一致时为 `no-op`；dry-run 不写入。
- 结构守卫变化、功能扇区内非管理字节变化均在主机侧阻止恢复，写入器不会被发送。
- 模拟桌面“检查 → 备份 → 解锁 → 恢复”闭环通过；模拟报告保持 `device_access=false`、`write_attempted=false`，另以 `simulated_write_attempted` 描述模拟写入。
- 物理桌面服务在真实模式适配器中创建备份，报告 `device_access=true`、`write_attempted=false`，并更新本机备份列表。
- CLI 菜单的备份／恢复映射、无备份时的提示、`backups` 命令均有无设备覆盖。

本轮没有连接相机，未执行实机备份创建或恢复写入，未重新运行 8 项可选原生 ELF 仿真；相机内 C／ELF、地址范围、固定掩码和写入协议未改。真实设备上的备份文件生成、恢复写入、失败回退与关机重开验收仍待维护者明确授权后完成。

SwiftUI 已用 `swiftc -parse-as-library` 做语法检查，仅有既有 macOS 14 `onChange` 弃用警告。已复用 dev12 包内固定 Python／PyUSB／libusb 运行时重建 dev13 `.app`（未下载新运行时），通过临时签名校验；`check_macos_app.py` 在搬移后的包上通过 `simulation-backup-restore` 与 `physical-environment-only`，即模拟“检查 → 备份 → 解锁 → 恢复”闭环和真实模式启动检查，均未访问相机。本轮未做实际窗口点击、真实 USB 接管或实机写入验收。

## dev12 内置桌面版实机只读预检

2026-10-19，经维护者明确授权，在同一台 A6700 2.00 上完成内置桌面版只读预检。完整桌面流程覆盖启动检查、准备确认、系统管理员授权、固定组件接管 MSC、两次认证、读取目标与结构守卫、正常退出及观察到 MSC；原生主页显示“只读预检通过”。

- 读取 152 个扇区、77,824 字节，适配与结构守卫通过，无不兼容项。
- FTP 和关机快门帘／静音联动均为已解锁；预计增量为 0 字节。
- 操作为 `inspect`，`write_attempted=false`，未发送功能写入器；临时配置与读取 ELF 会上传执行，因此不是“相机文件系统完全零写入”。
- 清理为 `msc-observed`，无清理警告。读取流程没有被当作完整备份或实机写入验收。

本次先发现 dev11 桌面进程接管后找不到 MSC bulk 设备；系统仍能观察到正确 MSC 身份，独立新进程使用相同包内 Python／PyUSB／libusb、已接管接口完成只读检查。启动检查原先调用 PyUSB `get_backend`，会提前执行 `libusb_init` 创建上下文。dev12 改为仅加载已校验库和检查 ABI 符号，真正 USB 上下文延后至接管完成后初始化，修复后桌面全流程复验通过；不修改第三方库内部缓存，也不扩大设备匹配范围。

86 项基础／模拟测试全部通过，无跳过。新增回归测试禁止环境检查调用后端初始化与设备枚举，损坏的内置库仍使检查失败。相机内 C／ELF、目标地址与写入协议未改，8 项可选原生仿真不重跑。开发包仍为临时签名、未公证；新桌面版实际写入、回退及写后独立回读闭环尚未实机验收。

本机只读报告保留在私有状态目录和维护者验证目录；公开材料仅记录上述结论，不包含固件、目标扇区、ProductInfo 或设备序列号。

## dev11 桌面实窗检查与退出保护

2026-10-19 在维护者 Apple Silicon Mac 上构建并启动内置环境版，85 项基础／模拟测试通过，无跳过。新增测试复现并修复真实环境诊断中的字典详情无法解码为 Swift 文本、界面一直停在启动检查的问题；诊断结果由桌面适配器转换为文本，保留 CLI 原有机器格式。真实模式启动检查已通过实际窗口复验，未开始设备预检。

已逐项点击确认 FTP 无菜单分支、MSC、自动关机和 USB 接线向导，进入模拟主页；完整备份／恢复仍禁用。模拟关闭后的状态显示未解锁，独立回读成功；写后取消明确保持“待核实”，未自动重发。

在模拟预检及修改操作发出后立即按 ⌘W、⌘Q，窗口和服务均保留，期间模式及场景切换禁用；操作完成后退出警告自动清除。空闲时正常退出可用。此项验证的是桌面生命周期保护，不代表真实相机写入或系统强制终止时可以安全恢复。

结果页已移除“所有结果都来自写入与独立回读”及固定设备访问次数的表述，按事务返回标记显示访问／写入尝试。libusb 在受限环境中不能读取 `kern.argmax` 时，固定保守命令长度可正常完成构建；最终包通过签名检查，14 个本机二进制的检查保持不变。

本轮相机载荷、地址范围与写入协议未修改，8 项可选原生 ELF 仿真不重跑。管理员授权、USB 接管及新应用的实机写入闭环尚未验收；仍为临时开发签名，未公证。

## dev10 内置 macOS 运行环境

84项基础／模拟测试通过，无跳过。新增6项覆盖内置组件哈希损坏、路径逃逸和软链接拒绝、源码安装回退、固定系统授权命令、授权取消无重试、PyUSB仅选择已校验库。8项可选原生ELF仿真本轮未运行；相机载荷C／ELF及固定修改范围未变化。

Apple Silicon macOS应用已在本机编译、临时签名及严格校验通过。内含固定CPython 3.13.16、PyUSB 1.2.1、按macOS 13最低版本从源码构建的libusb 1.0.30，以及预编译的接口接管组件。14份Mach-O资源的架构、最低系统版本、动态库依赖及运行路径通过检查；不采用本机要求macOS 26的Homebrew libusb。Python附带的未使用Tcl/Tk组件未分发。

应用复制到带空格、中文的新目录后，以精简PATH和无效PYTHONHOME／PYTHONPATH运行包内固定worker：

- 模拟模式完成准备、检查和解锁，`simulation=true`，`device_access=false`、`write_attempted=false`；
- 真实模式仅运行启动检查，全部通过；未调用inspect／unlock／close，`device_access=false`、`write_attempted=false`；
- 应用配置只使用包内相对路径，没有复制维护者虚拟环境。

本轮没有启动新的桌面窗口做点击验收，没有触发管理员授权或USB接管，没有连接或写入相机。系统授权命令仅使用模拟进程验证。真实GUI写入闭环、其他Mac上的实际运行、开发者签名和公证仍待完成；构建目标macOS 13+不等于已在macOS 13实机测试。

临时构建和测试证据保存在维护者的本地验证目录，不放进公开源码包。内置版构建／搬移检查见 `DESKTOP-PREVIEW.md`。

## dev9 桌面真实 USB 模式

86 项基础／模拟／原生执行测试通过（含 PyUSB、Unicorn 与 pyelftools）。新增两项桌面测试覆盖：

- 真实模式通过 `PhysicalService` 调用 `operations.execute`，检查与写入均返回真实 `device_access`，写入后返回 `write_attempted=true`，且模拟场景为空；
- 真实模式拒绝模拟场景、模拟断开与重连，避免把演示控件误当成真实连接状态。

模拟模式继续强制 `simulation=true`、`device_access=false`、`write_attempted=false`，并通过既有测试确认不构造 USB 后端、不获取物理设备锁。桌面界面新增模拟／真实模式切换，真实模式复用同一准备检查与事务正文。

dev9 源码包与 wheel 已离线构建：

- `a6700-unlock-0.1.0.dev9-source.zip`：`670ede2e14e15841fbd99c81f1b18d902200d5419da5a1a6a13180c9efbf5e27`
- `a6700_unlock-0.1.0.dev9-py3-none-any.whl`：`0872e9f3212ae1f4d75584f816f63ee7437a8bd6244a9bc0e228b165e8712205`

本轮未连接相机，未执行真实 USB 写入；SwiftUI 修改在 Ubuntu 环境完成静态审查，尚未在本机 macOS 编译或实际窗口验收。真实模式仍需在 macOS + 相机环境中完成只读预检、写入、失败回退与独立回读验收。

## dev8 操作前须知

76 项基础／模拟测试通过。新增两项桌面状态测试覆盖启动检查通过但未阅读时拒绝进入准备、阅读参数类型校验、撤销确认、重置清除阅读状态，以及重连不能绕过未阅读或启动失败；原有桌面协议测试已加入阅读步骤。阅读确认只管理桌面导航，不构造物理后端，也不授权实际写入。

SwiftUI 已在本机 Apple Silicon 编译并进行实际窗口验收：首屏为“操作前须知”，启动检查自动完成、详情默认折叠；A6700 2.00 范围、验证进度、变砖／数据风险、保修和免责声明均可完整滚动阅读，底栏保持可见。未阅读时继续按钮禁用，确认后进入相机准备；返回可保留当前会话阅读状态，撤销后再次禁用。切到模拟环境缺失后，即使已阅读，仍停留首屏；切回正常场景会清除阅读状态。最终预览留在正常首屏顶部，未确认阅读。

本轮未连接相机，未更改原生 C／ELF、固件清单或 USB 事务；8 项可选原生执行测试未重跑，远端 CI 未执行。保修风险措辞依据 2026-10-19 核对的 Sony 地区政策，保留条件和地区差异，来源见 `OPERATION-NOTICE.md`。未把阅读记录写成合同接受或设备写入授权。

dev8 wheel 离线构建并在干净虚拟环境安装后运行 84 项：76 项通过、8 项因缺少可选原生模拟依赖明确跳过。应用通过临时签名校验；源码、wheel 与应用资源中的运行代码已核对一致。

## dev7 相机准备菜单图解

74 项基础／模拟测试通过，原生 C／ELF 与 USB 事务未改，未新增纯文案或图示镜像测试。SwiftUI 已在本机 Apple Silicon 上编译；实际窗口检查 FTP 无菜单直接确认、USB 与自动关机完整路径／目标选项、非实机截图标签、步骤自动前进、长页面滚动到确认区域、最后接线示意、全部确认后解除阻断、撤销确认后重新阻断，以及从新向导进入模拟主页。

菜单路径和 USB／自动关机选项于 2026-10-19 核对 Sony A6700 官方简体中文帮助指南；FTP 为解锁后菜单，单独说明来源，未冒充原厂公开功能。画面由 SwiftUI 绘制，不含实机截图或固件图形资源；用户选择先用示意，实拍后补。当前准备服务与桌面预览都没有屏幕采集实现，未开启 USB 流式传输或 HDMI 采集，也未访问真实相机。

菜单图解数据与 CLI 共用 `preparation.py`，保持四项稳定确认 ID；“没有 FTP 菜单”只是该人工确认项的一种满足方式，不跳过环境或兼容性检查。实机菜单、供电和线材仍不能被人工确认自动验证。本轮未重跑 8 项可选原生执行测试，远端 CI 未执行。

dev7 wheel 离线构建并在干净虚拟环境安装后运行 82 项测试：74 项通过、8 项因缺少可选原生模拟依赖明确跳过。另在独立安装环境直接调用准备服务，核对新增菜单元数据、FTP 无菜单确认说明和新的准备顺序；CLI 的文字呈现也已核对。应用临时签名校验通过，源码包包含图解组件及其文档，不包含实拍、个人路径或本机运行配置。

## dev6 桌面模拟预览

74 项基础／模拟测试通过，其中 14 项新增桌面状态与协议测试覆盖环境／准备阻断、合成关闭→解锁→重复执行、部分增量、连接和场景失效、内容不兼容、未连接、通信中断、回读失败、回退、写前／写后取消，以及真实后端命令不可用。流式协议测试还直接验证进度期间可以接收取消并回到明确结果。测试显式禁止构造物理 USB 后端或获取物理设备锁，所有状态标记 simulation，真实设备访问与写入均为 false。

SwiftUI 原生预览已在本机 Apple Silicon 上编译，使用本机 Python 的模拟服务。2026-10-19 解锁桌面后完成实际窗口点击与视觉检查：环境页、四项准备（缺一项仍阻断）、四入口主页（完整备份／恢复禁用）、关闭后状态更新、重新解锁、重复执行无操作、已有 FTP 的增量场景、场景重置、断连／重连后准备失效、环境缺失阻断、通信中断结果、许可证弹窗，以及进度页的场景选择锁定均正常。

实际点击进度页取消按钮，发生在模拟写入后的独立回读阶段，结果保持“待核实”并要求重新检查，没有误报成功或自动重发。发现并修正取消说明沿用“相机写入”的措辞，最终应用已复验为“模拟设备写入”。模拟步骤停顿调整为 2.5 秒，便于观察与取消，不代表真实设备性能。写前取消、独立回读失败和回退的精确状态由自动化测试覆盖；没有把未逐项点击的场景写成窗口验收通过。

8 项可选 ARM64 原生执行测试本轮未重跑，原生 C／ELF 未改；本轮没有访问真实相机。以上界面验收仅适用于本机环境，不代表其他系统或真实 USB GUI 已验收。

预览应用通过本机临时签名校验；包内 33 份运行文件与当前源码逐字节一致。最终修订 wheel 已离线构建并在干净虚拟环境离线安装，共运行 82 项测试：74 项通过，8 项因未安装可选原生模拟依赖明确跳过。源码包另含 Swift 页面、进程模型、构建脚本和贡献工作流；本机 Python 路径配置仅存在生成的预览应用中，不进入源码包。共享卷自动生成的 `._` 元数据会干扰原地重新签名，使用干净临时目录构建并签名后再导出应用。

## dev5 历史准备与协作测试

60 项基础／模拟测试通过，其中 9 项新增检查准备项、人工取消／中断、环境失败阻断、无确认的非交互命令不能构造 USB 后端、人工确认不能跳过环境，以及准备状态不跨操作保存。准备服务不访问相机；本轮没有设备操作。

`python scripts/check.py --strict` 运行基础套件，明确排除 8 项可选原生模拟测试；它们本轮未重跑，原生源码、适配及 ELF 未改。`--native --strict` 用于原生模拟器正常的开发机或 CI，严格模式不把依赖缺失导致的跳过当作成功。

另有 2 项资源检查覆盖原生 C 源码改动但未重建、以及 ELF 损坏，均会在创建 USB 会话前拒绝。

干净虚拟环境离线安装后共运行 68 项：60 项通过，8 项因缺少可选原生模拟依赖明确跳过。已验证安装后的准备报告和未声明准备的设备命令均不会连接相机；独立源码包可以重建出与 wheel 一致的两个原生 ELF。

独立源码包包含 AI 入口、贡献指南、PR／问题模板和 CI 工作流。GitHub Actions 配置已提供，远端未启用／执行；本地配置检查不能替代远端运行结果。

## dev4 历史测试

- 49 项标准库／菜单／USB 模拟／许可测试通过。新增覆盖写后执行记录失败仍回读、多个报告错误保留、原生拒绝后前值漂移识别、离线许可入口及法律资源一致性。
- wheel 与源码包均在禁止联网条件下构建。干净虚拟环境从本地 wheel 安装并运行 57 项测试：49 项通过，8 项因未安装可选原生模拟依赖明确跳过。
- 从独立源码包重建 reader／writer，两份 ELF 与 wheel 内预编译产物逐字节一致；适配、源码哈希清单也完全一致。
- 已安装包的环境检查及 `license` 入口可独立运行；环境检查不枚举相机，许可入口可离线显示正文及第三方归属。
- 当前受限执行环境中，Unicorn 最小案例即以 SIGILL 退出；完整开发环境的 8 项原生执行测试本轮未完成重跑，不计为已通过。原生读写 C 源码、设备适配和两个 ELF 均未改动，保留 dev3 的历史验证证据。
- 本轮未访问相机，没有执行功能写入或全盘备份／恢复。

基础测试可独立运行：

```sh
PYTHONPATH=src:tests python3 -m unittest test_planner test_operations test_usb test_licensing -v
```

完整测试需要可工作的 Unicorn 和 pyelftools：

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## dev3 原生与事务测试

上一轮完整开发环境共 52 项测试通过：16 项原离线测试、14 项事务／稀疏适配测试、8 项实际 ARM64 ELF 执行测试、14 项菜单／模拟 USB 测试。

原生测试加载包内真实 ELF，在合成块设备系统调用上运行。覆盖只读采集、掩码限制、未知前值拒写、短写补齐、写入／fsync／回读失败回退和回退失败报告。确认实际调用 `fsync=82`，不会调用错误的 `74`。

真实历史小窗口通过同一 ELF 和主机事务框架，完成解锁 270 字节、重复解锁无操作、关闭 270 字节、重复关闭无操作，以及 FTP 基础上补齐 30 字节／22 个扇区。此项使用本地材料和模拟系统调用，不访问相机。维护者脚本为研究工程 `归档/历史脚本/发布早期验证/verify_release_device_pipeline.py`，本地结果在 `.local-validation/device-pipeline.json`，不随包分发。

## dev3 实机只读验收

宿主为本机 macOS，机身为 A6700 2.00。使用本机原有获授权助手卸载相机卷并接管接口，再由新框架执行双次认证、ProductInfo 响应确认、上传新 ARM64 读取 ELF、GET_FILE 回读与状态识别。

| 场景 | 实机结果 |
|---|---|
| `device inspect`，重复读取 | 152 个扇区、77,824 字节；全部字段、扇区与结构守卫通过 |
| 当前功能状态 | 原生 FTP、关机快门帘及静音联动均已解锁 |
| `device unlock --dry-run` | 0 字节、0 扇区，识别已有完整解锁 |
| `device close --dry-run` | 270 字节、104 扇区，无未知内容 |
| 退出服务模式 | 控制状态可返回管道错误；独立 IOKit 枚举确认回到唯一 MSC，`cleanup_status=msc-observed` |
| 功能写入器 | 未发送，本轮各次操作均为 `write_attempted=false` |

实机调试确认旧端点选择会被覆盖：服务接口同时有 `0x81/0x02` 与 `0x83/0x04`，错误选择后者导致第二次认证的 challenge 写入超时。运行版本保留第一组后，双次认证、读取与 dry-run 均通过；归档原件保持不变。

接管后的注册项短暂消失由初始枚举有界等待处理。STOP 的控制状态丢失不能直接判断退出失败，macOS 独立观察最终 MSC；观察失败保留警告。

新自动接管助手在非交互环境因 sudo 需要密码而停止。它已通过编译语法检查，本轮没有验证其实际授权／接管路径。

## 历史本地材料核对

离线规划器的 16 项测试使用合成数据，覆盖整套往返、增量、二期迁移、历史兼容值、未知内容拒绝、同扇区合并、跨扇区字段、输入文件变化和输出不覆盖输入。

维护者另用原始 App/WBI、历史密文扇区计划及已验证记录核对：

| 场景 | 结果 |
|---|---|
| 原始输入生成整套计划 | 270 个变化字节，104 个逻辑文件扇区 |
| FTP、FTP＋快门帘系统文件重现 | 与对应历史版本 SHA-256 一致 |
| WBI 独立重建 | 逐阶段核对 8 份历史密文计划，解密差分与逻辑清单一致 |
| 完整密文 WBI 身份 | 重建完整分区 SHA-256 与历史候选一致 |
| 关闭整套功能 | 两份逻辑输入逐字节恢复原始内容 |
| 已有 FTP，补齐整套 | 仅快门相关 30 字节、22 个逻辑文件扇区变化 |
| 研究原始输入 | 校验未改变 |

App 最终哈希：`d21706cad2d4340ffea63e340e541c5d5acad3a1fe3b5cb39c7bc751697f80f3`。

WBI 逻辑内容最终哈希：`93a58fbd13e40240857bcc9815db2a073f61508d59e047a95e1aa95ad41c49b1`。

对应完整密文 WBI 分区哈希：`046c61f4c41013c533567fff0183919503e4d4e466d734c597dcd5dd9861f65e`。三个哈希属于不同视图，不能互换。

原始输入、临时镜像和详细报告仅在维护者本地。当时使用的 `verify_release_offline.py` 已移入主工程 `归档/历史脚本/发布早期验证/`，只作历史追溯；当前检查使用 `scripts/check.py`，公开测试不依赖这些私人材料。

## 尚待验收或后续开发

实际关闭→重新解锁、相机内失败回退及主机独立回读的写入闭环仍待实机验收。适配元数据保留 `pending-for-integrated-executor`，本轮不修改其哈希或声称写入已验证。

新 macOS 接管助手、其他机身／实时 WBI 状态的普遍兼容性尚未实测。完整备份、完整恢复和 Pico 官方固件救砖仍按各自范围后续处理；当前窗口前镜像不是整机备份。

## 2026-10-20：暂时隐藏桌面备份恢复入口

移除工作区备份恢复页签与自动跳转，主界面只展示解锁和关闭。保留稀疏备份恢复核心、开发者命令、文件与测试；写前记录及事务保护未修改。同步须知与产品文档，不新增完整备份、自动备份或历史撤销。基础／模拟检查 112 项通过，无跳过；原生 UI 编译通过，已从模拟须知、准备、检查进入主页，确认入口隐藏且布局正常。安装包模拟备份恢复及真实模式环境检查通过；后者不访问相机。本轮未进行实机操作。
