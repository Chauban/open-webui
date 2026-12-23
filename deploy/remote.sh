#!/bin/bash
# 服务器端部署脚本，安装在 /opt/rightwrite/deploy.sh（root 所有）。
# 由本地 deploy/deploy.sh 按哈希自动覆盖安装，不要直接改服务器上的副本。
#
# 用法（root，nohup 后台跑，SSH 断线不影响）：
#   deploy.sh <目标提交 sha> <是否构建 1|0> [要清空的表,逗号分隔]
#
# 顺序有讲究：
#   - 备份、拉代码放在停机之前：GitHub 连不上时应用照常在线
#   - 构建必须先停应用：应用常驻 3.5GB，叠上 vite 会把 8GB 打满、机器失联
#   - 清表必须在停机之后：旧代码还在跑会继续写入证据
#   - 迁移由 systemd 的 ExecStartPre（migrate.sh）单进程执行
# 最后一行固定为 "DEPLOY OK <sha>" 或 "DEPLOY FAIL <原因>"，本地靠它判断结果。
set -uo pipefail

TARGET=${1:?缺目标提交}
BUILD=${2:?缺构建标记}
TRUNCATE=${3:-}
APP=/opt/rightwrite/app

exec 9>/tmp/rw-deploy.lock
flock -n 9 || { echo "DEPLOY FAIL 已有另一次部署在进行"; exit 1; }

step() { echo; echo ">> $(date +%T) $*"; }
fail() { echo "DEPLOY FAIL $*"; exit 1; }
as_app() { sudo -u rightwrite "$@"; }

step "备份数据库与上传文件"
systemctl start rightwrite-backup || fail "备份失败，未做任何改动（journalctl -u rightwrite-backup）"

step "拉取代码"
fetched=0
for i in 1 2 3 4 5; do
    as_app git -C "$APP" fetch -q origin main && { fetched=1; break; }
    echo "  fetch 第 $i 次失败，10 秒后重试"
    sleep 10
done
[ "$fetched" = 1 ] || fail "连不上 GitHub，未做任何改动，应用仍在线"
as_app git -C "$APP" merge -q --ff-only "$TARGET" || fail "无法快进到 $TARGET，未停应用"
echo "  代码已在 $(as_app git -C "$APP" log --oneline -1)"

step "停止应用"
systemctl stop rightwrite || fail "停止应用失败"

if [ -n "$TRUNCATE" ]; then
    step "清空迁移守卫要求的表"
    DB_URL=$(grep '^DATABASE_URL=' /opt/rightwrite/rightwrite.env | cut -d= -f2-)
    # 守卫点名的表之间常有外键，PG 不许单独清被引用的表（即便引用方已空），
    # 所以存在的表收齐后用一条 TRUNCATE 一起清；不加 CASCADE，免得连带清掉名单外的表
    existing=()
    for t in ${TRUNCATE//,/ }; do
        [[ $t =~ ^[a-z_][a-z0-9_]*$ ]] || fail "非法表名 $t（应用已停止）"
        exists=$(psql "$DB_URL" -tAc "select 1 from pg_tables where schemaname='public' and tablename='$t'")
        if [ "$exists" = 1 ]; then
            existing+=("\"$t\"")
        else
            echo "  $t 不存在，跳过"
        fi
    done
    if [ ${#existing[@]} -gt 0 ]; then
        list=$(IFS=,; echo "${existing[*]}")
        psql "$DB_URL" -qc "truncate table $list" || fail "清空 $list 失败（应用已停止）"
        echo "  已清空 $list"
    fi
fi

if [ "$BUILD" = 1 ]; then
    step "构建前端（约 3 分钟）"
    # /tmp 有 sticky 保护：别的用户留下的同名日志 root 也写不进，先删
    rm -f /tmp/rw-build.log
    if ! as_app env APP_BUILD_HASH="$TARGET" /opt/rightwrite/build.sh > /tmp/rw-build.log 2>&1; then
        tail -n 30 /tmp/rw-build.log
        fail "构建失败，应用已停止（完整日志 /tmp/rw-build.log）"
    fi
    # 本地据此判断前端是否需要重建；不能看 git HEAD，构建失败时 HEAD 已前移
    echo "$TARGET" > /opt/rightwrite/built-commit
else
    step "只改了后端，跳过构建"
fi

step "对齐构建号"
# 诊断日志优先读 DEPLOYMENT_ID；遗留的 WEBUI_BUILD_HASH 不更新就会一直打印过期构建号，
# 这里按本次目标提交对齐（只改已有的一行，不新增变量，也不打印文件内容）。
# 不能用 sed -i：它会换新 inode，环境文件属主变成 root:root（权限仍是 600），
# User=rightwrite 的 migrate.sh / backup.sh 就读不到环境文件，应用起不来。
# 改为把结果原地覆写回同一个文件，保留 inode、属主、权限、ACL 与符号链接。
ENV_FILE=/opt/rightwrite/rightwrite.env
if [ -f "$ENV_FILE" ] && grep -q '^WEBUI_BUILD_HASH=' "$ENV_FILE"; then
    tmp=$(mktemp) || fail "无法创建临时文件，未对齐构建号（应用已停止）"
    trap 'rm -f "$tmp"' EXIT
    # 两步必须分开判断：sed 失败时 $ENV_FILE 根本没被碰过，$tmp 是空或残缺文件，
    # 拿它回滚反而会毁掉完好的环境文件；只有 cat 覆写失败（$ENV_FILE 可能已被截断）才需要留住副本。
    if ! sed "s|^WEBUI_BUILD_HASH=.*|WEBUI_BUILD_HASH=$TARGET|" "$ENV_FILE" > "$tmp"; then
        rm -f "$tmp"
        fail "生成新环境文件失败，$ENV_FILE 未被改动（应用已停止）"
    fi
    if ! cat "$tmp" > "$ENV_FILE"; then
        # cat > $ENV_FILE 是 O_TRUNC 原地覆写：中途 ENOSPC/EIO 会把环境文件截断，而 backup.sh
        # 只备份数据库与 DATA_DIR、不含环境文件。失败时必须留住这份唯一完整副本并打印路径，
        # 否则站点起不来又没有任何回滚依据。只打印路径，不打印文件内容。
        trap - EXIT
        echo "  环境文件覆写失败，完整副本保留在 $tmp（root 600，未删除）"
        fail "未能对齐 WEBUI_BUILD_HASH（应用已停止；可用 $tmp 人工回滚 $ENV_FILE）"
    fi
    rm -f "$tmp"
    trap - EXIT
    echo "  WEBUI_BUILD_HASH 已对齐到 $TARGET"
fi

step "启动应用（ExecStartPre 执行迁移）"
# 启动前自检：环境文件必须仍然能被应用用户读到，否则 ExecStartPre 的 migrate.sh 会直接失败。
as_app test -r "$ENV_FILE" || fail "环境文件 $ENV_FILE 对应用用户不可读"
if ! systemctl start rightwrite; then
    journalctl -u rightwrite -n 40 -o cat --no-pager
    fail "启动失败，应用未运行"
fi

step "等待健康检查"
for i in $(seq 1 36); do
    curl -sf -m 5 http://127.0.0.1:8080/health > /dev/null && break
    sleep 5
done
if ! curl -sf -m 5 http://127.0.0.1:8080/health > /dev/null; then
    journalctl -u rightwrite -n 40 -o cat --no-pager
    fail "3 分钟内健康检查未通过"
fi

echo "DEPLOY OK $TARGET (NRestarts=$(systemctl show -p NRestarts --value rightwrite))"
