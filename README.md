# StaticWeb 个人知识站

## NAS 部署

当前交付版本为 **1.1.0-rc.15-nas**，适用于 Linux x86-64。管理端端口为 28080，发布端端口为 28081。按 [安装与升级说明](deploy/nas/README.md) 使用 [NAS Compose](deploy/nas/compose.yaml)。新安装请先填写初始密码，升级时保留数据挂载。

本机交付目录为 `artifacts/nas-rc15/`。镜像和 ZIP 不随 Git 分发。使用源码重建 NAS 镜像时，在项目根目录依次运行

```sh
docker build -f docker/Dockerfile -t staticweb:source .
docker build -f deploy/nas/Dockerfile -t staticweb:1.1.0-rc.15-nas .
docker save -o staticweb-1.1.0-rc.15-nas-amd64.tar staticweb:1.1.0-rc.15-nas
```

上述命令适用于 Linux amd64 构建环境。重建结果可能因基础镜像和系统依赖更新而变化。

[用户手册](docs/用户手册.md) · [开发进度](docs/开发进度.md) · [任务与验收](docs/开发任务与验收.md)

## 源码开发

在项目根目录使用 Node 24、npm 11、uv 和 Python 3.12。本工作区 Windows PowerShell 可先运行 `. .\scripts\local.ps1` 启用本地工具，然后以 npm.cmd、npx.cmd 运行。新机器请先安装 Node 和 uv，uv 会获取 Python。

```sh
npm ci
uv sync --frozen
npx playwright install chromium
npm run doctor
npm run check
```

doctor 的必需项缺失时退出非零。浏览器是视觉验收的前提，Docker Linux 引擎与 Compose v2 是部署验收的前提。测试数据使用临时目录，报告保留在 artifacts/<任务号>/<运行标识>。勿将 data、secrets 或 .env 加入版本控制。

## 本机使用

从 NAS rc.15 起，「附件管理」的文章文件夹支持批量下载 ZIP 和批量删除。Worker 在私有数据目录 `image-cache/` 复用已处理的图片，首次构建自动创建缓存。

执行 `npm run dev` 构建并启动本地管理端，访问 http://127.0.0.1:18080/ 。首次启动按提示输入至少 12 位密码（默认用户名 admin），或指定 ADMIN_PASSWORD_FILE 文件。再次启动不会重置密码。可用 DATA_DIR 指定全新数据目录。本机开发模式在 FastAPI 进程内运行独立消费线程，发布目录默认为 data/public，容器按独立进程和权限隔离。发布目录不能作为 HTTP 根目录直接公开。

NAS rc.12 使用迁移 008，升级前请备份原数据库与发布目录。登录后在「站点属性」设置标题、简介、图标形状、站点色调和备案号。发布后，文章页支持复制代码、复制当前链接和返回顶部。在「文章管理」导入 UTF-8 的 .md 文件，点标题只读查看原文，在齿轮中设置分类、标签和发布时间，点击状态切换是否发布。点击文件夹图标上传同篇附件。在「菜单配置」管理主菜单和子菜单。

选择「发布管理 → 构建预览」，逐页检查，再点「发布此版本 → 确认发布」。发布管理也可独立回滚或导出 ZIP。首次发布新版前请备份，旧页面和其他集合保留在数据库中，新构建只会包含知识站首页、已选文章及其附件。已有线上版本保持原样，直到手动确认发布。

## 标准源码部署与维护（根目录 Compose）

复制 .env.example 为 .env（示例双端口均为回环，未设置 SITE_BIND 的 Compose 默认发布端为全接口）。在 secrets/admin_password.txt 写入唯一初始密码，限制宿主文件权限。使用 `docker compose config --quiet`、`docker compose up -d --build`、`docker compose ps` 和 `docker compose logs --tail 100`。正式静态端口默认 18081。容器用 private 和 public 两个项目命名卷。保持 Compose 项目名稳定。使用 `docker compose stop -t 180` 正常关闭。不要删除数据卷。

其他设备可通过管理端的 [直连 HTTPS 配置](docs/用户手册.md#从其他设备访问管理端) 登录。把 `compose.admin-https.yaml` 与主 Compose 文件一同启用，并配置服务器地址和可信证书。也可沿用现有的 HTTPS 反向代理部署方式。

升级前执行 `uv run python -m services.worker.backup backup <新备份目录>`。在容器内使用 `docker compose exec -u builder personal-site python -m services.worker.backup backup /data/backups/日期` 并将备份复制至独立安全存储。初始密码文件单独保管。恢复命令为 `uv run python -m services.worker.backup restore <备份目录> --dest <新私有目录> --public <新发布目录>`。目标目录均须不存在。按新路径设置 DATA_DIR 和 RELEASE_DIR，验证摘要、登录、预览和再次发布，确认后再安排切换。升级时保留旧镜像，Alembic 向前执行，回退需匹配备份。出现指针损坏不得手动删除 current。

## 验收

`npm run verify` 串行执行 doctor、check、test:contracts、test:unit、build、pytest、test:visual、test:e2e、test:recovery、test:docker。Docker 不可用时会返回非零。核对[开发进度](docs/开发进度.md)。修改 API 后运行 `npm run client`。容器验收还需 openssl 和 Linux 独立挂载的 /dev/shm。可选的 `npm run test:native` 用于 Windows 原生 Nginx HTTPS 回归，需通过 NGINX_EXE 指定带 conf/mime.types 的 Nginx 安装路径。
