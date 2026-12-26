# 自由编程协会官网 · 公开演示版

本项目提供官网前端、会员中心、管理端、Python 服务和 Rust 网关的可运行示例。页面中的成员、班级、档案、竞赛及配图仅作演示。公开版使用独立的提交历史和示例管理员名称，不连接实际站点。

欢迎查看、下载、Fork，并通过 Issues 反馈问题。请勿在反馈中附上真实姓名、学号、验证码、密码、密钥或含个人信息的截图。本仓库不接收合并请求。

## 中文版本说明

### 【重大优化】注册验证码重发保护、批次提示与脱敏排查

- **改动**　重发成功后新码才会替换旧码。使用邮件注册时，可核对页面和邮件标题中的批次。本机模拟收信仍在页面显示验证码。
- **影响**　重发失败不会延长旧码的有效期或重置剩余尝试次数。验证码有效期为 5 分钟，最多尝试 5 次，重发间隔为 60 秒。遇到验码错误时，可用随机排查号查询原因，无需提供邮箱和验证码。
- **验证**　沿用 14 项隔离检查及前端模拟结果，覆盖注册、权限、加密备份还原、批次、重发、改名和过期提示。未向真实邮箱发信，未重跑全站测试。
- **升级与回退**　先备份演示数据，配套更新前后端并重启服务。启动时会补充 `active_at` 列，保留旧码的发信时间。回退时换回配套版本并重启，保留该列、演示数据及已启用的发信额度账本。遇到验证码不匹配时可重新获取。

### 早期版本

