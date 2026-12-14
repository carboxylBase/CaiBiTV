# 第三方项目和素材

本仓库的 [MIT 许可证](LICENSE) 适用于 CaiBiTV 自有代码和文档。安装时下载的依赖、外部软件和用户导入的素材保留各自的授权条件。

## 依赖和运行环境

| 项目 | 用途 | 上游许可或说明 |
| --- | --- | --- |
| [demoparser2](https://github.com/LaihoE/demoparser) | 解析 CS2 Demo 事件 | MIT |
| [pandas](https://github.com/pandas-dev/pandas)、[NumPy](https://github.com/numpy/numpy) | 数据处理和图像计算 | BSD-3-Clause 为主，随包组件见各自声明 |
| [PyArrow](https://github.com/apache/arrow) | 表格数据交换 | Apache-2.0 |
| [Pillow](https://github.com/python-pillow/Pillow) | 战绩表、头像、封面绘制 | MIT-CMU |
| [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) | 定位和调用 FFmpeg | Python 包装层采用 BSD-2-Clause |
| [CS Demo Manager](https://github.com/akiver/cs-demo-manager) | 独立安装，通过 CLI 录制本地回放 | MIT，组件另有各自许可 |

Python 直接依赖及版本见 [requirements.txt](requirements.txt)。Windows 版 imageio-ffmpeg 安装包可包含 FFmpeg 可执行文件，具体许可取决于其构建选项和编解码器。仓库不打包这些二进制文件。若要另行分发含依赖的整合包，请核对随包许可和 [FFmpeg 授权说明](https://ffmpeg.org/legal.html)。

## 项目参考

感谢 [CS2-Insight-Agent](https://github.com/DrEAmSs59/CS2-insight-agent) 对 Demo 自动剪辑工作流的启发。CaiBiTV 不依赖该项目，也不随仓库分发其代码、模型或素材。使用该项目时请查阅[上游许可证](https://github.com/DrEAmSs59/CS2-insight-agent/blob/main/LICENSE)。

## 画面与音频

- 可选脚本 [download_maps.py](download_maps.py) 从 [GhostCap 地图库](https://github.com/ghostcap-gaming/cs2-map-images/tree/2b24f0bef2977698a168a1b52c8e2f50fcbf32e3) 下载背景。图片未收入仓库，使用或再分发前请确认相应权限。
- 默认伴奏由 [swing.py](caibitv/swing.py) 合成。外部歌曲由用户自行提供，文件名和时间偏移预设不包含音频。
- 封面使用本机字体。README 的界面截图使用虚构数据和程序绘制的头像。用户的战绩截图、头像、Demo 和导出文件保存在本机。
- Counter-Strike 2、Steam、5E 等名称和标识归相应权利人所有。录制和发布前请查看所用平台的相关条款，包括 [Steam 订户协议](https://store.steampowered.com/subscriber_agreement/) 和 [Valve 视频政策](https://store.steampowered.com/video_policy)。请仅用于获准的本地回放。
