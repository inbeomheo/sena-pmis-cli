from __future__ import annotations

from dataclasses import dataclass
from http.cookiejar import MozillaCookieJar
from pathlib import Path
from typing import Iterable
from urllib.parse import urlencode
from urllib.request import HTTPCookieProcessor, Request, build_opener

from .config import SiteProfile
from .parser import WorkerItem, extract_hidden_fields, parse_inout_events, InOutEvent
from .rsa import rsa_encrypt_hex

BASE_URL = "https://sena.doallpmis.com"
LOGIN_URL = BASE_URL + "/"
INOUT_PATH = "/Manpower/ManpowerStatus/InOut_List.aspx"


@dataclass(frozen=True)
class LoginResult:
    ok: bool
    url: str
    body_length: int
    message: str


class PMISClient:
    def __init__(self, cookie_path: Path | None = None, timeout: int = 30) -> None:
        self.cookie_path = cookie_path or (Path.home() / ".cache" / "sena-pmis" / "cookies.txt")
        self.cookie_path.parent.mkdir(parents=True, exist_ok=True)
        self.cookies = MozillaCookieJar(str(self.cookie_path))
        if self.cookie_path.exists():
            try:
                self.cookies.load(ignore_discard=True, ignore_expires=True)
            except Exception:
                pass
        self.opener = build_opener(HTTPCookieProcessor(self.cookies))
        self.timeout = timeout

    def _request(self, url: str, data: dict[str, str] | None = None, referer: str | None = None) -> tuple[str, str]:
        encoded = None
        headers = {
            "User-Agent": "Mozilla/5.0 sena-pmis-cli/0.1",
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        }
        if referer:
            headers["Referer"] = referer
        if data is not None:
            encoded = urlencode(data).encode("utf-8")
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        req = Request(url, data=encoded, headers=headers)
        with self.opener.open(req, timeout=self.timeout) as resp:
            raw = resp.read()
            html = raw.decode("utf-8", "replace")
            final_url = resp.geturl()
        return final_url, html

    def save_cookies(self) -> None:
        self.cookie_path.parent.mkdir(parents=True, exist_ok=True)
        self.cookies.save(ignore_discard=True, ignore_expires=True)
        self.cookie_path.chmod(0o600)

    def login(self, profile: SiteProfile) -> LoginResult:
        _, html = self._request(LOGIN_URL)
        fields = extract_hidden_fields(html)
        modulus = fields.get("RSAModulus")
        exponent = fields.get("RSAExponent")
        if not modulus or not exponent:
            return LoginResult(False, LOGIN_URL, len(html), "login page did not include RSA fields")
        post = {
            "__VIEWSTATE": fields.get("__VIEWSTATE", ""),
            "__VIEWSTATEGENERATOR": fields.get("__VIEWSTATEGENERATOR", ""),
            "__EVENTVALIDATION": fields.get("__EVENTVALIDATION", ""),
            "hidID": rsa_encrypt_hex(profile.username, modulus, exponent),
            "hidPassword": rsa_encrypt_hex(profile.password, modulus, exponent),
            "txtUserID": "",
            "txtPassword": "",
            "btnSignIn": "로그인",
            "hidChecked": "N",
        }
        final_url, body = self._request(LOGIN_URL, post, referer=LOGIN_URL)
        self.save_cookies()
        ok = self.is_logged_in_html(body)
        message = "logged in" if ok else self._login_failure_message(body)
        return LoginResult(ok, final_url, len(body), message)

    def check(self) -> LoginResult:
        final_url, body = self._request(LOGIN_URL)
        ok = self.is_logged_in_html(body)
        return LoginResult(ok, final_url, len(body), "session valid" if ok else "not logged in")

    @staticmethod
    def is_logged_in_html(html: str) -> bool:
        return ("로그인 하셨습니다" in html or "님 로그인" in html) and "txtPassword" not in html

    @staticmethod
    def _login_failure_message(html: str) -> str:
        for token in ["비밀번호", "아이디", "로그인", "alert("]:
            if token in html:
                return "login failed or still on login page"
        return "login failed"

    def fetch_inout_html(self, profile: SiteProfile, worker: WorkerItem, work_date: str) -> str:
        query = {
            "pjt_cd": profile.project,
            "mnu_cd": "L3_DailyStatusSearch",
            "internal_type": "N",
            "group_type": "L3_ManpowerList",
            # Already URL-encoded by frontend; append manually below to avoid %25 double-encoding.
            "mpw_type": worker.mpw_type,
            "work_date": work_date,
        }
        base = BASE_URL + INOUT_PATH + "?" + urlencode(query)
        url = base + "&mpw_idx=" + worker.mpw_idx + "&mpw_chk_idx=" + worker.mpw_chk_idx
        _, html = self._request(url, referer=LOGIN_URL)
        if "<title>로그인" in html or "Login.aspx" in html or len(html) < 1000:
            raise RuntimeError("session expired, wrong project, or invalid worker token")
        return html

    def fetch_inout_events(self, profile: SiteProfile, workers: Iterable[WorkerItem], work_date: str) -> list[tuple[WorkerItem, list[InOutEvent]]]:
        out: list[tuple[WorkerItem, list[InOutEvent]]] = []
        for worker in workers:
            html = self.fetch_inout_html(profile, worker, work_date)
            out.append((worker, parse_inout_events(html, work_date)))
        return out
