from copy import deepcopy
import time

from requests.cookies import RequestsCookieJar

from .env import path_users_json
from .utility import read_dict

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)


class User:
    def __init__(self, user_name: str):
        self.user_name = None
        self.user_agent = None
        self.cookies = None
        self.cookies_dict = None
        self.cookies_json = None
        self.cookies_jar = None
        self.expired_cookie_names = []
        self.is_valid = self.login(user_name)

    @staticmethod
    def _normalize_same_site(value):
        if value is None:
            return None

        normalized = str(value).strip().lower()
        mapping = {
            "none": "None",
            "no_restriction": "None",
            "lax": "Lax",
            "strict": "Strict",
        }
        return mapping.get(normalized)

    @staticmethod
    def _get_cookie_expiration(item: dict):
        expiration = item.get("expirationDate")
        if expiration is None:
            expiration = item.get("expires")

        if expiration in (None, "", -1):
            return None

        try:
            return float(expiration)
        except (TypeError, ValueError):
            return None

    def _build_cookie_state(self, cookies_json):
        now = time.time()
        cookies_text = []
        browser_cookies = []
        cookies_jar = RequestsCookieJar()
        expired_cookie_names = []

        for raw_cookie in cookies_json or []:
            cookie = deepcopy(raw_cookie)
            expires = self._get_cookie_expiration(cookie)

            if expires is not None and expires <= now:
                expired_cookie_names.append(cookie.get("name", "<unknown>"))
                continue

            browser_cookie = {
                "name": cookie["name"],
                "value": cookie["value"],
                "domain": cookie.get("domain"),
                "path": cookie.get("path", "/"),
                "httpOnly": bool(cookie.get("httpOnly", False)),
                "secure": bool(cookie.get("secure", False)),
            }

            if expires is not None:
                browser_cookie["expires"] = expires

            same_site = self._normalize_same_site(cookie.get("sameSite"))
            if same_site is not None:
                browser_cookie["sameSite"] = same_site

            browser_cookies.append(browser_cookie)
            cookies_text.append(f"{browser_cookie['name']}={browser_cookie['value']}")
            cookies_jar.set(
                browser_cookie["name"],
                browser_cookie["value"],
                domain=browser_cookie.get("domain"),
                path=browser_cookie.get("path", "/"),
            )

        self.cookies_json = browser_cookies
        self.cookies_jar = cookies_jar
        self.cookies = "; ".join(cookies_text)
        self.expired_cookie_names = expired_cookie_names

    def login(self, user_name: str) -> bool:
        users = read_dict(path_users_json, default={})
        user_info = users.get(user_name)

        if not user_info:
            print(f"login failed: user not found -> {user_name}")
            return False

        self.user_name = user_name
        self.user_agent = user_info.get("user_agent", DEFAULT_USER_AGENT)
        self._build_cookie_state(user_info.get("cookies_json", []))

        print(
            "login ok: "
            f"{self.user_name}, cookies={len(self.cookies_json)}, "
            f"expired_skipped={len(self.expired_cookie_names)}"
        )
        return True

    def update_cookies(self, cookies_json):
        self._build_cookie_state(cookies_json)
        return len(self.cookies_json)
