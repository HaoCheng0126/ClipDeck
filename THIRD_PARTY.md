# 第三方组件与来源

ClipDeck 使用 Chrome 驱动 TikTok Studio。Google Chrome 由使用者自行安装。ClipDeck 与 TikTok 无隶属关系。

- [wkaisertexas/tiktok-uploader](https://github.com/wkaisertexas/tiktok-uploader/tree/1cea92dd4c815dbd5127ee4b3a0a7b6fabbaa5f0) 的上传表单和选择器经过改写，见 `core/vendor/studio_form.py`、`core/vendor/selectors.toml`。该部分遵循 MIT 许可，保留 William Kaiser 的版权和授权声明，见 `tiktok-uploader.LICENSE`。
- [Playwright Python](https://github.com/microsoft/playwright-python) 1.66.1 和 [greenlet](https://github.com/python-greenlet/greenlet) 3.5.6 随运行包提供。Playwright 驱动包含 Node.js 和其他依赖，许可文件随驱动目录保留。
- Mac 运行包使用 Python 3.12 和 [PyInstaller](https://pyinstaller.org/) 6.22.3 构建。Windows x64 包使用 [Python 3.14.11 的嵌入发行版](https://www.python.org/downloads/release/python-31411/) 和对应的 PyPI 二进制包。构建脚本固定并核对 Windows 依赖文件的 SHA-256。
- 相关许可文本位于源码 `core/vendor/notices/`、`core/vendor/tiktok-uploader.LICENSE` 或压缩包 `licenses/`。Windows 的 Python 许可也随其运行环境保留。

示例画面由仓库中 `tools/illustrations.js` 和 `tools/build_samples.py` 生成，无配乐。FFmpeg 仅用于重新生成示例，不随运行包分发。
