# ClipDeck · TikTok 本地发布工作台

把多条视频拖进表格，为每条选好 TikTok 账号和可见范围。核对清单后一次确认，ClipDeck 会依次操作本机 Chrome 中的 TikTok Studio。

**[下载 Mac 版（Apple 芯片）](https://github.com/HaoCheng0126/ClipDeck/releases/latest/download/ClipDeck-macos-arm64.zip)**　·　**[下载 Windows x64 版](https://github.com/HaoCheng0126/ClipDeck/releases/latest/download/ClipDeck-windows-x64.zip)**　·　[所有版本与校验值](https://github.com/HaoCheng0126/ClipDeck/releases)

运行包内置 Python 和浏览器驱动，另需安装 [Google Chrome](https://www.google.com/chrome/)。无需填写 TikTok API 密钥。网页在使用者自己的电脑上运行，GitHub 负责提供代码和下载包。

![三条示例视频分配到两个虚拟 TikTok 账号，可分别编辑文案和可见范围](docs/workspace.png)

## 第一次打开

| 电脑 | 下载并完整解压后 |
| --- | --- |
| Mac，Apple 芯片（M 系列） | 双击 `Start ClipDeck.command` |
| Windows，Intel 或 AMD 64 位 | 双击 `Start ClipDeck.cmd` |
| Intel Mac、Linux 或想看源码 | 按下方“从源码启动”操作 |

1. 浏览器会自动打开 [本机工作台](http://127.0.0.1:17963/)。请保持启动窗口开启，建议在桌面版 Chrome 中使用。
2. **先用「试用示例」走一遍。** 随包的三条短片和两个虚拟账号可以练习分配、预览、撤销和核对。演练不会上传视频或登录 TikTok，退出后恢复原工作台。
3. 退出演练，点 **「添加账号」**。在专用 Chrome 窗口登录 TikTok，识别成功后会自动返回。如果没有识别到用户名，点自己的 Profile（个人主页）。每个账号重复一次。

Mac 包已在 Apple 芯片电脑上解压并实测。Windows 包已校验文件和依赖，尚未经 Windows 实机验证。运行包没有做 Apple 公证或 Windows 发布者签名，下载后系统可能提示安全检查。请核对来源，遇到系统限制可改用源码启动。

<details>
<summary>查看首次打开的空工作台</summary>

![可拖入视频，也可先试用示例](docs/welcome.png)

</details>

## 发布一批视频

1. 拖入 MP4、MOV、M4V 或 WebM，支持多选。点击封面预览，文件名会用作初始文案。推荐使用 H.264 视频编码的 MP4。本机单条上限 4 GB，实际可发的大小和时长以账号和 Studio 为准。
2. 逐行选择账号和可见范围。批量操作只影响勾选行。**「轮流分配」** 可以选择参与的账号并预览结果。也能统一追加文案或标签，误操作时可撤销上次批量设置。
3. **「一键批量发布」** 会先打开核对清单。确认文件、文案、账号和谁能看到后，点 **「确认发布」** 才会上传。建议第一次只选一条，设置为「仅自己」。
4. 保持电脑联网、唤醒，不要手动切换账号或重复点击 Post。遇到需要本人决定的提示，点 **「查看 Chrome」**。停止批次会阻止后续任务，已经发给平台的请求无法撤回。
5. 在 **「发布记录」** 搜索视频、文案或账号。若识别到作品链接，可以查看作品、复制链接或刷新可见范围。处理完任务后在启动窗口按 Ctrl+C 退出。关闭网页不会停止本机服务。

![确认清单逐行列出视频、文案、账号和可见范围](docs/review.png)

## 卡住时怎么办

| 看到的情况 | 建议操作 |
| --- | --- |
| 登录、滑块、安全验证或授权 | 在专用 Chrome 窗口由本人完成。程序不会替你同意授权或处理验证码。 |
| Ready to post? | 阅读关于人脸和声音信息的提示，自行选择。Continue 表示同意，可能直接发布。之后请勿再次点 Post。 |
| 编辑引导挡住界面 | 程序会识别已知的剪辑新功能引导。其他弹窗请按工作台提示自行处理。 |
| 检查中 | 等待音乐或内容检查结束。需要额外披露时请直接使用 Studio。 |
| 失败 | 程序未进入发布点击步骤。按行内提示修复再选这条重试。若曾手动点过发布，请先查 Studio。 |
| **待核对** | 可能已提交，后续批次暂停。若有「查找回执」，它只比对作品列表。无法确定时打开 Studio 查看，包括审核中的作品。确认未提交后才退回队列。 |
| 已提交或审核中 | 已收到提交回执或经人工核实，最终可见范围仍以 Studio 为准。 |
| 账号不符或可见范围异常 | 程序会提示并暂停相关批次。请先到 Studio 核对账号和作品设置。 |
| 启动后显示已在运行 | 直接使用已有的网页。若使用过旧的 ClipDeck Mac 应用，请先退出旧版，避免同时使用同一份资料。 |

## 本地数据与边界

- 服务只监听 `127.0.0.1`。登录在 TikTok 的网页中完成，每个账号使用单独的 Chrome 资料目录。操作账号、查询作品和发布时会访问 TikTok。请勿将本机服务暴露到公网。
- 导入会在本机存一份工作副本，移除任务或确认提交后释放副本。原始文件不变。待核对的任务会保留副本，发布记录保留文案、缩略图、文件指纹和必要的作品标识，以便核对和防止重复提交。
- Mac 数据位于 `~/Library/Application Support/ClipDeck/`，Windows 位于 `%LOCALAPPDATA%\ClipDeck\`，Linux 默认位于 `~/.local/share/ClipDeck/`。请只分享原始发布包，切勿分享这些目录。移除登录资料会清理该账号的专用浏览器目录，保留历史记录。
- 本工具使用浏览器自动化，未接入 TikTok Content Posting API。网页、平台规则、地区、验证及账号权限变化可能影响可用性。仅用于有权管理的账号和内容，使用前请核对适用的平台规则。遇到限制请停止并在官方页面处理。
- 只支持立即发布，评论等设置沿用 Studio 当前选项。需要 AI 或商业内容声明、商品、音乐、封面等额外设置的作品请直接在 TikTok Studio 发布。

## 从源码启动

下载仓库的 **Code → Download ZIP** 后完整解压，或克隆仓库。在已安装 Python 3.11–3.15 和 Chrome 的电脑上，双击对应启动文件，或在仓库目录运行以下命令。首次启动会在目录内创建独立 Python 环境，联网下载并校验依赖。之后可以直接复用。

```bash
# macOS / Linux
python3 run.py

# Windows
py -3 run.py
```

双击 `web/index.html` 可以离线演练。连接真实账号和发布需要通过启动文件运行本机服务。GitHub 仓库页面本身不会操作你的浏览器。

若默认端口被占用，可运行 `python3 run.py --port 17965`。只想验证安装可运行 `python3 run.py --self-test`，会用临时目录和示例视频测试网页、Chrome 及导入流程，不访问 TikTok。

[开发、测试与构建](docs/development.md) · [开源复用和第三方许可](THIRD_PARTY.md)
