import datetime as dt
import json
import io
import re
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import collect_weread as cw
import build_report as br


class FakeClient:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []
        self.pause = 0

    def call(self, api_name, **kwargs):
        self.calls.append((api_name, kwargs))
        key = (api_name, kwargs.get("lastSort"), kwargs.get("synckey"))
        if key in self.responses:
            return self.responses[key]
        return self.responses.get(api_name, {})


class CollectorTests(unittest.TestCase):

    def test_gateway_body_is_flat_and_upgrade_notice_is_non_blocking(self):
        captured = {}

        class FakeResponse(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.close()

        def fake_urlopen(request, timeout=0):
            captured["body"] = json.loads(request.data.decode("utf-8"))
            captured["authorization"] = request.get_header("Authorization")
            return FakeResponse(json.dumps({"books": [], "hasMore": 0, "upgrade_info": {"version": "1.0.8"}}).encode("utf-8"))

        client = cw.WeReadClient("wrk-test-secret")
        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            response = client.call("/user/notebooks", count=100)
        self.assertEqual(captured["body"]["api_name"], "/user/notebooks")
        self.assertEqual(captured["body"]["count"], 100)
        self.assertEqual(captured["body"]["skill_version"], "1.0.7")
        self.assertNotIn("params", captured["body"])
        self.assertEqual(captured["authorization"], "Bearer wrk-test-secret")
        self.assertEqual(response["hasMore"], 0)
        self.assertEqual(len(client.upgrade_notices), 1)

    def test_timestamp_normalizes_seconds_and_milliseconds(self):
        seconds = 1767225600
        self.assertEqual(cw.norm_ts(seconds), seconds)
        self.assertEqual(cw.norm_ts(seconds * 1000), seconds)
        self.assertIsNone(cw.norm_ts(None))

    def test_review_classification_prefers_highlight_link(self):
        self.assertEqual(cw.classify_review({"abstract": "原文", "content": "想法"}), "thought_on_highlight")
        self.assertEqual(cw.classify_review({"chapterName": "第一章"}), "chapter_comment")
        self.assertEqual(cw.classify_review({"chapterUid": 123}), "personal_thought_or_comment")
        self.assertEqual(cw.classify_review({"isFinish": True}), "book_review")
        self.assertEqual(cw.classify_review({"content": "自由想法"}), "personal_thought_or_comment")

    def test_notebook_cursor_pagination(self):
        fake = FakeClient({
            ("/user/notebooks", None, None): {"books": [{"bookId": "a", "sort": 20}], "hasMore": 1},
            ("/user/notebooks", 20, None): {"books": [{"bookId": "b", "sort": 10}], "hasMore": 0},
        })
        errors = []
        result = cw.fetch_notebooks(fake, errors)
        self.assertEqual([x["bookId"] for x in result], ["a", "b"])
        self.assertEqual(fake.calls[1][1]["lastSort"], 20)
        self.assertFalse(errors)

    def test_review_cursor_pagination_and_nested_shape(self):
        fake = FakeClient({
            ("/review/list/mine", None, 0): {"reviews": [{"review": {"reviewId": "r1", "content": "A"}}], "hasMore": 1, "synckey": 12},
            ("/review/list/mine", None, 12): {"reviews": [{"review": {"reviewId": "r2", "content": "B"}}], "hasMore": 0, "synckey": 22},
        })
        errors = []
        result = cw.fetch_reviews(fake, "book-1", errors)
        self.assertEqual([x["reviewId"] for x in result], ["r1", "r2"])
        self.assertEqual(fake.calls[1][1]["synckey"], 12)
        self.assertFalse(errors)

    def test_full_collector_pipeline_with_mock_gateway(self):
        from unittest.mock import patch

        class PipelineClient:
            def __init__(self, api_key, pause=0):
                self.pause = 0
                self.upgrade_notices = []
                self.request_count = 0

            def call(self, api_name, **kwargs):
                self.request_count += 1
                if api_name == "/readdata/detail":
                    year = cw.year_of(kwargs["baseTime"])
                    active = year in (2025, 2026)
                    return {
                        "totalReadTime": 3600 if active else 0,
                        "readDays": 2 if active else 0,
                        "readTimes": {},
                        "shareInfo": {"hadReadingBookIds": ["id-1", "id-2"] if active else [], "finishReadingBookIds": [], "hadReadingCount": 2 if active else 0},
                    }
                if api_name == "/user/notebooks":
                    return {"books": [{"bookId": "id-1", "book": {"title": "样本书", "author": "作者甲"}, "reviewCount": 1, "noteCount": 1, "bookmarkCount": 0, "sort": 99}], "hasMore": 0}
                if api_name == "/book/bookmarklist":
                    stamp = int(dt.datetime(2026, 5, 1, tzinfo=dt.timezone.utc).timestamp())
                    return {"updated": [{"bookmarkId": "mark-1", "markText": "值得思考的一句话。", "createTime": stamp}]}
                if api_name == "/review/list/mine":
                    stamp = int(dt.datetime(2026, 5, 2, tzinfo=dt.timezone.utc).timestamp())
                    return {"reviews": [{"review": {"reviewId": "review-1", "content": "我开始重新理解这个问题。", "createTime": stamp}}], "hasMore": 0, "synckey": 1}
                if api_name == "/book/info":
                    return {"bookId": kwargs["bookId"], "title": "第二本样本书", "author": "作者乙"}
                raise AssertionError(f"unexpected API call: {api_name}")

        with tempfile.TemporaryDirectory() as td:
            output_dir = Path(td) / "collected"
            with patch.dict("os.environ", {"WEREAD_API_KEY": "wrk-test"}), patch.object(cw, "WeReadClient", PipelineClient), patch.object(sys, "argv", ["collect_weread.py", "--output-dir", str(output_dir)]):
                result = cw.main()
            self.assertEqual(result, 0)
            collection = json.loads((output_dir / "collection.json").read_text(encoding="utf-8"))
            manifest = json.loads((output_dir / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(collection["selected_years"], [2025, 2026])
            self.assertEqual(len(collection["notes"]), 2)
            self.assertEqual(collection["book_metadata"]["id-2"]["title"], "第二本样本书")
            self.assertEqual(manifest["status"], "complete")
            self.assertTrue(list((output_dir / "analysis_batches").glob("notes_2026_*.json")))

    def test_cover_data_uri_encodes_image(self):
        class FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.close()

        png = b"\x89PNG\r\n\x1a\n" + b"0" * 32
        with mock.patch("urllib.request.urlopen", return_value=FakeResp(png)):
            uri = cw.cover_data_uri("https://example.com/c.jpg")
        self.assertTrue(uri.startswith("data:image/png;base64,"))

    def test_embed_covers_stores_data_uri_and_skips_missing(self):
        class FakeResp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.close()

        class FakeClient:
            pause = 0

            def call(self, api_name, **kwargs):
                return {}

        meta = {"b1": {"title": "书一", "cover": "https://example.com/c.jpg"}, "b2": {"title": "书二"}}
        jpg = b"\xff\xd8\xff\xe0" + b"0" * 64
        with mock.patch("urllib.request.urlopen", return_value=FakeResp(jpg)):
            count = cw.embed_covers(FakeClient(), meta, ["b1", "b2", "missing"], max_covers=5)
        self.assertEqual(count, 1)
        self.assertTrue(meta["b1"]["cover_data"].startswith("data:image/jpeg;base64,"))
        self.assertNotIn("cover_data", meta["b2"])

    def test_cover_targets_follow_display_priority(self):
        annual = {"2025": {
            "readLongest": [{"book": {"bookId": "top1"}}],
            "shareInfo": {"hadReadingBookIds": ["un1", "nb1"]},
        }}
        notebooks = [
            {"bookId": "nb1", "reviewCount": 5, "noteCount": 1},
            {"bookId": "nb2", "reviewCount": 1, "noteCount": 1},
        ]
        notes = [
            {"book_id": "sil1", "kind": "highlight"},
            {"book_id": "sil1", "kind": "highlight"},
            {"book_id": "nb1", "kind": "highlight"},
            {"book_id": "nb1", "kind": "thought_on_highlight"},
        ]
        targets = cw.collect_cover_targets(annual, [2025], notebooks, notes)
        # 年度排行 → 喧哗区（按笔记数排的笔记本）→ 沉默区 → 无痕之书
        self.assertLess(targets.index("top1"), targets.index("nb1"))
        self.assertLess(targets.index("nb1"), targets.index("sil1"))
        self.assertLess(targets.index("sil1"), targets.index("un1"))
        self.assertEqual(targets.count("nb1"), 1)
        self.assertIn("nb2", targets)

    def test_year_selection_prefers_two_recent_years(self):
        annual = {str(y): {"totalReadTime": 1800, "readDays": 1} for y in (2024, 2025, 2026)}
        notes = []
        chosen, _ = cw.choose_years(annual, notes, 2026)
        self.assertEqual(chosen, [2025, 2026])

    def test_year_selection_extends_to_three_when_each_has_twenty_thoughts(self):
        annual = {str(y): {"totalReadTime": 1800, "readDays": 1} for y in (2024, 2025, 2026)}
        notes = []
        for year in (2024, 2025, 2026):
            ts = int(dt.datetime(year, 6, 1, tzinfo=dt.timezone.utc).timestamp())
            notes.extend({"date_year": year, "date_ts": ts, "kind": "personal_thought_or_comment"} for _ in range(20))
        chosen, _ = cw.choose_years(annual, notes, 2026)
        self.assertEqual(chosen, [2024, 2025, 2026])


class ReportTests(unittest.TestCase):
    def test_month_totals(self):
        jan = int(dt.datetime(2026, 1, 2, tzinfo=dt.timezone.utc).timestamp())
        feb = int(dt.datetime(2026, 2, 2, tzinfo=dt.timezone.utc).timestamp())
        self.assertEqual(br.month_totals({"dailyReadTimes": {str(jan): 60, str(feb): 120}}), {"2026-01": 60, "2026-02": 120})

    def _fixture(self):
        ts = int(dt.datetime(2025, 6, 1, tzinfo=dt.timezone.utc).timestamp())
        collection = {
            "selected_years": [2025],
            "current_year": 2026,
            "as_of_date": "2026-12-30",
            "annual_stats": {"2025": {"totalReadTime": 7200, "readDays": 4, "readTimes": {str(ts): 7200}, "shareInfo": {"hadReadingCount": 3, "finishReadingCount": 1}}},
            "coverage": {"exported_highlights": 1, "exported_personal_expressions": 1, "notebook_books": 1,
                         "notebook_reported_thought_count": 207, "notebook_reported_highlight_count": 12264},
            "errors": [],
            "notes": [
                {"evidence_id": "Rabc", "kind": "personal_thought_or_comment", "book_id": "b1", "book_title": "测试书",
                 "text": "这是我的原始想法。说白了，还是在跟自己较劲。", "date_ts": ts, "date_year": 2025},
                {"evidence_id": "Hdef", "kind": "highlight", "book_id": "b1", "book_title": "测试书",
                 "text": "书里的一段划线。", "date_ts": ts, "date_year": 2025},
                {"evidence_id": "Rghi", "kind": "thought_on_highlight", "book_id": "b2", "book_title": "第二本书",
                 "text": "说白了，这份焦虑来自比较。", "date_ts": ts, "date_year": 2025},
                {"evidence_id": "Hxxx", "kind": "highlight", "book_id": "b3", "book_title": "沉默之书",
                 "text": "沉默书划线一。", "date_ts": ts, "date_year": 2025},
                {"evidence_id": "Hyyy", "kind": "highlight", "book_id": "b3", "book_title": "沉默之书",
                 "text": "沉默书划线二。", "date_ts": ts, "date_year": 2025},
            ],
            "notebooks": [{"bookId": "b1"}, {"bookId": "b2"}, {"bookId": "b3"}],
            "book_metadata": {"b1": {"title": "测试书", "cover_data": "data:image/jpeg;base64,AAAA"},
                              "b2": {"title": "第二本书"}, "b3": {"title": "沉默之书"}},
            "evidence_index": {
                "Rabc": {"book_id": "b1", "book_title": "测试书", "date_ts": ts, "kind": "personal_thought_or_comment",
                         "text": "这是我的原始想法。说白了，还是在跟自己较劲。"},
                "Hdef": {"book_id": "b1", "book_title": "测试书", "date_ts": ts, "kind": "highlight", "text": "书里的一段划线。"},
                "Rghi": {"book_id": "b2", "book_title": "第二本书", "date_ts": ts, "kind": "thought_on_highlight",
                         "text": "说白了，这份焦虑来自比较。"},
            },
        }
        analysis = {
            "title": "2025 思想档案",
            "subtitle": "合成数据测试",
            "executive_summary": "阅读让我开始重新审视一个问题。",
            "personality": {
                "primary_label": "古典现实派",
                "tagline": "一边想通透，一边不肯天真",
                "summary": "你在古人书里找现实答案，也保留怀疑。",
                "keywords": [
                    {"word": "古为今用", "note": "从古书里找可执行的方法。", "evidence_ids": ["Rabc"]},
                    {"word": "保持怀疑", "note": "不照单全收。", "evidence_ids": ["Rabc"]},
                    {"word": "长期主义", "note": "重视积累。", "evidence_ids": ["Rabc"]},
                ],
                "keyword_decoys": ["效率至上", "极简主义", "宏大叙事"],
            },
            "contradictions": [{
                "title": "想通透 vs 不肯天真",
                "left": {"label": "想通透", "statement": "想把事情看明白。", "evidence_ids": ["Rabc"]},
                "right": {"label": "不肯天真", "statement": "又不想把世界想得太简单。", "evidence_ids": ["Rabc"]},
                "spark": "你先要求自己看清，再决定要不要相信。",
            }],
            "book_debates": [{
                "title": "《测试书》与《第二本书》的分歧",
                "book_a": {"title": "测试书", "claim": "先较劲再放下。", "evidence_ids": ["Rabc"]},
                "book_b": {"title": "第二本书", "claim": "放下再较劲。", "evidence_ids": ["Rghi"]},
                "verdict": "你两边都站了。",
            }],
            "voice_fingerprint": {
                "top_words": [
                    {"word": "说白了", "note": "你爱先把话挑明。"},
                    {"word": "较劲", "note": "和自己过不去。"},
                ],
                "catchphrases": [
                    {"phrase": "说白了", "note": "这是你开口的习惯。", "evidence_ids": ["Rabc"]},
                ],
                "sentence_patterns": [{"pattern": "先下判断，再补一个但是", "note": "留有余地。"}],
                "metaphors": [{"image": "较劲", "note": "和自己掰手腕。"}],
            },
            "signature_quote": {
                "most_like_you": {"evidence_id": "Rabc", "reason": "很典型。"},
                "most_unexpected": {"evidence_id": "Rghi", "reason": "少见。"},
            },
            "silence_and_noise": {
                "silent_comment": "划线不少，但你没开口。",
                "loud_comment": "你在书里跟自己较劲。",
            },
            "evolution": {
                "per_year": [
                    {"year": 2024, "label": "行动派", "note": "读什么做什么。"},
                    {"year": 2025, "label": "较劲派", "note": "读什么问什么。"},
                ],
                "shift": "从做中学，到学中问。",
            },
            "theme_links": [{"from": "长期主义", "to": "自省", "relation": "在复盘里坚持。", "evidence_ids": ["Rabc"]}],
            "future_letter": {
                "one_line": "这一年，你在练习带着怀疑去相信。",
                "untraveled_path": "读一本完全不认同的书。",
                "blind_spot": "如果只读能印证自己的书，视野会越读越窄——这是基于当前模式的推测。",
            },
            "narrative_sections": [{"title": "关注变化", "body": "从结果转向过程。"}],
            "themes": [
                {"name": "长期主义", "description": "关注过程与积累。", "strength": 0.8, "evidence_ids": ["Rabc"]},
                {"name": "自省", "description": "反复复盘自己的判断。", "strength": 0.6, "evidence_ids": ["Rabc"]},
            ],
            "timeline": [{"date": "2025-06", "title": "开始反思", "description": "出现新的表达。", "evidence_ids": ["Rabc"]}],
            "claims": [{"title": "观点变化", "statement": "从急于求成转向重视积累。", "confidence": "中", "evidence_ids": ["Rabc"], "caveat": "当前仅为单点观察。"}],
            "quotes": [{"evidence_id": "Rabc", "interpretation": "体现新的关注点。"}],
            "next_questions": ["如何把长期目标转成日常行动？"],
            "limitations": ["本测试使用合成数据。"],
        }
        return collection, analysis

    def test_html_smoke_output_is_self_contained_and_evidence_backed(self):
        collection, analysis = self._fixture()
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "report.html"
            br.build(collection, analysis, out)
            text = out.read_text(encoding="utf-8")
            # 核心板块
            self.assertIn("古典现实派", text)
            self.assertIn("一边想通透，一边不肯天真", text)
            self.assertIn("古为今用", text)
            self.assertIn("想通透 vs 不肯天真", text)
            self.assertIn("你先要求自己看清，再决定要不要相信。", text)
            self.assertIn("这一年，你在练习带着怀疑去相信。", text)
            self.assertIn("读一本完全不认同的书。", text)
            self.assertIn("下载当前款式 PNG", text)
            self.assertIn("mindmap", text)
            self.assertIn("自省", text)
            self.assertIn("笔记本概览统计", text)
            self.assertIn("本次实际导出", text)
            # 新交互板块
            self.assertIn("guess-chip", text)
            self.assertIn("极简主义", text)
            self.assertIn("你说话的样子", text)
            self.assertIn("说白了", text)
            self.assertIn("出现 2 次", text)
            self.assertIn("最像你的一条", text)
            self.assertIn("最不像你的一条", text)
            self.assertIn("书与书的辩论", text)
            self.assertIn("你两边都站了。", text)
            self.assertIn("人格迁移", text)
            self.assertIn("较劲派", text)
            self.assertIn("evo-arrow", text)
            self.assertIn("沉默区", text)
            self.assertIn("沉默之书", text)
            self.assertIn("喧哗区", text)
            self.assertIn("chap-nav", text)
            self.assertIn("progress-bar", text)
            self.assertIn("skin-btn", text)
            self.assertIn("再抽一条证据", text)
            self.assertIn('class="fx"', text)
            # 封面：真实封面走 .cov-N CSS 类内嵌一次，无封面时生成式封面兜底
            self.assertIn("bk-cover cov-0", text)
            self.assertIn('background-image:url("data:image/jpeg;base64,AAAA")', text)
            self.assertIn("bk-cover gen", text)
            # 猜谜文案跟随所选年份（fixture: 2025，当前年 2026）
            self.assertIn("最像 2025 年的你", text)
            # 附录里的原有证据内容
            self.assertIn("这是我的原始想法。", text)
            self.assertIn("单点观察", text)
            self.assertIn("2.0", text)
            self.assertIn("2026-12-30", text)
            self.assertNotIn("__TITLE__", text)
            self.assertNotIn("https://cdn", text)
            self.assertNotRegex(text, r"__[A-Z][A-Z_]+__")
            self.assertNotRegex(text, r"<(?:script|link)[^>]+(?:src|href)=['\"]https?://")
            self.assertIn("<script>", text)

    def test_legacy_analysis_without_new_fields_still_renders(self):
        collection, analysis = self._fixture()
        for key in ("personality", "contradictions", "theme_links", "future_letter",
                    "voice_fingerprint", "signature_quote", "book_debates",
                    "silence_and_noise", "evolution"):
            analysis.pop(key, None)
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "report.html"
            br.build(collection, analysis, out)
            text = out.read_text(encoding="utf-8")
            self.assertIn("2025 思想档案", text)
            self.assertNotRegex(text, r"__[A-Z][A-Z_]+__")
            self.assertNotIn("下载当前款式 PNG", text)
            self.assertNotIn('class="guess"', text)
            self.assertIn("mindmap", text)
            # 数据驱动的统计块仍可在旧版分析下渲染
            self.assertIn("沉默区", text)

    def test_period_phrase(self):
        self.assertEqual(br.period_phrase([2026], 2026), "今年")
        self.assertEqual(br.period_phrase([2025], 2026), "2025 年")
        self.assertEqual(br.period_phrase([2025, 2026], 2026), "这两年（2025–2026）")
        self.assertEqual(br.period_phrase([2024, 2025, 2026], 2026), "这三年（2024–2026）")
        self.assertEqual(br.period_phrase([2024, 2026], 2026), "这两年")
        self.assertEqual(br.period_phrase([], 2026), "这阵子")

    def test_guess_wording_follows_selected_years(self):
        collection, analysis = self._fixture()
        collection["selected_years"] = [2024, 2025, 2026]
        collection["current_year"] = 2026
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "report.html"
            br.build(collection, analysis, out)
            text = out.read_text(encoding="utf-8")
            self.assertIn("最像这三年（2024–2026）的你", text)

    def test_footprint_and_finish_rate_with_id_lists(self):
        collection, analysis = self._fixture()
        collection["annual_stats"]["2025"]["shareInfo"] = {
            "hadReadingBookIds": ["b1", "b2", "b9"], "hadReadingAlbumIds": [],
            "finishReadingBookIds": ["b1"], "finishReadingAlbumIds": [],
            "hadReadingCount": 3, "finishReadingCount": 1,
        }
        collection["book_metadata"]["b9"] = {"title": "没读完的书"}
        with tempfile.TemporaryDirectory() as td:
            out = Path(td) / "report.html"
            br.build(collection, analysis, out)
            text = out.read_text(encoding="utf-8")
            self.assertIn("翻开 3 本，读完 1 本，完成率 33%", text)
            self.assertIn("没有留下任何笔记", text)
            self.assertIn("没读完的书", text)


if __name__ == "__main__":
    unittest.main()
