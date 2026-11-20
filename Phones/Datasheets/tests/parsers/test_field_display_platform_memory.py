"""Field parsers of the Display, Platform and Memory rows (src/parsers/datasheet_fields.py)."""

import pytest

from src.parsers import datasheet_fields as F

from .datasheet_fixtures import run


def brightness(nits, mode=None, footnote=False):
    """The expected brightness item."""
    return {"nits": nits, "mode": mode, "footnote": footnote}


class TestDisplayType:
    """Display > Type: technology first, then the classified items."""

    def test_full_line(self):
        """Technology, colors, refresh rate, PWM frequency, HDR and brightness are typed."""
        out = run(
            F.p_display_type, "LTPO OLED, 1B colors, 120Hz, 4320Hz PWM, HDR10+, 1600 nits (HBM)"
        )
        assert out == {
            "technology": "LTPO OLED",
            "colors": "1B",
            "refresh_hz": [120],
            "pwm_hz": 4320,
            "hdr": ["HDR10+"],
            "brightness": [brightness(1600, "HBM")],
            "other": [],
        }

    @pytest.mark.parametrize(
        "item, key, value",
        [
            ("60-120Hz", "refresh_hz", [60, 120]),
            ("PWM", "pwm", True),
            ("1.07B colors", "colors", "1.07B"),
            ("16M colors", "colors", "16M"),
            ("Dolby Vision", "hdr", ["Dolby Vision"]),
            ("HDR Vivid", "hdr", ["HDR Vivid"]),
            ("BT.2020", "hdr", ["BT.2020"]),
            ("DCI-P3", "hdr", ["DCI-P3"]),
            ("800 nits (typ)", "brightness", [brightness(800, "typ")]),
            ("1200 nits peak", "brightness", [brightness(1200, "peak")]),
            ("2000 nits (peak)", "brightness", [brightness(2000, "peak")]),
            ("1000 nits HBM", "brightness", [brightness(1000, "HBM")]),
            ("500 nits", "brightness", [brightness(500)]),
            ("450 nits (outdoor)", "brightness", [brightness(450, "outdoor")]),
            ("1000 nits*", "brightness", [brightness(1000, None, True)]),
            ("1000 nits (HBM)*", "brightness", [brightness(1000, "HBM", True)]),
            ("Foo (bar)", "other", [{"name": "Foo", "detail": "bar"}]),
        ],
    )
    def test_items(self, item, key, value):
        """Each kind of item lands in its own field; the technology is the first item."""
        out = run(F.p_display_type, f"AMOLED, {item}")
        assert out["technology"] == "AMOLED"
        assert out[key] == value

    def test_lines_are_joined_and_empty_row(self):
        """Items of every line count; no line at all gives no technology."""
        out = run(F.p_display_type, ("AMOLED", "120Hz"))
        assert (out["technology"], out["refresh_hz"]) == ("AMOLED", [120])
        assert run(F.p_display_type, ()) == {
            "technology": None,
            "refresh_hz": [],
            "hdr": [],
            "brightness": [],
            "other": [],
        }


