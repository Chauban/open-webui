# 部署工具与服务器配置

本目录从外层工作区迁入仓库，所有本地命令均从仓库根目录运行。仅在明确的部署任务中使用；日常功能开发使用根目录的两个 `start_*.bat`。

| 位置                            | 用途                                                |
| ------------------------------- | --------------------------------------------------- |
| `deploy.sh`                     | 本地入口：同步 Git、检查目标版本、触发服务器部署    |
| `remote.sh`                     | 安装到服务器 `/opt/rightwrite/deploy.sh` 的部署脚本 |
| [server/](server/README.md)     | 服务器脚本、systemd 单元和 Nginx 配置副本           |
| [实例记录](#实例记录与相关资料) | 现网与哈工深部署流程                                |

## 生产实例慢查询日志

2026-12-09 已在南科大和哈工深的 PostgreSQL 16 业务库 `rightwrite` 设置数据库级默认值 `log_min_duration_statement = '1s'` 和 `log_parameter_max_length = 0`。新连接生效，应用连接池随本次部署重建。两台分别用新连接执行不含业务数据的 1.05 秒探针，均在 `/var/log/postgresql/postgresql-16-main.log` 找到对应的 duration 记录。常规语句日志省略绑定参数，SQL 中的字面量仍可能出现。

同日两个实例均在完成部署前备份后上线批改队列修复 `8615b3fe6`，服务健康检查通过，公网首页返回 200，公网 `/_app/version.json` 均与部署提交一致。

核查时连接业务库执行 `SHOW log_min_duration_statement` 和 `SHOW log_parameter_max_length`。数据库级默认值只适用于连接到该库的会话；在默认的 postgres 库执行 SHOW 会看到不同配置。查询耗时从数据库收到语句开始计算，应用获取连接所花的时间需对照服务日志。回退这次配置可分别执行 `ALTER DATABASE rightwrite RESET log_min_duration_statement` 和 `ALTER DATABASE rightwrite RESET log_parameter_max_length`，新连接恢复继承上层设置。

## 本地入口

Windows 使用 **Git Bash**，不要使用系统的 WSL `bash.exe`。Linux/macOS 使用 Bash。从克隆仓库的根目录执行：

```bash
bash deploy/deploy.sh
bash deploy/deploy.sh --target hitsz
```

脚本先处理本地 `main` 与 `origin/main` 的同步，再检查服务器版本，随后可能备份、停止服务、运行迁移和构建。执行前必须确认本次任务授权部署到指定实例；`--no-deploy` 仍可能合并和推送 Git，不能用它作只读检查。

`--truncate` 涉及清表，只有当前任务明确授权且备份、迁移要求已核对后才能使用。脚本注释、旧文档和历史测试记录不能替代本次操作授权。

参数说明见 `deploy.sh` 开头注释。入口按脚本位置定位本仓库和同目录 `remote.sh`，不依赖外层 `right-write/` 或其目录名称。

## 部署期间的升级维护页

[maintenance.html](maintenance.html) 是独立维护页，内嵌样式、品牌标识和插画，不依赖应用、网络字体或 JavaScript。本地可直接用浏览器打开预览；「重新访问网站」指向当前站点首页，需在 HTTP 站点环境验证。

页面遵守 [RightWrite VI](../docs/brand/README.md)：墨蓝、珊瑚、纸色、宋体标题和正式转曲字标。Logo、主标志及 favicon 从 `static/brand/rightwrite/svg/` 原样内嵌；上线仍只需安装这一份 HTML，无需额外复制品牌目录。

[maintenance.nginx.conf](maintenance.nginx.conf) 是配套的 Nginx 配置片段。接入后，应用停止或上游返回 502、503、504 时展示维护页，HTTP 状态统一为 503，禁止缓存并建议 60 秒后重试；应用恢复后新请求会正常进入网站。页面不会自动轮询、刷新，也不承诺恢复时间。配置会同时拦截 API 的上述错误（响应体为 HTML）；其他状态码和已经开始的流式响应不受它接管。指令行为参见 Nginx 官方的 [error_page](https://nginx.org/en/docs/http/ngx_http_core_module.html#error_page) 和 [proxy_intercept_errors](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_intercept_errors)。

首次安装需在明确授权的目标服务器上操作。以下命令在服务器的仓库根目录 `/opt/rightwrite/app` 执行，不要在本地开发环境执行，也不要运行整个部署脚本来预览页面：

```bash
sudo install -d -m 755 /var/www/rightwrite /etc/nginx/snippets
sudo install -m 644 deploy/maintenance.html /var/www/rightwrite/maintenance.html
sudo install -m 644 deploy/maintenance.nginx.conf /etc/nginx/snippets/rightwrite-maintenance.conf
```

先用 `nginx -T` 与 `ls -l /etc/nginx/sites-enabled` 确认实际生效的配置路径，不假设 `sites-enabled` 必为软链接。南科大在 2026-11-10 核查时实际使用 `/etc/nginx/sites-enabled/rightwrite` 独立文件；仅修改 `sites-available/rightwrite` 不会生效。在对应站点实际处理应用请求的 `server` 块内加入下面一行，与 `location /` 同级；不要放到仅用于 HTTP 跳转的块或 `http` 块。两个实例分别在自己的服务器上配置，保留现有域名、证书、代理与其他站点路由：

```nginx
include /etc/nginx/snippets/rightwrite-maintenance.conf;
```

确认语法通过后才重载：

```bash
sudo nginx -t && sudo systemctl reload nginx
```

之后按原部署流程运行即可：`remote.sh` 在构建前停止应用，Nginx 独立展示维护页；应用重新提供服务后，用户点击「重新访问网站」返回首页。维护页保存在构建目录之外，构建失败也能显示。页面或配置更新后需重新执行对应安装命令；配置变化还需检查并重载 Nginx。当前部署脚本不会自动安装这些文件。

验收时先检查正常访问未受影响，再在已授权的维护窗口确认停机期间首页、深层页面的 GET 请求均返回 503、`Cache-Control: no-store` 和 `Retry-After: 60`，页面文字与插画完整；恢复后点击按钮应进入网站。不要为测试页面在正常使用期间停服务。实际安装后，将服务器配置同步回 `server/nginx/` 的对应副本。撤回接入时删除新增的 include，检查并重载 Nginx。

若应用启动后还需完成画像重算与验收，在代理的 `location /` 内增加 `if (-f /var/www/rightwrite/maintenance.flag) { return 503; }`。已授权维护开始时创建该标记，先阻止新请求再停止应用，确保部署自动备份捕获最后一次业务写入。标记存在时即使应用已启动，外网仍显示维护页；本机可通过 `127.0.0.1:8080` 检查后端。迁移、重算、配置和数据一致性检查全部通过后才移除标记，无需重载 Nginx。失败时保留维护状态，按本次发布的备份恢复；不要只撤掉标记暴露未验收的服务。南科大已接入此控制；2026-11-13 为用户授权的双实例定时发布，哈工深也已接入，原 `/litcomp/`、域名与证书配置保留。是否正在维护以服务器标记与公网响应为准。

### 2026-11-25 教学功能定时发布

南科大和哈工深本次发布窗口为北京时间 2026-11-25 02:00。目标应用提交为 `cceb3f0021c9bf09cfcc82581b26fa5f415c76df`，包含作业初稿最低字数与教学模型设置。新增迁移 `e7bc13af8921` 为现有作业设置默认值 0。

两台服务器各自执行一次 `rightwrite-release-20261125.service`。定时器使用绝对日期，错过窗口不会补跑。程序先从公网核验首页、健康检查和教师入口均返回现有的 503 维护页，再等待教学调用结束，停服并备份数据库、上传文件、前端构建和环境配置。程序只快进到已预取的指定提交，重新构建并启动应用。解除维护前核对数据库版本、原作业最低字数、作业／提交／辅导版本数量、应用及前端版本、教学接口的权限响应。公网复验失败时重新启用维护页。

只读核对命令如下，在各自服务器上执行。定时器的下次触发时间用来检查排程，发布结果以状态文件、服务日志和公网版本为准。

```bash
systemctl list-timers --all rightwrite-release-20261125.timer
sudo cat /opt/rightwrite/releases/dual-20261125-0200/status.json
sudo journalctl -u rightwrite-release-20261125.service --no-pager
```

### 2026-11-13 单次定时发布

用户授权北京时间 2026-11-13 03:00 更新两个实例。两台服务器各安装单次 `rightwrite-release-20261113.timer`，执行对应 `rightwrite-release-20261113.service`，固定应用目标 `c592e567134782a4ab1cf56db96e69ebea6300a8`。后续仅文档提交不改变本次应用目标。该安排不是日常重复发布，也不依赖本机保持在线；`Persistent=false`，不会在错过时点后自动补部署。

定时程序、只读验收入口和固定版本的仓库 `remote.sh` 位于 `/usr/local/lib/rightwrite-release-20261113/`，root 管理的计划与文件指纹在 `/etc/rightwrite/releases/20261113/`。每台私有发布记录在 `/opt/rightwrite/releases/dual-20261113-0300/`。程序只允许 03:00 起 5 分钟内开始，检查准备文件、代码、未提交补丁及数据库基线未被另一个任务改变；同一计划不自动重复执行。

流程：创建本实例维护标记并核验两站均返回一致维护页 → 等待已有教学模型任务结束 → 停应用、保存最终数据指纹 → 备份并处理已核对的线上补丁 → 部署固定提交 → 校验最终备份、迁移、必要的画像重算、师生读取、工作区状态及原始数据 → 内部健康与资源检查 → 移除本实例拥有的维护标记并复验公网。全部成功才恢复；任何失败保留维护及日志，公网复验失败会重新开启维护。不会清表或自动覆盖冻结证据。哈工深新增教学开关沿用代码默认，不额外开启图片或个人写作功能。

只读检查计划与结果：

```bash
systemctl status rightwrite-release-20261113.timer rightwrite-release-20261113.service
sudo cat /opt/rightwrite/releases/dual-20261113-0300/scheduled-status.json
sudo tail -n 30 /opt/rightwrite/releases/dual-20261113-0300/timer.log
```

`schedule-armed.json` 和 `final-preparation-result.json` 只证明准备及计划已就绪，不能当作部署成功；实际结果以 `scheduled-status.json` 的 `success`、正式核验记录、应用/构建 SHA 与公网状态为准。若用户取消此计划，应在两台停止对应 timer，并在各自 `/etc/rightwrite/releases/20261113/` 创建 `cancelled` 标记；不要据此撤掉其他任务的维护标记。详细预演与本次进度见两份实例记录。

实际结果补充：哈工深于 03:06 完成；南科大因长期未结束的初读状态中止，用户另行授权后于 08:24 补发恢复。南科大当前恢复结果在 `/opt/rightwrite/releases/sustech-recovery-20261113/recovery-status.json`，夜间 failed 记录保留。下次安排前应核对长期 running 与模型调用终态，提前处理明确异常；不通过删除记录或无条件忽略运行状态来放行部署。

## 凭据与实例配置

SSH 别名 `rightwrite`、`rightwrite-hitsz` 由本机 `~/.ssh/config` 配置；私钥留在本机或密钥管理器。服务器的 `rightwrite.env`、`.cos.yaml`、数据库及备份不入库。

`server/` 保存的是实例文件副本，修改域名、证书路径、服务账户或服务器目录前需对照目标实例。文件入库不会自动安装到服务器；`deploy.sh` 自动更新的只有 `remote.sh`。

## 实例记录与相关资料

[现网部署流程](../docs/deployment/部署流程.md) 和 [哈工深部署流程](../docs/deployment/哈工深部署流程.md) 保存实际部署过程。记录应随环境变化维护，其中的价格、组件版本、已部署提交及验收结果属于注明日期时的事实，不代表读取时的实时状态。

- [本地开发](../docs/development/local-development.md)：日常开发的启动与排障。
- [修订初稿历史方案](../docs/archive/哈工深修订初稿方案.md)：实例记录中的课程背景。
- [当前 PRD](../docs/product/PRD.md) 与 [架构规则](../docs/product/education.md)：当前产品和实现边界。
- [压测工具](../scripts/loadtest/README.md) 与 [历史压测记录](../docs/archive/压测记录.md)：运行方法及旧实测数据。

服务器命令从对应服务器目录执行；本地 `deploy/deploy.sh` 从仓库根目录运行。本机 `.ssh`、实际密钥和外层 `哈工深批注/` 材料仍单独管理。

旧实例记录中的 `本地开发启动流程.md`、`哈工深修订初稿方案.md` 和 `loadtest/README.md` 分别对应以上开发说明、历史方案和当前压测工具说明。文档中的历史清表步骤不代表新的操作授权。

## 课程课件发布

课件功能复用网站账号，支持一个由管理员维护的 HTML 课件、同目录 MP4 视频及 PNG/WebP 图片。不增加数据库或迁移。

1. 将经过验证的 HTML 命名为 `index.html`，与它引用的五个压缩 MP4、29 个独立图片资源一起放入实例私有目录，例如 `/opt/rightwrite/courseware/agent-2026`。保留视频原文件名；不要上传 `qa/`、日志、压缩报告或其他课程源文件。
2. 目录归属 `rightwrite:rightwrite`，目录 750、文件 640。不要将课件放入 `app/static/`、构建产物或任何 Nginx 公共静态目录。
3. 在南科大 `/opt/rightwrite/rightwrite.env` 增加 `COURSEWARE_DIR=/opt/rightwrite/courseware/agent-2026`，部署包含课件路由和页面的版本并重启服务。哈工深不设置此变量；代码共用而课件目录、入口和权限校验由实例控制。
4. 用学生、教师与管理员账号检查侧边栏「课程课件」、`/courseware` 的页面与返回主页、视频起播与拖动。使用未登录窗口检查 HTML 和视频直链均返回 401；已登录的 Range 请求应返回 206。
5. 更新课件时先上传至新的版本目录并验证所有资源，再切换环境变量并重启；保留上一目录便于回退。撤回时移除 `COURSEWARE_DIR` 并重启。不要在学生正在播放时覆盖原视频。

后端 `/api/v1/courseware/` 检查可用性；`/api/v1/courseware/content/{filename}` 仅服务 `index.html` 和同目录 MP4 / PNG / WebP，所有请求要求已激活账号。响应禁止公共缓存，文件响应支持 Range。课件 HTML 是管理员发布的可信脚本，与网站同源；不要发布不可信来源的 HTML。

2026-11-07 本地课件接入从南科大线上基线 `bf064fed4` 在独立分支实现，未包含主工作区未提交的教学改造；首次接入于 2026-11-07 部署到南科大；随后以 `90da81d76` 增加独立图片资源，前端构建版本为 `c717d5759`。

本地验证：11 项课件后端测试与 8 项侧边栏/页面测试通过，生产构建通过（本机需 `NODE_OPTIONS=--max-old-space-size=8192`）。全量前端回归为 146 通过、3 项既有 PDF 路径测试失败，另有 2 个既有编辑器 jsdom 错误；随后新增的 3 项课件页面测试单独通过。全量类型检查仍有既有错误，新增课件组件/页面没有类型错误；不将此描述为全项目检查通过。真实浏览器和线上验收仍需在部署环节完成。

### 2026-11-07 南科大课件实例记录

- 发布目录：`/opt/rightwrite/courseware/agent-20261107-90da81d76`；HTML 122,401 字节、29 张独立图片、5 个已压缩视频。原 HTML 内嵌约 9 MB 图片导致生产嵌入页加载卡住，拆分资源后再验收。
- 原片和本地 `web-compressed` 源文件不修改；发布目录只包含网页使用的资源，源码、QA、日志和压缩报告不对外服务。
- 部署前数据库及上传文件备份成功；原前端和环境文件保存在服务器权限受限的 `/opt/rightwrite/courseware-rollback-c717d5759`，不得提交到 Git。
- 本次只部署南科大，不改哈工深，不引入数据库迁移。服务器原有 `static/pyodide/pyodide-lock.json` 工作区改动保留。
