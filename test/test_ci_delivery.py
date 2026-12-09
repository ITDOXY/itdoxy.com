from email.message import Message
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import build_opener, HTTPSHandler
from urllib.response import addinfourl

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts" / "ci"))

from check_public_site import check_public_site
from smoke_public import smoke_public


ORIGIN = "https://example.test"
ARTICLE = "/%D1%82%D0%B5%D1%81%D1%82/"
HTML = "<!doctype html><title>Статья</title>"
ERROR_HTML = "<!doctype html><title>Страница не найдена</title>"
SITEMAP = f"<urlset><url><loc>{ORIGIN}/</loc></url><url><loc>{ORIGIN}{ARTICLE}</loc></url></urlset>"
ROBOTS = f"User-agent: *\nSitemap: {ORIGIN}/sitemap.xml\n"
INDEX = json.dumps([{"title": "Статья", "permalink": ORIGIN + ARTICLE}])
STYLESHEET = "/css/main.css"
SEARCH_SCRIPT = "/assets/search.js"
COVER = ARTICLE + quote("обложка.jpg")
ARTICLE_IMAGE = ARTICLE + quote("картинка.png")
MISSING_PAGE = "/release-check-not-found/"
CSS = "body { color: black }"
JS = "const search = true;"


class Response(io.BytesIO):
    def __init__(self, url, body, status=200, content_type="text/html"):
        super().__init__(body.encode() if isinstance(body, str) else body)
        self.url = url
        self.status = status
        self.headers = {"Content-Type": content_type}


class DeliveryTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name)
        self.site = self.directory / "public"
        self.log = self.directory / "aws.log"
        for file, body in {
            "index.html": HTML + (
                f'<link rel="canonical" href="{ORIGIN}/">'
                f'<link rel="preload stylesheet" href="{ORIGIN}{STYLESHEET}?v=1">'
            ),
            "search/index.html": HTML + f'<script src="../{SEARCH_SCRIPT.lstrip("/")}"></script>',
            "тест/index.html": HTML + (
                f'<link rel="canonical" href="{ORIGIN}{ARTICLE}">'
                '<meta property="og:type" content="article">'
                '<img src="/favicon.svg">'
                '<div class="post-content"><div>'
                '<img src="обложка.jpg">'
                '</div><img src="картинка.png?v=2" srcset="data:image/png;base64,AAAA 1x, вторая.png 2x">'
                '<img src="https://other.example/remote.png">'
                '</div>'
                f'<meta property="og:image" content="{ORIGIN}{ARTICLE}обложка.jpg">'
            ),
            "другая/index.html": f'<link rel="canonical" href="{ORIGIN}{ARTICLE}"><img src="схема.svg">',
            "404.html": ERROR_HTML,
            "favicon.svg": "<svg/>",
            "тест/картинка.png": "image",
            "тест/вторая.png": "image",
            "тест/обложка.jpg": "image",
            "другая/схема.svg": "<svg/>",
            STYLESHEET.lstrip("/"): CSS,
            SEARCH_SCRIPT.lstrip("/"): JS,
            "sitemap.xml": SITEMAP,
            "robots.txt": ROBOTS,
            "index.json": INDEX,
        }.items():
            path = self.site / file
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, encoding="utf-8")
        self.env = {
            **os.environ,
            "PATH": str(self.directory) + os.pathsep + os.environ["PATH"],
            "CALL_LOG": str(self.log),
            "APP_ORIGIN": ORIGIN,
            "S3_BUCKET": "test-bucket",
            "S3_ENDPOINT_URL": "https://objects.example.test",
            "S3_ROBOTS": ROBOTS,
        }

    def stub(self, name, script):
        path = self.directory / name
        path.write_text("#!/bin/sh\n" + script + "\n", encoding="utf-8")
        path.chmod(0o755)

    def run_script(self, name, *args, **env):
        return subprocess.run(
            ["sh", str(ROOT / "scripts" / "ci" / name), *args],
            env={**self.env, **env}, capture_output=True, text=True, check=False,
        )

    def test_artifact_checks_required_files_origin_and_private_paths(self):
        check_public_site(self.site, ORIGIN)
        with self.assertRaisesRegex(ValueError, "sitemap"):
            check_public_site(self.site, "https://wrong.test")
        private = self.site / "research"
        private.mkdir()
        with self.assertRaisesRegex(ValueError, "research"):
            check_public_site(self.site, ORIGIN)
        private.rmdir()
        (self.site / "index.json").unlink()
        with self.assertRaisesRegex(OSError, r"index\.json"):
            check_public_site(self.site, ORIGIN)

    def test_search_index_accepts_root_paths_and_requires_a_local_sitemap_page(self):
        index = self.site / "index.json"
        for link in (ARTICLE, ORIGIN + ARTICLE):
            with self.subTest(link=link):
                index.write_text(json.dumps([{"permalink": link}]), encoding="utf-8")
                self.assertIn(ARTICLE, check_public_site(self.site, ORIGIN))
        for link in ("/", "/missing/", "//other.test" + ARTICLE, "https://other.test" + ARTICLE):
            with self.subTest(link=link):
                index.write_text(json.dumps([{"permalink": link}]), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "index.json"):
                    check_public_site(self.site, ORIGIN)

    def test_sitemap_url_requires_a_generated_html_page(self):
        broken = SITEMAP.replace("</urlset>", f"<url><loc>{ORIGIN}/missing/</loc></url></urlset>")
        (self.site / "sitemap.xml").write_text(broken, encoding="utf-8")
        with self.assertRaisesRegex(ValueError, r"sitemap\.xml.*missing"):
            check_public_site(self.site, ORIGIN)

    def test_each_sitemap_page_requires_one_matching_canonical(self):
        page = self.site / "тест/index.html"
        original = page.read_text(encoding="utf-8")
        canonical = f'<link rel="canonical" href="{ORIGIN}{ARTICLE}">'
        cases = ("", f'<link rel="canonical" href="{ORIGIN}/">', canonical * 2)
        for replacement in cases:
            with self.subTest(replacement=replacement):
                page.write_text(original.replace(canonical, replacement), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, r"тест/index\.html.*canonical"):
                    check_public_site(self.site, ORIGIN)

    def test_any_symlink_in_artifact_is_rejected(self):
        hidden = self.site / ".hidden"
        hidden.mkdir()
        for name, target in (
            ("file-link", self.site / "robots.txt"),
            ("directory-link", self.site / "search"),
            ("dangling-link", self.directory / "missing"),
        ):
            link = hidden / name
            with self.subTest(name=name):
                link.symlink_to(target)
                try:
                    with self.assertRaisesRegex(ValueError, rf"символическая ссылка.*\.hidden/{name}"):
                        check_public_site(self.site, ORIGIN)
                finally:
                    link.unlink()

    def test_artifact_rejects_missing_or_empty_referenced_assets(self):
        for file in ("css/main.css", "assets/search.js", "тест/картинка.png",
                     "тест/вторая.png", "тест/обложка.jpg", "другая/схема.svg"):
            path = self.site / file
            expected = path.read_bytes()
            for missing in (True, False):
                with self.subTest(file=file, missing=missing):
                    if missing:
                        path.unlink()
                    else:
                        path.write_bytes(b"")
                    try:
                        with self.assertRaisesRegex(ValueError, file):
                            check_public_site(self.site, ORIGIN)
                    finally:
                        path.write_bytes(expected)

    def test_missing_resource_prevents_any_aws_call(self):
        (self.site / SEARCH_SCRIPT.lstrip("/")).unlink()
        self.stub("aws", 'printf "%s\\n" "$*" >> "$CALL_LOG"')
        result = self.run_script("s3.sh", str(self.site))
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(SEARCH_SCRIPT, result.stderr)
        self.assertFalse(self.log.exists())

    def test_artifact_checks_local_links_to_pages_and_files(self):
        source = self.site / "другая/index.html"
        with source.open("a", encoding="utf-8") as page:
            page.write(
                '<a href="../тест/?via=article#section">Статья</a>'
                f'<a href="{ORIGIN}{ARTICLE}картинка.png?v=2">Изображение</a>'
                '<a href="/robots.txt">Robots</a>'
                '<a href="/?from=link#top">Главная</a>'
                '<a href="#section">Раздел</a>'
                '<a href="https://other.example/missing/">Внешняя страница</a>'
                '<a href="mailto:hi@example.test">Почта</a>'
            )
        check_public_site(self.site, ORIGIN)
        with source.open("a", encoding="utf-8") as page:
            page.write('<a href="../удалённая/?old=1#intro">Удалённая статья</a>')
        with self.assertRaisesRegex(ValueError, r"другая/index\.html.*удалённая"):
            check_public_site(self.site, ORIGIN)

    def stub_s3(self):
        self.stub("aws", """printf '%s\\n' "$*" >> "$CALL_LOG"
case "$1 $2 $3" in
    's3api list-objects-v2 --bucket') step=list ;;
    's3 cp s3://test-bucket/robots.txt') step=read ;;
    's3 cp '*) step=upload ;;
    's3 sync '*) step=sync ;;
    *) exit 2 ;;
esac
count=$(wc -l < "$CALL_LOG" | tr -d ' ')
if [ "$step" = "${FAIL_STEP:-}" ] || [ "$count" = "${FAIL_AT:-}" ]; then exit 1; fi
if [ "$step" = read ]; then printf '%s' "$S3_ROBOTS"; fi""")

    def s3_read_calls(self):
        return [
            "s3api list-objects-v2 --bucket test-bucket --page-size 1 --max-items 1 "
            "--no-cli-pager --endpoint-url https://objects.example.test",
            "s3 cp s3://test-bucket/robots.txt - --only-show-errors --endpoint-url https://objects.example.test",
        ]

    def test_bucket_read_or_identity_failure_prevents_writes(self):
        self.stub_s3()
        cases = (
            ("list", ROBOTS, 1, "список объектов"),
            ("read", ROBOTS, 2, "robots.txt"),
            ("", "", 2, "robots.txt"),
            ("", "Sitemap: https://other.example/sitemap.xml\n", 2, "robots.txt"),
            ("", ROBOTS + f"Sitemap: {ORIGIN}/sitemap.xml\n", 2, "robots.txt"),
        )
        for fail_step, robots, call_count, error in cases:
            with self.subTest(step=fail_step, robots=robots):
                self.log.write_text("")
                result = self.run_script("s3.sh", str(self.site), FAIL_STEP=fail_step, S3_ROBOTS=robots)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(error, result.stderr)
                self.assertEqual(self.log.read_text().splitlines(), self.s3_read_calls()[:call_count])

    def test_uploads_resources_and_html_before_deleting(self):
        self.stub_s3()
        expected = [
            "s3 cp {site}/ s3://test-bucket/ --exclude *.html --recursive --no-follow-symlinks",
            "s3 cp {site}/ s3://test-bucket/ --exclude * --include *.html --recursive --no-follow-symlinks",
            "s3 sync {site}/ s3://test-bucket/ --delete --no-follow-symlinks",
        ]
        expected = [
            call.format(site=self.site) + " --endpoint-url https://objects.example.test"
            for call in expected
        ]
        expected = self.s3_read_calls() + expected
        for fail_at in ("", "3", "4", "5"):
            with self.subTest(fail_at=fail_at):
                self.log.write_text("")
                result = self.run_script("s3.sh", str(self.site), FAIL_AT=fail_at)
                self.assertEqual(result.returncode, int(bool(fail_at)), result.stderr)
                self.assertEqual(self.log.read_text().splitlines(), expected[:int(fail_at or "5")])
        self.log.write_text("")
        result = self.run_script("s3.sh", str(self.site), APP_ORIGIN="https://wrong.test")
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(self.log.read_text(), "")

    def test_only_current_main_sha_passes(self):
        self.stub("gh", 'printf "%s\\n" "$CURRENT_SHA"')
        for sha, code in (("current", 0), ("previous", 1)):
            result = self.run_script(
                "assert-main.sh", GITHUB_REPOSITORY="ITDOXY/itdoxy.com",
                GITHUB_SHA="current", CURRENT_SHA=sha,
            )
            self.assertEqual(result.returncode, code, result.stderr)

    def open_site(self, url, *, timeout):
        route = url.removeprefix(ORIGIN)
        if route == MISSING_PAGE:
            raise HTTPError(url, 404, "Not Found", {"Content-Type": "text/html; charset=utf-8"},
                            io.BytesIO(ERROR_HTML.encode()))
        files = {
            "/": "index.html", ARTICLE: "тест/index.html", "/search/": "search/index.html",
            "/sitemap.xml": "sitemap.xml", "/robots.txt": "robots.txt", "/index.json": "index.json",
            STYLESHEET: STYLESHEET.lstrip("/"), SEARCH_SCRIPT: SEARCH_SCRIPT.lstrip("/"),
            COVER: "тест/обложка.jpg", ARTICLE_IMAGE: "тест/картинка.png",
        }
        content_types = {STYLESHEET: "text/css; charset=utf-8", SEARCH_SCRIPT: "application/javascript"}
        body = (self.site / files[route]).read_bytes()
        return Response(url, body, content_type=content_types.get(route, "text/html"))

    def test_https_check_accepts_current_release(self):
        with patch("smoke_public.build_opener") as opener:
            opener.return_value.open.side_effect = self.open_site
            smoke_public(ORIGIN, self.site)
            image_urls = {
                args.args[0] for args in opener.return_value.open.call_args_list
                if args.args[0].endswith((".jpg", ".png", ".svg"))
            }
            self.assertEqual(image_urls, {ORIGIN + COVER, ORIGIN + ARTICLE_IMAGE})

    def test_https_check_checks_resource_bytes_types_and_missing_page(self):
        cases = (
            (ARTICLE, "Прежняя версия", 200, "text/html", ARTICLE),
            ("/index.json", "", 503, "text/html", r"index\.json.*503"),
            (STYLESHEET, "body { color: red }", 200, "text/css", r"main\.css.*отличается"),
            (SEARCH_SCRIPT, "", 200, "text/javascript", r"search\.js.*отличается"),
            (SEARCH_SCRIPT, JS, 200, "text/html", r"search\.js.*Content-Type"),
            (ARTICLE_IMAGE, b"", 404, "text/html", r"\.png.*404"),
            (COVER, b"\xff\xd8old", 200, "image/jpeg", r"\.jpg.*отличается"),
            (ARTICLE, (self.site / "тест/index.html").read_text(encoding="utf-8"), 200, "text/plain",
             ARTICLE + ".*Content-Type"),
            (MISSING_PAGE, ERROR_HTML, 200, "text/html", r"release-check-not-found/.*200"),
            (MISSING_PAGE, "Заглушка", 404, "text/html", r"release-check-not-found/.*отличается"),
            (MISSING_PAGE, ERROR_HTML, 404, "text/plain", r"release-check-not-found/.*Content-Type"),
            ("/search/", "", 302, "text/html", r"search/.*302"),
        )
        for route, body, status, content_type, error in cases:
            def open_with_override(url, *, timeout):
                if url == ORIGIN + route:
                    return Response(url, body, status, content_type)
                return self.open_site(url, timeout=timeout)

            with self.subTest(route=route, error=error), patch("smoke_public.build_opener") as opener:
                opener.return_value.open.side_effect = open_with_override
                with self.assertRaisesRegex(ValueError, error):
                    smoke_public(ORIGIN, self.site)

    def test_opener_stops_before_requesting_redirect_destination(self):
        from smoke_public import NoRedirect

        calls = []

        class RedirectingServer(HTTPSHandler):
            def https_open(self, request):
                calls.append(request.full_url)
                headers = Message()
                headers["Location"] = "https://other.example/destination"
                response = addinfourl(io.BytesIO(), headers, request.full_url, 302)
                response.msg = "Found"
                return response

        opener = build_opener(NoRedirect(), RedirectingServer())
        with self.assertRaises(HTTPError) as error:
            opener.open(ORIGIN + "/search/")
        error.exception.close()
        self.assertEqual(error.exception.code, 302)
        self.assertEqual(calls, [ORIGIN + "/search/"])
