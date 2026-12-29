import ipaddress
import json
import os
import re
import secrets
import time
from collections import deque
from typing import Annotated

from argon2.exceptions import VerificationError
from fastapi import FastAPI, Form, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.exc import IntegrityError, OperationalError

from services.common.db import Error, Repo, dump, hasher, sha, uid
from services.common.media import normalize
from services.common.validate import Invalid, validate


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


Name = Annotated[str, Field(min_length=1, max_length=120)]


class Login(Model):
    username: Name
    password: str


class Password(Model):
    current_password: str
    new_password: Annotated[str, Field(min_length=12, max_length=512)]


class Revision(Model):
    expected_site_revision: int


class Site(Revision):
    title: Name


class Page(Model):
    name: Name
    slug: Name
    copy_from: str | None = None


class Change(Revision):
    seo: str | None = Field(default=None, max_length=500)
    name: Name | None = None
    slug: Name | None = None
    is_home: bool | None = None


class Save(Model):
    document: dict
    expected_revision_no: int


def slug(s):
    v = s.strip().lower()
    if (
        not re.fullmatch("[a-z0-9][a-z0-9_-]{0,62}", v)
        or v in ("api", "assets", "current", "con", "nul", "prn", "aux")
        or re.fullmatch("(com|lpt)[0-9]", v)
    ):
        raise Error(422, "BAD_SLUG", "路径请使用小写英文、数字或连字符，并避开保留名称")
    return v


