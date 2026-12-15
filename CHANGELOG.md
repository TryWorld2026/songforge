# Changelog

记录 songforge 的版本变化，日期为 GitHub 上的发布时间（UTC）。

现在在线的发布只有 **v0.2.7**；v0.2.0–v0.2.6 的发布包已删除，下面保留为历史记录。

## Unreleased

## v0.2.7 — 2026-12-15

- 跟进上游 ACE Music 的第一批修复（只移植 Rust 侧，Python 引擎的修复暂未跟；上游 #78、#77、#61、#67、#119、#108、#103、#104）：
  - 服务只接受回环地址的 `Host`，并拒绝来自其他站点页面的写请求（防 DNS rebinding 与跨站请求），不通过时返回 403
  - 模型进程被杀或预热失败后，下次启动会替换掉无法恢复的失败服务，不再一直占着端口
  - shell 里设了 `UV_PYTHON_PREFERENCE` 时 setup 不再报参数冲突；conda 激活的 shell 里优先用托管 runtime，不再误用继承的 conda 解释器
  - 16/24 GB NVIDIA 档位如实报告解码器默认半精度，并支持手动关闭（`ACEMUSIC_DECODER_HALF=0`）
  - Windows 上删除歌曲时等待占用的文件释放后重试约 3 秒
  - 多张 NVIDIA 卡时按计划选中的 GPU 绑定 worker（`CUDA_VISIBLE_DEVICES` 用 GPU UUID）；Windows Turing 8 GB 默认 staged 生成

## v0.2.6 — 2026-12-13

- `songforge run`（以及 `resume`、`retake`）保存歌曲后在标准错误打印一句提醒：可以用 `songforge video <id>` 渲染成播放器风格的 MP4；不会自动渲染，`--quiet` 时不打印
- SKILL 的交付阶段写明：MP4 是可选交付，交付音频后先问用户要不要，不擅自渲染
- 文档与仓库呈现对齐现状：README、SKILL 和部署文档不再指向已删除的 v0.2.3 / v0.2.4；README 的视频小节写明按歌曲自适应的画面参数；仓库描述和 topics 补上视频功能（`music-video`、`mp4`）

## v0.2.5 — 2026-12-13

- 视频渲染器按歌曲自适应：速度决定声纹环的柱子数和粗细（60 BPM 48 根、188 BPM 141 根），亮度决定背景波纹的密度和柱子高光，圆封面跟着封面的主体裁；背景改成把封面铺满整帧再模糊，环底换成中心深边缘透的渐变，内圈换成随频谱起伏的波纹环，新增随频谱变化的背景波纹；文字区重新排开，切歌键的三角改成尖朝外
- 视频渲染冒烟加了 9 项画面检查（波纹随频谱变化、环柱子数随速度变化、背景铺满、圆封面跟着主体裁、切歌键朝外等），共 16 项
- 渲染出错时也会收掉编码器，临时目录不再被锁住

## v0.2.4 — 2026-12-13

- 新增 `scripts/render-video.py`：把一首歌渲染成播放器风格的 MP4：标题卡之后是环形声纹（圆形封面外一圈整首歌的指纹环，再外一圈实时频谱），下面居中是标题、副标题、当前歌词（逐字点亮）或风格描述，再下面是播放控件和波形进度条；配色、logo 波形和声纹都取自这首歌自己的封面与音频；动态层 2× 超采样抗锯齿，带辉光与暗角调色；另有 `--draft` 预览档（1280×720、15 fps）。标题卡默认 1 秒；标题卡上的大封面会缩成环心里的圆封面，环入场带一点回弹，段落强度分级（副歌柱子更长更亮），鼓点触发光点，播放头带拖尾。引擎不提供逐行歌词时间，字幕时间可用 LRC 精确对齐（`--lrc` 或曲库目录的 `lyrics.lrc`），没有 LRC 时按字数估算，`--export-lrc` 可把估算值导出成 LRC
- 新增 `songforge video` 子命令：把曲库里的一首歌渲染成播放器风格的 MP4，参数是脚本的子集（`--output`、`--fps`、`--size`、`--title-card`、`--still`）
- README 拆成中文与英文两份（`README.md` / `README.en.md`），首屏加入首图
- 手动部署文档改为优先装 songforge 自有发布包，上游构建降为回退路径
- 新增英文版 `CONTRIBUTING.en.md`
- 仓库协作基建：issue 与 PR 模板、Discussions、每周检查上游漂移的 `upstream-drift` 工作流、英文版 `SKILL.en.md` 与 `references/en/`

## v0.2.3 — 2026-12-12

- `NOTICE` 的改动清单补全：逐文件点名 MP3 分享副本、队列积压等待、CLI 参考文档与生成脚本三处上游改动
- 程序本身与 v0.2.2 相同

## v0.2.2 — 2026-12-12

- 仓库代码从 MIT 换成 Apache-2.0（与 `vendor/ace-music` 一致），发布包内的 `LICENSE` 同步更新

## v0.2.1 — 2026-12-12

- 发布包随附第三方许可：`LICENSE`（当时是 MIT）、`NOTICE`、`licenses/` 下的上游 Apache-2.0 与权重协议副本
- `--version` 与 `--help` 显示 `acemusic.ai` 署名，README 与 SKILL.md 同步
- Windows 部署优先装 songforge 自有发布包（校验 sha256），找不到才回落上游构建

## v0.2.0 — 2026-12-12

- 第一个 Windows x86_64 预编译包
- 发布后因缺少许可证文件与署名被删除

## 更早（未作为 release 发布）

- 默认交付 flac 母版 + 320k MP3 分享版；JSONL 清单批量出歌；队列积压时客户端可等待
- 产品层改名 songforge；二进制不再内嵌网页层，只提供 CLI 与 HTTP API
- 以 git subtree 导入上游 ACE Music V1 Flash（`bcd16f8`）
