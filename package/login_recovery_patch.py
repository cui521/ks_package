import time

from playwright.sync_api import BrowserContext

from .promoter import LOGIN_HINTS, LoginExpiredError, Promoter, PromoterX
from .users import User

_ORIGINAL_GET_BASE = PromoterX.get_base
_ORIGINAL_GET_DHFX = PromoterX.get_dhfx
_ORIGINAL_GET_DHSP_SPYL = PromoterX.get_dhsp_spyl
_ORIGINAL_GET_TGXH_PAY_GMV_3M = PromoterX.get_tgxh_pay_gmv_3m
_ORIGINAL_RESOLVE_PROMOTER_BY_SEARCH = PromoterX._resolve_promoter_by_search
FETCH_RETRY_ATTEMPTS = 2
FETCH_RETRY_WAIT_SECONDS = 3
HIDDEN_VALUE = "隐藏"
BASE_PLACEHOLDERS = {
    "达人信息": ["姓名", "快手ID", "数据更新于"],
    "概况": [
        "粉丝数",
        "推广商品数",
        "合作店铺数",
        "分销销售额",
        "带货直播次数",
        "场均销售额",
        "进入直播间人数",
        "直播GPM",
        "带货视频数量",
        "带货视频播放量",
        "带货短视频销售额",
        "单视频平均观看人数",
        "单视频平均销售额",
        "视频GPM",
    ],
    "达人匹配度": [
        "综合匹配度",
        "综合匹配度描述",
        "商品匹配度",
        "粉丝匹配度",
        "历史带货匹配",
    ],
}
DHFX_PLACEHOLDERS = {
    "带货分析_近30天": [
        "总销售额",
        "推广商品数量",
        "合作店铺数量",
        "平均客单价",
        "场均观看人数",
        "场均销售额",
    ]
}
DHSP_PLACEHOLDERS = {"带货商品_食品饮料类": ["total"]}
TGXH_PLACEHOLDERS = {
    "推广效果_近3个月": [
        "支付GMV总和",
        "支付GMV总和_分",
        "记录数",
        "开始日期",
        "结束日期",
        "历史总GMV",
        "历史总GMV_分",
        "历史累计记录数",
    ],
    "推广效果_GMV历史": [
        "历史总GMV",
        "历史总GMV_分",
        "最近查询3个月GMV",
        "最近查询3个月GMV_分",
        "最近查询开始日期",
        "最近查询结束日期",
        "累计记录数",
        "本次窗口记录数",
        "本次替换记录数",
    ],
}


def _patched_resolve_promoter_by_search(self, promoter: Promoter, cur_user: User):
    self._active_user = cur_user
    return _ORIGINAL_RESOLVE_PROMOTER_BY_SEARCH(self, promoter, cur_user)


def _patched_is_login_url(url: str):
    lowered = str(url or "").lower()
    return (
        "login.kwaixiaodian.com" in lowered
        or "/passport/login" in lowered
        or "/user/login" in lowered
    )


def _patched_contains_login_hint(text: str):
    text = str(text or "")
    lowered = text.lower()
    extra_hints = (
        "login.kwaixiaodian.com",
        "/passport/login",
        "passport-login",
        "login-container",
        "qr-login",
        "user/login",
    )
    return any(hint in text for hint in LOGIN_HINTS) or any(
        hint in lowered for hint in extra_hints
    )


def _patched_page_requires_login(self, url: str, content: str):
    return self._is_login_url(url) or self._contains_login_hint(content)


def _patched_ensure_not_login_page(
    self, promoter: Promoter, url: str, content: str
):
    if self._page_requires_login(url, content):
        raise LoginExpiredError(
            f"{promoter.log_prefix} login page detected, retry required."
        )


def _ensure_placeholder_sections(promoter: Promoter, placeholders: dict):
    for section, keys in placeholders.items():
        section_data = promoter.table.setdefault(section, {})
        if not isinstance(section_data, dict):
            section_data = {}
            promoter.table[section] = section_data

        for key in keys:
            if section_data.get(key) in ("", None):
                section_data[key] = HIDDEN_VALUE


def _salvage_hidden_base_data(promoter: Promoter):
    detail = promoter.table.get("达人信息")
    if not isinstance(detail, dict):
        return False

    visible_markers = [
        detail.get("姓名"),
        detail.get("快手ID"),
        promoter.table.get("概况", {}).get("粉丝数")
        if isinstance(promoter.table.get("概况"), dict)
        else None,
    ]
    if not any(value not in ("", None) for value in visible_markers):
        return False

    _ensure_placeholder_sections(promoter, BASE_PLACEHOLDERS)
    return True


def _patched_open_effect_list(self, promoter: Promoter, context: BrowserContext):
    page = context.new_page()
    try:
        response = page.goto(
            "https://cps.kwaixiaodian.com/pc/cps/data/effectList",
            wait_until="networkidle",
            timeout=60000,
        )
        content = page.content()
        if self._page_requires_login(page.url, content):
            return False
        if response is not None and response.status != 200:
            print(
                f"{promoter.log_prefix} effectList warm-up failed "
                f"(status={response.status})"
            )
            return False
        return True
    finally:
        page.close()