def create(repo=None):
    repo = repo or Repo()
    app = FastAPI(version="1.1.0-rc.5", docs_url=None, redoc_url=None, openapi_url=None)
    hosts = os.getenv("ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
    simple_http = os.getenv("ADMIN_SIMPLE_HTTP") == "true"
    secure = os.getenv("COOKIE_SECURE", "false") == "true"
    origin = os.getenv("ADMIN_PUBLIC_URL", "").rstrip("/")
    any_host = simple_http and os.getenv("ADMIN_ANY_HOST") == "true"
    nas_host = (
        os.getenv("NAS_ADMIN_HOST", "").lower() if simple_http and not any_host else ""
    )
    nas_origin = "https://" + nas_host if nas_host else None
    failures = deque()
    requests = deque()

    def error(exc):
        return JSONResponse(
            exc.body, status_code=exc.status, headers={"Cache-Control": "no-store"}
        )

    @app.exception_handler(Error)
    async def handle(_, exc):
        return error(exc)

    @app.exception_handler(RequestValidationError)
    async def invalid(_, exc):
        return error(
            Error(
                422,
                "BAD_REQUEST",
                "请求参数有误",
                pointer="/" + "/".join(map(str, exc.errors()[0]["loc"])),
            )
        )

    @app.exception_handler(Invalid)
    async def document_error(_, exc):
        return error(
            Error(422, exc.code, "页面格式或资源引用无效", pointer=exc.pointer)
        )

    @app.exception_handler(IntegrityError)
    async def conflict(_, exc):
        return error(Error(409, "CONFLICT", "名称或路径已被使用"))

    @app.exception_handler(OperationalError)
    async def busy(_, exc):
        return error(Error(503, "DATABASE_BUSY", "数据库暂时无法写入，请稍后重试"))

    @app.get("/health/live")
    def live():
        return {"alive": True}

    @app.middleware("http")
    async def guard(r: Request, call):
        try:
            if r.url.path == "/health/live":
                return await call(r)
            host = r.headers.get("host", "").lower()
            if not re.fullmatch(r"[a-z0-9.-]+(:[0-9]{1,5})?", host):
                raise Error(403, "HOST", "管理地址未授权")
            hostname = host.split(":", 1)[0]
            external_nas = bool(nas_host and hostname == nas_host)
            if any_host:
                if (
                    len(hostname) > 253
                    or not 1 <= int(host.partition(":")[2] or "80") <= 65535
                    or not all(
                        re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
                        for label in hostname.split(".")
                    )
                ):
                    raise Error(403, "HOST", "管理地址不合法")
            elif simple_http:
                if not external_nas and hostname != "localhost":
                    try:
                        ipaddress.IPv4Address(hostname)
                    except ipaddress.AddressValueError:
                        raise Error(403, "HOST", "请通过服务器 IPv4 地址访问") from None
            elif hostname not in hosts:
                raise Error(403, "HOST", "管理地址未授权")
            if (
                secure
                and r.headers.get("x-staticweb-https") != "1"
                and r.url.scheme != "https"
            ):
                raise Error(403, "HTTPS", "请通过 HTTPS 访问")
            if not r.url.path.startswith("/api/"):
                return await call(r)
            limit = repo.limit + 65536 if "/assets" in r.url.path else 2 * 1024**2
            if int(r.headers.get("content-length", 0)) > limit:
                raise Error(413, "TOO_LARGE", "请求过大")
            t0 = time.monotonic()
            while requests and requests[0] < t0 - 60:
                requests.popleft()
            if len(requests) >= 1500:
                raise Error(429, "LIMIT", "请求过于频繁")
            requests.append(t0)
            # Browsers share cookies across ports. Keep parallel LAN installs independent.
            r.state.cookie_name = (
                "session_" + host.split(":")[1] if ":" in host else "session"
            )
            r.state.sid = sha(r.cookies.get(r.state.cookie_name, ""))
            with repo.tx() as t:
                r.state.session = t.one(
                    "SELECT * FROM admin_sessions WHERE token_hash=? AND expires>?",
                    r.state.sid,
                    time.time(),
                    required=False,
                )
            session = r.state.session
            r.state.actor = session and session["user_id"]
            if not r.state.actor and r.url.path not in [
                "/api/auth/session",
                "/api/auth/login",
            ]:
                raise Error(401, "AUTH", "请先登录")
            # Some NAS relays replace Host with the LAN address. Use only
            # the configured HTTPS origin, never arbitrary forwarded headers.
            request_origin = r.headers.get("origin")
            relay = external_nas or bool(
                nas_origin
                and (
                    request_origin == nas_origin
                    or (
                        not request_origin
                        and r.headers.get("referer", "").startswith(nas_origin + "/")
                    )
                )
            )
            r.state.secure_cookie = secure or relay
            expected_origin = nas_origin if relay else (origin or "http://" + host)
            if any_host:
                referer = r.headers.get("referer", "")
                https = "https://" + host
                if (
                    request_origin == https
                    or referer.startswith(https + "/")
                    or r.url.scheme == "https"
                ):
                    expected_origin = https
                    r.state.secure_cookie = True
                # HTTPS relays may rewrite Host. Require browser fetch metadata
                # and a matching HTTPS referrer in addition to the CSRF token.
                if r.headers.get(
                    "sec-fetch-site"
                ) == "same-origin" and referer.startswith("https://"):
                    browser_origin = referer.split("/", 3)
                    if len(browser_origin) == 4 and re.fullmatch(
                        r"[a-z0-9.-]+(:[0-9]{1,5})?", browser_origin[2]
                    ):
                        expected_origin = "https://" + browser_origin[2]
                        r.state.secure_cookie = True
            if r.method not in ("GET", "HEAD") and (
                request_origin != expected_origin
                or not session
                or not secrets.compare_digest(
                    r.headers.get("x-csrf-token", ""), session["csrf"]
                )
            ):
                raise Error(403, "CSRF", "来源或会话无效，请刷新")
            resp = await call(r)
            resp.headers["Cache-Control"] = "no-store"
            resp.headers["X-Content-Type-Options"] = "nosniff"
            return resp
        except Error as exc:
            return error(exc)
        except OperationalError:
            return error(Error(503, "DATABASE_BUSY", "数据库繁忙"))

    def mutate(r, data, fn):
        key = r.headers.get("idempotency-key", "")
        if not re.fullmatch("[a-zA-Z0-9_-]{1,128}", key):
            raise Error(422, "KEY", "需要幂等键")
        params = (r.state.actor, r.method, r.url.path, key)
        digest = sha(dump(data))
        with repo.tx(True) as t:
            row = t.one(
                "SELECT * FROM idempotency_keys WHERE user_id=? AND method=? AND path=? AND key=?",
                *params,
                required=False,
            )
            if row:
                if row["request_hash"] != digest:
                    raise Error(409, "KEY_CONFLICT", "幂等键已用于不同内容")
                return json.loads(row["response"])
            result = fn(t)
            t.execute(
                "INSERT INTO idempotency_keys VALUES(?,?,?,?,?,?)",
                *params,
                digest,
                dump(result),
            )
            return result

    def rotate(r, res, user=None):
        sid, csrf = repo.session(r.state.sid, user)
        res.set_cookie(
            r.state.cookie_name,
            sid,
            httponly=True,
            secure=r.state.secure_cookie,
            samesite="strict",
            path="/api",
        )
        return {"authenticated": bool(user), "csrf_token": csrf}

    @app.get("/api/auth/session")
    def session(r: Request, res: Response):
        if not r.state.session:
            return rotate(r, res)
        return {
            "authenticated": bool(r.state.actor),
            "csrf_token": r.state.session["csrf"],
        }

    @app.post("/api/auth/login")
    def login(r: Request, res: Response, body: Login):
        while failures and failures[0] < time.monotonic() - 60:
            failures.popleft()
        if len(failures) >= 5:
            raise Error(429, "LOCKED", "登录失败过多，请一分钟后再试")
        with repo.tx() as t:
            user = t.one("SELECT * FROM admin_users")
        try:
            hasher.verify(user["password_hash"], body.password)
            if user["username"] != body.username:
                raise VerificationError
        except VerificationError:
            failures.append(time.monotonic())
            raise Error(401, "CREDENTIALS", "用户名或密码不正确") from None
        failures.clear()
        return rotate(r, res, user["id"])

    @app.post("/api/auth/logout", status_code=204)
    def logout(r: Request, res: Response):
        with repo.tx(True) as t:
            t.execute("DELETE FROM admin_sessions WHERE token_hash=?", r.state.sid)
        res.delete_cookie(r.state.cookie_name, path="/api")

    @app.post("/api/auth/password", status_code=204)
    def password(r: Request, body: Password):
        with repo.tx() as t:
            user = t.one("SELECT * FROM admin_users WHERE id=?", r.state.actor)
        try:
            hasher.verify(user["password_hash"], body.current_password)
        except VerificationError:
            raise Error(403, "PASSWORD", "当前密码错误") from None
        digest = hasher.hash(body.new_password)
        with repo.tx(True) as t:
            t.update("admin_users", "id=?", r.state.actor, password_hash=digest)
            t.execute("DELETE FROM admin_sessions WHERE token_hash<>?", r.state.sid)

    @app.get("/api/site")
    def site():
        with repo.tx() as t:
            return t.site()

    @app.patch("/api/site")
    def rename(body: Site):
        with repo.tx(True) as t:
            t.site(body.expected_site_revision)
            t.update("site_state", "id=1", title=body.title)
            t.bump()
            return t.site()

    @app.get("/api/pages")
    def pages():
        with repo.tx() as t:
            return t.pages()

    @app.post("/api/pages", status_code=201)
    def add(r: Request, body: Page):
        def create_page(t):
            pid = uid()
            doc = (
                t.page(body.copy_from)["document"]
                if body.copy_from
                else {
                    "schema_version": 2,
                    "root": {"type": "PageRoot", "id": uid(), "children": []},
                }
            )
            theme = t.one(
                "SELECT value FROM site_settings WHERE name='theme'", required=False
            )
            if theme and not body.copy_from:
                doc["theme"] = json.loads(theme["value"])
            doc["document_id"] = uid()
            t.insert(
                "pages",
                page_id=pid,
                name=body.name,
                slug=slug(body.slug),
                is_home=int(not t.pages()),
            )
            return t.save(pid, doc, 1)

        return mutate(r, body.model_dump(), create_page)

    @app.patch("/api/pages/{pid}")
    def change(pid: str, body: Change):
        with repo.tx(True) as t:
            t.site(body.expected_site_revision)
            t.page(pid)
            data = body.model_dump(
                exclude_none=True, exclude={"expected_site_revision"}
            )
            if "slug" in data:
                data["slug"] = slug(body.slug)
            if body.is_home:
                t.execute("UPDATE pages SET is_home=0 WHERE is_home=1")
            if body.is_home is False or not data:
                raise Error(422, "HOME", "请选择要设为首页的页面")
            t.update("pages", "page_id=?", pid, **data)
            return {"site_revision": t.bump()}

    @app.delete("/api/pages/{pid}")
    def remove(pid: str, expected_site_revision: int):
        with repo.tx(True) as t:
            t.site(expected_site_revision)
            if t.one("SELECT is_home FROM pages WHERE page_id=?", pid)["is_home"]:
                raise Error(409, "HOME", "请先指定其他首页")
            t.execute("DELETE FROM pages WHERE page_id=?", pid)
            return {"site_revision": t.bump()}

    @app.get("/api/pages/{pid}/document")
    def document(pid: str):
        with repo.tx() as t:
            return t.page(pid)

    @app.put("/api/pages/{pid}/document")
    def save(pid: str, r: Request, body: Save):
        validate(body.document)

        def write(t):
            old = t.page(pid)
            if old["revision_no"] != body.expected_revision_no:
                raise Error(
                    409,
                    "REVISION_CONFLICT",
                    "草稿已更新",
                    actual_revision_no=old["revision_no"],
                )
            validate(
                body.document,
                {a["asset_id"] for a in t.assets()},
                owner=old["document"]["document_id"],
            )
            return t.save(pid, body.document, body.expected_revision_no + 1)

        return mutate(r, body.model_dump(), write)

    @app.get("/api/assets")
    def assets():
        with repo.tx() as t:
            return t.assets()

    @app.post("/api/assets", status_code=201)
    def upload(r: Request, file: UploadFile, alt: str = Form("")):
        a = normalize(
            repo, file.filename, file.content_type, file.file.read(repo.limit + 1), alt
        )

        def persist(t):
            item = t.one(
                "SELECT * FROM assets WHERE sha256=? AND deleted_at IS NULL AND NOT EXISTS (SELECT 1 FROM article_files f WHERE f.asset_id=assets.asset_id)",
                a["sha256"],
                required=False,
            )
            if item:
                return dict(item, site_revision=t.site()["site_revision"])
            aid = uid()
            t.insert("assets", asset_id=aid, **a)
            return dict(a, asset_id=aid, site_revision=t.bump())

        return mutate(r, a, persist)

    @app.get("/api/assets/{aid}/content")
    def image(aid: str):
        with repo.tx() as t:
            a = t.one(
                "SELECT * FROM assets WHERE asset_id=? AND deleted_at IS NULL", aid
            )
        return FileResponse(
            repo.media / a["sha256"],
            media_type=a["mime_type"],
            filename=None if a["mime_type"].startswith("image/") else a["alt"],
        )

    from services.api import builds

    builds.install(app, repo, mutate)
    from services.api import releases

    releases.install(app, repo, mutate)
    from services.api import layouts

    layouts.install(app, repo, mutate)
    from services.api import content

    content.install(app, repo, mutate)
    from services.api import knowledge

    knowledge.install(app, repo, mutate)
    return app


if __name__ == "__main__":
    import tempfile

    with tempfile.TemporaryDirectory() as root:
        print(
            json.dumps(
                create(Repo(root)).openapi(),
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
            )
        )