class TestDisplayOther:
    """Untitled Display rows: secondary displays and other text."""

    def test_lines_without_label_are_other(self):
        """A line is plain text unless a 'Label:' line opened a secondary display."""
        assert run(F.p_display_other, "x only") == {"other": ["x only"], "secondary": []}

    def test_label_collects_the_lines_after_it(self):
        """The lines up to the next label belong to the secondary display."""
        out = run(
            F.p_display_other,
            (
                "Some note",
                "Cover display:",
                'AMOLED, 1.9", 320 x 240 pixels, 3:4 ratio',
                "Ceramic Shield, 1 ppi, 120Hz",
                "Back display:",
                "TFT",
            ),
        )
        assert out["other"] == ["Some note"]
        cover, back = out["secondary"][0], out["secondary"][1]
        assert cover == {
            "label": "Cover display",
            "technology": "AMOLED",
            "inches": 1.9,
            "width_px": 320,
            "height_px": 240,
            "aspect_ratio": "3:4",
            "protection": ["Ceramic Shield"],
            "ppi": 1,
            "refresh_hz": [120],
            "hdr": [],
            "brightness": [],
            "other": [],
        }
        assert back["label"] == "Back display" and back["technology"] == "TFT"

    @pytest.mark.parametrize(
        "item, key, value",
        [
            ("6.2 inches", "inches", 6.2),
            ("904 x 2316 pixels", "width_px", 904),
            ("413 ppi", "ppi", 413),
            ("21:9 ratio", "aspect_ratio", "21:9"),
            ("Gorilla Glass Victus", "protection", ["Gorilla Glass Victus"]),
            ("Sapphire glass", "protection", ["Sapphire glass"]),
            ("Foo", "other", [{"name": "Foo"}]),
        ],
    )
    def test_secondary_items(self, item, key, value):
        """Each item of a secondary display is classified."""
        out = F.secondary_display("Cover display", ["OLED", item])
        assert out["technology"] == "OLED"
        assert out[key] == value

    def test_secondary_pixels_detail_and_second_technology(self):
        """A parenthesis after the pixels is classified like any item; a second technology stays."""
        out = F.secondary_display("Cover", ["OLED, LCD, 904 x 2316 pixels (HDR)"])
        assert out["height_px"] == 2316
        assert out["technology"] == "OLED"
        assert out["other"] == [{"name": "LCD"}]
        assert out["hdr"] == ["HDR"]

    def test_empty_label_and_leading_label(self):
        """A bare ':' line closes a block without naming a new display."""
        out = run(F.p_display_other, ("Back:", "TFT", ":", "x"))
        assert [s["label"] for s in out["secondary"]] == ["Back"]
        assert out["other"] == ["x"]


class TestDisplaySizeAndResolution:
    """Display > Size and Resolution."""

    @pytest.mark.parametrize(
        "text, expected",
        [
            (
                "6.7 inches, 110.2 cm2 (~88.6% screen-to-body ratio)",
                {"inches": 6.7, "area_cm2": 110.2, "screen_to_body_percent": 88.6},
            ),
            ("6.7 inches", {"inches": 6.7, "area_cm2": None, "screen_to_body_percent": None}),
            (
                "6.7 inches (~80% screen-to-body ratio)",
                {"inches": 6.7, "area_cm2": None, "screen_to_body_percent": 80},
            ),
            ("foo", {"notes": ["foo"]}),
        ],
    )
    def test_size(self, text, expected):
        """Inches, area and screen-to-body ratio; a text that does not fit goes to notes."""
        assert run(F.p_display_size, text) == expected

    @pytest.mark.parametrize(
        "text, expected",
        [
            (
                "1080 x 2400 pixels, 20:9 ratio (~395 ppi density)",
                {
                    "width_px": 1080,
                    "height_px": 2400,
                    "footnote": False,
                    "aspect_ratio": "20:9",
                    "ppi": 395,
                },
            ),
            (
                "1080 x 2400 pixels",
                {
                    "width_px": 1080,
                    "height_px": 2400,
                    "footnote": False,
                    "aspect_ratio": None,
                    "ppi": None,
                },
            ),
            (
                "1080 x 2400 pixels*, 20:9 ratio",
                {
                    "width_px": 1080,
                    "height_px": 2400,
                    "footnote": True,
                    "aspect_ratio": "20:9",
                    "ppi": None,
                },
            ),
            ("bad", {"notes": ["bad"]}),
        ],
    )
    def test_resolution(self, text, expected):
        """Pixels, ratio and density; a footnote star is a flag."""
        assert run(F.p_resolution, text) == expected


