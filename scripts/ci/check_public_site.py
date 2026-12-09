import argparse
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import sys
from urllib.parse import quote, unquote, urljoin, urlsplit
from xml.etree import ElementTree


def srcset_urls(value):
    while value := value.lstrip(" ,\t\n\r\f"):
        url, *rest = value.split(maxsplit=1)
        yield url.rstrip(",")
        value = rest[0] if rest else ""
        if not url.endswith(","):
            value = value.partition(",")[2]


class PageReferences(HTMLParser):
    def __init__(self):
        super().__init__()
        self.assets = []
        self.covers = []
        self.content_images = []
        self.content_depth = 0
        self.links = []
        self.canonicals = []
        self.is_article = False

    def handle_starttag(self, tag, attributes):
        attrs = {key: value or "" for key, value in attributes}
        if tag == "div" and (self.content_depth or "post-content" in attrs.get("class", "").split()):
            self.content_depth += 1
        if tag == "a":
            self.links.append(attrs.get("href", ""))
        if tag == "script":
            self.assets.append(attrs.get("src", ""))
        if tag in {"img", "source"}:
            images = [attrs.get("src", "")] if tag == "img" else []
            images.extend(srcset_urls(attrs.get("srcset", "")))
            self.assets.extend(images)
            if self.content_depth:
                self.content_images.extend(images)
        if tag == "video":
            self.assets.append(attrs.get("poster", ""))
        if tag == "link":
            rel = set(attrs.get("rel", "").lower().split())
            if "canonical" in rel:
                self.canonicals.append(attrs.get("href", "").strip())
            if rel & {"stylesheet", "modulepreload"} or (
                "preload" in rel and attrs.get("as", "").lower() in {"style", "script", "image"}
            ):
                self.assets.append(attrs.get("href", ""))
                self.assets.extend(srcset_urls(attrs.get("imagesrcset", "")))
        if tag == "meta":
            prop = attrs.get("property", "").lower()
            content = attrs.get("content", "")
            if prop in {"og:image", "og:image:url", "og:image:secure_url"}:
                self.covers.append(content)
            if prop == "og:type" and content.strip().lower() == "article":
                self.is_article = True
            if attrs.get("name", "").lower() == "twitter:image":
                self.assets.append(content)

    def handle_endtag(self, tag):
        if tag == "div" and self.content_depth:
            self.content_depth -= 1


def local_target(page_url, value, origin):
    value = value.strip()
    if not value or value.startswith("#"):
        return None
    url = urlsplit(urljoin(page_url, value))
    if f"{url.scheme}://{url.netloc.lower()}" != origin:
        return None
    return unquote(url.path, errors="strict").lstrip("/")


def check_page_references(directory, origin, sitemap_pages):
    checked_assets = set()
    checked_links = set()
    public_assets = {}
    covers = []
    article_covers = []
    home_covers = set()
    article_images = []
    for html in sorted(directory.rglob("*.html")):
        page = html.relative_to(directory)
        if html.is_symlink() or not html.is_file():
            raise ValueError(f"{page}: ожидался обычный HTML-файл.")
        route = page.as_posix()
        if page.name == "index.html":
            route = route.removesuffix("index.html")
        page_url = origin + "/" + quote(route)
        markup = PageReferences()
        markup.feed(html.read_text(encoding="utf-8"))
        markup.close()
        if page in sitemap_pages and markup.canonicals != [sitemap_pages[page]]:
            raise ValueError(f"{page}: ожидался один canonical с адресом {sitemap_pages[page]}.")
        for value in (*markup.assets, *markup.covers):
            asset = local_target(page_url, value, origin)
            if asset is None or asset in checked_assets:
                continue
            path = directory / asset
            resolved = path.resolve()
            if ".." in Path(asset).parts or not resolved.is_relative_to(directory):
                raise ValueError(f"{page}: ресурс /{asset} за пределами сборки.")
            if path != resolved or not path.is_file() or not path.stat().st_size:
                raise ValueError(f"{page}: ресурс /{asset} отсутствует или пуст.")
            checked_assets.add(asset)
            if path.suffix.lower() in {".css", ".js", ".mjs"}:
                public_assets["/" + quote(asset)] = path.relative_to(directory)
        page_covers = [local_target(page_url, value, origin) for value in markup.covers]
        covers.extend(page_covers)
        if not route:
            home_covers.update(page_covers)
        if markup.is_article:
            article_covers.extend(page_covers)
            article_images.extend(local_target(page_url, value, origin) for value in markup.content_images)
        for value in markup.links:
            target = local_target(page_url, value, origin)
            if target is None or target in checked_links:
                continue
            path = directory / target
            candidates = [path / "index.html"]
            if target and not target.endswith("/"):
                candidates.append(path)
            if ".." in Path(target).parts or not any(
                candidate.resolve() == candidate and candidate.is_file()
                for candidate in candidates
            ):
                raise ValueError(f"{page}: внутренняя ссылка /{target} ведёт на отсутствующую страницу или файл.")
            checked_links.add(target)
    cover = next((asset for asset in article_covers if asset and asset not in home_covers), None)
    if cover is None:
        cover = next((asset for asset in covers if asset), None)
    article_image = next((asset for asset in article_images if asset and asset != cover), None)
    for asset in (cover, article_image):
        if asset:
            public_assets["/" + quote(asset)] = Path(asset)
    return public_assets


