# 自由编程协会官网 · 公开演示版

本项目提供官网前端、会员中心、管理端、Python 服务和 Rust 网关的可运行示例。页面中的成员、班级、档案、竞赛及配图仅作演示。公开版使用独立的提交历史和示例管理员名称，不连接实际站点。

欢迎查看、下载、Fork，并通过 Issues 反馈问题。请勿在反馈中附上真实姓名、学号、验证码、密码、密钥或含个人信息的截图。本仓库不接收合并请求。

## 本机体验

使用 Python 3.11 或更新版本。前端已经构建好。请在仓库根目录运行以下命令。

~~~sh
python -B -X utf8 preview.py --port 8765
~~~

打开 http://127.0.0.1:8765/login.html?mode=register ，填写演示用户名、两次密码和 demo@example.test，点击「发送验证码」后在页面的模拟邮件中查看验证码。小由默认离线。请勿将模拟服务转发至公网。

如需体验后台，先停止预览，执行下方命令并按提示设置本地密码，再启动预览。

~~~sh
python -B -X utf8 preview.py --create-admin demo001
~~~

## 构建与验证

在候选目录执行。请先激活 Python 3.11 或更新版本的虚拟环境。此候选已用 Node.js 24.22.3 和 Rust 1.100.1 构建。Windows 的 MSVC 工具链需使用 Visual Studio Developer PowerShell。

```powershell
npm ci
npm run build
node --test tests/check_feeds.js
python -B -X utf8 tests/check_privacy.py
python -m pip install -r requirements.txt
cargo build --release --locked --manifest-path gateway/Cargo.toml
python -B -X utf8 tests/check_site.py
python -B -X utf8 tests/check_registration.py
python -B -X utf8 tests/check_account_admin.py
python -B -X utf8 tests/check_xiaoyou.py
python -B -X utf8 tests/check_preview.py
python -B -X utf8 tests/check_release.py gateway/target/release/association-gateway.exe
```

设置了 `CARGO_TARGET_DIR` 时，请把测试命令中的可执行文件换成该目录下的实际路径。测试在候选目录旁生成临时数据库并使用独立回环端口，完成后清理。修改前端模块后请运行 `npm run build`，将 `site-build/portal.js` 和 `site-build/community.js` 一起发布。

根路径直接返回登录页或当前用户的个人中心。服务端为模板引用的公开脚本、样式和标志添加内容摘要，匹配的版本可长期缓存。代理应保留上游的 `Cache-Control`，页面、接口、会员图片和附件继续使用 `no-store`。首页航拍图由浏览器按需选择 960、1440、1920 或 2560 像素宽的 WebP，4096 像素原图保留在素材目录。

首页由共享的 `script.js` 显示周年和节日提示。登录页与会员精选使用 `site-build/community.js`，会员中心与管理端使用 `site-build/portal.js`。更新时一同部署模板、共享脚本和两个构建文件。后端的 `image_metadata.py` 按批读取配图编号和文件名，实际图片仍通过原有的鉴权接口获取。

## 注册验证

注册分两步。先输入用户名、密码和确认密码，再填写邮箱并验证。请求验证码时只提交用户名和邮箱，验证成功后才创建会员并登录。原有账号仍用用户名和密码登录。

独立的 `preview.py` 仅监听本机。打开 `/login.html?mode=register`，可用 `demo@example.test` 测试。点击「发送验证码」后，模拟邮件显示在验证码栏下方。即使本机设置了发信凭据，预览也不会外发邮件。请勿将这个模拟服务转发到公网。正式服务不会把验证码返回给浏览器。

正式注册仅使用阿里云邮件推送（DirectMail）。先按[阿里云发信域名指南](https://help.aliyun.com/zh/direct-mail/user-guide/how-to-configure-sending-domain-names)验证域名，再[新建触发邮件类型的发信地址并设置 SMTP 密码](https://help.aliyun.com/zh/direct-mail/user-guide/setup-sender-addresses/)。在服务端配置以下环境变量，重启 FastAPI 服务后生效。使用进程的密钥管理工具注入凭据，勿写入页面或版本库。

| 用途 | 配置 |
| --- | --- |
| 开启注册 | `ASSOCIATION_REGISTRATION_OPEN=1`，并将 `ASSOCIATION_VERIFICATION_SECRET` 设置为独立的随机密钥，至少 32 字节，各进程使用相同值 |
| 发信账号 | `ASSOCIATION_SMTP_USER` 填完整发信地址，`ASSOCIATION_SMTP_PASSWORD` 填该地址的 SMTP 密码。发件人默认与账号相同，已有的 `ASSOCIATION_SMTP_FROM` 如保留也应一致 |
| 服务地域 | `ASSOCIATION_SMTP_HOST` 默认使用杭州 `smtpdm.aliyun.com`，其他地域需填写对应的[阿里云 SMTP 服务地址](https://help.aliyun.com/zh/direct-mail/smtp-endpoints)。使用隐式 TLS，端口固定为 465，无需另设 `ASSOCIATION_SMTP_PORT` |

自助注册默认关闭。缺少验证密钥、发信地址或 SMTP 密码时，注册入口保持关闭，已有账号可继续登录。验证码为 6 位数字，5 分钟内有效，最多尝试 5 次。每个收件地址 60 秒后可以重发，每小时最多 5 次。发送和注册共用网关的注册频率限制。注册库只保存校验摘要和限流信息，邮箱不写入会员资料。`tests/check_registration.py` 使用模拟 SMTP 验证发信设置和注册逻辑，不会外发邮件。

## 小由文字问答

登录后打开 /index.html#xiaoyou，或点击各栏目右下角的「问问小由」。点击头像右侧箭头可收至右边缘，点击「小由」展开，浏览器会记住收起状态。普通咨询分给 Qwen，代码和算法问题分给 DeepSeek。默认使用离线示例，不需要密钥。输入“最近有哪些比赛可以报名”查看站内报名数据，再输入“用 Python 写二分查找”和“那它的复杂度呢”检查切换和追问。按 Shift + Enter 可在输入框内换行。

真实请求需要给启动 Python 服务的进程提供以下环境变量，重启该服务后生效。通过本机密钥管理工具注入密钥，避免写入代码、网页、启动参数或版本库。

| 变量 | 用途 |
| --- | --- |
| XIAOYOU_MODE | 默认 offline。仅 online 开启可产生费用的真实请求 |
| DASHSCOPE_API_KEY | 阿里云百炼北京地域，使用 qwen-flash |
| DASHSCOPE_WORKSPACE_ID | 可选的北京业务空间 ID，留空使用百炼共享域名 |
| DEEPSEEK_API_KEY | DeepSeek 官方接口，使用 deepseek-flash |

在线模式只发送当前问题、最近三轮对话的限长文本和本轮选中的官网参考资料。历史记录只保留在当前页面内，点击「重新提问」可清空。请勿提交个人隐私或密钥。每个进程允许同时发起四个模型请求，每个账户每分钟最多十二次。缺密钥、超时或接口异常时显示本地回答和原因，不自动转发至另一个供应商。

离线联调脚本 tests/check_xiaoyou.py 使用两个独立回环服务和测试凭据验证请求与响应格式。它无法验证真实供应商的密钥、余额或生成质量。
