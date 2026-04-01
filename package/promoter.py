import calendar
import json
import os
import time
from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

import requests
from playwright.sync_api import sync_playwright, BrowserContext
from lxml import html
from lxml.etree import _Element

from .ai_analysis import PromoterAIAnalyzer
from .env import path_promoters, path_test_txt
from .users import User
from .utility import read_dict, write_dict, write_text

EFFECT_OVERVIEW_3M_KEY = "推广效果_近3个月"
EFFECT_HISTORY_KEY = "推广效果_GMV历史"
LOGIN_HINTS = (
    "当前登录失效",
    "请重新登录",
    "扫码登录",
    "登录快手小店",
    "手机号登录",
)


class LoginExpiredError(RuntimeError):
    pass

class Promoter:
    def __init__(self, promoter_id):
        self.path_json = f"{path_promoters}\\{promoter_id}.json"
        self.table = read_dict(self.path_json)

        self.query_id = str(promoter_id)
        self.promoter_id = str(promoter_id)
        self.kwai_id = None
        self.nickname = None

    @property
    def log_prefix(self):
        _time = time.strftime("%Y-%m-%d %H:%M:%S",time.localtime())
        _id = self.promoter_id
        if self.query_id != self.promoter_id:
            _id = f"{self.query_id}->{self.promoter_id}"
        return f"[{_time} ID:{_id}]"

    def is_exists(self):
        return os.path.exists(self.path_json)

    def is_valid(self):
        item = self.table.get("达人信息")
        if item:
            for value in [item["姓名"], item["快手ID"], item["数据更新于"]]:
                if value=="":
                    return False
            return True
        return False

    def gen_path(self, path: str, ext: str, include_time: bool=False) -> str:
        if include_time==True:
            date = time.strftime("%Y%m%d",time.localtime())
            return os.path.join(path, f"{self.promoter_id}_{date}{ext}")
        else:
            return os.path.join(path, f"{self.promoter_id}{ext}")

    def write_json(self, path: str = path_promoters):
        path = self.gen_path(path, ".json", False)
        write_dict(self.table, path)
        print(f"{self.log_prefix} 写出文件：{path}")

