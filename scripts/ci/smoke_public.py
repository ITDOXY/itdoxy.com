import os
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPRedirectHandler
from xml.etree import ElementTree

from check_public_site import check_public_site


JAVASCRIPT_TYPES = {"application/javascript", "application/x-javascript",
                    "text/javascript", "text/x-javascript"}
HTML_TYPES = {"text/html"}
CONTENT_TYPES = {".html": HTML_TYPES, ".css": {"text/css"},
                 ".js": JAVASCRIPT_TYPES, ".mjs": JAVASCRIPT_TYPES}
MISSING_PAGE = "/release-check-not-found/"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        return None


def smoke_public(origin, directory):
    opener = build_opener(NoRedirect())

    def check(route, status=200, expected=None, content_types=None):
        url = origin + route
        try:
            try:
                response = opener.open(url, timeout=15)
            except HTTPError as error:
                response = error
            with response:
                if response.url != url:
                    raise ValueError(f"Перенаправление на {response.url}")
                if response.status != status:
                    raise ValueError(f"HTTP {response.status}, ожидался {status}.")
                if content_types:
                    content_type = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
                    if content_type not in content_types:
                        raise ValueError(f"Неверный Content-Type ({content_type or 'отсутствует'}).")
                if expected is not None and response.read(len(expected) + 1) != expected:
                    raise ValueError("Ответ отличается от артефакта.")
        except (OSError, ValueError) as error:
            raise ValueError(f"{url} — {error}") from error

    for route, file in check_public_site(directory, origin).items():
        path = directory / file
        check(route, expected=path.read_bytes(), content_types=CONTENT_TYPES.get(path.suffix.lower()))
    check(MISSING_PAGE, status=404, expected=(directory / "404.html").read_bytes(), content_types=HTML_TYPES)


if __name__ == "__main__":
    try:
        smoke_public(os.environ.get("APP_ORIGIN", ""), Path(sys.argv[1]))
    except (OSError, ValueError, ElementTree.ParseError) as error:
        sys.exit(str(error))
