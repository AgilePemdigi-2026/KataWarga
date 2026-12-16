"""Uji layanan tren sentimen dashboard dan endpoint API JSON /dashboard/api/sentiment-trend/."""
from datetime import date, datetime, timezone as dt_timezone
import json
import re
from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse

from accounts.models import User
from dashboard.services.metrics import (
    NAMA_BULAN,
    VALID_CHART_RANGES,
    build_sentiment_chart_data,
    data_tren_periode,
)
from extraction.models import Cluster
from reviews.models import Aplikasi, Ulasan
from stories.models import UserStory


class SentimentTrendTestCase(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="trend_tester",
            email="trend@katawarga.test",
            password="Xk9!pQ2#mL7v",
            role=User.RolePengguna.REQUIREMENTS_ENGINEER,
        )
        self.app = Aplikasi.objects.create(
            nama_aplikasi="Aplikasi Uji Tren",
            package_name="id.go.katawarga.tren",
        )
        self.api_url = reverse("dashboard:sentiment_trend_api")
        self._story_seq = 0

    def _create_review(self, tanggal, skor_bintang, suffix="r"):
        return Ulasan.objects.create(
            aplikasi=self.app,
            isi_ulasan=f"Ulasan uji {suffix} rating {skor_bintang}",
            tanggal_ulasan=tanggal,
            skor_bintang=skor_bintang,
            status_filter=Ulasan.StatusFilter.LOLOS,
        )

    def _create_story(self, utc_dt=None):
        self._story_seq += 1
        cluster = Cluster.objects.create(
            nama_topik=f"Topik Uji {self._story_seq}",
            jumlah_anggota=1,
            skor_signifikansi=4.0,
            status_cluster=Cluster.StatusCluster.TERVALIDASI,
        )
        story = UserStory.objects.create(
            cluster=cluster,
            peran="warga",
            kebutuhan=f"fitur uji {self._story_seq}",
            alasan="mengukur tren dashboard",
            skor_prioritas=75,
        )
        if utc_dt is not None:
            UserStory.objects.filter(pk=story.pk).update(tanggal_disusun=utc_dt)
            story.refresh_from_db()
        return story

    # =======================================================================
    # 1. Validasi 4 Rentang Waktu (7D, 1M, 6M, 1Y) & Format Label
    # =======================================================================

    @patch("django.utils.timezone.localdate", return_value=date(2026, 12, 16))
    def test_all_four_ranges_bucket_counts_labels_and_metadata(self, _mock_localdate):
        expected_specs = {
            "7D": (7, "7 hari terakhir", True),
            "1M": (30, "30 hari terakhir", True),
            "6M": (6, "enam bulan terakhir", False),
            "1Y": (12, "satu tahun terakhir", False),
        }

        bulan_pattern = "|".join(NAMA_BULAN)
        daily_label_re = re.compile(rf"^\d{{1,2}} ({bulan_pattern})$")
        daily_tooltip_re = re.compile(rf"^\d{{1,2}} ({bulan_pattern}) \d{{4}}$")
        monthly_label_re = re.compile(rf"^({bulan_pattern})$")
        monthly_tooltip_re = re.compile(rf"^({bulan_pattern}) \d{{4}}$")

        for range_key, (expected_len, expected_period_label, is_daily) in expected_specs.items():
            tren = data_tren_periode(range_key)
            payload = build_sentiment_chart_data(tren)

            self.assertEqual(payload["range"], range_key)
            self.assertEqual(payload["valid_ranges"], list(VALID_CHART_RANGES))
            self.assertEqual(payload["period_label"], expected_period_label)
            self.assertEqual(
                payload["empty_message"],
                f"Belum ada ulasan bertanggal atau User Story pada {expected_period_label}.",
            )
            self.assertEqual(len(payload["labels"]), expected_len)
            self.assertEqual(len(payload["tooltip_labels"]), expected_len)
            self.assertEqual(len(payload["series"][0]["values"]), expected_len)
            self.assertEqual(len(payload["series"][1]["values"]), expected_len)

            if is_daily:
                for lbl, tip in zip(payload["labels"], payload["tooltip_labels"]):
                    self.assertRegex(lbl, daily_label_re)
                    self.assertRegex(tip, daily_tooltip_re)
                self.assertEqual(payload["labels"][-1], "16 Des")
                self.assertEqual(payload["tooltip_labels"][-1], "16 Des 2026")
            else:
                for lbl, tip in zip(payload["labels"], payload["tooltip_labels"]):
                    self.assertRegex(lbl, monthly_label_re)
                    self.assertRegex(tip, monthly_tooltip_re)
                self.assertEqual(payload["labels"][-1], "Des")
                self.assertEqual(payload["tooltip_labels"][-1], "Des 2026")

        # Cek khusus lintas tahun untuk 6M pada Februari 2026
        with patch("django.utils.timezone.localdate", return_value=date(2026, 2, 10)):
            tren_cross = data_tren_periode("6M")
            self.assertEqual(tren_cross["labels"], ["Sep", "Okt", "Nov", "Des", "Jan", "Feb"])
            self.assertEqual(
                tren_cross["tooltip_labels"],
                ["Sep 2025", "Okt 2025", "Nov 2025", "Des 2025", "Jan 2026", "Feb 2026"],
            )

    def test_api_case_insensitive_and_default_range(self):
        self.client.force_login(self.user)

        for raw_param, expected_range in [
            ("7d", "7D"),
            ("1m", "1M"),
            ("6m", "6M"),
            ("1y", "1Y"),
            (" 7d ", "7D"),
        ]:
            resp = self.client.get(self.api_url, {"range": raw_param})
            self.assertEqual(resp.status_code, 200)
            self.assertIn("application/json", resp["Content-Type"])
            self.assertEqual(resp["Cache-Control"], "private, no-store")
            data = json.loads(resp.content.decode("utf-8"))
            self.assertEqual(data["range"], expected_range)

        # Tanpa parameter atau parameter kosong -> default 6M
        for resp in [
            self.client.get(self.api_url),
            self.client.get(self.api_url, {"range": ""}),
            self.client.get(self.api_url, {"range": "   "}),
        ]:
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp["Cache-Control"], "private, no-store")
            data = json.loads(resp.content.decode("utf-8"))
            self.assertEqual(data["range"], "6M")

    # =======================================================================
    # 2. Autentikasi, Metode HTTP & Validasi Parameter
    # =======================================================================

    def test_api_auth_method_and_invalid_range_guards(self):
        # Anonim -> 302 redirect ke /login/
        anon_resp = self.client.get(self.api_url)
        self.assertEqual(anon_resp.status_code, 302)
        self.assertIn(reverse("accounts:login"), anon_resp.url)

        self.client.force_login(self.user)

        # Metode selain GET ditolak 405
        self.assertEqual(self.client.post(self.api_url).status_code, 405)
        self.assertEqual(self.client.put(self.api_url).status_code, 405)

        # Parameter range tidak valid -> 400 JSON dengan "error" + Cache-Control
        for bad_range in ["2Y", "INVALID", "30D"]:
            bad_resp = self.client.get(self.api_url, {"range": bad_range})
            self.assertEqual(bad_resp.status_code, 400)
            self.assertIn("application/json", bad_resp["Content-Type"])
            self.assertEqual(bad_resp["Cache-Control"], "private, no-store")
            payload = json.loads(bad_resp.content.decode("utf-8"))
            self.assertIn("error", payload)
            self.assertTrue(payload["error"])

    # =======================================================================
    # 3. Null vs 0, Filter Skor 1-5, Weighted avg_rating & Empty States
    # =======================================================================

    @patch("django.utils.timezone.localdate", return_value=date(2026, 12, 16))
    def test_null_vs_zero_out_of_range_stars_and_weighted_avg_rating(self, _mock_localdate):
        # Bulan Nov 2026 (index 4 pada 6M): 1 ulasan bintang 1
        self._create_review(date(2026, 11, 10), 1, "nov-1")
        # Bulan Des 2026 (index 5 pada 6M): 3 ulasan bintang 5
        for idx in range(3):
            self._create_review(date(2026, 12, 10), 5, f"des-{idx}")

        # Ulasan di luar rentang 1..5 pada bulan Okt 2026 (index 3) & Des 2026
        # Harus diabaikan total agar Okt tetap None (bukan 0) dan Des tetap 5.0
        self._create_review(date(2026, 10, 5), 0, "okt-zero")
        self._create_review(date(2026, 10, 6), 6, "okt-six")
        self._create_review(date(2026, 12, 12), 0, "des-zero")
        self._create_review(date(2026, 12, 12), 6, "des-six")

        # Ulasan di luar window 6M (Jan 2026) tidak boleh masuk avg_rating 6M
        self._create_review(date(2026, 1, 15), 2, "lama")

        self.client.force_login(self.user)
        resp = self.client.get(self.api_url, {"range": "6M"})
        self.assertEqual(resp.status_code, 200)
        payload = json.loads(resp.content.decode("utf-8"))

        sent_values = payload["series"][0]["values"]
        story_values = payload["series"][1]["values"]

        # Bucket tanpa ulasan valid harus None (JSON null), bukan 0
        self.assertIsNone(sent_values[0])
        self.assertIsNone(sent_values[1])
        self.assertIsNone(sent_values[2])
        self.assertIsNone(sent_values[3])  # Okt hanya punya skor 0 & 6
        self.assertEqual(sent_values[4], 1.0)
        self.assertEqual(sent_values[5], 5.0)
        self.assertEqual(story_values, [0, 0, 0, 0, 0, 0])

        # Weighted avg = (1 + 5 + 5 + 5) / 4 = 4.0 (bukan unweighted (1.0 + 5.0)/2 = 3.0)
        self.assertEqual(payload["avg_rating"], 4.0)
        self.assertTrue(payload["has_data"])

    @patch("django.utils.timezone.localdate", return_value=date(2026, 12, 16))
    def test_empty_db_and_stories_only_states(self, _mock_localdate):
        # 1. Database kosong total
        tren_empty = data_tren_periode("6M")
        self.assertFalse(tren_empty["has_data"])
        self.assertIsNone(tren_empty["avg_rating"])
        self.assertTrue(all(v is None for v in tren_empty["sentiment"]))
        self.assertEqual(tren_empty["stories"], [0] * 6)
        self.assertEqual(tren_empty["max_stories"], 5)

        # 2. Hanya ada UserStory (0 ulasan)
        self._create_story(utc_dt=datetime(2026, 12, 16, 4, 0, 0, tzinfo=dt_timezone.utc))
        tren_stories_only = data_tren_periode("6M")
        self.assertTrue(tren_stories_only["has_data"])
        self.assertIsNone(tren_stories_only["avg_rating"])
        self.assertTrue(all(v is None for v in tren_stories_only["sentiment"]))
        self.assertEqual(tren_stories_only["stories"], [0, 0, 0, 0, 0, 1])

    # =======================================================================
    # 4. Skala Sumbu Kanan (max_stories)
    # =======================================================================

    @patch("django.utils.timezone.localdate", return_value=date(2026, 12, 16))
    def test_max_stories_right_axis_scaling(self, _mock_localdate):
        target_utc = datetime(2026, 12, 16, 4, 0, 0, tzinfo=dt_timezone.utc)
        checkpoints = [
            (0, 5),
            (3, 5),
            (5, 5),
            (6, 10),
            (11, 15),
        ]

        created = 0
        for story_count, expected_max in checkpoints:
            while created < story_count:
                self._create_story(utc_dt=target_utc)
                created += 1

            payload = build_sentiment_chart_data(data_tren_periode("7D"))
            self.assertEqual(payload["max_stories"], expected_max)
            self.assertEqual(payload["series"][1]["max"], expected_max)

    # =======================================================================
    # 5. Query Budget (<= 3 SQL Queries untuk Semua Range)
    # =======================================================================

    @patch("django.utils.timezone.localdate", return_value=date(2026, 12, 16))
    def test_query_budget_at_most_3_queries_across_all_ranges(self, _mock_localdate):
        # Isi data di beberapa bucket lintas 7D, 1M, 6M, dan 1Y agar tidak ada short-circuit kosong
        samples = [
            (date(2026, 12, 16), 5),
            (date(2026, 12, 14), 4),
            (date(2026, 12, 6), 3),
            (date(2026, 11, 10), 2),
            (date(2026, 9, 10), 4),
            (date(2026, 3, 15), 1),
        ]
        for idx, (target_date, star) in enumerate(samples):
            self._create_review(target_date, star, f"qb-{idx}")
            self._create_story(
                utc_dt=datetime(
                    target_date.year,
                    target_date.month,
                    target_date.day,
                    5,
                    0,
                    0,
                    tzinfo=dt_timezone.utc,
                )
            )

        for range_key in VALID_CHART_RANGES:
            with self.subTest(range_key=range_key):
                with self.assertNumQueries(3):
                    data_tren_periode(range_key)

    # =======================================================================
    # 6. Batas Zona Waktu Asia/Jakarta (UTC+7)
    # =======================================================================

    @patch("django.utils.timezone.localdate", return_value=date(2026, 12, 16))
    def test_asia_jakarta_timezone_boundary_mapping(self, _mock_localdate):
        # 2026-12-15 18:00:00 UTC == 2026-12-16 01:00:00 WIB -> bucket 2026-12-16 (index -1)
        self._create_story(utc_dt=datetime(2026, 12, 15, 18, 0, 0, tzinfo=dt_timezone.utc))

        tren_7d = data_tren_periode("7D")
        self.assertEqual(tren_7d["labels"][-2:], ["15 Des", "16 Des"])
        self.assertEqual(tren_7d["stories"][-1], 1)
        self.assertEqual(tren_7d["stories"][-2], 0)

        # 2026-12-15 16:59:59 UTC == 2026-12-15 23:59:59 WIB -> bucket 2026-12-15 (index -2)
        self._create_story(utc_dt=datetime(2026, 12, 15, 16, 59, 59, tzinfo=dt_timezone.utc))
        tren_7d_after = data_tren_periode("7D")
        self.assertEqual(tren_7d_after["stories"][-1], 1)
        self.assertEqual(tren_7d_after["stories"][-2], 1)

        # Batas pergantian bulan WIB: 2026-11-30 18:00:00 UTC == 2026-12-01 01:00:00 WIB -> Des
        self._create_story(utc_dt=datetime(2026, 11, 30, 18, 0, 0, tzinfo=dt_timezone.utc))
        tren_6m = data_tren_periode("6M")
        self.assertEqual(tren_6m["labels"][-2:], ["Nov", "Des"])
        self.assertEqual(tren_6m["stories"][-1], 3)
        self.assertEqual(tren_6m["stories"][-2], 0)
