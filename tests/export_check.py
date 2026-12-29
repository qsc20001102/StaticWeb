import re
import sys
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory

with TemporaryDirectory() as d, zipfile.ZipFile(sys.argv[1]) as z:
    names = z.namelist()
    assert len(names) == len(set(names))
    assert all(
        (Path(d) / n).resolve().is_relative_to(Path(d).resolve())
        and not n.startswith("/")
        and "\\" not in n
        and ".." not in n
        for n in names
    )
    assert all(
        n in ("index.html", "about/index.html", "404.html", "robots.txt", "sitemap.xml")
        or n in ("articles/index.html", "articles/valley/index.html")
        or re.fullmatch(r"articles/n[a-f0-9]{32}/index.html", n)
        or re.fullmatch(r"(category|tag)/[1-9][0-9]*/index.html", n)
        or n.startswith("assets/")
        for n in names
    )
    z.extractall(d)
    with ThreadingHTTPServer(
        ("127.0.0.1", 0), partial(SimpleHTTPRequestHandler, directory=d)
    ) as server:
        print(server.server_port, flush=True)
        server.serve_forever()
