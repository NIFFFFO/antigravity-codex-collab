# Antigravity × Codex · Windows v1.1.0 RC3

[Windows 安装包](antigravity-codex-collab-windows.zip) · [SHA-256](antigravity-codex-collab-windows.zip.sha256) · [使用手册](windows/README.md) · [更新记录](CHANGELOG.md)

从 Antigravity 把任务交给 Codex，或在 Codex 里让 Gemini 独立审查脱敏文本。默认独立使用。Windows 用户通过桌面开关控制派单方向和新任务的模型设置。

双击 `windows/preview.cmd` 即可隔离预览四个选择器，设置只写入预览目录。

**升级前先确认版本。** 只有未经定制的 v1.0.0 支持自动升级。已经手改脚本或添加过桌面开关时，请保留原安装，单独核对差异。安装包不含第三方 CLI 或账号信息。

## 本地构建与验收

使用 Windows、Git 和带 Tk 的 Python 3.10+。构建从 `windows/` 生成文件清单及根目录 ZIP。测试解压最终 ZIP，在独立用户目录完成安装和故障恢复，不派发在线工单。

```powershell
python.exe -I -B -S -X utf8 build.py
# 仅本进程指定原版源码中的 windows 目录，用于升级、回退和失败恢复测试
$env:V100_DIR = 'C:\path\to\antigravity-codex-collab-1.0.0\windows'
python.exe -I -B -S -X utf8 tests\release.py
```

未设置 `V100_DIR` 会跳过依赖旧版的用例。以测试输出中的跳过数为准。脚本保留输出的测试目录，方便排查。请勿把测试目录、个人配置或本机 CLI 一起分发。

## English

Windows integration for Antigravity and Codex CLI. Version 1.1.0 adds bidirectional delegation with text-only Gemini review, a desktop mode selector, configurable worker models, and automatic or explicit local skill selection. See the [Windows guide](windows/README.md#english-quick-start). This community project is independent of Google and OpenAI.