class PromoterX:
    def __init__(self, promoter_ids: list[str], users: list[User]):
        self.promoter_ids = promoter_ids
        self.users = users
        self.ai_analyzer = PromoterAIAnalyzer()

    def _json_headers(self, cur_user: User):
        return {
            "accept": "application/json",
            "accept-language": "zh-CN,zh;q=0.9",
            "user-agent": cur_user.user_agent,
        }

    def _sync_user_cookies(self, cur_user: User, context: BrowserContext):
        latest_cookies = context.cookies()
        cur_user.update_cookies(latest_cookies)
        print(
            f"sync cookies from browser for {cur_user.user_name}: "
            f"{len(cur_user.cookies_json)} active cookies"
        )

    def _recover_after_login_issue(
        self,
        promoter: Promoter,
        cur_user: User,
        context: BrowserContext,
        retry_index: int,
        retry_wait_seconds: int,
    ):
        print(
            f"{promoter.log_prefix} 第 {retry_index} 次检测到登录异常，"
            f"等待 {retry_wait_seconds} 秒后尝试恢复..."
        )
        time.sleep(retry_wait_seconds)

        page = context.new_page()
        try:
            response = page.goto(
                "https://cps.kwaixiaodian.com/pc/cps/data/effectList",
                wait_until="networkidle",
                timeout=60000,
            )
            content = page.content()
            self._ensure_not_login_page(promoter, page.url, content)
            if response is not None and response.status != 200:
                print(
                    f"{promoter.log_prefix} 恢复登录态失败 "
                    f"(status={response.status})"
                )
                return False
        except LoginExpiredError:
            return False
        finally:
            page.close()

        self._sync_user_cookies(cur_user, context)
        return self._validate_json_auth(promoter, cur_user) is True

    def _validate_json_auth(self, promoter: Promoter, cur_user: User):
        _url = (
            "https://cps.kwaixiaodian.com/gateway/distribute/platform/"
            "seller/promoter/cargo/analysis/key/indicator"
            f"?promoterId={promoter.promoter_id}&timeRangeType=2"
        )

        try:
            response = requests.get(
                _url,
                headers=self._json_headers(cur_user),
                cookies=cur_user.cookies_jar,
                timeout=20,
            )
        except requests.RequestException as exc:
            print(f"{promoter.log_prefix} JSON auth check failed: {exc}")
            return False

        if response.status_code != 200:
            print(
                f"{promoter.log_prefix} JSON auth check failed "
                f"(status={response.status_code})"
            )
            return False

        try:
            json_data = response.json()
        except ValueError:
            preview = response.text[:200].replace("\n", " ")
            preview = preview.encode("ascii", "backslashreplace").decode("ascii")
            if self._is_login_url(response.url) or self._contains_login_hint(response.text):
                raise LoginExpiredError(
                    f"{promoter.log_prefix} JSON鉴权时检测到登录失效，请更新 cookie 后重试。"
                )
            print(f"{promoter.log_prefix} JSON auth check failed: invalid JSON response -> {preview}")
            return False

        if json_data.get("result") == 1:
            return True

        self._ensure_not_login_json(promoter, json_data)

        print(
            f"{promoter.log_prefix} JSON auth invalid: "
            f"{json_data.get('msg', '')} {json_data.get('error_msg', '')}"
        )
        return False

    @staticmethod
    def _subtract_months(cur_date: date, months: int) -> date:
        year = cur_date.year
        month = cur_date.month - months

        while month <= 0:
            year -= 1
            month += 12

        day = min(cur_date.day, calendar.monthrange(year, month)[1])
        return date(year, month, day)

    @staticmethod
    def _date_to_timestamp_ms(cur_date: date) -> int:
        return int(time.mktime(cur_date.timetuple()) * 1000)

    @staticmethod
    def _to_decimal(value) -> Decimal:
        if value in (None, ""):
            return Decimal("0")

        try:
            return Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            return Decimal("0")

    @staticmethod
    def _texts(node):
        return [text.strip() for text in node.xpath(".//text()") if text and text.strip()]

    @staticmethod
    def _console_safe(value):
        return str(value).encode("gbk", errors="backslashreplace").decode("gbk")

    @staticmethod
    def _is_login_url(url: str):
        return "login.kwaixiaodian.com" in str(url or "").lower()

    @staticmethod
    def _contains_login_hint(text: str):
        text = str(text or "")
        return any(hint in text for hint in LOGIN_HINTS)

    def _ensure_not_login_page(self, promoter: Promoter, url: str, content: str):
        if self._is_login_url(url) or self._contains_login_hint(content):
            raise LoginExpiredError(
                f"{promoter.log_prefix} 检测到登录页或登录失效提示，请更新 cookie 后重试。"
            )

    def _ensure_not_login_json(self, promoter: Promoter, json_data: dict):
        combined_text = " ".join(
            str(json_data.get(key, "")) for key in ("msg", "error_msg", "errorMsg", "message")
        )
        if self._contains_login_hint(combined_text):
            raise LoginExpiredError(
                f"{promoter.log_prefix} 接口返回登录失效，请更新 cookie 后重试。"
            )

    @staticmethod
    def _date_compact(cur_date: date) -> str:
        return cur_date.strftime("%Y%m%d")

    def _effect_record_key(self, item: dict) -> str:
        parts = [
            item.get("date", ""),
            item.get("promoterId", ""),
            item.get("itemId", ""),
            item.get("planType", ""),
            item.get("activityId", ""),
            item.get("activityUserId", ""),
            item.get("sellerId", ""),
            item.get("stepId", ""),
        ]
        return "|".join(str(part) for part in parts)

    def _build_effect_record(self, item: dict, promoter: Promoter, plan_type: int):
        return {
            "date": str(item.get("date", "")),
            "promoterId": str(item.get("promoterId", promoter.promoter_id)),
            "itemId": str(item.get("itemId", "")),
            "planType": int(item.get("planType", plan_type) or 0),
            "activityId": int(item.get("activityId", 0) or 0),
            "activityUserId": int(item.get("activityUserId", 0) or 0),
            "sellerId": int(item.get("sellerId", 0) or 0),
            "stepId": int(item.get("stepId", 0) or 0),
            "payOrderAmount": int(self._to_decimal(item.get("payOrderAmount", 0))),
            "payOrderNum": int(item.get("payOrderNum", 0) or 0),
            "totalPv": int(item.get("totalPv", 0) or 0),
            "totalUv": int(item.get("totalUv", 0) or 0),
        }

    def _update_effect_history(
        self,
        promoter: Promoter,
        current_records: list[dict],
        start_date: date,
        end_date: date,
        pay_gmv_total_fen: Decimal,
        plan_type: int,
    ):
        history_table = promoter.table.get(EFFECT_HISTORY_KEY, {})
        record_map = history_table.get("记录映射", {})
        if not isinstance(record_map, dict):
            record_map = {}

        start_compact = self._date_compact(start_date)
        end_compact = self._date_compact(end_date)

        retained_record_map = {}
        removed_count = 0
        for key, value in record_map.items():
            if not isinstance(value, dict):
                continue

            record_date = str(value.get("date", ""))
            record_plan_type = int(value.get("planType", plan_type) or 0)
            if record_plan_type == plan_type and start_compact <= record_date <= end_compact:
                removed_count += 1
                continue

            retained_record_map[key] = value

        for record in current_records:
            retained_record_map[self._effect_record_key(record)] = record

        history_total_fen = sum(
            int(self._to_decimal(value.get("payOrderAmount", 0)))
            for value in retained_record_map.values()
            if isinstance(value, dict)
        )
        history_total = (
            Decimal(history_total_fen) / Decimal("100")
        ).quantize(Decimal("0.00"), rounding=ROUND_HALF_UP)
        current_total = (
            pay_gmv_total_fen / Decimal("100")
        ).quantize(Decimal("0.00"), rounding=ROUND_HALF_UP)

        updated_history = {
            "历史总GMV": str(history_total),
            "历史总GMV_分": int(history_total_fen),
            "最近查询3个月GMV": str(current_total),
            "最近查询3个月GMV_分": int(pay_gmv_total_fen),
            "最近查询开始日期": start_date.isoformat(),
            "最近查询结束日期": end_date.isoformat(),
            "累计记录数": len(retained_record_map),
            "本次窗口记录数": len(current_records),
            "本次替换记录数": removed_count,
            "planType": plan_type,
            "记录映射": retained_record_map,
        }

        promoter.table[EFFECT_HISTORY_KEY] = updated_history
        promoter.table.setdefault(EFFECT_OVERVIEW_3M_KEY, {}).update(
            {
                "历史总GMV": str(history_total),
                "历史总GMV_分": int(history_total_fen),
                "历史累计记录数": len(retained_record_map),
            }
        )

        return updated_history

    def _missing_required_paths(self, promoter: Promoter):
        required_paths = [
            ("查询信息", "达人链接ID"),
            ("带货分析_近30天", "总销售额"),
            ("带货商品_食品饮料类", "total"),
            (EFFECT_OVERVIEW_3M_KEY, "支付GMV总和"),
            (EFFECT_HISTORY_KEY, "历史总GMV"),
        ]
        missing = []

        for parent_key, child_key in required_paths:
            parent_value = promoter.table.get(parent_key)
            if not isinstance(parent_value, dict):
                missing.append(f"{parent_key}.{child_key}")
                continue

            child_value = parent_value.get(child_key)
            if child_value in (None, ""):
                missing.append(f"{parent_key}.{child_key}")

        return missing

    def _should_skip_promoter(self, promoter: Promoter, ignore_valid: bool):
        if ignore_valid is not True:
            return False

        if promoter.is_exists() is not True or promoter.is_valid() is not True:
            return False

        missing = self._missing_required_paths(promoter)
        if missing:
            print(
                f"{promoter.log_prefix} 已有达人数据缺少字段，继续补抓："
                f"{', '.join(missing)}"
            )
            return False

        if self.ai_analyzer.enabled and self._needs_ai_analysis(promoter):
            print(f"{promoter.log_prefix} 已有达人数据，但缺少 AI 分析，继续补全。")
            return False

        print(
            f"{promoter.log_prefix} 该达人已存在，跳过！"
            f"(昵称：{self._console_safe(promoter.table['达人信息']['姓名'])}, "
            f"快手ID：{promoter.table['达人信息']['快手ID']}, "
            f"数据更新于：{promoter.table['达人信息']['数据更新于']})"
        )
        return True

    def _needs_ai_analysis(self, promoter: Promoter):
        analysis = promoter.table.get("ai_analysis")
        if not isinstance(analysis, dict):
            return True

        required_fields = [
            "summary",
            "recommendation_level",
            "fit_score",
            "audience_profile",
        ]
        for field in required_fields:
            if analysis.get(field) in (None, ""):
                return True

        return False

    def _can_run_ai_only(self, promoter: Promoter):
        if self.ai_analyzer.enabled is not True:
            return False

        if promoter.is_exists() is not True or promoter.is_valid() is not True:
            return False

        if self._missing_required_paths(promoter):
            return False

        return self._needs_ai_analysis(promoter)

    def _run_ai_analysis(self, promoter: Promoter):
        if self.ai_analyzer.enabled is not True:
            return False

        if self._needs_ai_analysis(promoter) is not True:
            print(f"{promoter.log_prefix} AI 分析已存在，跳过。")
            return True

        try:
            result = self.ai_analyzer.analyze(promoter)
        except requests.RequestException as exc:
            print(f"{promoter.log_prefix} AI 分析请求失败: {exc}")
            return False
        except (ValueError, json.JSONDecodeError) as exc:
            print(f"{promoter.log_prefix} AI 分析结果解析失败: {exc}")
            return False

        if not result:
            print(f"{promoter.log_prefix} AI 分析未返回有效结果。")
            return False

        promoter.table["ai_analysis"] = result
        print(
            f"{promoter.log_prefix} AI 分析完成: "
            f"recommendation={result.get('recommendation_level')}, "
            f"fit_score={result.get('fit_score')}"
        )
        return True

    def _resolve_promoter_by_search(self, promoter: Promoter, cur_user: User):
        _url = "https://cps.kwaixiaodian.com/distribute/pc/seller/promoter/search"
        _headers = self._json_headers(cur_user)
        _params = {"keyWord": promoter.query_id}

        try:
            response = requests.get(
                _url,
                params=_params,
                headers=_headers,
                cookies=cur_user.cookies_jar,
                timeout=20,
            )
        except requests.RequestException as exc:
            print(f"{promoter.log_prefix} 达人广场搜索失败: {exc}")
            return False

        if response.status_code != 200:
            print(
                f"{promoter.log_prefix} 达人广场搜索失败 "
                f"(status={response.status_code})"
            )
            return False

        try:
            json_data = response.json()
        except ValueError:
            preview = response.text[:200].replace("\n", " ")
            preview = preview.encode("ascii", "backslashreplace").decode("ascii")
            if self._is_login_url(response.url) or self._contains_login_hint(response.text):
                raise LoginExpiredError(
                    f"{promoter.log_prefix} 达人广场搜索时检测到登录失效，请更新 cookie 后重试。"
                )
            print(f"{promoter.log_prefix} 达人广场搜索失败: invalid JSON -> {preview}")
            return False

        self._ensure_not_login_json(promoter, json_data)

        if json_data.get("result") != 1:
            print(
                f"{promoter.log_prefix} 达人广场搜索失败: "
                f"{json_data.get('msg', '')} {json_data.get('error_msg', '')}"
            )
            return False

        promoter_list = json_data.get("data", {}).get("promoterList", [])
        if len(promoter_list) == 0:
            print(f"{promoter.log_prefix} 达人广场未搜索到结果: {promoter.query_id}")
            return False

        query_id = str(promoter.query_id).strip()
        target = None
        for item in promoter_list:
            user_id = str(item.get("userId", "")).strip()
            kwai_id = str(item.get("kwaiId", "")).strip()
            if query_id and (query_id == user_id or query_id == kwai_id):
                target = item
                break

        if target is None:
            target = promoter_list[0]

        resolved_id = str(target.get("userId", "")).strip()
        kwai_id = str(target.get("kwaiId", "")).strip()
        if resolved_id == "":
            resolved_id = kwai_id

        if resolved_id == "":
            print(f"{promoter.log_prefix} 达人广场搜索结果缺少可用ID")
            return False

        promoter.promoter_id = resolved_id
        promoter.kwai_id = kwai_id or promoter.kwai_id
        promoter.nickname = target.get("name") or promoter.nickname
        promoter.table.setdefault("查询信息", {}).update(
            {
                "输入ID": promoter.query_id,
                "达人链接ID": resolved_id,
                "页面快手ID": kwai_id,
                "搜索昵称": target.get("name", ""),
            }
        )

        if promoter.query_id != resolved_id or (kwai_id and promoter.query_id != kwai_id):
            print(
                f"{promoter.log_prefix} 达人广场搜索完成: 输入ID={promoter.query_id}, "
                f"达人链接ID={resolved_id}, 页面快手ID={kwai_id}"
            )

        return True

    def get(
        self,
        wait=0,
        keep_page_num=6,
        ignore_valid=True,
        batch_pause_every=0,
        batch_pause_seconds=0,
        login_retry_count=2,
        login_retry_wait_seconds=8,
    ):
        self.table = {}
        with sync_playwright() as playwright:
            self.browser = playwright.chromium.launch(headless=False)
            try:
                for cur_user in self.users:
                    extra_headers = {
                        "accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7",
                        "accept-encoding": "gzip, deflate, br, zstd",
                        "accept-language": "zh-CN,zh;q=0.9",
                        "user-agent": cur_user.user_agent,
                    }

                    context = self.browser.new_context(extra_http_headers=extra_headers)
                    try:
                        context.add_cookies(cur_user.cookies_json)

                        if cur_user.expired_cookie_names:
                            print(
                                f"skip expired cookies for {cur_user.user_name}: "
                                f"{', '.join(cur_user.expired_cookie_names)}"
                            )

                        json_auth_ready = False
                        queried_count = 0
                        stop_current_user = False
                        for promoter_id in self.promoter_ids:
                            promoter = Promoter(promoter_id)
                            queried_this_round = False
                            login_retry_used = 0
                            while True:
                                try:
                                    if self._can_run_ai_only(promoter):
                                        queried_this_round = True
                                        self._run_ai_analysis(promoter)
                                        promoter.write_json()
                                        break

                                    if len(context.pages) > keep_page_num:
                                        for page in context.pages[:-keep_page_num]:
                                            page.close()

                                    # 跳过已存在且有效的达人
                                    if self._should_skip_promoter(promoter, ignore_valid):
                                        break

                                    queried_this_round = True

                                    if self._resolve_promoter_by_search(promoter, cur_user) != True:
                                        break

                                    print(f"{promoter.log_prefix} 正在访问达人页面...")

                                    # 概况
                                    result = self.get_base(promoter, context)
                                    if result!=True:
                                        break

                                    if json_auth_ready is False:
                                        if self._validate_json_auth(promoter, cur_user) != True:
                                            self._sync_user_cookies(cur_user, context)
                                            if self._validate_json_auth(promoter, cur_user) != True:
                                                stop_current_user = True
                                                break
                                        json_auth_ready = True

                                    # 带货分析_近30天
                                    self.get_dhfx(promoter, cur_user)

                                    # 带货分析_近30天 带货商品_食品饮料
                                    self.get_dhsp_spyl(promoter, cur_user)

                                    # 推广效果_近3个月 支付GMV总和
                                    self.get_tgxh_pay_gmv_3m(promoter, cur_user)

                                    # 粉丝特性分析
                                    # self.get_fstxfx(promoter, cur_user)

                                    if self.ai_analyzer.enabled:
                                        self._run_ai_analysis(promoter)

                                    # end
                                    promoter.write_json()
                                    time.sleep(wait)
                                    break
                                except LoginExpiredError as exc:
                                    print(self._console_safe(exc))
                                    login_retry_used += 1
                                    json_auth_ready = False
                                    if login_retry_used > login_retry_count:
                                        print(
                                            f"{promoter.log_prefix} 连续 {login_retry_used} 次出现登录异常，"
                                            "停止当前账号后续查询。"
                                        )
                                        stop_current_user = True
                                        break

                                    recovered = self._recover_after_login_issue(
                                        promoter,
                                        cur_user,
                                        context,
                                        retry_index=login_retry_used,
                                        retry_wait_seconds=login_retry_wait_seconds,
                                    )
                                    if recovered is not True:
                                        continue

                                    print(f"{promoter.log_prefix} 登录态恢复成功，重试当前ID。")
                                    continue

                            if queried_this_round:
                                queried_count += 1
                                if (
                                    batch_pause_every > 0
                                    and batch_pause_seconds > 0
                                    and queried_count % batch_pause_every == 0
                                ):
                                    print(
                                        f"{promoter.log_prefix} 已查询 {queried_count} 个ID，"
                                        f"暂停 {batch_pause_seconds} 秒后继续..."
                                    )
                                    time.sleep(batch_pause_seconds)

                            if stop_current_user:
                                break
                    finally:
                        context.close()
            finally:
                self.browser.close()
            return True

    def _get_base_v2(self, promoter: Promoter, tree: _Element, response_status: int):
        table = {
            "达人信息": {"姓名": "", "快手ID": "", "达人链接ID": promoter.promoter_id, "数据更新于": ""},
            "概况": {},
            "达人匹配度": {},
            "热销类目top3": [],
            "粉丝特性分析_标签": {},
        }

        name_list = tree.xpath("//*[contains(@class, 'detail_name')]/text()")
        kwai_id_list = tree.xpath("//*[contains(@class, 'kwaiId')]/text()")
        update_list = tree.xpath("//*[contains(@class, 'detail_top')]/div[1]/text()")
        if len(name_list) == 0 or len(kwai_id_list) == 0 or len(update_list) == 0:
            print(f"{promoter.log_prefix} 解析达人信息失败！有可能限流，也有可能CK失效了！(状态：{response_status})")
            return False

        self.nickname = name_list[0].strip()
        table["达人信息"]["姓名"] = self.nickname
        table["达人信息"]["快手ID"] = kwai_id_list[0].split("：", 1)[-1].strip()
        promoter.kwai_id = table["达人信息"]["快手ID"]
        table["达人信息"]["数据更新于"] = update_list[0].split("：", 1)[-1].strip()

        overview_cards = tree.xpath("//*[contains(@class, 'top_info_card')]")
        for card in overview_cards:
            texts = self._texts(card)
            if len(texts) >= 2:
                table["概况"][texts[0]] = texts[-1]

        summary_items = tree.xpath("//*[contains(@class, 'data-description___')]")
        for item in summary_items:
            texts = self._texts(item)
            if len(texts) >= 2:
                table["概况"][texts[0]] = texts[1]

        comprehensive_list = tree.xpath("//*[contains(@class, 'progress-center-content')]")
        if comprehensive_list:
            texts = self._texts(comprehensive_list[0])
            if len(texts) >= 3:
                table["达人匹配度"]["综合匹配度"] = texts[1]
                table["达人匹配度"]["综合匹配度描述"] = texts[2]

        score_items = tree.xpath("//*[contains(@class, 'score-container')]")
        for item in score_items:
            title = "".join([text.strip() for text in item.xpath("./text()") if text and text.strip()])
            value = "".join(
                [
                    text.strip()
                    for text in item.xpath(".//*[contains(@class, 'match-score-text')]//text()")
                    if text and text.strip()
                ]
            )
            if title:
                table["达人匹配度"][title] = value

        hot_rows = tree.xpath(
            "//*[contains(@class, 'rank_list_container')][.//span[contains(text(), '热销类目top3')]]"
            "//*[contains(@class, 'rank_content___')]"
        )
        for row in hot_rows[:3]:
            texts = self._texts(row)
            if len(texts) >= 4:
                table["热销类目top3"].append(
                    {
                        "类目": texts[0],
                        "均价": texts[1],
                        "销售额": texts[2],
                        "佣金参考": texts[3],
                    }
                )

        fan_rows = tree.xpath("//*[contains(@class, 'fen_label_list')]")
        for row in fan_rows:
            texts = [text for text in self._texts(row) if text != "|"]
            if len(texts) >= 2:
                table["粉丝特性分析_标签"][texts[0]] = texts[1:]

        promoter.table.update(table)
        if promoter.is_valid() == False:
            print(f"{promoter.log_prefix} 解析达人信息失败！有可能限流了(状态：{response_status})")
            return False

        print(
            f"{promoter.log_prefix} 昵称：{self._console_safe(table['达人信息']['姓名'])}, "
            f"快手ID：{table['达人信息']['快手ID']}, "
            f"数据更新于：{table['达人信息']['数据更新于']}"
        )
        print(f"{promoter.log_prefix} 解析概况页面成功！")
        return True

    # 概况
    def get_base(self, promoter: Promoter, context: BrowserContext):

        page = context.new_page()
        response = page.goto(f"https://cps.kwaixiaodian.com/zone-cps/talent_detail?promoterId={promoter.promoter_id}", wait_until="networkidle")
        content = page.content()
        self._ensure_not_login_page(promoter, page.url, content)
        
        if response.status != 200:
            print(f"{promoter.log_prefix} 访问概况页面失败！(状态：{response.status})")
            return False

        table = {
            "达人信息": {"姓名": "", "快手ID": promoter.kwai_id or "", "达人链接ID": promoter.promoter_id, "数据更新于": ""},
            "概况": {},
            "达人匹配度": {}
        }
        
        tree = html.fromstring(content) # type: _Element

        # panel 0
        list_element = tree.xpath("""//*[@id="root"]/section/main/div/div[1]/div[2]/div[2]/text()""")
        if len(list_element)==0:
            return self._get_base_v2(promoter, tree, response.status)

        self.nickname = list_element[0]
        table["达人信息"]["姓名"] = self.nickname

        # panel 1 (直播带货数据)
        xpaths = [
            """//*[@id="root"]/section/main/div/div[1]/div[1]/div[1]/text()""",
            """//*[@id="root"]/section/main/div/div[1]/div[3]/span[3]/text()"""
        ]

        for xpath in xpaths:
            list_element = tree.xpath(xpath)
            for text in list_element:
                key, value = text.split("：")
                table["达人信息"][key] = value

        print(
            f"{promoter.log_prefix} 昵称：{self._console_safe(table['达人信息']['姓名'])}, "
            f"快手ID：{table['达人信息']['快手ID']}, "
            f"数据更新于：{table['达人信息']['数据更新于']}"
        )

        # panel 2 (短视频带货数据)
        xpaths = [
            """//*[@id="rc-tabs-0-panel-situation"]/div/div[1]/div[1]/div""",
            """//*[@id="rc-tabs-0-panel-situation"]/div/div[1]/div[2]/div[2]/div""",
            """//*[@id="rc-tabs-0-panel-situation"]/div/div[1]/div[3]/div[2]/div"""
        ]

        for xpath in xpaths:
            list_element = tree.xpath(xpath) # type: list[_Element]
            for div in list_element:
                if len(div)!=2:
                    print(f"{promoter.log_prefix} 解析概况页面失败！(状态：{response.status})")
                    return False
                div_title, div_value = div
                table["概况"][div_title.text] = div_value.text

        # panel 3 (综合匹配度)
        list_element = tree.xpath("""//*[@id="rc-tabs-0-panel-situation"]/div/div[1]/div[4]/div[2]/div[1]/div[3]/div[2]/div/text()""") # type: list[_Element]
        if len(list_element) >= 3:
            table["达人匹配度"]["综合匹配度"] = list_element[1]
            table["达人匹配度"]["综合匹配度描述"] = list_element[2]
        else:
            table["达人匹配度"]["综合匹配度"] = ""
            table["达人匹配度"]["综合匹配度描述"] = ""
            print(f"{promoter.log_prefix} 达人匹配度面板缺少综合匹配度，已跳过。")

        # 商品匹配度、粉丝匹配度、历史带货匹配
        list_element = tree.xpath("""//*[@id="rc-tabs-0-panel-situation"]/div/div[1]/div[4]/div[2]/div[2]/div""") # type: list[_Element]
        for div in list_element:
            if len(div) == 0:
                continue
            table["达人匹配度"][div.text] = div[0].text

        promoter.table.update(table)
        if promoter.is_valid() == False:
            print(f"{promoter.log_prefix} 解析达人信息失败！有可能限流了(状态：{response.status})")
            return False
        
        # panel 4 (带货能力分析:热销类目top3)
        list_element = tree.xpath("""//*[@id="rc-tabs-0-panel-situation"]/div/div[3]/div[2]/div[1]/div[2]/div""") # type: list[_Element]
        table["热销类目top3"] = []
        if len(list_element) < 2:
            print(f"{promoter.log_prefix} 热销类目top3面板缺失，已跳过。")
        else:
            for element in list_element[1:]:
                if len(element) < 4:
                    continue
                table["热销类目top3"].append({
                    "类目": element[0].text_content(),
                    "均价": element[1].text_content(),
                    "销售额": element[2].text_content(),
                    "佣金参考": element[3].text_content()
                })
        
        # panel 5 (粉丝特性分析)
        list_element = tree.xpath("""//*[@id="rc-tabs-0-panel-situation"]/div/div[4]/div[2]/div/div""") # type: list[_Element]
        table["粉丝特性分析_标签"] = {}
        for _list_element in list_element:
            tags = []
            for element in _list_element:
                if element.text != "|":
                    tags.append(element.text)

            if tags:
                table["粉丝特性分析_标签"][tags[0]] = tags[1:]

        promoter.table.update(table)
        print(f"{promoter.log_prefix} 解析概况页面成功！")
        return True

    # 带货分析:近30天
    def get_dhfx(self, promoter: Promoter, cur_user: User):
        _url = f"https://cps.kwaixiaodian.com/gateway/distribute/platform/seller/promoter/cargo/analysis/key/indicator?promoterId={promoter.promoter_id}&timeRangeType=2" # timeRange: 1: 7天 2: 30天 3: 90天
        _headers = self._json_headers(cur_user)
        response = requests.get(_url, headers=_headers, cookies=cur_user.cookies_jar, timeout=20)
        if response.status_code != 200:
            print(f"{promoter.log_prefix} 访问带货分析页面失败！(状态：{response.status_code})")
            return False

        json_data = response.json() # type: dict
        self._ensure_not_login_json(promoter, json_data)
        result = json_data["result"] 

        if result != 1:
            print(f"{promoter.log_prefix} {json_data['msg']}: {json_data['error_msg']}")
            return False

        elif result == 1 and "data" in json_data.keys():

            key = "带货分析_近30天"
            table = {
                key: {}
            }

            data_0 = json_data["data"] # type: dict
            table[key]["总销售额"] = data_0.get("totalSale", "")
            table[key]["推广商品数量"] = data_0.get("promotedProductsNum", "")
            table[key]["合作店铺数量"] = data_0.get("coopStoresNum", "")
            table[key]["平均客单价"] = data_0.get("avgItemPrice", "")
            table[key]["场均观看人数"] = data_0.get("avgLiveVisitorCount", "")
            table[key]["场均销售额"] = data_0.get("avgTransactionSale", "")

            promoter.table.update(table)
            print(f"{promoter.log_prefix} 解析带货分析页面成功！")
            return True

        print(f"{promoter.log_prefix} 解析带货分析页面失败！(状态：{response.status_code})")
        return False

    # 带货商品_食品饮料类
    def get_dhsp_spyl(self, promoter: Promoter, cur_user: User):
        _url = "https://cps.kwaixiaodian.com/gateway/distribute/platform/seller/promoter/cargo/analysis/item/list"
        _json = {"channelIdList":[3],"channelNameList":["食品饮料"],"pageNum":1,"pageSize":1000,"timeRangeType":2,"promoterId":promoter.promoter_id}
        _headers = self._json_headers(cur_user)
        response = requests.post(url=_url, json=_json, headers=_headers, cookies=cur_user.cookies_jar, timeout=20)
        if response.status_code!=200:
            print(f"{promoter.log_prefix} 访问带货商品（食品饮料类）页面失败！(状态：{response.status_code})")
            return False

        json_data = response.json() # type: dict
        self._ensure_not_login_json(promoter, json_data)
        result = json_data.get("result", -1)
        
        if result != 1:
            print(f"{promoter.log_prefix} {json_data['msg']}: {json_data['error_msg']}")
            return False

        elif result == 1 and "data" in json_data.keys():
            table = {"带货商品_食品饮料类": json_data.get("data")}
            promoter.table.update(table)
            print(f"{promoter.log_prefix} 解析带货商品（食品饮料类）页面成功！(数量：{json_data['data']['total']})")
            return True

        print(f"{promoter.log_prefix} 解析带货商品（食品饮料类）页面失败！(状态：{response.status_code})")
        return False

    # 推广效果:近3个月 支付GMV总和
    def get_tgxh_pay_gmv_3m(
        self,
        promoter: Promoter,
        cur_user: User,
        plan_type: int = 0,
        limit: int = 200,
    ):
        end_date = date.today()
        start_date = self._subtract_months(end_date, 3)
        start_time = self._date_to_timestamp_ms(start_date)
        end_time = self._date_to_timestamp_ms(end_date)
        offset = 0
        total = None
        pay_gmv_total_fen = Decimal("0")
        current_records = []
        _url = "https://cps.kwaixiaodian.com/distribute/pc/seller/board/list"
        _headers = self._json_headers(cur_user)

        while True:
            _params = {
                "startTime": start_time,
                "endTime": end_time,
                "promoterId": promoter.promoter_id,
                "planType": plan_type,
                "orderByType": 1,
                "offset": offset,
                "limit": limit,
            }
            response = requests.get(
                _url,
                params=_params,
                headers=_headers,
                cookies=cur_user.cookies_jar,
                timeout=20,
            )
            if response.status_code != 200:
                print(
                    f"{promoter.log_prefix} 访问推广效果页面失败！"
                    f"(状态：{response.status_code})"
                )
                return False

            json_data = response.json()
            self._ensure_not_login_json(promoter, json_data)
            result = json_data.get("result", -1)
            if result != 1:
                print(f"{promoter.log_prefix} {json_data.get('msg', '')}: {json_data.get('error_msg', '')}")
                return False

            data = json_data.get("data", [])
            if total is None:
                total = int(json_data.get("total", 0) or 0)

            for item in data:
                pay_gmv_total_fen += self._to_decimal(item.get("payOrderAmount", 0))
                current_records.append(self._build_effect_record(item, promoter, plan_type))

            offset += len(data)
            if not data or offset >= total:
                break

        pay_gmv_total = (
            pay_gmv_total_fen / Decimal("100")
        ).quantize(Decimal("0.00"), rounding=ROUND_HALF_UP)

        promoter.table[EFFECT_OVERVIEW_3M_KEY] = {
            "支付GMV总和": str(pay_gmv_total),
            "支付GMV总和_分": int(pay_gmv_total_fen),
            "记录数": total or 0,
            "开始日期": start_date.isoformat(),
            "结束日期": end_date.isoformat(),
            "planType": plan_type,
        }
        history_table = self._update_effect_history(
            promoter,
            current_records,
            start_date,
            end_date,
            pay_gmv_total_fen,
            plan_type,
        )
        print(
            f"{promoter.log_prefix} 解析推广效果页面成功！"
            f"(记录数：{total or 0}, 3个月支付GMV：{pay_gmv_total}, "
            f"历史总GMV：{history_table['历史总GMV']})"
        )
        return True

    # 粉丝特性分析
    def get_fstxfx(self, promoter: Promoter, cur_user: User):
        _url = f"https://cps.kwaixiaodian.com/distribute/pc/seller/promoter/fans/info?promoterId={promoter.promoter_id}&timeRangeType=3"
        _headers = self._json_headers(cur_user)
        response = requests.get(_url, headers=_headers, cookies=cur_user.cookies_jar, timeout=20)
        if response.status_code!=200:
            print(f"{promoter.log_prefix} 访问粉丝特性分析页面失败！(状态：{response.status_code})")
            return False

        json_data = response.json() # type: dict
        self._ensure_not_login_json(promoter, json_data)
        result = json_data.get("result", -1)

        if result != 1:
            print(f"{promoter.log_prefix} {json_data['msg']}: {json_data['error_msg']}")
            return False

        elif result == 1 and "data" in json_data.keys():

            _table = {
                "性别":[],
                "年龄":[],
                "城市":[],
                "地域":[]
            }
                
            data = json_data["data"]

            # 性别
            words = {"F": "女性", "M": "男性"}
            for item in data["fansGenderFeature"]:
                key = item["genderFeature"]
                rate = item["genderFeatureRate"]
                key = words.get(key, key)
                _table["性别"].append({"key": key, "rate": rate})
            
            _table["性别"].sort(key=lambda x: x["rate"], reverse=True)

            # 年龄
            for item in data["fansAgeFeature"]:
                key = item["ageFeature"]
                rate = item["ageFeatureRate"]
                _table["年龄"].append({"key": key, "rate": rate})
            
            _table["年龄"].sort(key=lambda x: x["rate"], reverse=True)

            # 城市
            for item in data["fansCityFeature"]:
                key = item["cityFeature"]
                rate = item["cityFeatureRate"]
                _table["城市"].append({"key": key, "rate": rate})
            
            _table["城市"].sort(key=lambda x: x["rate"], reverse=True)
            
            # 地域    
            for item in data["fansCityLevelFeature"]:
                key = item["cityLevelFeature"]
                rate = item["cityLevelRate"]
                _table["地域"].append({"key": key, "rate": rate})
            
            _table["地域"].sort(key=lambda x: x["rate"], reverse=True)

            promoter.table.update({"粉丝特性分析": _table})
            print(f"{promoter.log_prefix} 解析粉丝特性分析页面成功！")
            return True

        print(f"{promoter.log_prefix} 解析粉丝特性分析页面失败！(状态：{response.status_code})")
        return False
