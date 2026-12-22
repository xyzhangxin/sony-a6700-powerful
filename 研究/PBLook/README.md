# PBLook 离线转换器

把全范围 RGB `.cube` 拟合为可在 PowerBox 导入的 v2 `.pblook`。转换器根据 α6700 的色卡实拍估计创意外观网格。支持单个文件、目录批量转换和 Python 调用，允许单独试验暗部曲线。仅针对 **ILCE-6700 固件 2.00、sRGB 照片**。

[色卡实验、算法和局限](RESEARCH.md) · [无设备测试](test_pblook.py) · [PowerBox 助手说明](../../应用/powerbox-installer/README.md)

转换过程只读本地文件。工具不连接相机、不上传照片，也不安装插件或改动网页。第一次使用需从 PowerBox 导出一个恒等外观作为参考。仓库不分发该参考文件。

## 快速开始

用 Python 3.10 或更高版本，建议使用独立虚拟环境。在仓库根目录执行以下命令，后续命令均在 `研究/PBLook` 中运行。

```sh
cd 研究/PBLook
python -m pip install -r requirements.txt
python -m pblook identity ID.cube
```

1. 在 [PowerBox 在线控制台](https://pb.susukele.com/online/) 的个人 LUT 页面导入生成的 `ID.cube`。名称可填「恒等参照」，简称填 `ID`，填写描述，使用网页的「导出 .pblook」保存为 `ID.pblook`。只需导出文件。保留它供以后复用。
2. 将待转换的 `Look.cube` 放在当前目录，运行下面的命令。文件名可以更换。`--output` 必须指向尚不存在的目录。
3. 检查 `result/report.json`，在 PowerBox 支持 v2 外观导入的页面选用 `result/PBL_C01.pblook`。请保留原外观和个人配置，先用空位置做同场景对照。

```sh
python -m pblook convert Look.cube --base ID.pblook --name "日光" --label C01 --output result
```

若提示 `unknown base`，确认用本工具生成的恒等表导出，且没有在网页上附加调整。转换器检查机型、固件标记、容器、CRC32、内容摘要及整个恒等数值体的 SHA-256。网页版本或底表发生变化时应先验证新基线。

### 批量转换和暗部对照

```sh
python -m pblook convert inputs --base ID.pblook -o results
python -m pblook convert Look.cube --base ID.pblook -o shadows --label C02 --name "日光暗部" --toe
```

- 目录模式处理当前层的 1 至 999 个 `.cube` 文件，扩展名不分大小写。按文件名排序，自动分配 `L001` 至 `L999`，暗部版用 `T`。不同批次从头编号。输出目录内的 `report.json` 记录输入与外观的对应关系。已有文件或目录不会被覆盖，任一输入失败则不发布整批结果。
- 单文件可指定 `--name` 和 `--label`。名称必须含汉字，UTF-8 最长 63 字节。简称首位用大写英文字母或数字，总长 1 至 4 位，后续还允许 `+`、`-`、`=`。默认名称含输入文件名的主干。`--description` 最长 240 字节。对外分享前请检查名称、描述与报告中的文件名。
- 支持 17³、33³、65³ 的三维表，红通道变化最快，输入域和输出均为 0 到 1。允许省略单位域声明。遇到 1D 前置表、非单位域、越界、缺行和非有限数值时拒绝转换。
- 直接以 RGB 码值查表。请先在色彩管理软件中准备适合照片输入的 LUT。工具不会根据文件名转换 Rec.709、Log、视频范围或色域。
- 默认保持参考曲线。当纯黑的目标色度超过当前网格范围时，会自动重新拟合中性轴。`--toe` 还会改变暗部曲线，优先考虑纯黑和暗灰。有些 LUT 的中间调会因此略有偏差，建议保留默认版比较。

### 查看报告

`predicted` 中的 ΔE00 为模型相对源 CUBE 的预测误差，越小表示越接近目标。`rgb`、`dark`、`gray` 分别统计全色、暗部和灰阶。`median` 和 `p95` 为中位数和第 95 百分位，`above5` 为色差超过 5 的样本数。`black` 单列纯黑点。

`requested_black_Y_Cb_Cr` 给出黑点理想修正量。`at_limit_Y_Cb_Cr` 分别统计三组 405 个节点中达到 ±63 的个数。一个触界节点可能影响一片颜色，节点数不能直接换算为受影响的像素比例。`web_error_field` 只供 v2 文件兼容使用，计算方法见[研究记录](RESEARCH.md)。

若 `neutral_seed_budget_reached` 为 `true`，选中候选的中性轴连续优化已用完 160 次函数求值预算。后续整数搜索和预测评分已执行。建议重点查看纯黑误差和暗部 P95。

### Python 接口

```python
from pathlib import Path
from pblook import Converter

converter = Converter("ID.pblook")
data, report = converter.convert("Look.cube", name="日光", label="C01")
with Path("PBL_C01.pblook").open("xb") as file:
    file.write(data)
print(report["predicted"]["rgb"])
```

`Converter` 只在创建时验证并读取一次参考文件。`convert` 返回文件字节和可直接序列化为 JSON 的诊断字典。调用方可复用实例处理多份输入，按需传入 `description` 和 `toe=True`。CLI 也使用该接口。

## 无设备测试

```sh
python -m unittest -v
```

测试只使用临时目录、合成 CUBE 和合成参考表，不需要 PowerBox 账户、相机或个人素材。测试中仅对合成模板临时替换预期指纹，正常入口始终检查真实参考指纹。覆盖数值模型、整数限幅、暗部曲线、文件校验、批处理、错误清理和 CLI 与 Python 接口的一致性。
