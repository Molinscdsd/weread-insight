#!/usr/bin/env python3
"""Read-only collector for the WeRead Agent Gateway.

Uses only the Python standard library. The API key is read only from
WEREAD_API_KEY and is never written to disk or included in diagnostics.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import json
import os
import random
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

GATEWAY = "https://i.weread.qq.com/api/agent/gateway"
SKILL_VERSION = "1.0.7"
RETRYABLE_HTTP = {408, 425, 429, 500, 502, 503, 504}
AUTH_CODES = {"401", "403", "UNAUTHORIZED", "AUTH_FAILED", "INVALID_TOKEN"}


class ApiError(RuntimeError):
    def __init__(self, message: str, code: str = "", status: int | None = None):
        super().__init__(message)
        self.code = str(code or "")
        self.status = status


class AuthError(ApiError):
    pass


def compact_error(payload: Any, fallback: str) -> tuple[str, str]:
    if isinstance(payload, dict):
        code = str(payload.get("errcode") or payload.get("code") or payload.get("status") or "")
        msg = payload.get("errmsg") or payload.get("message") or payload.get("error_description") or payload.get("error") or fallback
        if isinstance(msg, (dict, list)):
            msg = json.dumps(msg, ensure_ascii=False)[:300]
        return str(msg)[:300], code
    return fallback[:300], ""


class WeReadClient:
    def __init__(self, api_key: str, timeout: int = 35, retries: int = 2, pause: float = 0.18):
        self.api_key = api_key
        self.timeout = timeout
        self.retries = retries
        self.pause = pause
        self.upgrade_notices: list[Any] = []
        self.request_count = 0

    def call(self, api_name: str, **params: Any) -> dict[str, Any]:
        body = {"api_name": api_name, **params, "skill_version": SKILL_VERSION}
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            GATEWAY,
            data=raw,
            headers={
                "Authorization": f"Bearer {self.api_key}",
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "weread-insight-skill/1.0",
            },
            method="POST",
        )
        last_error: Exception | None = None
        for attempt in range(self.retries + 1):
            try:
                with urllib.request.urlopen(request, timeout=self.timeout) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                self.request_count += 1
                if not isinstance(payload, dict):
                    raise ApiError(f"{api_name}: 响应不是 JSON 对象")
                if payload.get("upgrade_info"):
                    # Non-blocking notice: keep and process the business payload.
                    self.upgrade_notices.append(payload.get("upgrade_info"))
                code = str(payload.get("errcode") or "0")
                if code not in {"0", "", "None"}:
                    message, parsed_code = compact_error(payload, f"接口返回错误 {code}")
                    code = parsed_code or code
                    if code.upper() in AUTH_CODES:
                        raise AuthError(message, code)
                    raise ApiError(message, code)
                # Some gateways may wrap the business result in data. Preserve
                # top-level upgrade metadata while supporting either shape.
                data = payload.get("data")
                if isinstance(data, dict) and not any(k in payload for k in ("books", "reviews", "updated", "totalReadTime", "shareInfo", "albumInfo")):
                    result = dict(data)
                    if payload.get("upgrade_info"):
                        result["upgrade_info"] = payload["upgrade_info"]
                    return result
                return payload
            except urllib.error.HTTPError as exc:
                detail = ""
                try:
                    error_payload = json.loads(exc.read().decode("utf-8"))
                    detail, code = compact_error(error_payload, f"HTTP {exc.code}")
                except Exception:
                    detail, code = f"HTTP {exc.code}", str(exc.code)
                if exc.code in (401, 403):
                    raise AuthError(detail or "微信读书 API Key 无效或无权限", str(exc.code), exc.code) from None
                if exc.code not in RETRYABLE_HTTP or attempt >= self.retries:
                    raise ApiError(detail, code or str(exc.code), exc.code) from None
                last_error = exc
            except AuthError:
                raise
            except ApiError:
                raise
            except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
                last_error = exc
                if attempt >= self.retries:
                    break
            if last_error is not None:
                time.sleep(min(4.0, 0.55 * (2 ** attempt)) + random.random() * 0.15)
        raise ApiError(f"网络请求失败：{type(last_error).__name__ if last_error else '未知错误'}")


def as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def norm_ts(value: Any) -> int | None:
    if value in (None, "", 0, "0"):
        return None
    try:
        n = int(float(value))
        # Defensive tolerance for millisecond timestamps, although the docs
        # describe these fields as Unix seconds.
        if n > 10_000_000_000:
            n //= 1000
        if n < 0:
            return None
        return n
    except (TypeError, ValueError, OverflowError):
        return None


def year_of(value: Any) -> int | None:
    ts = norm_ts(value)
    if ts is None:
        return None
    try:
        return dt.datetime.fromtimestamp(ts).year
    except (ValueError, OSError, OverflowError):
        return None


def stable_id(prefix: str, *parts: Any) -> str:
    joined = "|".join(str(p or "") for p in parts)
    return prefix + hashlib.sha1(joined.encode("utf-8")).hexdigest()[:12]


def json_write(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


def get_annual_stats(client: WeReadClient, years: list[int], errors: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for year in years:
        # Noon UTC avoids crossing the year boundary in UTC+/- time zones.
        base_time = int(dt.datetime(year, 1, 1, 12, 0, tzinfo=dt.timezone.utc).timestamp())
        try:
            stat = client.call("/readdata/detail", mode="annually", baseTime=base_time)
            stat["_year"] = year
            result[str(year)] = stat
        except AuthError:
            raise
        except ApiError as exc:
            errors.append({"scope": "annual_stats", "year": year, "error": str(exc), "code": exc.code})
    return result


def fetch_notebooks(client: WeReadClient, errors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    books: list[dict[str, Any]] = []
    seen: set[str] = set()
    last_sort: Any = None
    seen_cursors: set[str] = set()
    for page_no in range(1, 1001):
        params: dict[str, Any] = {"count": 100}
        if last_sort is not None:
            params["lastSort"] = last_sort
        try:
            payload = client.call("/user/notebooks", **params)
        except AuthError:
            raise
        except ApiError as exc:
            errors.append({"scope": "notebooks", "page": page_no, "error": str(exc), "code": exc.code})
            break
        page = payload.get("books") or []
        for item in page:
            if not isinstance(item, dict):
                continue
            book_id = str(item.get("bookId") or item.get("bookid") or "")
            if book_id and book_id not in seen:
                seen.add(book_id)
                books.append(item)
        has_more = as_int(payload.get("hasMore"), 0) == 1
        if not has_more:
            break
        if not page:
            errors.append({"scope": "notebooks", "page": page_no, "error": "hasMore=1 但当前页为空，已停止以防无限循环"})
            break
        next_sort = page[-1].get("sort") if isinstance(page[-1], dict) else None
        cursor_key = str(next_sort)
        if next_sort in (None, "") or cursor_key in seen_cursors or str(next_sort) == str(last_sort):
            errors.append({"scope": "notebooks", "page": page_no, "error": "lastSort 游标缺失或未前进，已停止分页"})
            break
        seen_cursors.add(cursor_key)
        last_sort = next_sort
    else:
        errors.append({"scope": "notebooks", "error": "笔记本分页超过 1000 页上限，结果可能不完整"})
    return books


def extract_book_payload(raw: dict[str, Any]) -> dict[str, Any]:
    nested = raw.get("book")
    if isinstance(nested, dict):
        return {**nested, **{k: v for k, v in raw.items() if k != "book"}}
    return raw


def flatten_review(item: Any) -> dict[str, Any]:
    if not isinstance(item, dict):
        return {}
    inner = item.get("review")
    if isinstance(inner, dict):
        return {**item, **inner}
    return item


def classify_review(review: dict[str, Any]) -> str:
    if review.get("abstract") or review.get("range"):
        return "thought_on_highlight"
    if review.get("chapterName"):
        return "chapter_comment"
    if review.get("isFinish") is not None:
        return "book_review"
    return "personal_thought_or_comment"


def fetch_reviews(client: WeReadClient, book_id: str, errors: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    synckey: Any = 0
    seen_cursors: set[str] = {"0"}
    for page_no in range(1, 1001):
        try:
            payload = client.call("/review/list/mine", bookid=book_id, synckey=synckey, count=100)
        except AuthError:
            raise
        except ApiError as exc:
            errors.append({"scope": "reviews", "book_id": book_id, "page": page_no, "error": str(exc), "code": exc.code})
            break
        items = payload.get("reviews") or []
        new_items = 0
        for wrapped in items:
            review = flatten_review(wrapped)
            if not review:
                continue
            review_id = str(review.get("reviewId") or stable_id("r", book_id, review.get("createTime"), review.get("content")))
            if review_id in seen_ids:
                continue
            seen_ids.add(review_id)
            new_items += 1
            review["reviewId"] = review_id
            review["_kind"] = classify_review(review)
            out.append(review)
        has_more = as_int(payload.get("hasMore"), 0) == 1
        if not has_more:
            break
        next_key = payload.get("synckey")
        next_cursor = str(next_key)
        if next_key in (None, "") or next_cursor in seen_cursors or new_items == 0:
            errors.append({"scope": "reviews", "book_id": book_id, "page": page_no, "error": "synckey 游标未前进或本页无新增记录，已停止分页"})
            break
        seen_cursors.add(next_cursor)
        synckey = next_key
    else:
        errors.append({"scope": "reviews", "book_id": book_id, "error": "想法分页超过 1000 页上限，结果可能不完整"})
    return out


def collect_notes(client: WeReadClient, notebooks: list[dict[str, Any]], errors: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    notes: list[dict[str, Any]] = []
    book_meta: dict[str, dict[str, Any]] = {}
    global_seen: set[str] = set()
    total = len(notebooks)
    for index, entry in enumerate(notebooks, 1):
        book_id = str(entry.get("bookId") or entry.get("bookid") or "")
        if not book_id:
            continue
        book_obj = entry.get("book") if isinstance(entry.get("book"), dict) else {}
        meta = {**book_obj, "bookId": book_id}
        if not meta.get("title"):
            try:
                info = client.call("/book/info", bookId=book_id)
                nested = info.get("book") if isinstance(info.get("book"), dict) else info
                meta.update({k: v for k, v in nested.items() if v is not None})
            except AuthError:
                raise
            except ApiError as exc:
                errors.append({"scope": "book_info", "book_id": book_id, "error": str(exc), "code": exc.code})
        book_meta[book_id] = meta

        # /book/bookmarklist returns highlights only, not bookmark records.
        try:
            highlights_payload = client.call("/book/bookmarklist", bookId=book_id)
            highlights = highlights_payload.get("updated") or []
            for mark in highlights:
                if not isinstance(mark, dict):
                    continue
                item_id = str(mark.get("bookmarkId") or stable_id("h", book_id, mark.get("createTime"), mark.get("markText")))
                evidence_id = stable_id("H", book_id, item_id)
                if evidence_id in global_seen:
                    continue
                global_seen.add(evidence_id)
                notes.append({
                    "evidence_id": evidence_id,
                    "kind": "highlight",
                    "book_id": book_id,
                    "book_title": meta.get("title") or entry.get("title") or "未能识别书名",
                    "author": meta.get("author") or book_obj.get("author") or "",
                    "date_ts": norm_ts(mark.get("createTime")),
                    "date_year": year_of(mark.get("createTime")),
                    "chapter": "",
                    "text": str(mark.get("markText") or ""),
                    "related_text": "",
                    "source_id": item_id,
                })
        except AuthError:
            raise
        except ApiError as exc:
            errors.append({"scope": "highlights", "book_id": book_id, "error": str(exc), "code": exc.code})

        reviews = fetch_reviews(client, book_id, errors)
        for review in reviews:
            item_id = str(review.get("reviewId") or "")
            evidence_id = stable_id("R", book_id, item_id)
            if evidence_id in global_seen:
                continue
            global_seen.add(evidence_id)
            ts_value = review.get("createTime") or review.get("updateTime")
            notes.append({
                "evidence_id": evidence_id,
                "kind": review.get("_kind") or classify_review(review),
                "book_id": book_id,
                "book_title": meta.get("title") or entry.get("title") or "未能识别书名",
                "author": meta.get("author") or book_obj.get("author") or "",
                "date_ts": norm_ts(ts_value),
                "date_year": year_of(ts_value),
                "chapter": review.get("chapterName") or "",
                "text": str(review.get("content") or ""),
                "related_text": str(review.get("abstract") or ""),
                "source_id": item_id,
                "star": review.get("star"),
            })
        if index % 10 == 0 or index == total:
            print(f"已处理笔记本 {index}/{total}，已收集 {len(notes)} 条可导出内容。", flush=True)
        time.sleep(client.pause)
    return notes, book_meta


def fetch_annual_metadata(
    client: WeReadClient,
    annual: dict[str, dict[str, Any]],
    selected_years: list[int],
    book_meta: dict[str, dict[str, Any]],
    errors: list[dict[str, Any]],
    max_book_info: int,
    max_album_info: int,
) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, int]]:
    """Resolve annual book/audio IDs where possible; non-book IDs are expected."""
    book_ids: list[str] = []
    album_ids: list[str] = []
    for year in selected_years:
        stat = annual.get(str(year), {})
        share = stat.get("shareInfo") if isinstance(stat.get("shareInfo"), dict) else {}
        for field in ("hadReadingBookIds", "finishReadingBookIds"):
            book_ids.extend(str(x) for x in (share.get(field) or []) if x not in (None, ""))
        for field in ("hadReadingAlbumIds", "finishReadingAlbumIds"):
            album_ids.extend(str(x) for x in (share.get(field) or []) if x not in (None, ""))
        # Books in the annual top-10 list also deserve metadata (used for covers).
        for row in (stat.get("readLongest") or []):
            if isinstance(row, dict):
                row_book = row.get("book") if isinstance(row.get("book"), dict) else {}
                row_id = str(row_book.get("bookId") or "")
                if row_id:
                    book_ids.append(row_id)
    unique_books = list(dict.fromkeys(book_ids))
    unique_albums = list(dict.fromkeys(album_ids))
    # Notebook entries already carry metadata or were already looked up.
    pending_books = [bid for bid in unique_books if bid not in book_meta]
    resolved_albums: dict[str, dict[str, Any]] = {}
    attempted_books = 0
    attempted_albums = 0
    for book_id in pending_books[:max(0, max_book_info)]:
        attempted_books += 1
        try:
            payload = client.call("/book/info", bookId=book_id)
            raw_book = payload.get("book") if isinstance(payload.get("book"), dict) else payload
            book_meta[book_id] = {k: v for k, v in raw_book.items() if v is not None}
        except AuthError:
            raise
        except ApiError as exc:
            # Some annual IDs are public-account articles or cloud books, not
            # normal book catalog IDs. Keep the unresolved ID and disclose it.
            book_meta[book_id] = {"bookId": book_id, "metadata_unavailable": True}
            errors.append({"scope": "annual_book_info", "book_id": book_id, "error": str(exc), "code": exc.code})
        time.sleep(client.pause)
    for album_id in unique_albums[:max(0, max_album_info)]:
        attempted_albums += 1
        try:
            payload = client.call("/album/info", albumId=album_id)
            resolved_albums[album_id] = payload
        except AuthError:
            raise
        except ApiError as exc:
            errors.append({"scope": "album_info", "album_id": album_id, "error": str(exc), "code": exc.code})
        time.sleep(client.pause)
    limits = {
        "annual_unique_book_ids": len(unique_books),
        "annual_book_info_attempted": attempted_books,
        "annual_book_info_not_attempted_due_to_limit": max(0, len(pending_books) - attempted_books),
        "annual_unique_album_ids": len(unique_albums),
        "annual_album_info_attempted": attempted_albums,
        "annual_album_info_not_attempted_due_to_limit": max(0, len(unique_albums) - attempted_albums),
    }
    return book_meta, resolved_albums, limits


def cover_data_uri(url: str, timeout: int = 20, max_bytes: int = 120_000) -> str | None:
    """Download a cover image and return it as a base64 data URI (None on failure)."""
    try:
        request = urllib.request.Request(str(url), headers={"User-Agent": "Mozilla/5.0 weread-insight-cover"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(max_bytes + 1)
    except Exception:
        return None
    if not raw or len(raw) > max_bytes:
        return None
    mime = "image/jpeg"
    if raw[:8] == b"\x89PNG\r\n\x1a\n":
        mime = "image/png"
    elif raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        mime = "image/webp"
    return f"data:{mime};base64," + base64.b64encode(raw).decode("ascii")


def collect_cover_targets(
    annual: dict[str, dict[str, Any]],
    selected_years: list[int],
    notebooks: list[dict[str, Any]],
    notes: list[dict[str, Any]],
) -> list[str]:
    """Books actually displayed with covers, in priority order:
    1) annual top reads  2) most-annotated notebooks (喧哗区)  3) silent books (划线多想法少)
    4) books read with no notes at all (无痕之书)."""
    targets: list[str] = []
    for year in selected_years:
        stat = annual.get(str(year), {})
        for row in (stat.get("readLongest") or []):
            if isinstance(row, dict):
                row_book = row.get("book") if isinstance(row.get("book"), dict) else {}
                row_id = str(row_book.get("bookId") or "")
                if row_id:
                    targets.append(row_id)
    ranked = sorted(notebooks, key=lambda b: -(as_int(b.get("reviewCount")) + as_int(b.get("noteCount"))))
    notebook_ids = {str(b.get("bookId") or b.get("bookid") or "") for b in notebooks if isinstance(b, dict)}
    targets.extend(str(b.get("bookId") or b.get("bookid") or "") for b in ranked if isinstance(b, dict))
    hl_counts: dict[str, int] = {}
    thought_counts: dict[str, int] = {}
    for n in notes:
        bid = str(n.get("book_id") or "")
        if not bid:
            continue
        if n.get("kind") == "highlight":
            hl_counts[bid] = hl_counts.get(bid, 0) + 1
        else:
            thought_counts[bid] = thought_counts.get(bid, 0) + 1
    silent_ids = sorted((bid for bid, c in hl_counts.items() if c >= 2 and not thought_counts.get(bid)),
                        key=lambda b: -hl_counts[b])
    targets.extend(silent_ids)
    for year in selected_years:
        stat = annual.get(str(year), {})
        share = stat.get("shareInfo") if isinstance(stat.get("shareInfo"), dict) else {}
        for bid in (share.get("hadReadingBookIds") or []):
            bid = str(bid)
            if bid and bid not in notebook_ids:
                targets.append(bid)
    return list(dict.fromkeys(x for x in targets if x))


def embed_covers(
    client: WeReadClient,
    book_meta: dict[str, dict[str, Any]],
    priority_ids: list[str],
    max_covers: int = 40,
    max_total_chars: int = 1_200_000,
) -> int:
    """Embed cover images (as data URIs) for the most important books so the HTML stays offline-readable."""
    done = 0
    total = 0
    info_lookups = 0
    for bid in priority_ids:
        if done >= max_covers or total >= max_total_chars:
            break
        meta = book_meta.get(str(bid))
        if not isinstance(meta, dict) or meta.get("cover_data"):
            continue
        url = str(meta.get("cover") or meta.get("coverUrl") or meta.get("cover_url") or "")
        if not url and info_lookups < max_covers:
            info_lookups += 1
            try:
                info = client.call("/book/info", bookId=bid)
                nested = info.get("book") if isinstance(info.get("book"), dict) else info
                if isinstance(nested, dict):
                    url = str(nested.get("cover") or nested.get("coverUrl") or nested.get("cover_url") or "")
                    for key in ("title", "author", "cover"):
                        if nested.get(key) and not meta.get(key):
                            meta[key] = nested.get(key)
            except (AuthError, ApiError):
                continue
        if not url:
            continue
        data = cover_data_uri(url)
        if data:
            meta["cover_data"] = data
            done += 1
            total += len(data)
    return done


def year_has_activity(stat: dict[str, Any]) -> bool:
    if as_int(stat.get("totalReadTime")) > 0 or as_int(stat.get("readDays")) > 0:
        return True
    share = stat.get("shareInfo") if isinstance(stat.get("shareInfo"), dict) else {}
    return bool(share.get("hadReadingBookIds") or share.get("hadReadingAlbumIds") or share.get("finishReadingBookIds") or share.get("finishReadingAlbumIds"))


def choose_years(annual: dict[str, dict[str, Any]], notes: list[dict[str, Any]], current_year: int) -> tuple[list[int], dict[str, Any]]:
    note_year_counts: dict[int, dict[str, int]] = {}
    for item in notes:
        year = item.get("date_year")
        if year:
            counts = note_year_counts.setdefault(int(year), {"all": 0, "personal": 0})
            counts["all"] += 1
            if item.get("kind") != "highlight":
                counts["personal"] += 1
    active = sorted((int(y) for y, stat in annual.items() if year_has_activity(stat)), reverse=True)
    # Include years with actual notes even if annual statistics have no activity payload.
    active = sorted(set(active) | {y for y, c in note_year_counts.items() if c["all"] > 0}, reverse=True)
    if not active:
        return [], {"reason": "近五年没有检测到可用阅读统计或有日期的个人笔记"}
    chosen = active[:2]
    # Extend to three adjacent active calendar years only when each contains
    # enough personal expressions to support temporal comparison.
    recent_three = [current_year, current_year - 1, current_year - 2]
    if all(y in active and note_year_counts.get(y, {}).get("personal", 0) >= 20 for y in recent_three):
        chosen = recent_three
    chosen = sorted(chosen)
    return chosen, {
        "reason": "最近两个有有效活动数据的年份；若最近三年连续且每年个人表达不少于 20 条，则扩展为三年。",
        "active_years": active,
        "note_year_counts": {str(y): v for y, v in sorted(note_year_counts.items())},
        "selected_years": chosen,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="采集微信读书年度阅读与笔记数据（只读）")
    parser.add_argument("--output-dir", required=True, help="临时输出目录")
    parser.add_argument("--years-back", type=int, default=5, help="探测近几年，默认 5")
    parser.add_argument("--pause", type=float, default=0.18, help="请求间隔秒数，默认 0.18")
    parser.add_argument("--max-book-info", type=int, default=300, help="最多补充查询多少个年度普通内容详情，默认 300")
    parser.add_argument("--max-album-info", type=int, default=100, help="最多补充查询多少个年度有声专辑详情，默认 100")
    parser.add_argument("--max-covers", type=int, default=40, help="最多内嵌多少本书的封面（base64），默认 40，0 表示不下载")
    args = parser.parse_args()

    api_key = os.environ.get("WEREAD_API_KEY", "").strip()
    if not api_key:
        print("缺少 WEREAD_API_KEY。请先在本机配置微信读书官方 Agent API Key；不要把 Key 发到聊天中。", file=sys.stderr)
        return 2

    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now().astimezone()
    current_year = now.year
    years = list(range(current_year, current_year - max(1, args.years_back), -1))
    errors: list[dict[str, Any]] = []
    client = WeReadClient(api_key, pause=max(0.0, args.pause))

    print(f"正在探测 {years[-1]}–{years[0]} 年的阅读数据…", flush=True)
    try:
        annual = get_annual_stats(client, years, errors)
        if not annual:
            raise ApiError("所有年度统计请求均失败，无法确定可用分析年份。")
        notebooks = fetch_notebooks(client, errors)
        notes, book_meta = collect_notes(client, notebooks, errors)
    except AuthError as exc:
        print(f"微信读书授权失败：{exc}。请重新获取并配置 WEREAD_API_KEY。", file=sys.stderr)
        return 3
    except ApiError as exc:
        print(f"微信读书数据采集失败：{exc}", file=sys.stderr)
        return 4

    selected_years, selection = choose_years(annual, notes, current_year)
    book_meta, album_meta, lookup_limits = fetch_annual_metadata(
        client, annual, selected_years, book_meta, errors,
        max_book_info=args.max_book_info, max_album_info=args.max_album_info,
    ) if selected_years else (book_meta, {}, {})
    if not selected_years:
        # Still emit the collected dataset and manifest so the caller can
        # produce a transparent no-data report rather than inventing values.
        selection["selected_years"] = []
    else:
        selection["selected_years"] = selected_years

    # Embed book covers (base64 data URIs) for the books the report will display,
    # so the single-file HTML can show real covers offline.
    cover_targets = collect_cover_targets(annual, selected_years, notebooks, notes)
    covers_embedded = embed_covers(client, book_meta, cover_targets, max_covers=max(0, args.max_covers)) if args.max_covers > 0 else 0

    # Keep all content in the temporary collection for cross-year analysis;
    # only selected years are fed to the LLM batches.
    evidence_index = {item["evidence_id"]: {
        "kind": item.get("kind"), "book_id": item.get("book_id"),
        "book_title": item.get("book_title"), "author": item.get("author"),
        "date_ts": item.get("date_ts"), "date_year": item.get("date_year"),
        "chapter": item.get("chapter"), "text": item.get("text"),
        "related_text": item.get("related_text"),
    } for item in notes}

    coverage = {
        "notebook_books": len(notebooks),
        "exported_highlights": sum(1 for n in notes if n.get("kind") == "highlight"),
        "exported_personal_expressions": sum(1 for n in notes if n.get("kind") != "highlight"),
        "bookmark_counts_total": sum(as_int(b.get("bookmarkCount")) for b in notebooks),
        "bookmark_text_exported": False,
        "notebook_reported_thought_count": sum(as_int(b.get("reviewCount")) for b in notebooks),
        "notebook_reported_highlight_count": sum(as_int(b.get("noteCount")) for b in notebooks),
        "non_book_thoughts_guaranteed_exported": False,
        "covers_embedded": covers_embedded,
        **lookup_limits,
        "errors": len(errors),
    }
    collection = {
        "generated_at": now.isoformat(),
        "as_of_date": now.date().isoformat(),
        "current_year": current_year,
        "selected_years": selected_years,
        "year_selection": selection,
        "annual_stats": annual,
        "notebooks": notebooks,
        "book_metadata": book_meta,
        "album_metadata": album_meta,
        "metadata_lookup_limits": lookup_limits,
        "notes": notes,
        "evidence_index": evidence_index,
        "coverage": coverage,
        "errors": errors,
        "upgrade_notices": client.upgrade_notices,
        "request_count": client.request_count,
    }
    json_write(output_dir / "collection.json", collection)

    # Create compact, year-filtered batches for the agent's semantic analysis.
    batch_dir = output_dir / "analysis_batches"
    batch_dir.mkdir(exist_ok=True)
    selected = set(selected_years)
    selected_notes = [n for n in notes if n.get("date_year") in selected]
    undated = [n for n in notes if not n.get("date_year")]
    batch_size = 120
    for year in selected_years:
        year_notes = [n for n in selected_notes if n.get("date_year") == year]
        for start in range(0, len(year_notes), batch_size):
            chunk = year_notes[start:start + batch_size]
            json_write(batch_dir / f"notes_{year}_{start // batch_size + 1:03d}.json", chunk)
    if undated:
        for start in range(0, len(undated), batch_size):
            json_write(batch_dir / f"notes_undated_{start // batch_size + 1:03d}.json", undated[start:start + batch_size])

    manifest = {
        "status": "partial" if errors else "complete",
        "generated_at": now.isoformat(),
        "as_of_date": now.date().isoformat(),
        "selected_years": selected_years,
        "year_selection": selection,
        "coverage": coverage,
        "notebook_books": len(notebooks),
        "exported_note_items": len(notes),
        "analysis_batches": sorted(p.name for p in batch_dir.glob("*.json")),
        "errors": errors,
        "upgrade_notice_present": bool(client.upgrade_notices),
        "request_count": client.request_count,
        "metadata_lookup_limits": lookup_limits,
    }
    json_write(output_dir / "manifest.json", manifest)
    print(f"采集完成：{len(notebooks)} 本有笔记的书，{len(notes)} 条可导出内容；分析年份：{selected_years or '无'}。", flush=True)
    if errors:
        print(f"有 {len(errors)} 项接口或数据覆盖问题，详见 manifest.json。", flush=True)
    if client.upgrade_notices:
        print("官方接口回包包含非阻塞版本更新提示；本次数据已继续处理。", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
