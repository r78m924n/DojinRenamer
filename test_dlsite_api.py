import unittest
from unittest.mock import MagicMock, patch

import requests

import DojinRenamer as app

WORK = {
    "workno": "RJ01775534",
    "work_name": "Title Ver1.2",
    "maker_name": "Circle",
    "work_type_string": "マンガ",
    "regist_date": "2026-11-22 16:00:00",
    "update_date": "2026-11-22 16:01:44",
    "image_main": {"url": "//img.dlsite.jp/modpub/images2/work/doujin/RJ01776000/RJ01775534_img_main.jpg"},
}


def response(payload):
    r = MagicMock()
    r.json.return_value = payload
    return r


class DlsiteApiTests(unittest.TestCase):
    def setUp(self):
        patcher = patch("builtins.print")
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_api_fields_are_mapped(self):
        with patch.object(app.requests, "get", return_value=response([WORK])):
            data = app.fetch_dlsite_api("RJ01775534")
        self.assertEqual(data, {
            "title": "Title Ver1.2",
            "circle": "Circle",
            "format": "マンガ",
            "release_date": "2026/11/22",
            "thumb": "https://img.dlsite.jp/modpub/images2/work/doujin/RJ01776000/RJ01775534_img_main.jpg",
        })
        # JSONの update_date は更新情報と一致しないため使わない。
        self.assertNotIn("update_date", data)

    def test_api_failures_return_empty(self):
        for get in (MagicMock(side_effect=requests.ConnectionError("down")),
                    MagicMock(return_value=response([])),
                    MagicMock(return_value=response([dict(WORK, workno="RJ00000001")]))):
            with self.subTest(get=get), patch.object(app.requests, "get", get):
                self.assertEqual(app.fetch_dlsite_api("RJ01775534"), {})

    def test_api_data_wins_and_page_fills_missing_fields(self):
        api = {"title": "Title Ver1.2", "circle": "Circle", "format": "マンガ", "release_date": "2026/11/22", "thumb": "api.jpg"}
        page = {"title": "Page title", "circle": "Page circle", "update_date": "2026年12月01日", "thumb": "page.jpg"}
        with patch.object(app, "fetch_dlsite_api", return_value=api), \
             patch.object(app, "fetch_dlsite_page", return_value=page):
            data = app.fetch_dlsite(MagicMock(), "RJ01775534")
        self.assertEqual((data["title"], data["circle"], data["thumb"]), ("Title Ver1.2", "Circle", "api.jpg"))
        self.assertEqual(data["update_date"], "2026年12月01日")
        self.assertEqual(data["version"], "Ver1.2")
        self.assertEqual(app.build_base_name(data),
                         "[Circle][RJ01775534][マンガ][20261122] Title Ver1.2")

    def test_api_data_survives_page_failure_or_unreadable_page(self):
        api = {"title": "Title", "circle": "Circle"}
        for page in (MagicMock(side_effect=TimeoutError("slow")), MagicMock(return_value=None),
                     MagicMock(return_value={})):
            with self.subTest(page=page), patch.object(app, "fetch_dlsite_api", return_value=api), \
                 patch.object(app, "fetch_dlsite_page", page):
                data = app.fetch_dlsite(MagicMock(), "RJ01775534")
                self.assertTrue(app.has_required_metadata(data))
                # サムネイルはURL直接生成で補う。
                self.assertIn("RJ01775534_img_main.jpg", data["thumb"])

    def test_page_is_fallback_when_api_has_nothing(self):
        with patch.object(app, "fetch_dlsite_api", return_value={}):
            with patch.object(app, "fetch_dlsite_page", return_value={"title": "T", "circle": "C"}):
                self.assertTrue(app.has_required_metadata(app.fetch_dlsite(MagicMock(), "RJ123456")))
            with patch.object(app, "fetch_dlsite_page", return_value=None):
                self.assertIsNone(app.fetch_dlsite(MagicMock(), "RJ123456"))
            with patch.object(app, "fetch_dlsite_page", side_effect=TimeoutError("slow")):
                with self.assertRaises(TimeoutError):
                    app.fetch_dlsite(MagicMock(), "RJ123456")

    def test_unpadded_and_iso_dates(self):
        self.assertEqual(app.format_date("2025年3月6日"), "20250306")
        self.assertEqual(app.format_date("2026/11/22"), "20261122")


if __name__ == "__main__":
    unittest.main()
