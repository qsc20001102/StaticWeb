import ipaddress
import os
import re
import subprocess
from pathlib import Path
from urllib.parse import urlsplit

from services.common.db import Repo


def config(env):
    bind = ipaddress.ip_address(env.get("ADMIN_BIND", "127.0.0.1"))
    external = env.get("ADMIN_EXTERNAL_ACCESS", "false")
    secure = env.get("COOKIE_SECURE", "false")
    direct = env.get("ADMIN_DIRECT_HTTPS", "false")
    http = env.get("ADMIN_DIRECT_HTTP", "false")
    simple = env.get("ADMIN_SIMPLE_HTTP", "false")
    if any(
        value not in ("true", "false")
        for value in (external, secure, direct, http, simple)
    ):
        raise ValueError("开关仅允许 true 或 false")
    if external == "false" and not bind.is_loopback:
        raise ValueError("本机模式 ADMIN_BIND 必须为回环地址")
    if external == "true" and bind.is_loopback:
        raise ValueError("外部管理模式 ADMIN_BIND 必须为非回环地址")
    if direct == "true" and external != "true":
        raise ValueError("直连 HTTPS 要求开启 ADMIN_EXTERNAL_ACCESS")
    hosts = env.get("ALLOWED_HOSTS", "127.0.0.1,localhost").split(",")
    if not all(re.fullmatch("[a-z0-9.-]+", h) for h in hosts):
        raise ValueError("ALLOWED_HOSTS 不合法")
    url = urlsplit(env.get("ADMIN_PUBLIC_URL", ""))
    trusted = [
        ipaddress.ip_network(ip)
        for ip in env.get("TRUSTED_PROXY_IPS", "").split(",")
        if ip
    ]
    if any(net.prefixlen == 0 for net in trusted):
        raise ValueError("禁止信任全网代理")
    if simple == "true":
        if (
            secure == "true"
            or direct == "true"
            or trusted
            or env.get("ADMIN_PUBLIC_URL")
        ):
            raise ValueError("简易 HTTP 模式不能配置 HTTPS 或反向代理")
        hosts = ["localhost", "~^[0-9]+[.][0-9]+[.][0-9]+[.][0-9]+$"]
        nas_host = env.get("NAS_ADMIN_HOST", "").lower()
        if env.get("ADMIN_ANY_HOST") == "true":
            label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
            hosts = [f'"~^(?:{label}[.])*{label}$"']
        elif nas_host:
            if len(nas_host) > 253 or not re.fullmatch(
                r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?[.])+ugdocker[.]link", nas_host
            ):
                raise ValueError(
                    "NAS_ADMIN_HOST 必须为完整的绿联管理域名，请勿填写协议、端口或路径"
                )
            hosts.append(nas_host)
    elif http == "true":
        if (
            external != "true"
            or secure != "false"
            or direct != "false"
            or trusted
            or env.get("ADMIN_PUBLIC_URL")
            or hosts != [str(bind)]
            or bind.version != 4
            or bind.is_unspecified
            or bind.is_multicast
        ):
            raise ValueError(
                "HTTP 直连需指定服务器 IPv4，ALLOWED_HOSTS 与绑定地址一致，"
                "关闭 Secure Cookie 和 HTTPS，清空代理和管理网址配置"
            )
    elif (external == "true" or secure == "true" or url.geturl()) and (
        secure != "true"
        or url.scheme != "https"
        or url.hostname not in hosts
        or (direct == "false" and not trusted)
        or url.path not in ("", "/")
        or url.query
        or url.fragment
        or url.username is not None
        or url.port == 0
    ):
        raise ValueError(
            "HTTPS 管理要求 COOKIE_SECURE=true、有效的 ADMIN_PUBLIC_URL 和 ALLOWED_HOSTS。"
            "由反向代理终止 HTTPS 时还需配置 TRUSTED_PROXY_IPS。"
        )
    if direct == "true":
        transport = (
            "ssl_certificate /run/secrets/admin_tls_cert;\n"
            "  ssl_certificate_key /run/secrets/admin_tls_key;\n"
            "  ssl_protocols TLSv1.2 TLSv1.3;\n"
            "  map $https $verified { default 0; on 1; }"
        )
    else:
        proxy_ips = " ".join(f"{net} 1;" for net in trusted)
        transport = (
            f"geo $trusted {{ default 0; {proxy_ips} }}\n"
            '  map "$trusted:$http_x_forwarded_proto" $verified { default 0; "1:https" 1; }'
        )
    return (
        Path("docker/nginx.conf")
        .read_text()
        .replace("@TRANSPORT@", transport)
        .replace("@ADMIN_TLS@", " ssl" if direct == "true" else "")
        .replace("@HOSTS@", " ".join(hosts))
        .replace("@LIMIT@", str(int(env.get("MAX_UPLOAD_MB", "50")) + 1))
    )


def initialize(repo):
    # Keep the bootstrap password out of supervisor and its child processes.
    password = os.environ.pop("ADMIN_PASSWORD", None)
    repo.setup(os.environ.get("ADMIN_USERNAME", "admin"), password or None)


def main():
    Path("/etc/nginx/nginx.conf").write_text(config(os.environ))
    subprocess.run(["nginx", "-t"], check=True)
    os.umask(0o007)
    for path, owner, mode in [("/data", 2301, 0o2770), ("/releases", 2302, 0o755)]:
        os.chown(path, owner, 2300)
        os.chmod(path, mode)
    repo = Repo()
    initialize(repo)
    for path in [repo.media, *repo.root.glob("site.sqlite*")]:
        os.chown(path, 2301, 2300)
        os.chmod(path, 0o2770 if path.is_dir() else 0o660)
    os.execvp(
        "supervisord", ["supervisord", "-n", "-c", "/etc/supervisor/supervisord.conf"]
    )


if __name__ == "__main__":
    main()