class TestOs:
    """Platform > OS."""

    @pytest.mark.parametrize(
        "text, expected",
        [
            (
                "Android 14, up to 4 major Android upgrades, One UI 6.1",
                {
                    "name": "Android",
                    "version": "14",
                    "detail": None,
                    "major_upgrades": 4,
                    "skin": "One UI 6.1",
                    "notes": None,
                },
            ),
            (
                "Android 15 (Go edition), upgradable to Android 16",
                {
                    "name": "Android",
                    "version": "15",
                    "detail": "Go edition",
                    "upgradable_to": "Android 16",
                    "notes": None,
                },
            ),
            (
                "iOS 17, planned upgrade to iOS 18",
                {
                    "name": "iOS",
                    "version": "17",
                    "detail": None,
                    "planned_upgrade_to": "iOS 18",
                    "notes": None,
                },
            ),
            (  # the last left-over item is the skin, the earlier ones stay in the notes
                "Android 12, MIUI 13, ColorOS",
                {
                    "name": "Android",
                    "version": "12",
                    "detail": None,
                    "skin": "ColorOS",
                    "notes": ["MIUI 13"],
                },
            ),
            (  # these words introduce a remark, never a skin
                "Android 13, planned",
                {"name": "Android", "version": "13", "detail": None, "notes": ["planned"]},
            ),
            (
                "Android 14, no updates",
                {"name": "Android", "version": "14", "detail": None, "notes": ["no updates"]},
            ),
            (
                "Windows Phone 8.1",
                {"name": "Windows Phone", "version": "8.1", "detail": None, "notes": None},
            ),
            (
                "Android, with Google",
                {"name": "Android", "version": None, "detail": None, "notes": ["with Google"]},
            ),
            (
                "Symbian OS 9.3, Series 60 v3.2",
                {
                    "name": "Symbian OS",
                    "version": "9.3",
                    "detail": None,
                    "skin": "Series 60 v3.2",
                    "notes": None,
                },
            ),
        ],
    )
    def test_os(self, text, expected):
        """Name and version, upgrade promises, the skin, and remarks."""
        assert run(F.p_os, text) == expected

    def test_empty_row(self):
        """Nothing to parse: only the empty notes."""
        assert run(F.p_os, ()) == {"notes": None}


class TestChipset:
    """Platform > Chipset."""

    @pytest.mark.parametrize(
        "lines, expected",
        [
            (
                "Qualcomm SM8650-AB Snapdragon 8 Gen 3 (4 nm) - International",
                [
                    {
                        "scope": "International",
                        "process_nm": 4,
                        "vendor": "Qualcomm",
                        "name": "SM8650-AB Snapdragon 8 Gen 3",
                    }
                ],
            ),
            (  # one spelling of MediaTek; a '*' line is a note of the chipset above it
                ("Mediatek Dimensity 9300 (4 nm)", "* the chipset is not officially confirmed"),
                [
                    {
                        "scope": None,
                        "process_nm": 4,
                        "vendor": "MediaTek",
                        "name": "Dimensity 9300",
                        "notes": ["* the chipset is not officially confirmed"],
                    }
                ],
            ),
            ("Apple A17 Pro", [{"scope": None, "vendor": "Apple", "name": "A17 Pro"}]),
            (
                "Exynos 2400 (4 nm)",
                [{"scope": None, "process_nm": 4, "vendor": "Exynos", "name": "2400"}],
            ),
            ("Unknown", [{"scope": None, "name": "Unknown"}]),  # not a known vendor: all name
            (
                ("A", "B (7 nm)"),
                [{"scope": None, "name": "A"}, {"scope": None, "process_nm": 7, "name": "B"}],
            ),
            ("* first", [{"scope": None, "name": "* first"}]),  # a note with nothing above it
        ],
    )
    def test_chipset(self, lines, expected):
        """Vendor, name, process and market; a starred line annotates the previous chipset."""
        assert run(F.p_chipset, lines) == expected


