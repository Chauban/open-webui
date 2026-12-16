# 部署工具与服务器配置

本目录从外层工作区迁入仓库，所有本地命令均从仓库根目录运行。仅在明确的部署任务中使用；日常功能开发使用根目录的两个 `start_*.bat`。

| 位置                            | 用途                                                |
| ------------------------------- | --------------------------------------------------- |
| `deploy.sh`                     | 本地入口：同步 Git、检查目标版本、触发服务器部署    |
| `remote.sh`                     | 安装到服务器 `/opt/rightwrite/deploy.sh` 的部署脚本 |
| [server/](server/README.md)     | 服务器脚本、systemd 单元和 Nginx 配置副本           |
| [实例记录](#实例记录与相关资料) | 现网与哈工深部署流程                                |

## AI 标准发布流程

先读 [仓库规范](../AGENTS.md) 和 [Git 协作规范](../docs/development/git-workflow.md)。外层工作区请先进入 `open-webui/`，直接克隆仓库时从仓库根目录开始。以下步骤适用于 Codex、Claude Code 和其他具备终端权限的助手。

**首次交接可直接发送**

> 请先读仓库根目录的 AGENTS.md 和 deploy/README.md 中的「AI 标准发布流程」。先只读核对当前分支、工作树、待提交内容、远端同步情况和可用权限，告诉我有哪些风险。等我明确发布范围后再提交、推送或部署。

**按任务选择终点**

| 用户要求 | 执行范围 |
| --- | --- |
| 询问流程、检查状态、查看在线情况 | 只读核查。不要运行部署入口，连 `--no-deploy` 也可能合并和推送 |
| 提交、合并、推送 | 按授权完成第 1 节相应步骤，在 GitHub 核验后结束 |
| 部署已推送版本 | 核实指定提交已在 GitHub，按第 2 至 5 节执行。保留本地新增修改 |
| 提交、合并、推送并部署 | 执行完整流程。目标站点或分支不明确且无法从上下文确定时先问清 |

GitHub 写权限、SSH 别名和服务器权限由当前机器提供，换机器需重新核对。不得在聊天或仓库里保存密钥、口令、令牌、学生身份、正文或原始请求日志。

### 1. 选择改动、测试并同步 GitHub

1. 按 [Git 同步检查](../docs/development/git-workflow.md#核查-github-同步) 核实当前仓库和各工作树，避免带入其他工作树的修改或无关分支。
2. 看 `git diff`、`git diff --cached` 和新增文件。按功能用 `git add -- <路径>` 选择文件，检查 `git diff --cached --check` 和完整暂存差异。排除密钥、本地状态、手册备份和无关的自动生成变动（常见于 `static/pyodide/pyodide-lock.json`）。保留他人的修改，不擅自清理或覆盖。教学页面、接口、状态变化同步更新 [Userflow](../docs/product/教学模块Userflow.md)。
3. 按 [测试规范](../AGENTS.md#testing-guidelines) 在提交前跑前端测试及相关后端 pytest。迁移、SQL、列类型或约束变化须在 SQLite 和专用 PostgreSQL 测试库验证，严禁将测试指向生产库。测试失败要查明原因，不能把未运行写成通过。
4. 用中文祈使句提交，例如 `git commit -m "fix: 修复试教方案保存"`。只合入指定分支。若当前分支已是 `main` 且包含目标提交，跳过多余合并。仅落后时可用 `git merge --ff-only origin/main`。分叉时检查双方独有提交，逐文件解冲突，避免整批选用某一侧。复查合并差异，合并改变已测内容时重跑相关测试。不要强推或改写既有提交。
5. 推送前检查 `git log --oneline origin/main..main` 和 `git diff --stat origin/main main`，确认没有夹带无关提交。执行 `git push origin main`。远端前进导致拒绝时重新获取、合并和验证。推送后重新 fetch，核对 `git status --short --branch`、`git rev-list --left-right --count main...origin/main` 为 `0 0`，且 `git rev-parse main` 与 `git ls-remote origin refs/heads/main` 的完整 SHA 相同。记录此 SHA 作为本次目标。若只部署指定旧提交，核对它已包含在 `origin/main` 中，并检查线上能否快进。

### 2. 逐站做只读预检

| 实例 | SSH 别名 | 公网入口 | 实例记录 |
| --- | --- | --- | --- |
| 南科大 | `rightwrite` | https://rightwrite.cc | [南科大部署流程](../docs/deployment/部署流程.md) |
| 哈工深 | `rightwrite-hitsz` | https://hitsz.rightwrite.cc | [哈工深部署流程](../docs/deployment/哈工深部署流程.md) |

双站使用同一个已验证的完整 SHA，默认先南科大，验收通过再发哈工深。用户指定顺序或维护窗口时按其要求执行。以下命令在目标服务器运行，每站单独核验，历史记录不能代替现场结果。

```bash
date
systemctl is-active rightwrite
systemctl show -p Result rightwrite-backup
df -h /opt
sudo -u rightwrite git -C /opt/rightwrite/app status -sb
sudo -u rightwrite git -C /opt/rightwrite/app rev-parse HEAD
sudo cat /opt/rightwrite/built-commit
sudo test ! -e /var/www/rightwrite/maintenance.flag || echo '已有维护标记，先核实归属'
curl -fsS http://127.0.0.1:8080/health
curl -fsS http://127.0.0.1:8080/_app/version.json
```

核对线上 HEAD、已构建 SHA、实际提供的前端版本、未提交补丁、磁盘、现有发布进程及备份状态。预取目标后用 `git merge-base --is-ancestor <线上SHA> <目标SHA>` 确认能快进。遇到已有维护、并发部署、来源不明的改动或非快进先查明，禁止强制覆盖。

**实际使用情况。** 以北京时间记录检查时刻。以下为只读示例，先按线上版本确认表和时间单位。结合最近 15 分钟 Nginx 成功请求的时间、方法与路由类别，区分页面轮询、管理员操作、师生读写。只报告汇总。活跃时间可能来自后台请求，不能凭它断言有人写作或无人使用。

```bash
sudo -u postgres psql -X -v ON_ERROR_STOP=1 -d rightwrite <<'SQL'
BEGIN READ ONLY;
SET LOCAL timezone = 'Asia/Shanghai';
SET LOCAL statement_timeout = '8s';
SELECT now(), version_num FROM alembic_version;
SELECT role, count(*) FILTER (WHERE last_active_at > extract(epoch FROM now())-180) AS active_3m,
       count(*) FILTER (WHERE last_active_at > extract(epoch FROM now())-900) AS active_15m
FROM "user" GROUP BY role;
SELECT count(*) AS edits_15m FROM editor_operation WHERE created_at > extract(epoch FROM now())-900;
SELECT count(*) AS submissions_15m FROM submission WHERE submitted_at > extract(epoch FROM now())-900;
SELECT status, count(*) FROM teaching_call GROUP BY status;
SELECT status, count(*) FROM revision_reading GROUP BY status;
ROLLBACK;
SQL
```

停服前再查一次。有人正在编辑、提交、批改或管理配置时先协调窗口。等待初读、对话、批改等在途任务结束，长期 running 要查明原因，不删除或强改状态。HTTP 请求已返回任务编号时，后台生成仍可能继续。

**迁移与依赖。** 按每站当前数据库版本和 `git diff --name-status <线上SHA> <目标SHA>` 核对待执行迁移、依赖及配置。逐条读 `upgrade()` 和 `downgrade()`，检查删除、覆盖、级联、约束、不可逆操作及回退条件。按实际谓词只读统计受影响的作业、会话、版本、编辑、提交等。涉及破坏性变更，向用户说明每站数量、备份和恢复方式，取得明确授权后再执行。已明确批准同一范围无需反复询问，范围扩大则重新确认。历史清表记录、普通部署指令和开发期清理原则均不授权生产清表。

### 3. 固定版本、维护、备份与执行

- **选择入口。** [本地入口](#本地入口) 适合允许同步并发布当前 main 的任务。它会重新 fetch、可能合并并推送，之后才检查依赖和迁移。它不会替你提交工作区文件，也没有固定 SHA 参数。脚本中止时分别核对远端和生产状态。仅允许部署指定 SHA、双站需锁定同一版本或有并行开发时，使用下面的固定版本路径。
- **检查脚本条件。** `--deps-done` 只用于已完成依赖安装并验证的站点。脚本搜索新增迁移中的 `raise RuntimeError`，可能只命中降级逻辑，也可能漏掉直接删除数据的升级。核实全部前置条件后才可用 `--guards-ok`。未经单独明确授权不得使用 `--truncate`。直接运行服务器脚本会跳过本地检查，须先手工完成同等核验。
- **进入维护。** 先确认 [维护页配置](#部署期间的升级维护页) 已生效。记录本站旧 SHA、前端构建、数据库版本、配置及回退所需文件的位置。在服务器独立发布目录记录本次标识、日志和汇总基线。独占创建 `/var/www/rightwrite/maintenance.flag` 并写入本次标识，已有标记不得接管。验证公网首页、教师页和健康接口均返回维护页 503，再查在途任务、迁移影响范围并保存最终数据基线。数量变化时先重新评估。按迁移预期分别统计保留数据与授权删除数据。
- **固定版本路径。** 核实服务器 `/opt/rightwrite/deploy.sh` 对应目标提交的 `deploy/remote.sh`，比较去除 CRLF 后的内容，必要时按本地入口方式备份并安装核验过的脚本。通过可脱离 SSH 的任务运行下方命令，保存独立日志。参数 `1` 表示重建前端，不传清表参数。先将 `TARGET` 设为本次核验过的完整 SHA。

```bash
# 目标服务器。仅在上述条件满足后运行一次。
sudo systemd-run --unit="rightwrite-release-$(date +%Y%m%d-%H%M%S)" \
  --property=WorkingDirectory=/opt/rightwrite \
  /opt/rightwrite/deploy.sh "${TARGET:?缺少已核验的目标提交}" 1
```

记录返回的单元名，用 `sudo journalctl -u <单元名> -f` 跟踪，注意脱敏。脚本先调用 `rightwrite-backup`，再拉取、快进、停应用、构建及启动，启动时执行迁移。启动任务成功仅表示已受理。检查备份服务结果、本轮 `/opt/rightwrite/backups/` 下数据库和上传文件的时间、大小及对应 `checksums.txt` 校验值，用 `pg_restore -l`、`gzip -t` 检查归档。结构检查不等于恢复演练。需要额外备份构建或配置时在变更前单独保存。

### 4. 验收后再恢复公网

1. 核对日志 `DEPLOY OK <目标SHA>`、`systemctl is-active rightwrite`、重启次数和错误日志。对照目标核实服务器 HEAD、Alembic 版本及内部 `http://127.0.0.1:8080/health`。重建时 `built-commit` 和 `/_app/version.json` 均应等于目标 SHA。仅后端更新且确实跳过构建时，核对上次成功构建及前端无差异的证据。
2. 对照维护前基线，检查作业、提交、写作会话、写作版本、账号数量和本次迁移特有条件，差异只能来自已核准的变更。核对首页和 `/teacher/assignments` 返回 200，未登录访问 `/api/v1/teacher/assignments` 和 `/api/v1/me/writing/home` 应被拒绝（通常 401）。
3. 内部检查通过后只移走属于本次的维护标记，从外部逐站复验 HTTPS 首页、教师页、健康、版本及接口权限。确认实际页面可用，公网异常立即恢复本站维护并排查。涉及教学模型或备用线路时，按 [模型验收要求](../AGENTS.md#troubleshooting-priority) 用隔离验收账号验证真实写作页初读、改稿、发送、后台回复及刷新持久化。缺少账号时明确列出未验项目，不借用真实师生账号。

### 5. 故障处理与交付

- SSH 中断或等待超时，先查已有任务、部署日志、`/tmp/rw-build.log`、服务状态和数据库版本，避免重复发布。备份失败或停服前中止时，先确认旧版本、数据及健康状态再解除自己的维护。
- 已停服、迁移异常、校验失败或状态不明时保留维护，暂停下一站。保存失败证据，核对实际迁移进度。仅在确认数据库兼容时回退应用和前端。不可逆迁移需评估本次备份及恢复后可能丢失的新写入，覆盖生产数据前取得对应授权。不要用强制重置、清表或反复重启来解除维护。修复或恢复后重做第 4 节。
- 最终逐站报告北京时间、域名、实际提交与构建、备份标识、迁移结果、保留及删除数量、服务和公网状态。列出测试结果、未验项目、未提交或未上线内容。区分本地已提交、GitHub 已推送和各站已上线。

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

以上命令分别用于南科大和哈工深，按目标选择。固定 SHA 发布使用第 3 节的服务器入口。参数见 [deploy.sh](deploy.sh)。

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

## 历史定时发布

以下为一次性计划的追溯信息。2026-11-13 的状态文件为 `/opt/rightwrite/releases/dual-20261113-0300/scheduled-status.json`。准备文件或定时器状态只能证明排程，结果需核对当次服务日志、状态文件与版本。

| 北京时间 | 应用目标与记录 |
| --- | --- |
| 2026-11-25 02:00 | `cceb3f002`，迁移 `e7bc13af8921` 将已有作业最低字数设为 0。核查 `rightwrite-release-20261125.service` 与 `/opt/rightwrite/releases/dual-20261125-0200/status.json`。 |
| 2026-11-13 03:00 | `c592e5671`，哈工深 03:06 完成，南科大因遗留初读任务中止，08:24 补发恢复。见 [双站执行记录](../docs/deployment/部署流程.md#2026-11-13-凌晨定时执行结果哈工深成功南科大中止) 和 [南科大补发记录](../docs/deployment/部署流程.md#2026-11-13-0824-南科大补发与初读取消状态修复)。 |

## 凭据与实例配置

SSH 别名 `rightwrite`、`rightwrite-hitsz` 由本机 `~/.ssh/config` 配置；私钥留在本机或密钥管理器。服务器的 `rightwrite.env`、`.cos.yaml`、数据库及备份不入库。

`server/` 保存的是实例文件副本，修改域名、证书路径、服务账户或服务器目录前需对照目标实例。文件入库不会自动安装到服务器；`deploy.sh` 自动更新的只有 `remote.sh`。

## 实例记录与相关资料

[现网部署流程](../docs/deployment/部署流程.md) 和 [哈工深部署流程](../docs/deployment/哈工深部署流程.md) 保存实例配置和历史发布证据。线上状态以现场检查为准。

- [本地开发](../docs/development/local-development.md)：日常开发的启动与排障。
- [修订初稿历史方案](../docs/archive/哈工深修订初稿方案.md)：实例记录中的课程背景。
- [当前 PRD](../docs/product/PRD.md) 与 [架构规则](../docs/product/education.md)：当前产品和实现边界。
- [压测工具](../scripts/loadtest/README.md) 与 [历史压测记录](../docs/archive/压测记录.md)：运行方法及旧实测数据。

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