- [2026122512 · 邮箱验证后进入会员社区](https://github.com/FrorstSerein/free-programming-association-website-public/tree/2026122512)　演示账号验证邮箱后即可登录，旧版待审核账号保留原状态。
- [2026122017 · 会员审核与隐私保护](https://github.com/FrorstSerein/free-programming-association-website-public/tree/2026122017)　加入登录限流、安全记录、附件检查和恢复后的会话清理。此版本注册后需审核。
- [2026122014 · 首页练习、管理端检索与加密存储](https://github.com/FrorstSerein/free-programming-association-website-public/releases/tag/2026122014)　增加 12 种互动练习，管理端支持跨页搜索。首次使用新版建议新建演示数据。
- [2026121411 · 首个公开演示版](https://github.com/FrorstSerein/free-programming-association-website-public/releases/tag/2026121411)　体验官网栏目、会员中心和管理端，使用示例资料与合成配图。

## 本机体验

前端已经构建好。使用 Python 3.11 或更新版本，在独立虚拟环境内安装依赖。Windows 预览会使用当前账号保护本机数据库密钥。其他平台请在首次运行前通过本机密钥管理工具提供独立随机的 32 字节数据库密钥，以 64 位十六进制字符串注入 `ASSOCIATION_DB_KEY`。后续启动保持相同的密钥。也可以使用下文的 Docker Compose 本地环境。

~~~sh
python -m pip install -r requirements.txt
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
npm run check:build
node --test tests/check_feeds.js tests/check_discoveries.js tests/check_transport.js
python -B -X utf8 tests/check_privacy.py
python -m pip install -r requirements.txt
cargo build --release --locked --manifest-path gateway/Cargo.toml
python -B -X utf8 tests/check_site.py
python -B -X utf8 tests/check_registration.py
python -B -X utf8 tests/check_account_admin.py
python -B -X utf8 tests/check_training.py
python -B -X utf8 tests/check_xiaoyou.py
python -B -X utf8 tests/check_secure_storage.py
python -B -X utf8 tests/check_attachments.py
$env:TEST_GATEWAY = (Resolve-Path gateway\target\release\association-gateway.exe).Path
$env:TEST_CADDY = (Get-Command caddy).Source
python -B -X utf8 tests/check_streaming.py
python -B -X utf8 tests/check_preview.py
python -B -X utf8 tests/check_release.py gateway/target/release/association-gateway.exe
```

设置了 `CARGO_TARGET_DIR` 时，请把测试命令中的可执行文件换成该目录下的实际路径。测试在候选目录旁生成临时数据库并使用独立回环端口，完成后清理。修改前端模块后运行 `npm run build`。共享样式源码在 `frontend/styles/`，轮播、练习和相册分别维护在 `frontend/carousel.js`、`frontend/practice.js` 和 `photo-dialog.js`。登录场景的粒子交互和水面投影分在 `login-effects.js` 与 `login-water.js`。请一并检查和提交 `styles.css`、`home.js`、`site-build/portal.js`、`site-build/community.js` 四个构建产物。构建在内存中完成，每个文件写好后再替换，避免预览短暂缺文件。`npm run check:build` 只验证内容，不覆盖文件。Docker 的 API 镜像在独立 Node 构建阶段进行同样的检查。基础镜像通过标签和清单摘要固定，升级时从官方仓库核对新摘要，复测后一起更新。

根路径直接返回登录页或当前用户的个人中心。服务端为模板引用的公开脚本、样式和标志添加内容摘要，匹配的版本可长期缓存。代理应保留上游的 `Cache-Control`，页面、接口、会员图片和附件继续使用 `no-store`。首页航拍图由浏览器按需选择 960、1440、1920 或 2560 像素宽的 WebP，4096 像素原图保留在素材目录。

首页由共享的 `script.js` 显示周年和节日提示。登录页与会员精选使用 `site-build/community.js`，会员中心与管理端使用 `site-build/portal.js`。更新时一同部署模板、共享脚本和两个构建文件。后端的 `image_metadata.py` 按批读取配图编号和文件名，实际图片仍通过原有的鉴权接口获取。

## 隐藏交互验收

彩蛋仅在主动操作后出现。网站不展示收集入口、解锁进度或操作清单。登录页到实验台的联动只在当前标签页保留短时、一次性的状态，无需账号标识或持久化记录。终端只接受预设指令，不执行系统命令。星空、粒子和代码雨在用户触发后加载。

终端用同一队列逐字显示启动信息、命令和回复。清屏或关闭会取消待输出的内容。简介摘要取自“协会概况”，更新培养人数和奖项统计时同步核对摘要。贪吃蛇在浏览器本地运行，最高分仅写入当前浏览器。切到后台时自动暂停。

回归时检查正常轮播、个人中心、普通实验任务和 404 页面不会自动进入特殊模式。键盘序列需要连续输入，切换焦点、使用输入法或打开对话框时中断。另需验证手机横竖屏、减少动态效果、禁用存储、连续发送命令及游戏退出后恢复终端的情况。

## 本轮安全升级

- 正式服务默认关闭自助注册。开启后，任何能接收验证码的邮箱都可以注册普通会员，直接访问会员名录、社区和会员附件。管理端仍仅限管理员。
- 网关的 IP 限制与账号失败次数分别计数。同一账号 10 分钟内连续失败 5 次后暂停尝试 60 秒，成功登录清掉失败记录。已有会话不会因密码输错而失效。
- 管理端「账号管理 → 安全记录」显示最近 50 条。加密库中只记录时间、操作类型和数字编号，最多 5,000 条，按 90 天窗口查询并在写入时清理。共用账号的记录只能归属到账号，不能据此识别具体操作人。永久删除前需复核用户名和关联发布数量。
- 资料包最多 512 项。压缩包检查路径、文件类型、嵌套及展开总量，解压内容上限 48 MiB。新上传的图片按真实格式解码、纠正方向、去除元数据并重新编码，单图最多 120 帧、累计 2,400 万像素。单批最多 32 张。历史原图不批量改写。每账号会员附件合计上限 256 MiB，隐藏内容仍占用额度。结构检查无法代替恶意软件检测。
- Windows 部署使用专用目录，限制源码、数据、凭据和备份的访问权限，仅保留当前操作账户、必要服务账户、系统和管理员。新建本机 Compose 密钥目录时会显式设置权限。只对回环地址允许 HTTP，正式入口使用 HTTPS，Caddy 示例启用一年 HSTS，使用前确认域名长期支持 HTTPS。
- 演示版的推送钩子拒绝删除引用、非快进更新和改写旧标签，并保护演示版主分支。钩子只在启用它的本地克隆中生效。各分支推送会触发 GitHub Actions 的只读回归，覆盖脱敏、依赖告警、构建、离线测试、网关编译与容器配置。先用 `python -B -X utf8 tests/check_hardening.py` 在隔离环境验证。

## 注册验证

注册分两步。先输入用户名、密码和确认密码，再填写邮箱并验证。请求验证码时只提交用户名和邮箱，验证成功后自动创建普通会员并登录，无需管理员审核。自助注册使用 8–128 个字符的密码，原账号仍按原密码登录。升级前已有的待审核记录仍可在「账号管理」中处理，原有禁登和拉黑设置保持有效。

独立的 `preview.py` 仅监听本机。打开 `/login.html?mode=register`，可用 `demo@example.test` 测试。点击「发送验证码」后，模拟邮件显示在验证码栏下方。即使本机设置了发信凭据，预览也不会外发邮件。请勿将这个模拟服务转发到公网。正式服务不会把验证码返回给浏览器。

正式注册仅使用阿里云邮件推送（DirectMail）。先按[阿里云发信域名指南](https://help.aliyun.com/zh/direct-mail/user-guide/how-to-configure-sending-domain-names)验证域名，再[新建触发邮件类型的发信地址并设置 SMTP 密码](https://help.aliyun.com/zh/direct-mail/user-guide/setup-sender-addresses/)。在服务端配置以下环境变量，重启 FastAPI 服务后生效。使用进程的密钥管理工具注入凭据，勿写入页面或版本库。

| 用途 | 配置 |
| --- | --- |
| 开启注册 | `ASSOCIATION_REGISTRATION_OPEN=1`，并将 `ASSOCIATION_VERIFICATION_SECRET` 设置为独立的随机密钥，至少 32 字节，各进程使用相同值 |
| 发信账号 | `ASSOCIATION_SMTP_USER` 填完整发信地址，`ASSOCIATION_SMTP_PASSWORD` 填该地址的 SMTP 密码。发件人默认与账号相同，已有的 `ASSOCIATION_SMTP_FROM` 如保留也应一致 |
| 服务地域 | `ASSOCIATION_SMTP_HOST` 默认使用杭州 `smtpdm.aliyun.com`，其他地域需填写对应的[阿里云 SMTP 服务地址](https://help.aliyun.com/zh/direct-mail/smtp-endpoints)。使用隐式 TLS，端口固定为 465，无需另设 `ASSOCIATION_SMTP_PORT` |
| 限制外连的 Linux 服务 | 可选的 `ASSOCIATION_SMTP_SOCKET` 指定仅供网站服务使用的 Unix 套接字绝对路径。由 systemd-socket-proxyd 将字节流转发到同地域的阿里云 SMTP 主机 465 端口，网站仍校验证书和原始主机名。通道失效时停止发送，不回退到公网直连 |

仅使用免费额度的 systemd 部署通过 `LoadCredential` 提供名为 `free-smtp` 的发信密码，不设置 `ASSOCIATION_SMTP_PASSWORD`。将 `ASSOCIATION_SMTP_FREE_LEDGER` 指向服务可写的独立 SQLite 文件绝对路径。只有确认主账号免费额度全额可用且专供本站时，才首次建表 `CREATE TABLE dispatches (reserved_at INTEGER NOT NULL)`。后续部署和恢复均保留此文件，不能随业务库回退或清空。仅记录发送尝试的时间，每 24 小时另加 5 分钟缓冲最多 200 次，累计 2000 次，发送失败也占用一次。账本不可读写时停发。阿里云按主账号共享[免费额度](https://help.aliyun.com/zh/direct-mail/billing-methods)，本站无法统计其他渠道的用量。

自助注册默认关闭。缺少验证密钥、发信地址或 SMTP 密码时，注册入口保持关闭，已有账号可继续登录。验证码为 6 位数字，5 分钟内有效，最多尝试 5 次。每个收件地址 60 秒后可以重发，每小时最多 5 次。发送和注册共用网关的注册频率限制。注册库只保存校验摘要和限流信息，邮箱不写入会员资料。`tests/check_registration.py` 使用模拟 SMTP 验证发信设置和注册逻辑，不会外发邮件。

注册页显示邮件批次，收件时请核对邮件标题中的相同标记，避免使用延迟送达的旧邮件。成功重发后只接受新码。重发失败时，原验证码的有效期和剩余次数保持不变。改过用户名后，需恢复发信时的用户名或重新发信。旧页面仍可提交有效的验证码，缺少当次发信标识时只显示通用错误。

排查验码失败时，请用户只提供排查号和大致时间。用排查号在 API 服务日志中查找 `registration_verification`，无需收集邮箱、密码、验证码或完整截图。`mismatch` 表示数字不符，`expired` 表示过期，`exhausted` 表示次数耗尽，`used` 表示已使用，`missing` 表示没有已激活的记录，`delivery_changed` 表示当前页面与发信记录不匹配。`delivery_failed` 和 `delivery_timeout` 分别表示投递失败和超时，`superseded` 表示已有更新请求，`quota_limit` 和 `quota_unavailable` 分别表示免费额度用尽和账本不可用。日志只含随机排查号、固定原因和可选的 SMTP 数字状态。

## 数据保护与迁移

先在网站使用的 Python 环境安装 `requirements.txt`。Windows 本地预览创建新库时自动生成 32 字节随机根密钥，使用当前 Windows 用户的 DPAPI 保护后保存到数据库旁的 `association.sqlite3.dpapi`。外部托管或非 Windows 服务通过密钥管理器提供 `ASSOCIATION_DB_KEY`，值为独立随机 32 字节的 64 位十六进制表示。该变量优先于 DPAPI，各工作进程、维护命令和重启必须使用相同的根密钥。测试库使用独立测试密钥。不要将根密钥写入 Git、命令行或日志。

SQLCipher 保护数据库页和 WAL 中的数据页。用不同用途标记分别从根密钥派生数据库、字段加密和检索密钥。官网用户名和 VJudge 账号通过 AES-256-GCM 加密，通过 HMAC-SHA256 索引匹配。登录后按权限解密展示。新密码用 Argon2id 单向处理，每个账号使用独立的 16 字节随机盐，参数为 64 MiB、3 次迭代、1 路并行。旧密码验证仍支持原有 PBKDF2，成功登录后自动升级。邮件验证码与会话令牌保留原有摘要机制。

迁移旧库前先停止所有读写进程，确认数据目录和备份位置。以下命令会创建新的专用备份目录，目录须尚不存在。

```powershell
python -B -X utf8 migrate_database.py --data-dir <原数据库目录> --backup <新备份目录>
```

迁移会导出加密副本、保留加密的升级前备份，执行数据库完整性、外键与逐行比对，包括附件和解密后的账号。校验通过才替换原文件。失败时保留原库与已生成的备份，排查原因后再启动。加密库密钥缺失或错误会拒绝打开。早期未加密的副本和备份需要另外保管。

**重装系统或更换 Windows 账户前，先在密钥工具中导出恢复文件。** 用单独的强口令保护，恢复文件、口令和数据库备份分开保管。恢复文件只包含加密后的数据库根密钥，不含数据库内容或 API Key。停服后备份完整数据库文件及仍存在的 WAL 等配套文件。换机时还原数据库文件，通过工具指定同一目录，点击「恢复密钥」。口令及数据库完整性校验通过后才会为当前用户生成新的 DPAPI 密钥文件。外部管理的根密钥由服务器密钥管理器负责备份与恢复。

### 加密快照与恢复演练

`backup_database.py` 使用 SQLCipher 的在线备份接口，把同一读取快照中的已提交内容写到独立的加密库。完成时检查数据库页、结构和外键，并写入密钥派生的校验值 `snapshot.hmac`。该校验文件与加密库一起保存。备份目标和恢复目标都须是仓库外的新目录，工具拒绝覆盖已有数据。将目标放在仅限本人或服务账号访问的存储中。

```powershell
python -B -X utf8 backup_database.py backup <现有数据目录> <新备份目录>
python -B -X utf8 backup_database.py restore <备份目录> <新演练目录> --recovery <另行保管的恢复文件>
```

Windows 预览请先用密钥工具导出恢复文件，恢复时在终端输入口令。使用外部数据库密钥的服务在备份和还原时注入同一密钥，省略 `--recovery`。Docker 版的工具位于 API 镜像，源目录为 `/data`。备份和还原目标都应位于独立的可写持久卷中，容器根目录只读。快照不含数据库根密钥、模型密钥和证书。恢复后在隔离环境验证账号登录、附件、练习和成就。还原工具校验备份校验值后仅在新副本清除旧登录会话、注册验证码和临时写入记录，然后再次检查完整性。恢复后所有用户重新登录。演练时保持发信和模型调用关闭，不要把演练副本直接切到线上。

## 小由文字问答

在线时可切换「仅离线」，切换会清空用于下一次请求的对话上下文。检测到明显的密码、令牌或验证码时该问题仅在本站回答。外发前遮盖常见邮箱、手机号、身份证号及标注的学号等字段，过滤可能含凭据的历史轮次。自动识别有局限，请勿输入个人资料或密钥。

按北京时间自然日计算调用尝试，默认每账号 100 次、全站 2,000 次，分别用 `XIAOYOU_DAILY_ACCOUNT_LIMIT` 和 `XIAOYOU_DAILY_SITE_LIMIT` 覆盖。设为 0 会停止在线调用。切换供应商也计次，额度耗尽时改为离线。计数只保存日期、数字账号编号和次数，不存问题与回复。另行在供应商设置费用上限。

网页通过带登录 Cookie 的同源 POST 请求 `/api/guide/chat`，请求头为 `Accept: text/event-stream`。小由从模型服务接收增量文本，按 SSE 事件返回。先发 `start` 标明回答来源，再发 `delta` 文本片段，最后发 `done`。中途断线会保留已显示文字并标记中断，未完成的回答不计入下次追问。生成中可以点「停止生成」，收起对话也会中止浏览器请求。离线回答通过同一接口分段展示。减少动态效果时按收到的片段更新。未请求事件流的客户端仍使用原 JSON 格式。

登录后打开 `/index.html#xiaoyou`，或点击各栏目右下角的「问问小由」。点击头像右侧箭头可收至右边缘，点击「小由」展开，浏览器会记住收起状态。按 Shift + Enter 可在输入框内换行。

Windows 上使用独立桌面工具，或在网站 Python 环境中运行 `python -B key_manager.py`。默认管理本机预览的 `.preview-data`，可加 `--data-dir <数据库目录>`。打包程序使用旁边的 `website.txt` 定位数据目录。工具中先确认「数据位置」，再填写任意一家或两家的 API Key，点击「加密保存」。留空会保留原值，点击「移除」并保存才删除。可手动「检测连接」查询模型列表，未发起对话请求，也无法证明余额或模型生成正常。**有密钥时，实际提问可能产生费用。**

密钥文件 `xiaoyou.vault` 内层为 AES-256-GCM，使用独立随机密钥和新随机数。内层密钥放在 Windows 凭据管理器。外层由当前用户的 DPAPI 再加密。启动时校验，每次查询状态和提问时自动读取。不向网页返回任何密钥。两层保护依赖同一 Windows 账户，无法防止该账户下已获权限的恶意进程。换机后请重新填写 API Key。

读取顺序为强制离线、本机密钥文件、环境变量。已保存的空配置也会覆盖环境变量。文件损坏时小由保持离线，保留原文件。仅当不存在本机密钥文件时才使用下表中的服务进程密钥。服务器应通过专用密钥管理器注入环境变量，修改后重启。不要把密钥放在代码、网页、启动参数或版本库中。

| 变量 | 用途 |
| --- | --- |
| XIAOYOU_MODE | 可省略，默认 `auto`。旧值 `online` 等同于 `auto`。设为 `offline` 可强制离线，无法识别的值也会保持离线 |
| DASHSCOPE_API_KEY | 阿里云百炼北京地域，使用 qwen-flash |
| DASHSCOPE_WORKSPACE_ID | 可选的北京业务空间 ID，留空使用百炼共享域名 |
| DEEPSEEK_API_KEY | DeepSeek 官方接口，使用 deepseek-flash |

- 两家都有密钥时，服务器根据问题内容和最近的追问在本地判断难度。日常咨询、简短概念解释优先使用 Qwen，复杂分析、方案设计、代码实现与调试优先使用 DeepSeek。正常情况下每题只请求一家。可用“Python 是什么”“用 Python 写二分查找”和“那它的复杂度呢”检查切换和追问。
- 只有一家有密钥时，简单和复杂问题都由它回答。没有密钥时直接使用站内资料和本地编程示例。
- 服务商明确返回额度用完、预算耗尽或余额不足时，小由会标明是哪一家。另一家可用时，同一问题会转给它回答。没有可用模型时，仍返回离线回答。当前进程会暂停使用该密钥 5 分钟，期满后由下一次适合它的问题触发重试。查看状态不会请求模型，也不会查询余额。
- 普通限流、验证失败、超时或其他异常只对本次提问显示原因和离线回答。每个进程允许同时发起四个模型请求，每个账户每分钟最多十二次，切换时的第二次请求也计入限制。

在线请求只发送当前问题、最近三轮对话的限长文本和本轮选中的官网参考资料。切换模型时会向接手的服务商发送相同内容。页面只在本次对话中保留历史，点击「重新提问」可清空。请勿提交个人隐私或密钥。

离线联调脚本 tests/check_xiaoyou.py 使用两个独立回环服务和测试凭据验证请求与响应格式。它无法验证真实供应商的密钥、余额或生成质量。

## 本机 Docker Compose 验收

使用 Linux 容器模式和新版 Docker Compose。先按“构建与验证”生成 `site-build`。以下配置只供本机体验，入口仅绑定 `127.0.0.1:8443`。容器使用独立的数据库卷、证书卷和密钥目录，不读取宿主机的 `.preview-data` 或 Windows 凭据。端口 8443 与下方原生 HTTPS 验收二选一。

```powershell
$env:ASSOCIATION_SECRET_DIR = Join-Path $HOME '.association-local-secrets'
# 仅在首次创建全新测试环境时执行下一行
python -B ops/local_stack.py init
docker compose config --quiet
docker compose up --build --detach --wait
python -B ops/local_stack.py status
docker compose exec api python -B preview.py --data-dir /data --create-member demo_member
```

访问 `https://localhost:8443`。Caddy 使用容器内独立的本地 CA。可执行 `docker compose cp edge:/data/caddy/pki/authorities/local/root.crt ./local-root.crt` 导出公钥证书，再用 `curl.exe --cacert ./local-root.crt https://localhost:8443/health/ready` 校验。保管好证书卷中的私钥。默认关闭自助注册，测试账号通过上一条命令交互创建。使用 `docker compose down` 停止，保留命名卷；请勿加删除卷的参数。

密钥目录放在仓库外，仅授权当前用户。容器只读挂载 `database`、`qwen`、`deepseek` 三个文件。首次初始化生成独立数据库密钥，模型文件默认为空，保持离线。妥善备份数据库密钥及对应数据库卷。已有卷时不要生成新密钥覆盖旧密钥。若要联调真实模型，在本机安全编辑对应文件后重建 API 容器，避免把密钥写入命令行、构建参数、镜像或日志。采用外部密钥时，`ASSOCIATION_DB_KEY_FILE`、`DASHSCOPE_API_KEY_FILE`、`DEEPSEEK_API_KEY_FILE` 与各自的直接值不能同时配置。

容器使用 Caddy → Rust → FastAPI。只有 Caddy 发布本机端口。网关仅在显式 Compose 模式下接受固定私网代理，后端地址固定为 `api:8870`。若默认的 172.30.84.0/24 网段冲突，可设置 `ASSOCIATION_EDGE_NET` 为其他空闲私网的前三段。原生模式仍只允许回环地址。

### 故障恢复和请求重试

- `/health/live` 检查进程响应，`/health/ready` 实际检查加密数据库能否读取。容器异常退出后按重启策略恢复。单机故障仍需要主机恢复或备用机。
- 运行 `python -B ops/local_stack.py watch` 在本机终端报告状态变化。加 `--recover` 会重启连续健康检查失败的运行中服务，每个服务至少间隔五分钟。监控命令退出后不再主动恢复卡死的进程。未配置对外消息通知。
- 通用请求对查询及有请求编号保护的写入最多自动重试一次。帖子、资料、活动与荣誉、赛事发布和练习作答通过 `Idempotency-Key` 在同一个写事务中保存结果，15 分钟内同账号、同接口、同编号的同一请求只执行一次。相同编号对应不同内容会被拒绝。手动重新发布属于新操作。登录、验证码、账号管理与 AI 请求不自动重发。
- 对话流只转发回答正文，不转发服务商返回的思考内容、密钥或原始错误。原生及容器 HTTPS 路径都避免缓存事件流。测试脚本使用隔离测试账号与本机模拟模型，设置上方两个测试程序路径后还会验证 HTTPS 首段转发。