class TestCpuAndGpu:
    """Platform > CPU and GPU."""

    @pytest.mark.parametrize(
        "line, expected",
        [
            (
                "Octa-core (2x2.2 GHz Cortex-A76 & 6x2.0 GHz Cortex-A55)",
                {
                    "scope": None,
                    "cores": 8,
                    "notes": [],
                    "clusters": [
                        {"cores": 2, "ghz": 2.2, "core": "Cortex-A76"},
                        {"cores": 6, "ghz": 2.0, "core": "Cortex-A55"},
                    ],
                },
            ),
            (
                "Quad-core 1.3 GHz Cortex-A7",
                {
                    "scope": None,
                    "cores": 4,
                    "notes": [],
                    "clusters": [{"cores": 4, "ghz": 1.3, "core": "Cortex-A7"}],
                },
            ),
            (
                "Octa-core (1x3.3 GHz Cortex-X4 & 2x2.0 GHz) - International",
                {
                    "scope": "International",
                    "cores": 8,
                    "notes": [],
                    "clusters": [
                        {"cores": 1, "ghz": 3.3, "core": "Cortex-X4"},
                        {"cores": 2, "ghz": 2.0, "core": None},
                    ],
                },
            ),
            ("Octa-core", {"scope": None, "cores": 8, "notes": [], "clusters": []}),
            (
                "12-core 2.0 GHz",
                {
                    "scope": None,
                    "cores": 12,
                    "notes": [],
                    "clusters": [{"cores": 12, "ghz": 2.0, "core": None}],
                },
            ),
            (  # a part that is not a cluster stays in the notes
                "Dual-core (2x1.2 GHz Cortex-A53 + something)",
                {
                    "scope": None,
                    "cores": 2,
                    "notes": ["something"],
                    "clusters": [{"cores": 2, "ghz": 1.2, "core": "Cortex-A53"}],
                },
            ),
            (  # a clock with no core count anywhere is no cluster
                "2.0 GHz Cortex-A7",
                {"scope": None, "notes": ["2.0 GHz Cortex-A7"], "clusters": []},
            ),
            ("Foo-core 2.0 GHz", {"scope": None, "notes": ["Foo-core 2.0 GHz"], "clusters": []}),
            ("ARM11 528 MHz", {"scope": None, "notes": ["ARM11 528 MHz"], "clusters": []}),
        ],
    )
    def test_cpu(self, line, expected):
        """Core count, clusters (count, GHz, core) and unparsed parts in notes."""
        assert run(F.p_cpu, line) == [expected]

    @pytest.mark.parametrize(
        "line, expected",
        [
            (
                "Adreno 750 (1 GHz) - USA/Canada/China",
                {"name": "Adreno 750", "detail": "1 GHz", "scope": "USA/Canada/China"},
            ),
            ("Mali-G610 MP4", {"name": "Mali-G610 MP4", "scope": None}),
        ],
    )
    def test_gpu(self, line, expected):
        """GPU name, clock as detail, market as scope."""
        assert run(F.p_gpu, line) == [expected]