def _patched_recover_after_login_issue(
    self,
    promoter: Promoter,
    cur_user: User,
    context: BrowserContext,
    retry_index: int,
    retry_wait_seconds: int,
):
    self._sync_user_cookies(cur_user, context)
    if self._validate_json_auth(promoter, cur_user) is True:
        self._open_effect_list(promoter, context)
        self._sync_user_cookies(cur_user, context)
        print(
            f"{promoter.log_prefix} transient login page recovered "
            f"without waiting (retry={retry_index})"
        )
        return True

    print(
        f"{promoter.log_prefix} login issue detected, wait "
        f"{retry_wait_seconds}s before recovery (retry={retry_index})"
    )

    wait_seconds = retry_wait_seconds
    for warm_up_attempt in range(1, 3):
        if wait_seconds > 0:
            time.sleep(wait_seconds)

        if self._open_effect_list(promoter, context) is not True:
            wait_seconds = 2
            continue

        self._sync_user_cookies(cur_user, context)
        if self._validate_json_auth(promoter, cur_user) is True:
            print(
                f"{promoter.log_prefix} session recovered after "
                f"effectList warm-up #{warm_up_attempt}"
            )
            return True

        wait_seconds = 2

    return False


def _patched_get_base(self, promoter: Promoter, context: BrowserContext):
    cur_user = getattr(self, "_active_user", None)
    self._active_context = context
    last_result = False

    for retry_index in range(FETCH_RETRY_ATTEMPTS + 1):
        try:
            result = _ORIGINAL_GET_BASE(self, promoter, context)
        except LoginExpiredError:
            if cur_user is None:
                raise

            self._sync_user_cookies(cur_user, context)
            if self._validate_json_auth(promoter, cur_user) is not True:
                raise

            print(
                f"{promoter.log_prefix} detail page looked logged out, "
                "warming session and retrying once"
            )
            self._open_effect_list(promoter, context)
            time.sleep(2)
            result = _ORIGINAL_GET_BASE(self, promoter, context)

        last_result = result
        if result is not False:
            return result

        if retry_index >= FETCH_RETRY_ATTEMPTS:
            break

        print(
            f"{promoter.log_prefix} detail page data incomplete, "
            f"retrying in {FETCH_RETRY_WAIT_SECONDS}s "
            f"({retry_index + 1}/{FETCH_RETRY_ATTEMPTS})"
        )
        if cur_user is not None:
            self._sync_user_cookies(cur_user, context)
            if self._validate_json_auth(promoter, cur_user) is True:
                self._open_effect_list(promoter, context)
                self._sync_user_cookies(cur_user, context)
        time.sleep(FETCH_RETRY_WAIT_SECONDS)

    if _salvage_hidden_base_data(promoter):
        print(
            f"{promoter.log_prefix} detail page opened but some fields stayed hidden, "
            "writing hidden placeholders and continuing"
        )
        return True

    return last_result


def _retry_json_fetch(
    self,
    method_name: str,
    original_method,
    promoter: Promoter,
    cur_user: User,
    placeholder_sections: dict | None = None,
    *args,
    **kwargs,
):
    context = getattr(self, "_active_context", None)

    for retry_index in range(FETCH_RETRY_ATTEMPTS + 1):
        result = original_method(self, promoter, cur_user, *args, **kwargs)
        if result is not False:
            return result

        if retry_index >= FETCH_RETRY_ATTEMPTS:
            return result

        print(
            f"{promoter.log_prefix} {method_name} returned no data, "
            f"retrying in {FETCH_RETRY_WAIT_SECONDS}s "
            f"({retry_index + 1}/{FETCH_RETRY_ATTEMPTS})"
        )

        if context is not None:
            self._sync_user_cookies(cur_user, context)
            if self._validate_json_auth(promoter, cur_user) is True:
                self._open_effect_list(promoter, context)
                self._sync_user_cookies(cur_user, context)

        time.sleep(FETCH_RETRY_WAIT_SECONDS)

    if placeholder_sections:
        _ensure_placeholder_sections(promoter, placeholder_sections)
        print(
            f"{promoter.log_prefix} {method_name} stayed unavailable, "
            "writing hidden placeholders"
        )

    return False


def _patched_get_dhfx(self, promoter: Promoter, cur_user: User):
    return _retry_json_fetch(
        self,
        "cargo analysis",
        _ORIGINAL_GET_DHFX,
        promoter,
        cur_user,
        placeholder_sections=DHFX_PLACEHOLDERS,
    )


def _patched_get_dhsp_spyl(self, promoter: Promoter, cur_user: User):
    return _retry_json_fetch(
        self,
        "food item list",
        _ORIGINAL_GET_DHSP_SPYL,
        promoter,
        cur_user,
        placeholder_sections=DHSP_PLACEHOLDERS,
    )


def _patched_get_tgxh_pay_gmv_3m(
    self,
    promoter: Promoter,
    cur_user: User,
    plan_type: int = 0,
    limit: int = 200,
):
    return _retry_json_fetch(
        self,
        "effect gmv",
        _ORIGINAL_GET_TGXH_PAY_GMV_3M,
        promoter,
        cur_user,
        placeholder_sections=TGXH_PLACEHOLDERS,
        plan_type=plan_type,
        limit=limit,
    )


def install():
    if getattr(PromoterX, "_soft_login_patch_installed", False):
        return

    PromoterX._soft_login_patch_installed = True
    PromoterX._resolve_promoter_by_search = _patched_resolve_promoter_by_search
    PromoterX._is_login_url = staticmethod(_patched_is_login_url)
    PromoterX._contains_login_hint = staticmethod(_patched_contains_login_hint)
    PromoterX._page_requires_login = _patched_page_requires_login
    PromoterX._ensure_not_login_page = _patched_ensure_not_login_page
    PromoterX._open_effect_list = _patched_open_effect_list
    PromoterX._recover_after_login_issue = _patched_recover_after_login_issue
    PromoterX.get_base = _patched_get_base
    PromoterX.get_dhfx = _patched_get_dhfx
    PromoterX.get_dhsp_spyl = _patched_get_dhsp_spyl
    PromoterX.get_tgxh_pay_gmv_3m = _patched_get_tgxh_pay_gmv_3m


install()