def validate_origin(origin):
    base = urlsplit(origin)
    if base.scheme != "https" or not base.hostname or origin != f"https://{base.netloc}" or base.username:
        raise ValueError("APP_ORIGIN должен быть HTTPS-адресом сайта без пути.")


def check_robots_origin(robots, origin, source):
    sitemaps = []
    for line in robots.splitlines():
        name, _, value = line.split("#", 1)[0].partition(":")
        if name.strip().lower() == "sitemap":
            sitemaps.append(value.strip())
    expected = f"{origin}/sitemap.xml"
    if sitemaps != [expected]:
        raise ValueError(f"{source}: ожидалась ровно одна директива Sitemap с адресом {expected}.")


def check_sitemap(directory, origin):
    sitemap = ElementTree.fromstring((directory / "sitemap.xml").read_bytes())
    locations = {entry.text for entry in sitemap.findall("./{*}url/{*}loc")}
    if origin + "/" not in locations or any(
        not location or not location.startswith(origin + "/") for location in locations
    ):
        raise ValueError("sitemap.xml содержит неверные адреса сайта.")

    pages = {}
    for location in sorted(locations):
        url = urlsplit(location)
        route = unquote(url.path, errors="strict").lstrip("/")
        page = Path(route)
        if url.query or url.fragment or ".." in page.parts:
            raise ValueError(f"sitemap.xml: недопустимый адрес {location}.")
        if not route or route.endswith("/") or (directory / page).is_dir():
            page /= "index.html"
        path = directory / page
        if page.suffix != ".html" or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"sitemap.xml: для {location} отсутствует непустая HTML-страница {page}.")
        if pages.setdefault(page, location) != location:
            raise ValueError(f"sitemap.xml: для страницы {page} указано несколько адресов.")
    return pages


def check_public_site(directory, origin):
    validate_origin(origin)
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("Требуется каталог публичной сборки.")

    for path in directory.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"В публичной сборке найдена символическая ссылка: {path.relative_to(directory)}.")

    for name in (".git", ".agents", ".github", "docs", "openspec", "reports", "research", "work"):
        if (directory / name).exists() or (directory / name).is_symlink():
            raise ValueError(f"Служебный путь в публичной сборке: {name}")

    sitemap_pages = check_sitemap(directory, origin)
    locations = set(sitemap_pages.values())

    index = json.loads((directory / "index.json").read_bytes())
    if not isinstance(index, list):
        raise ValueError("index.json должен содержать массив страниц.")
    article = None
    for entry in index:
        if not isinstance(entry, dict) or not isinstance(entry.get("permalink"), str):
            continue
        permalink = entry["permalink"]
        if permalink.startswith("/") and not permalink.startswith("//"):
            permalink = origin + permalink
        if permalink in locations and permalink != origin + "/":
            article = urlsplit(permalink).path
            break
    if not article:
        raise ValueError("index.json не содержит страниц из sitemap.xml.")
    article_path = unquote(article, errors="strict").lstrip("/")
    if ".." in Path(article_path).parts:
        raise ValueError(f"Недопустимый путь страницы: {article}")

    files = {
        "/": "index.html",
        "/search/": "search/index.html",
        "/index.json": "index.json",
        "/sitemap.xml": "sitemap.xml",
        "/robots.txt": "robots.txt",
        article: Path(article_path) / "index.html",
    }
    for file in (*files.values(), "404.html"):
        path = directory / file
        if not path.is_file() or path.is_symlink() or not path.stat().st_size:
            raise ValueError(f"В сборке отсутствует непустой файл: {file}")
        if not path.resolve().is_relative_to(directory.resolve()):
            raise ValueError(f"Файл за пределами сборки: {file}")
    robots = (directory / "robots.txt").read_text(encoding="utf-8")
    check_robots_origin(robots, origin, "robots.txt публичной сборки")
    files.update(check_page_references(directory.resolve(), origin.lower(), sitemap_pages))
    return files


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Проверить публичную сборку или robots.txt целевого бакета.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("directory", type=Path, nargs="?")
    mode.add_argument("--bucket-origin", action="store_true", help="Прочитать robots.txt из stdin.")
    args = parser.parse_args()
    origin = os.environ.get("APP_ORIGIN", "")
    try:
        if args.bucket_origin:
            validate_origin(origin)
            check_robots_origin(sys.stdin.read(), origin, "robots.txt целевого бакета")
        else:
            check_public_site(args.directory, origin)
    except (OSError, ValueError, ElementTree.ParseError) as error:
        sys.exit(str(error))
