# 开发与验证

## 运行

使用 Python 3.11 及以上版本和已安装的 Google Chrome。开发时建议指定独立的空数据目录，避免读取日常工作台的账号。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --only-binary=:all: --require-hashes -r requirements.txt
python core/server.py --self-test
python core/server.py --home ./build/test-profile --port 17965 --no-open
```

Windows 可用 `py -3 -m venv .venv` 和 `.venv\Scripts\activate`。生产和测试均不需要下载 Playwright 自带的 Chromium。使用源码启动器时，依赖安装在本仓库的 `.venv-clipdeck-*` 中。

## 分工

| 位置 | 职责 |
| --- | --- |
| `web/` | 静态界面、文件解码与缩略图、发布核对、账号管理和历史。示例状态单独留在浏览器内存中。 |
| `core/server.py` | 仅绑定本机的 HTTP 服务，校验来源、会话和任务版本，支持本地视频分段预览。 |
| `core/storage.py` | 流式接收用户选择的文件、计算指纹、管理工作副本。浏览器不能向服务提交本机路径。 |
| `core/queue_store.py` | 队列、账号独立资料目录、原子写入、任务中断恢复和重复提交拦截。 |
| `core/browser.py` | 启动可见 Chrome，核对当前登录身份，按顺序操作 Studio。 |
| `core/vendor/studio_form.py` | 从 tiktok-uploader 改写的 DOM 操作，处理编辑引导、文案和可见范围检查、提交流程及人工确认。 |
| `core/receipts.py` | 检查作品 ID、归属账号、新增数量、文案与时长。核对过程不上传或重发视频。 |

## 保持提交记录一致

- 发布前复核用户看到的整张清单和文件指纹。切换账号时关闭上一个专用上下文。
- 在第一次可能触发发布的点击之前写盘。此后即使窗口关闭或进程退出，也不能把不确定的任务当作普通失败自动重试。
- 成功提示需要来自平台回执，不能把文案、标题或页面跳转当成成功。若只有列表证据，需要数量恰好增加 1、出现唯一新作品 ID、账号正确、文案相符且时长误差不超过 1 秒。数量不同步时等待稳定，证据不足时留待人工核对。
- 不自动处理账号授权、版权声明、验证或平台限制。测试不能连接真实上传页。

## 测试和打包

```bash
python -m pip install pytest
python -B -m pytest -q
python -m pip install pyinstaller==6.22.3
python tools/pack.py macos-arm64
python tools/pack.py windows-x64
```

测试在临时目录中完成，Studio 页由本机测试样本响应。Mac 构建需在 Apple 芯片设备上执行，会运行一次隔离自检。Windows 构建从 Python.org 和 PyPI 下载固定版本、验证散列，支持用 `--cache` 指定已下载的文件目录。产物默认在 `dist/`。请在 Windows 实机解压并运行 `"Start ClipDeck.cmd" --self-test` 进行独立验证。

如需重新生成三条示例短片，安装 FFmpeg 后运行 `python tools/build_samples.py`。这一步会覆盖 `web/assets/` 内对应的样片与封面。普通使用无需运行。
