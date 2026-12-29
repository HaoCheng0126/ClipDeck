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
| `core/planner.py` | 批次预约、开始顺序、间隔、过期和中断恢复。`web/plans.js` 提供多目标选择和本机时间预览。 |
| `core/queue_store.py` | 队列、账号独立资料目录、原子写入、任务中断恢复和重复提交拦截。 |
| `core/browser.py` | 启动可见 Chrome，核对当前登录身份，按顺序操作 Studio。 |
| `core/vendor/studio_form.py` | 从 tiktok-uploader 改写的 DOM 操作，处理编辑引导、文案和可见范围检查、提交流程及人工确认。 |
| `core/studio_prompts.py` | 中英文提示分类、检查进度、严格的发布确认文本规则和临时片段过滤。 |
| `core/receipts.py` | 检查作品 ID、归属账号、新增数量、文案与时长。核对过程不上传或重发视频。 |

## 保持提交记录一致

- 发布前复核用户看到的整张清单和文件指纹。切换账号时关闭上一个专用上下文。
- 在第一次可能触发发布的点击之前写盘。此后即使窗口关闭或进程退出，也不能把不确定的任务当作普通失败自动重试。
- 成功提示需要来自平台回执，不能把文案、标题或页面跳转当成成功。若只有列表证据，需要数量恰好增加 1、出现唯一新作品 ID、账号正确、文案相符且时长误差不超过 1 秒。数量不同步时等待稳定，证据不足时留待人工核对。
- 定时任务若已匹配到唯一作品但仍在审核，先持久化 ID，再只读检查同一账号、同一作品。等待期间可中断。实际可见范围符合清单后才进入下一次间隔，超过核对次数会退回剩余任务。
- 不自动处理账号授权、版权声明、验证或平台限制。测试不能连接真实上传页。

## 弹窗与自动确认

- 批次参数 `autoConfirm` 必须是布尔值，缺省为开启。它只控制页面主发布按钮之后的常规二次确认。页面发起发布之前仍必须核对清单，不能把模型输出作为确认依据。
- 根据已知提示识别授权、检查中和账号验证。遇到陌生文本时，本地小型最近邻分类器以字符三元组做相似度匹配。相似度不足或类别接近时不显示推测，任何推测都不会触发点击。
- 自动二次确认要求 Studio 上传页、单一弹窗、明确的文案及按钮组合。排除额外按钮、输入控件、链接、警告与声明。确认前重新读取账号、编辑器和弹窗，当前视频文件控件仍可读时复核文件名与大小。若平台已移除该控件，则沿用本次已核对并上传的文件。
- 进度对象中的 `prompt` 仅用于当前工作台，切换步骤即清空。队列中的 `promptActions` 仅写固定动作类型和时间。禁止将原始弹窗、验证码、浏览器快照或登录凭证写入记录。
- 用 `python -B -m pytest -q tests/test_prompts.py` 单独检查弹窗。测试用本地 HTML 模拟 Studio，不接触用户的 Chrome 资料。

## 本机排程与分发

- `distribute` 原子校验所有视频与账号组合，展开独立任务，共用本机文件。清理时须确认已没有未完成的引用。外部状态用 `sourceId` 关联同一文件，隐藏文件指纹、真实路径和内部计划。
- `publishAt` 是本机界面转换出的 Unix 秒数。`interval` 是当前任务与本批上一条完成后间隔的秒数。0 分别代表立即和不间隔。非零值必须纳入发布核对清单，拒绝过期时间或过时的确认。
- `scheduled` 表示已确认但未启动。服务循环在队列锁内取得到期任务。文件、账号、可见范围和清单仍须复核。下一次执行不得早于上一条实际结束加间隔。执行中断、回执不明或错过 120 秒窗口均不得自动补发。`cancelPlan` 将该批次仍在等待的行退回草稿。
- `tests/test_plans.py` 使用可控时钟覆盖重启、中断、取消、文件共享、并发触发和错误范围。`tests/test_scheduled_browser.py` 从真实工作台导入两条样片，分配给两个隔离账号，关闭工作台标签页后由服务定时完成四次模拟提交，核对内容、回执和实际间隔。测试仅使用临时目录，Chrome 请求均由本机拦截。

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
