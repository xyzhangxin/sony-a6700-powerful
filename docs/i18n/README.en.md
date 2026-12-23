# PowerBox for Sony α6700

[简体中文](../../README.md) · English · [Español](README.es.md)

**PowerBox is an open-source plugin platform for the Sony α6700 running firmware 2.00.**

For the first installation, connect your camera to a computer over USB and run PowerBox Assistant. Then connect your phone or computer to the same Wi-Fi network as the camera. You can install plugins, update the core, import LUTs and change shutter sounds in your browser.

**[Web console](https://pb.susukele.com/) · [Get Assistant](https://github.com/xyzhangxin/sony-a6700-powerful/releases/tag/powerbox-v1.1.0) · [Build plugins](../../skills/) · [Pico recovery](../../pico/)**

[![PowerBox home with camera discovery, manual connection and a LUT comparison](../assets/powerbox/home-en.png)](../assets/powerbox/home-en.png)

- **Already installed** — [Open the web console](https://pb.susukele.com/) and update the core directly.
- **First install, migration or earlier connection failure** — [Get Assistant 1.1.0](https://github.com/xyzhangxin/sony-a6700-powerful/releases/tag/powerbox-v1.1.0) for Windows x64 or Apple silicon. Let it check compatibility first.
- **Interrupted write or uncertain service exit** — Keep power and the connection stable. Avoid retrying the write. Use the feedback form in Assistant and keep private backups off public issues.

## Online markets

**[Feature Market](https://pb.susukele.com/online/?tab=features)** · Check versions and installation requirements for nine features.

[![Feature Market with FL2 / FL3, custom shutter sounds, Cine EI and flexible exposure](../assets/powerbox/features-en.png)](../assets/powerbox/features-en.png)

**[LUT Market](https://pb.susukele.com/online/?tab=looks)** · Preview 11 looks or import your own LUT.

[![LUT Market showing portraits, landscapes and film looks](../assets/powerbox/looks-en.png)](../assets/powerbox/looks-en.png)

## On the camera · PBC 1.1.2

Open Settings → PowerBox → PB Feature Management to see installed features and their startup modes. These screenshots show the Chinese menu on an α6700.

<p align="center">
  <a href="../assets/powerbox/pbc-menu.png"><img src="../assets/powerbox/pbc-menu.png" alt="PowerBox menu on the α6700" width="400"></a>
  <a href="../assets/powerbox/pbc-features.png"><img src="../assets/powerbox/pbc-features.png" alt="Seven-row feature list with status indicators" width="400"></a>
</p>

## Developers

[Architecture](../architecture.md) · [Build guide](../development.md) · [Assistant](../../installer/) · [Core 1.1.2](../../core/) · [Nine plugins](../../plugins/) · [Developer and acceptance Skills](../../skills/) · [Web console](../../web/) · [Cloud](../../services/cloud/)

Start with [Pico backup and recovery](../../pico/) before firmware research. The core and plugin builds produce unsigned modules for offline comparisons. Official signing credentials are kept separately.

Independent community project, unaffiliated with Sony. Read the [usage boundaries](../safety.en.md), [license](../../LICENSE) and [notices](../../NOTICE). [Legacy desktop app](../../legacy/powerful6700/) · [Issues](https://github.com/xyzhangxin/sony-a6700-powerful/issues)

## Contributors and acknowledgments

- [@zhuorantiancheng](https://github.com/zhuorantiancheng) fixed false compatibility warnings caused by timestamp changes and improved Windows portability and cross-platform testing ([#7](https://github.com/xyzhangxin/sony-a6700-powerful/pull/7), [#8](https://github.com/xyzhangxin/sony-a6700-powerful/pull/8)).
- [@wanghm105](https://github.com/wanghm105) reported a compatibility check failure after a camera restart and shared research on custom shutter sound encoding ([#9](https://github.com/xyzhangxin/sony-a6700-powerful/issues/9)).
- [@Binceenigne](https://github.com/Binceenigne) shared research on photo PPLUTs ([#22](https://github.com/xyzhangxin/sony-a6700-powerful/pull/22)) and submitted two proposals still under review, covering Pico image restoration tests ([#37](https://github.com/xyzhangxin/sony-a6700-powerful/pull/37)) and LUT color cast correction ([#48](https://github.com/xyzhangxin/sony-a6700-powerful/pull/48)).
- [@dentikit](https://github.com/dentikit) contributed English and Spanish translations of the earlier README and usage guidelines ([#28](https://github.com/xyzhangxin/sony-a6700-powerful/pull/28)).

Thank you to everyone who tested on a camera, reported issues or shared steps to reproduce them. See [project notices](../../NOTICE) and [third-party credits](../../legacy/powerful6700/THIRD_PARTY_NOTICES.md) for upstream work.

## Support the project

If PowerBox has helped you, you can contribute to AI token costs for development and camera testing.

<p align="center">
  <a href="../assets/支持项目.png"><img src="../assets/支持项目.png" alt="WeChat Pay and Alipay donation QR codes" width="600"></a>
</p>
