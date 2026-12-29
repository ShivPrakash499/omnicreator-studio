"""Unit tests for Meta (Facebook Long Video, FB Reels, Instagram Reels) Publisher."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

from backend.meta_publisher import (
    MetaPublishError,
    build_meta_caption,
    discover_and_save_meta_pages,
    format_meta_streamlit_secret_toml,
    hydrate_meta_destinations_from_env,
    publish_facebook_long_video,
    publish_facebook_reel,
    publish_instagram_reel,
    publish_project_to_meta,
    save_manual_meta_destination,
)
from backend.omni_cli import main as omni_cli_main
from storage.db import OmniDatabase


def _mock_resp(payload: dict, status_code: int = 200) -> MagicMock:
    r = MagicMock()
    r.ok = 200 <= status_code < 300
    r.status_code = status_code
    r.json.return_value = payload
    r.text = json.dumps(payload)
    return r


class TestMetaPublisher(unittest.TestCase):
    def test_discover_pages_upgrades_long_lived_token_and_maps_youtube_channels(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db = OmniDatabase(Path(td) / "meta_test.db")
            yt_chs = [
                {"channel_id": "UCSgIxfNl4oZa_2lwLAN9FZw", "channel_title": "DharmaGatha (धर्मगाथा)"},
                {"channel_id": "UCatnQJXRLzEub2ee_WeJuHw", "channel_title": "THE CORE ARC"},
            ]

            def fake_get(url, params=None, timeout=30.0):
                if "/oauth/access_token" in url:
                    return _mock_resp({"access_token": "LL_USER_TOKEN_60D", "expires_in": 5184000})
                if "/me/accounts" in url:
                    return _mock_resp({
                        "data": [
                            {
                                "id": "111222333",
                                "name": "DharmaGatha",
                                "access_token": "NEVER_EXPIRING_PAGE_TOK_1",
                                "category": "Digital creator",
                                "fan_count": 12000,
                                "instagram_business_account": {
                                    "id": "17841400001",
                                    "username": "dharmagathaepic",
                                    "followers_count": 45000,
                                },
                            },
                            {
                                "id": "444555666",
                                "name": "CoreArc Systems",
                                "access_token": "NEVER_EXPIRING_PAGE_TOK_2",
                                "category": "Science & Tech",
                                "fan_count": 3200,
                                "instagram_business_account": {
                                    "id": "17841400002",
                                    "username": "corearcsystems",
                                    "followers_count": 8500,
                                },
                            },
                        ]
                    })
                raise AssertionError(f"Unexpected GET {url}")

            with patch("backend.meta_publisher.requests.get", side_effect=fake_get):
                res = discover_and_save_meta_pages(
                    "SHORT_USER_TOK",
                    app_id="999888777",
                    app_secret="SEC_123",
                    yt_channels=yt_chs,
                    db=db,
                )

            self.assertTrue(res["ok"])
            self.assertTrue(res["upgraded_long_lived"])
            self.assertEqual(res["pages_found"], 2)

            dg = db.get_meta_destination_for_youtube_channel("UCSgIxfNl4oZa_2lwLAN9FZw")
            self.assertIsNotNone(dg)
            self.assertEqual(dg["fb_page_id"], "111222333")
            self.assertEqual(dg["ig_user_id"], "17841400001")
            self.assertEqual(dg["ig_username"], "dharmagathaepic")

            ca = db.get_meta_destination_for_youtube_channel("UCatnQJXRLzEub2ee_WeJuHw")
            self.assertIsNotNone(ca)
            self.assertEqual(ca["fb_page_id"], "444555666")

    def test_facebook_long_video_cloud_pull_polls_status_and_attaches_thumbnail(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            thumb = Path(td) / "thumb.png"
            thumb.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00" * 4096)

            with self.assertRaisesRegex(MetaPublishError, "cloud_video_url is required"):
                publish_facebook_long_video(
                    page_id="111222333",
                    page_access_token="PAGE_TOK",
                    video_path=None,
                    title="No URL",
                )

            calls = []
            poll_count = {"n": 0}

            def fake_post(url, data=None, files=None, params=None, headers=None, json=None, timeout=60.0):
                calls.append((url, (data or {}).get("file_url")))
                if url.endswith("/videos"):
                    return _mock_resp({"id": "fbvid_99"})
                if "/thumbnails" in url:
                    return _mock_resp({"success": True})
                raise AssertionError(f"Unexpected POST {url}")

            def fake_get(url, params=None, timeout=30.0):
                if url.endswith("/fbvid_99"):
                    poll_count["n"] += 1
                    up_st = "in_progress" if poll_count["n"] == 1 else "complete"
                    vid_st = "uploading" if poll_count["n"] == 1 else "processing"
                    return _mock_resp({"status": {"uploading_phase": {"status": up_st}, "video_status": vid_st}})
                raise AssertionError(f"Unexpected GET {url}")

            with (
                patch("backend.meta_publisher.requests.post", side_effect=fake_post),
                patch("backend.meta_publisher.requests.get", side_effect=fake_get),
                patch("backend.meta_publisher.time.sleep", return_value=None),
            ):
                out = publish_facebook_long_video(
                    page_id="111222333",
                    page_access_token="PAGE_TOK",
                    video_path=None,
                    title="Karna Kavach Kundal",
                    description="Epic Mahabharata story",
                    thumbnail_path=thumb,
                    publish_mode="scheduled",
                    scheduled_publish_at_iso="2026-12-25T14:00:00Z",
                    cloud_video_url="https://drive.usercontent.google.com/download?id=fid99&export=download&confirm=t",
                )

            self.assertTrue(out["ok"])
            self.assertEqual(out["video_id"], "fbvid_99")
            self.assertEqual(out["upload_method"], "cloud_pull")
            self.assertTrue(out["thumbnail_attached"])
            self.assertEqual(poll_count["n"], 2)
            self.assertIn("fbvid_99", out["permalink"])
            self.assertEqual(calls[0][1], "https://drive.usercontent.google.com/download?id=fid99&export=download&confirm=t")
            self.assertIn("/thumbnails", calls[1][0])

    def test_facebook_reel_and_instagram_reel_cloud_pull_only_flow(self) -> None:
        from contextlib import nullcontext

        with tempfile.TemporaryDirectory() as td:
            reel = Path(td) / "short_9x16.mp4"
            reel.write_bytes(b"\x00" * 24000)
            db = OmniDatabase(Path(td) / "pub_test.db")
            save_manual_meta_destination(
                label="DharmaGatha",
                fb_page_id="111222333",
                fb_page_access_token="FB_PAGE_TOK",
                ig_user_id="17841400001",
                ig_username="dharmagathaepic",
                ig_access_token="IG_USER_TOK",
                youtube_channel_id="UCSgIxfNl4oZa_2lwLAN9FZw",
                db=db,
            )
            dest = db.get_meta_destination_for_youtube_channel("UCSgIxfNl4oZa_2lwLAN9FZw")
            assert dest is not None

            with self.assertRaisesRegex(MetaPublishError, "cloud_video_url is required"):
                publish_facebook_reel(page_id="111222333", page_access_token="FB_PAGE_TOK", video_path=reel, description="x")
            with self.assertRaisesRegex(MetaPublishError, "cloud_video_url is required"):
                publish_instagram_reel(ig_user_id="17841400001", access_token="IG_USER_TOK", video_path=reel, caption="x")

            drive_url = "https://drive.usercontent.google.com/download?id=fid_r1&export=download&confirm=t"
            poll_counter = {"n": 0}

            def fake_post(url, data=None, files=None, params=None, headers=None, json=None, timeout=60.0):
                # Facebook Reels start/finish
                if "/video_reels" in url:
                    if isinstance(json, dict) and json.get("upload_phase") == "start":
                        return _mock_resp({"video_id": "fbreel_77", "upload_url": "https://rupload.facebook.com/video-upload/v22.0/fbreel_77"})
                    if isinstance(params, dict) and params.get("upload_phase") == "finish":
                        return _mock_resp({"success": True})
                # Instagram Reels container create via video_url (NO upload_type=resumable)
                if url.endswith("/17841400001/media"):
                    self.assertNotIn("upload_type", data)
                    self.assertEqual(data["media_type"], "REELS")
                    self.assertEqual(data["video_url"], drive_url)
                    return _mock_resp({"id": "ig_cont_55"})
                # FB rupload uses file_url header (NO offset/file_size binary stream)
                if "rupload.facebook.com" in url:
                    self.assertTrue(headers["Authorization"].startswith("OAuth "))
                    self.assertEqual(headers["file_url"], drive_url)
                    self.assertNotIn("offset", headers)
                    self.assertNotIn("file_size", headers)
                    return _mock_resp({"success": True})
                # Instagram media_publish
                if url.endswith("/17841400001/media_publish"):
                    self.assertEqual(data["creation_id"], "ig_cont_55")
                    return _mock_resp({"id": "ig_media_88"})
                raise AssertionError(f"Unexpected POST {url}")

            def fake_get(url, params=None, timeout=30.0):
                if url.endswith("/ig_cont_55"):
                    poll_counter["n"] += 1
                    st = "IN_PROGRESS" if poll_counter["n"] == 1 else "FINISHED"
                    return _mock_resp({"status_code": st})
                if url.endswith("/ig_media_88"):
                    return _mock_resp({"permalink": "https://www.instagram.com/reel/DHARMA88/"})
                raise AssertionError(f"Unexpected GET {url}")

            with (
                patch("storage.gdrive_sync.resolve_cloud_pull_url_for_media", side_effect=lambda *a, **kw: nullcontext(drive_url)),
                patch("backend.meta_publisher.requests.post", side_effect=fake_post),
                patch("backend.meta_publisher.requests.get", side_effect=fake_get),
                patch("backend.meta_publisher.time.sleep", return_value=None),
            ):
                res = publish_project_to_meta(
                    project_id="omni_demo_1",
                    destination=dest,
                    targets=["fb_reel", "ig_reel"],
                    reel_video_path=reel,
                    title="Karna Kavach Kundal",
                    reel_caption=build_meta_caption(
                        title="Karna Kavach Kundal",
                        tags=["mahabharata", "dharmagatha"],
                        linked_youtube_url="https://youtu.be/abc123",
                        is_reel=True,
                    ),
                    db=db,
                )

            self.assertTrue(res["ok"])
            self.assertEqual(res["published"]["fb_reel"]["video_id"], "fbreel_77")
            self.assertEqual(res["published"]["fb_reel"]["upload_method"], "cloud_pull")
            self.assertEqual(res["published"]["ig_reel"]["media_id"], "ig_media_88")
            self.assertEqual(res["published"]["ig_reel"]["upload_method"], "cloud_pull")
            self.assertEqual(res["published"]["ig_reel"]["permalink"], "https://www.instagram.com/reel/DHARMA88/")

            hist = db.list_meta_publish_records(project_id="omni_demo_1")
            self.assertEqual(len(hist), 2)

            # Verify omni_cli.py meta-list works cleanly against this DB
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = omni_cli_main(["--db-path", str(db.db_path), "meta-list"])
            self.assertEqual(rc, 0)
            listed = json.loads(buf.getvalue())
            self.assertTrue(listed["ok"])
            self.assertEqual(listed["destinations"][0]["ig_username"], "dharmagathaepic")

    def test_background_worker_meta_publish_path_and_get_task_error(self) -> None:
        import time as _time
        from contextlib import nullcontext
        from worker import BackgroundWorkerManager

        with tempfile.TemporaryDirectory() as tmp:
            db = OmniDatabase(Path(tmp) / "test_worker_meta.db")
            mgr = BackgroundWorkerManager(max_workers=2, db=db)
            reel = Path(tmp) / "short.mp4"
            reel.write_bytes(b"\x00" * 20000)

            dest = {
                "id": "meta_111",
                "label": "DharmaGatha",
                "fb_page_id": "111",
                "fb_page_access_token": "TOK",
                "ig_user_id": "",
                "ig_access_token": "",
            }
            fake_url = "https://drive.usercontent.google.com/download?id=fid_w1&export=download&confirm=t"
            with (
                patch("storage.gdrive_sync.resolve_cloud_pull_url_for_media", side_effect=lambda *a, **kw: nullcontext(fake_url)),
                patch("backend.meta_publisher.publish_facebook_reel", return_value={"video_id": "fb_r1", "permalink": "https://fb.com/reel/fb_r1", "status": "published", "upload_method": "cloud_pull"}),
            ):
                launched = mgr.submit_task(
                    task_key="omni_w1_meta_publish",
                    project_id="omni_w1",
                    job_type="meta_publish",
                    label="Meta Reels Upload",
                    fn=publish_project_to_meta,
                    kwargs=dict(
                        project_id="omni_w1",
                        destination=dest,
                        targets=["fb_reel"],
                        reel_video_path=reel,
                        title="Test Reel",
                        reel_caption="Caption",
                        db=db,
                    ),
                    persist_job=False,
                )
                self.assertTrue(launched)
                for _ in range(50):
                    if not mgr.is_running("omni_w1_meta_publish"):
                        break
                    _time.sleep(0.05)

            self.assertIsNone(mgr.get_task_error("omni_w1_meta_publish"))
            hist = db.list_meta_publish_records(project_id="omni_w1")
            self.assertEqual(len(hist), 1)
            self.assertEqual(hist[0]["media_id"], "fb_r1")

    def test_format_and_hydrate_meta_secrets_toml(self) -> None:
        import os

        with tempfile.TemporaryDirectory() as td:
            src_db = OmniDatabase(Path(td) / "src.db")
            dst_db = OmniDatabase(Path(td) / "dst.db")
            save_manual_meta_destination(
                label="DharmaGatha",
                fb_page_id="1478893498649351",
                fb_page_access_token="PAGE_TOK_ABC",
                youtube_channel_id="UCSgIxfNl4oZa_2lwLAN9FZw",
                ig_user_id="17841453741112122",
                ig_username="dharmagathaepic",
                db=src_db,
            )
            toml_txt = format_meta_streamlit_secret_toml(
                src_db.list_meta_destinations(),
                app_id="1695326138749538",
                app_secret="SEC_XYZ",
            )
            self.assertIn('META_APP_ID = "1695326138749538"', toml_txt)
            self.assertIn('META_APP_SECRET = "SEC_XYZ"', toml_txt)
            self.assertIn("META_DESTINATIONS_JSON = '''", toml_txt)
            json_body = toml_txt.split("META_DESTINATIONS_JSON = '''\n", 1)[1].rsplit("\n'''", 1)[0]

            with patch.dict(
                os.environ,
                {
                    "META_APP_ID": "1695326138749538",
                    "META_APP_SECRET": "SEC_XYZ",
                    "META_DESTINATIONS_JSON": json_body,
                },
                clear=False,
            ):
                count = hydrate_meta_destinations_from_env(dst_db)
                self.assertEqual(count, 1)
                # Running again should not duplicate or overwrite
                self.assertEqual(hydrate_meta_destinations_from_env(dst_db), 0)

            self.assertEqual(dst_db.get_setting("meta_app_id", ""), "1695326138749538")
            dg = dst_db.get_meta_destination_for_youtube_channel("UCSgIxfNl4oZa_2lwLAN9FZw")
            self.assertIsNotNone(dg)
            self.assertEqual(dg["ig_username"], "dharmagathaepic")
            self.assertEqual(dg["fb_page_id"], "1478893498649351")


if __name__ == "__main__":
    unittest.main()