class TestMemory:
    """Memory rows."""

    @pytest.mark.parametrize(
        "lines, expected",
        [
            (
                "microSDXC (uses shared SIM slot) - USA only",
                [
                    {
                        "present": True,
                        "scope": "USA only",
                        "notes": [],
                        "type": "microSDXC",
                        "shared_with_sim": True,
                    }
                ],
            ),
            (
                "microSD (dedicated slot)",
                [
                    {
                        "present": True,
                        "scope": None,
                        "notes": [],
                        "type": "microSD",
                        "dedicated": True,
                    }
                ],
            ),
            ("microSD", [{"present": True, "scope": None, "notes": [], "type": "microSD"}]),
            (
                "microSD (up to 1TB; uses shared SIM slot)",
                [
                    {
                        "present": True,
                        "scope": None,
                        "notes": ["up to 1TB"],
                        "type": "microSD",
                        "shared_with_sim": True,
                    }
                ],
            ),
            ("No", [{"present": False, "unspecified": False, "scope": None}]),
            ("Yes", [{"present": True, "unspecified": False, "scope": None}]),
            ("Unspecified", [{"present": None, "unspecified": True, "scope": None}]),
            (
                ("microSDXC", "No - India"),
                [
                    {"present": True, "scope": None, "notes": [], "type": "microSDXC"},
                    {"present": False, "unspecified": False, "scope": "India"},
                ],
            ),
        ],
    )
    def test_card_slot(self, lines, expected):
        """Present or not per variant, the type, whether it shares the SIM slot, remarks."""
        assert run(F.p_card_slot, lines) == expected

    @pytest.mark.parametrize(
        "lines, expected",
        [
            (
                "128GB 8GB RAM, 256GB 8GB RAM",
                {
                    "internal": [
                        {
                            "storage": {"amount": 128, "unit": "GB"},
                            "ram": {"amount": 8, "unit": "GB"},
                        },
                        {
                            "storage": {"amount": 256, "unit": "GB"},
                            "ram": {"amount": 8, "unit": "GB"},
                        },
                    ],
                    "notes": [],
                },
            ),
            ("Unspecified", {"internal_unspecified": True}),
            (
                "256GB",
                {
                    "internal": [{"storage": {"amount": 256, "unit": "GB"}, "ram": None}],
                    "notes": [],
                },
            ),
            (
                "128GB 8GB",
                {
                    "internal": [
                        {
                            "storage": {"amount": 128, "unit": "GB"},
                            "ram": {"amount": 8, "unit": "GB"},
                        }
                    ],
                    "notes": [],
                },
            ),
            (
                "64 MB 8 MB RAM",
                {
                    "internal": [
                        {
                            "storage": {"amount": 64, "unit": "MB"},
                            "ram": {"amount": 8, "unit": "MB"},
                        }
                    ],
                    "notes": [],
                },
            ),
            (
                "1TB 16GB RAM",
                {
                    "internal": [
                        {
                            "storage": {"amount": 1, "unit": "TB"},
                            "ram": {"amount": 16, "unit": "GB"},
                        }
                    ],
                    "notes": [],
                },
            ),
            (
                "512GB, foo",
                {
                    "internal": [{"storage": {"amount": 512, "unit": "GB"}, "ram": None}],
                    "notes": ["foo"],
                },
            ),
            (
                "4GB RAM",
                {"internal": [], "notes": ["4GB RAM"]},
            ),  # RAM alone is not a storage option
            (
                ("128GB 6GB RAM", "256GB 8GB RAM"),
                {
                    "internal": [
                        {
                            "storage": {"amount": 128, "unit": "GB"},
                            "ram": {"amount": 6, "unit": "GB"},
                        },
                        {
                            "storage": {"amount": 256, "unit": "GB"},
                            "ram": {"amount": 8, "unit": "GB"},
                        },
                    ],
                    "notes": [],
                },
            ),
        ],
    )
    def test_internal(self, lines, expected):
        """Storage with its RAM per option; what is not an option is a note."""
        assert run(F.p_internal, lines) == expected

    @pytest.mark.parametrize(
        "line, expected",
        [
            ("UFS 4.0", [{"name": "UFS 4.0", "scope": None}]),
            ("eMMC 5.1", [{"name": "eMMC 5.1", "scope": None}]),
            ("UFS 3.1 - 128GB", [{"name": "UFS 3.1", "scope": "128GB"}]),
            (
                "UFS 3.1 (512GB 12GB RAM only)",
                [{"name": "UFS 3.1", "scope": "512GB 12GB RAM only"}],
            ),
            (
                "UFS 4.0 or UFS 4.1",
                [{"name": "UFS 4.0", "scope": None}, {"name": "UFS 4.1", "scope": None}],
            ),
            ("UFS 3.1 (512GB) - India", [{"name": "UFS 3.1", "scope": "512GB; India"}]),
        ],
    )
    def test_storage_type(self, line, expected):
        """Storage technology; the model it applies to is the scope (both are kept)."""
        assert run(F.p_storage_type, line) == expected
