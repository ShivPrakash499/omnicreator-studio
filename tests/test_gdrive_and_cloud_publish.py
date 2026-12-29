"""
Unit tests for Google Drive backup, GCS temporary public ACL pull, Cloud-to-Meta server-to-server
ingestion, 32 MB Cloud-to-YouTube streaming, parallel Meta Reel uploads, and safe local cleanup.
"""

from __future__ import annotations

import json
import tempfile
import threading
import time
import unittest
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import MagicMock, patch

from backend import agent4_youtube_publisher as a4
from backend import meta_publisher as mp
from backend import publish_all as pa
from storage import cloud_sync as cs
from storage import gdrive_sync as gd
from storage.db import OmniDatabase


def _seed_project(db: OmniDatabase, root: Path, *, with_backup: bool = False) -> Dict[str, Any]:
    pdir = root / "projects" / "omni_test123"
    renders = pdir / "renders"
    openshorts = renders / "openshorts"
    dubs = pdir / "dubs"
    pub = pdir / "publish"
    for d in (renders, openshorts, dubs, pub, pdir / "clips_16x9", pdir / "audio"):
        d.mkdir(parents=True, exist_ok=True)

    v16 = renders / "OMNI_FINAL_16x9_1080p.mp4"
    v9 = renders / "OMNI_SHORTS_9x16.mp4"
    es1 = openshorts / "detail_1.mp4"
    t16 = renders / "thumbnail_16x9.png"
    t9 = renders / "thumbnail_9x16_short.png"
    sub16 = renders / "subtitles_16x9.ass"
    dub_zip = dubs / "OMNI_GLOBAL_DUB_PACK.zip"
    dub_man = dubs / "dub_manifest.json"
    pub_man = pub / "publish_manifest.json"

    v16.write_bytes(b"V" * 20000)
    v9.write_bytes(b"S" * 16000)
    es1.write_bytes(b"E" * 12000)
    t16.write_bytes(b"PNG16")
    t9.write_bytes(b"PNG9")
    sub16.write_text("[Script Info]\n", encoding="utf-8")
    dub_zip.write_bytes(b"ZIP" * 1000)
    dub_man.write_text("{}", encoding="utf-8")
    pub_man.write_text('{"videos":[]}', encoding="utf-8")
    (pdir / "clips_16x9" / "scene1.mp4").write_bytes(b"C" * 8000)
    (pdir / "audio" / "scene1.wav").write_bytes(b"A" * 5000)

    a3: Dict[str, Any] = {
        "project_dir": str(pdir),
        "video_format": "long_and_short",
        "video_16x9_path": str(v16),
        "video_9x16_shorts_path": str(v9),
        "thumbnail_16x9_path": str(t16),
        "thumbnail_9x16_path": str(t9),
        "ass_subtitles_16x9_path": str(sub16),
        "ass_subtitles_9x16_path": "",
        "bgm_stem_path": "",
        "final_duration_sec": 60.0,
        "shorts_duration_sec": 15.0,
        "scene_count_rendered": 3,
        "exact_chapters_text": "00:00 Intro",
        "extra_shorts": [{"path": str(es1), "short_role": "detail_1", "clean_title": "Detail One"}],
    }
    if with_backup:
        a3["cloud_backup"] = {
            "gdrive": {
                "folder_id": "gd_proj_1",
                "folder_url": "https://drive.google.com/drive/folders/gd_proj_1",
                "files": {
                    "renders/OMNI_FINAL_16x9_1080p.mp4": {"file_id": "fid_16", "size": 20000},
                    "renders/OMNI_SHORTS_9x16.mp4": {"file_id": "fid_9", "size": 16000},
                    "renders/openshorts/detail_1.mp4": {"file_id": "fid_es1", "size": 12000},
                    "dubs/OMNI_GLOBAL_DUB_PACK.zip": {"file_id": "fid_zip", "size": 3000},
                },
            }
        }

    pid = db.create_project(
        topic="Test Cloud Topic",
        niche="Tech",
        language_tone="English",
        target_minutes=5.0,
        target_channel_id="UC_TEST",
        target_channel_title="Test Channel",
    )
    db.update_project_stage(
        pid,
        status="step3_rendered",
        agent1_data={
            "topic": "Test Cloud Topic",
            "selected_title": "Test Cloud Topic Title",
            "seo_description": "Desc",
            "tags": [f"tag{i}" for i in range(20)],
            "storyboard_beats": [],
        },
        agent3_data=a3,
    )
    return db.get_project(pid) or {}


class GDriveAndCloudPublishTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tmp.name)
        self.db = OmniDatabase(db_path=self.tmp_path / "test_omni.db")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_gdrive_oauth_url_and_token_exchange(self) -> None:
        fake_oauth_cfg = {
            "client_id": "cid.apps.googleusercontent.com",
            "client_secret": "csecret",
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
        }
        with patch("backend.agent4_youtube_publisher.resolve_oauth_client_config", return_value=(fake_oauth_cfg, "OK")):
            url, msg = gd.build_gdrive_oauth_url(redirect_uri="http://localhost:8501", db=self.db)
        self.assertEqual(msg, "OK")
        self.assertIsNotNone(url)
        qs = urllib.parse.parse_qs(urllib.parse.urlparse(str(url)).query)
        self.assertEqual(qs["state"], ["gdrive|http://localhost:8501"])
        self.assertEqual(qs["scope"], ["https://www.googleapis.com/auth/drive.file"])

        mock_token_resp = MagicMock(status_code=200)
        mock_token_resp.json.return_value = {"access_token": "at_1", "refresh_token": "rt_1"}
        mock_about_resp = MagicMock(status_code=200)
        mock_about_resp.json.return_value = {"user": {"emailAddress": "shiv@example.com", "displayName": "Shiv"}}

        with (
            patch("backend.agent4_youtube_publisher.resolve_oauth_client_config", return_value=(fake_oauth_cfg, "OK")),
            patch.object(gd.requests, "post", return_value=mock_token_resp),
            patch.object(gd.requests, "get", return_value=mock_about_resp),
            patch.object(gd, "ensure_gdrive_root_folder", return_value=("root_fid", "https://drive.google.com/drive/folders/root_fid")),
        ):
            ok, ex_msg, rec = gd.exchange_gdrive_oauth_code_and_store(
                "http://localhost:8501/?code=abc123&state=gdrive%7Chttp%3A%2F%2Flocalhost%3A8501",
                redirect_uri="http://localhost:8501",
                db=self.db,
            )
        self.assertTrue(ok)
        self.assertIn("shiv@example.com", ex_msg)
        self.assertIsNotNone(rec)
        self.assertEqual(rec["account_email"], "shiv@example.com")
        self.assertTrue(gd.is_gdrive_connected(self.db))

        toml_txt = gd.format_gdrive_secret_toml(rec)
        self.assertIn("GDRIVE_OAUTH_TOKEN_JSON", toml_txt)
        self.db.delete_oauth_token(gd.GDRIVE_OAUTH_PROVIDER)
        self.assertFalse(gd.is_gdrive_connected(self.db))
        with patch.dict("os.environ", {"GDRIVE_OAUTH_TOKEN_JSON": json.dumps(rec["token_dict"])}):
            self.assertTrue(gd.hydrate_gdrive_token_from_env(self.db))
        self.assertTrue(gd.is_gdrive_connected(self.db))

    def test_gdrive_upload_skip_same_size_and_sync_project(self) -> None:
        rec = _seed_project(self.db, self.tmp_path, with_backup=False)
        pid = rec["id"]
        f = Path(rec["agent3_data"]["video_9x16_shorts_path"])

        with patch.object(gd, "_find_existing_drive_file", return_value={"id": "existing_id", "size": str(f.stat().st_size), "webViewLink": "https://drive/file"}):
            res_skip = gd.upload_file_to_gdrive("tok", f, f.name, "parent_1")
        self.assertTrue(res_skip["skipped"])
        self.assertEqual(res_skip["file_id"], "existing_id")

        r_init = MagicMock(status_code=200, headers={"Location": "https://upload.example/session"})
        r_put = MagicMock(status_code=200)
        r_put.json.return_value = {"id": "new_fid", "size": str(f.stat().st_size), "webViewLink": "https://drive/new"}
        fake_sess = MagicMock()
        fake_sess.__enter__.return_value = fake_sess
        fake_sess.__exit__.return_value = False
        fake_sess.request.return_value = r_init
        fake_sess.put.return_value = r_put
        with (
            patch.object(gd, "_find_existing_drive_file", return_value=None),
            patch.object(gd.requests, "Session", return_value=fake_sess),
        ):
            res_up = gd.upload_file_to_gdrive("tok", f, f.name, "parent_1")
        self.assertFalse(res_up["skipped"])
        self.assertEqual(res_up["file_id"], "new_fid")

        fake_creds = MagicMock(token="tok_xyz")
        with (
            patch.object(gd, "get_gdrive_credentials", return_value=fake_creds),
            patch.object(gd, "ensure_gdrive_root_folder", return_value=("root_1", "https://drive.google.com/drive/folders/root_1")),
            patch.object(gd, "_find_or_create_drive_folder", side_effect=lambda _t, name, parent_id=None: f"fld_{name}"),
            patch.object(
                gd,
                "upload_file_to_gdrive",
                side_effect=lambda _t, lp, fn, _pid, mime_type=None, progress_cb=None: {
                    "file_id": f"fid_{fn}",
                    "size": Path(lp).stat().st_size,
                    "web_view_link": f"https://drive/{fn}",
                    "skipped": False,
                },
            ),
        ):
            sync_res = gd.sync_project_to_gdrive(pid, db=self.db)
        self.assertTrue(sync_res["ok"])
        self.assertIn("renders/OMNI_FINAL_16x9_1080p.mp4", sync_res["files"])
        self.assertIn("renders/openshorts/detail_1.mp4", sync_res["files"])
        self.assertIn("dubs/OMNI_GLOBAL_DUB_PACK.zip", sync_res["files"])
        updated = self.db.get_project(pid) or {}
        self.assertEqual(gd.is_project_cloud_backed_up(updated, require_gdrive=True), (True, "gdrive"))

    def test_delete_local_videos_safety_and_preserves_artifacts(self) -> None:
        unbacked = _seed_project(self.db, self.tmp_path / "unb", with_backup=False)
        refused = gd.delete_project_local_videos(unbacked["id"], db=self.db, require_cloud_backup=True)
        self.assertFalse(refused["ok"])
        self.assertTrue(Path(unbacked["agent3_data"]["video_16x9_path"]).exists())

        backed = _seed_project(self.db, self.tmp_path / "bak", with_backup=True)
        pid = backed["id"]
        pdir = Path(backed["agent3_data"]["project_dir"])
        res = gd.delete_project_local_videos(pid, db=self.db, require_cloud_backup=True, include_intermediates=True)
        self.assertTrue(res["ok"])
        self.assertGreater(res["freed_bytes"], 0)
        self.assertFalse((pdir / "renders" / "OMNI_FINAL_16x9_1080p.mp4").exists())
        self.assertFalse((pdir / "renders" / "OMNI_SHORTS_9x16.mp4").exists())
        self.assertFalse((pdir / "renders" / "openshorts" / "detail_1.mp4").exists())
        self.assertFalse((pdir / "dubs" / "OMNI_GLOBAL_DUB_PACK.zip").exists())
        self.assertFalse((pdir / "clips_16x9").exists())
        self.assertTrue((pdir / "renders" / "thumbnail_16x9.png").exists())
        self.assertTrue((pdir / "renders" / "thumbnail_9x16_short.png").exists())
        self.assertTrue((pdir / "renders" / "subtitles_16x9.ass").exists())
        self.assertTrue((pdir / "publish" / "publish_manifest.json").exists())
        self.assertTrue((pdir / "dubs" / "dub_manifest.json").exists())
        has_v, src = gd.has_local_or_cloud_media(backed, pdir / "renders" / "OMNI_FINAL_16x9_1080p.mp4", "renders/OMNI_FINAL_16x9_1080p.mp4")
        self.assertEqual((has_v, src), (True, "gdrive"))

    def test_temporary_gcs_public_url_always_revokes_acl(self) -> None:
        calls: List[tuple] = []

        class _FakeResp:
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                return b'{"size":"1234"}'

        def _fake_urlopen(req, timeout=30.0):
            calls.append((req.get_method(), req.full_url))
            return _FakeResp()

        with (
            patch.object(cs, "_get_gcs_auth", return_value=("tok", "proj", "my-bucket")),
            patch.object(cs, "_ensure_bucket", return_value=True),
            patch.object(cs, "gcs_object_info", return_value={"name": "projects/p1/renders/v.mp4", "size": "1234"}),
            patch.object(cs, "_urlopen", side_effect=_fake_urlopen),
        ):
            with self.assertRaisesRegex(RuntimeError, "boom"):
                with cs.temporary_gcs_public_url("projects/p1/renders/v.mp4") as url:
                    self.assertEqual(url, "https://storage.googleapis.com/my-bucket/projects/p1/renders/v.mp4")
                    raise RuntimeError("boom")

        self.assertTrue(any(m == "POST" and u.endswith("/acl") for m, u in calls))
        self.assertTrue(any(m == "DELETE" and u.endswith("/acl/allUsers") for m, u in calls))

    def test_collect_gcs_targets_includes_openshorts_and_dubs(self) -> None:
        rec = _seed_project(self.db, self.tmp_path, with_backup=False)
        targets = cs._collect_gcs_targets(rec["agent3_data"])
        rel_keys = {rel for _, rel, _ in targets}
        self.assertIn("renders/OMNI_FINAL_16x9_1080p.mp4", rel_keys)
        self.assertIn("renders/OMNI_SHORTS_9x16.mp4", rel_keys)
        self.assertIn("renders/openshorts/detail_1.mp4", rel_keys)
        self.assertIn("dubs/OMNI_GLOBAL_DUB_PACK.zip", rel_keys)
        self.assertIn("dubs/dub_manifest.json", rel_keys)
        self.assertIn("publish/publish_manifest.json", rel_keys)

    def test_gdrive_credentials_refresh_when_expiry_missing_and_persists_expiry(self) -> None:
        import datetime as _dt

        self.db.save_oauth_token(
            gd.GDRIVE_OAUTH_PROVIDER,
            {
                "token": "stale_tok",
                "access_token": "stale_tok",
                "refresh_token": "valid_rt",
                "token_uri": "https://oauth2.googleapis.com/token",
                "client_id": "cid",
                "client_secret": "csec",
                "scopes": gd.GDRIVE_SCOPES,
            },
            account_email="shiv@example.com",
            channel_id="gdrive_root",
            channel_title="Shiv",
            scopes=gd.GDRIVE_SCOPES,
        )

        def _fake_refresh(self_creds, _req):
            self_creds.token = "fresh_tok_123"
            self_creds.expiry = _dt.datetime(2030, 1, 1, 12, 0, 0)

        with patch.object(gd.Credentials, "refresh", autospec=True, side_effect=_fake_refresh) as m_ref:
            creds = gd.get_gdrive_credentials(self.db)

        self.assertEqual(m_ref.call_count, 1)
        self.assertIsNotNone(creds)
        self.assertEqual(creds.token, "fresh_tok_123")
        saved = self.db.get_oauth_token(gd.GDRIVE_OAUTH_PROVIDER) or {}
        self.assertEqual(saved["token_dict"]["token"], "fresh_tok_123")
        self.assertEqual(saved["token_dict"]["expiry"], "2030-01-01T12:00:00")

    def test_ensure_media_file_on_gdrive_on_demand_and_parallel_merge(self) -> None:
        rec = _seed_project(self.db, self.tmp_path, with_backup=False)
        pid = rec["id"]
        v16 = Path(rec["agent3_data"]["video_16x9_path"])
        v9 = Path(rec["agent3_data"]["video_9x16_shorts_path"])
        fake_creds = MagicMock(token="tok_live")

        def _fake_up(_tok, lp, fn, _pid, mime_type=None, progress_cb=None):
            time.sleep(0.05)
            return {
                "file_id": f"fid_{fn}",
                "name": fn,
                "size": Path(lp).stat().st_size,
                "web_view_link": f"https://drive/{fn}",
                "skipped": False,
            }

        with (
            patch.object(gd, "get_gdrive_credentials", return_value=fake_creds),
            patch.object(gd, "ensure_gdrive_root_folder", return_value=("root_1", "https://drive/root_1")),
            patch.object(gd, "_find_or_create_drive_folder", side_effect=lambda _t, name, parent_id=None: f"fld_{name}"),
            patch.object(gd, "upload_file_to_gdrive", side_effect=_fake_up) as m_up,
        ):
            t1 = threading.Thread(target=gd.ensure_media_file_on_gdrive, args=(pid, v16, rec), kwargs={"db": self.db})
            t2 = threading.Thread(target=gd.ensure_media_file_on_gdrive, args=(pid, v9, rec), kwargs={"db": self.db})
            t1.start()
            t2.start()
            t1.join()
            t2.join()

            self.assertEqual(m_up.call_count, 2)
            # Second call with valid remote metadata skips re-uploading
            r_meta = MagicMock(status_code=200)
            r_meta.json.return_value = {"id": f"fid_{v9.name}", "size": str(v9.stat().st_size), "trashed": False, "webViewLink": "https://drive/v9"}
            with patch.object(gd.requests, "get", return_value=r_meta):
                res_skip = gd.ensure_media_file_on_gdrive(pid, v9, rec, db=self.db)
            self.assertTrue(res_skip["skipped"])
            self.assertEqual(m_up.call_count, 2)

        updated = self.db.get_project(pid) or {}
        gd_files = (((updated.get("agent3_data") or {}).get("cloud_backup") or {}).get("gdrive") or {}).get("files") or {}
        self.assertIn("renders/OMNI_FINAL_16x9_1080p.mp4", gd_files)
        self.assertIn("renders/OMNI_SHORTS_9x16.mp4", gd_files)

    def test_temporary_gdrive_public_url_uuid_fallback_and_revoke(self) -> None:
        self.assertGreaterEqual(gd.GDRIVE_MAX_DIRECT_PULL_BYTES, 1000 * 1024 * 1024)
        fake_creds = MagicMock(token="tok_g")
        r_perm = MagicMock(status_code=200)
        r_perm.json.return_value = {"id": "perm_any"}
        r_del = MagicMock(status_code=204)

        html_page = b'<form action="https://drive.usercontent.google.com/download"><input name="confirm" value="t"><input name="uuid" value="abc-uuid-123"></form>'

        def _make_probe(status_code: int, ctype: str, body: bytes = b"") -> MagicMock:
            cm = MagicMock()
            cm.__enter__.return_value = cm
            cm.__exit__.return_value = False
            cm.status_code = status_code
            cm.headers = {"Content-Type": ctype}
            cm.iter_content.return_value = [body] if body else []
            return cm

        with (
            patch.object(gd, "get_gdrive_credentials", return_value=fake_creds),
            patch.object(gd.requests, "post", return_value=r_perm),
            patch.object(
                gd.requests,
                "get",
                side_effect=[_make_probe(200, "text/html; charset=utf-8", html_page), _make_probe(206, "video/mp4")],
            ),
            patch.object(gd.requests, "delete", return_value=r_del) as m_del,
        ):
            with gd.temporary_gdrive_public_url("fid_550mb", db=self.db) as url:
                self.assertIn("uuid=abc-uuid-123", url)
                self.assertIn("confirm=t", url)

        self.assertEqual(m_del.call_count, 1)
        self.assertIn("/files/fid_550mb/permissions/perm_any", m_del.call_args.args[0])

    def test_meta_cloud_pull_only_no_binary_fallback(self) -> None:
        vpath = self.tmp_path / "reel.mp4"
        vpath.write_bytes(b"X" * 16384)

        # Calling without cloud_video_url must fail immediately on all 3 formats
        with self.assertRaises(mp.MetaPublishError):
            mp.publish_facebook_long_video(page_id="pg1", page_access_token="tok1", video_path=vpath, title="No URL")
        with self.assertRaises(mp.MetaPublishError):
            mp.publish_facebook_reel(page_id="pg1", page_access_token="tok1", video_path=vpath, description="No URL")
        with self.assertRaises(mp.MetaPublishError):
            mp.publish_instagram_reel(ig_user_id="ig1", access_token="tok1", video_path=vpath, caption="No URL")

        ok_pull = MagicMock(status_code=200)
        ok_pull.json.return_value = {"id": "fb_vid_1"}
        ok_stat = MagicMock(status_code=200)
        ok_stat.json.return_value = {"status": {"uploading_phase": {"status": "complete"}, "video_status": "processing"}}
        with (
            patch.object(mp.requests, "post", return_value=ok_pull) as m_post,
            patch.object(mp.requests, "get", return_value=ok_stat),
        ):
            r_long = mp.publish_facebook_long_video(
                page_id="pg1",
                page_access_token="tok1",
                video_path=None,
                title="Cloud Video",
                cloud_video_url="https://storage.googleapis.com/b/v.mp4",
            )
        self.assertEqual(r_long["upload_method"], "cloud_pull")
        self.assertEqual(r_long["video_id"], "fb_vid_1")
        self.assertEqual(m_post.call_args.kwargs["data"]["file_url"], "https://storage.googleapis.com/b/v.mp4")

        r_start = MagicMock(status_code=200)
        r_start.json.return_value = {"video_id": "fb_r1", "upload_url": "https://rupload.facebook.com/r1"}
        r_up = MagicMock(status_code=200)
        r_up.json.return_value = {"success": True}
        r_fin = MagicMock(status_code=200)
        r_fin.json.return_value = {"success": True}
        with patch.object(mp.requests, "post", side_effect=[r_start, r_up, r_fin]) as m_post:
            r_reel = mp.publish_facebook_reel(
                page_id="pg1",
                page_access_token="tok1",
                video_path=None,
                description="Reel",
                cloud_video_url="https://storage.googleapis.com/b/r.mp4",
            )
        self.assertEqual(r_reel["upload_method"], "cloud_pull")
        self.assertEqual(m_post.call_args_list[1].kwargs["headers"]["file_url"], "https://storage.googleapis.com/b/r.mp4")

        r_ig_fail = MagicMock(status_code=400, text='{"error":{"message":"bad url"}}')
        r_ig_fail.json.return_value = {"error": {"message": "bad url"}}
        with patch.object(mp.requests, "post", return_value=r_ig_fail):
            with self.assertRaises(mp.MetaPublishError):
                mp.publish_instagram_reel(
                    ig_user_id="ig1",
                    access_token="tok1",
                    video_path=vpath,
                    caption="Test IG",
                    cloud_video_url="https://bad.url/x.mp4",
                )

        r_ig_create = MagicMock(status_code=200)
        r_ig_create.json.return_value = {"id": "c1"}
        r_ig_stat = MagicMock(status_code=200)
        r_ig_stat.json.return_value = {"status_code": "FINISHED"}
        r_ig_pub = MagicMock(status_code=200)
        r_ig_pub.json.return_value = {"id": "ig_m1"}
        r_ig_perm = MagicMock(status_code=200)
        r_ig_perm.json.return_value = {"permalink": "https://instagram.com/reel/ig_m1/"}
        with (
            patch.object(mp.requests, "post", side_effect=[r_ig_create, r_ig_pub]),
            patch.object(mp.requests, "get", side_effect=[r_ig_stat, r_ig_perm]),
        ):
            r_ig = mp.publish_instagram_reel(
                ig_user_id="ig1",
                access_token="tok1",
                video_path=None,
                caption="Test IG",
                cloud_video_url="https://drive.usercontent.google.com/download?id=fid1&export=download&confirm=t",
            )
        self.assertEqual(r_ig["upload_method"], "cloud_pull")
        self.assertEqual(r_ig["media_id"], "ig_m1")

    def test_youtube_chunk_size_and_cloud_stream_upload(self) -> None:
        self.assertEqual(a4.CHUNK_SIZE_BYTES, 32 * 1024 * 1024)
        fake_creds = MagicMock(token="yt_tok")
        r_init = MagicMock(status_code=200, headers={"Location": "https://yt.upload/res"})
        r_c1 = MagicMock(status_code=308)
        r_c2 = MagicMock(status_code=200)
        r_c2.json.return_value = {"id": "yt_vid_999"}
        pcts: List[int] = []
        with (
            patch.object(a4.requests, "post", return_value=r_init),
            patch.object(a4.requests, "put", side_effect=[r_c1, r_c2]) as m_put,
        ):
            vid = a4._resumable_upload_from_cloud_stream(
                fake_creds,
                chunk_iter=iter([b"1111", b"2222"]),
                total_size=8,
                body={"snippet": {"title": "T"}},
                progress_cb=lambda p, _m: pcts.append(p),
                source_label="GCS",
            )
        self.assertEqual(vid, "yt_vid_999")
        self.assertEqual(m_put.call_count, 2)
        self.assertEqual(m_put.call_args_list[0].kwargs["headers"]["Content-Range"], "bytes 0-3/8")
        self.assertEqual(m_put.call_args_list[1].kwargs["headers"]["Content-Range"], "bytes 4-7/8")

    def test_publish_project_meta_pack_runs_reels_in_parallel(self) -> None:
        rec = _seed_project(self.db, self.tmp_path, with_backup=True)
        pid = rec["id"]
        dest = {"id": "m1", "fb_page_id": "pg1", "fb_page_access_token": "tok1", "ig_user_id": "ig1", "fb_page_name": "Test Page"}

        active = 0
        max_active = 0
        lock = threading.Lock()

        def _fake_meta_pub(**kwargs):
            nonlocal active, max_active
            if "fb_long" in kwargs["targets"]:
                return {"ok": True, "published": {"fb_long": {"video_id": "L1", "permalink": "https://fb/L1"}}, "errors": {}}
            with lock:
                active += 1
                max_active = max(max_active, active)
            try:
                time.sleep(0.08)
            finally:
                with lock:
                    active -= 1
            return {
                "ok": True,
                "published": {
                    "fb_reel": {"video_id": "R1", "permalink": "https://fb/R1"},
                    "ig_reel": {"media_id": "I1", "permalink": "https://ig/I1"},
                },
                "errors": {},
            }

        with patch("backend.meta_publisher.publish_project_to_meta", side_effect=_fake_meta_pub):
            res = pa.publish_project_meta_pack(pid, destination=dest, db=self.db, fb_mode="published", skip_existing=True)

        self.assertTrue(res["ok"])
        self.assertGreaterEqual(max_active, 2)


if __name__ == "__main__":
    unittest.main()
