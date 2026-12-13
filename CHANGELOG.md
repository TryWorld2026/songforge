# Changelog

记录 songforge 的版本变化，日期为 GitHub 上的发布时间（UTC）。

现在在线的发布是 **v0.2.4** 和 v0.2.3；v0.2.0–v0.2.2 的发布包已删除，下面保留为历史记录。

## Unreleased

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
