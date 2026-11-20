"""Field parsers of the camera rows (src/parsers/field_camera.py)."""

import pytest

from src.parsers import field_camera as C

from .datasheet_fixtures import make_row, run


def module(line):
    """camera_module(line) of a line with no scope, without the empty `other`."""
    out = C.camera_module(line)
    assert out.pop("scope") is None
    return {k: v for k, v in out.items() if v != []}


class TestCameraModule:
    """One module line: 'MP, aperture, focal length (role), sensor, pixel, AF, OIS, ...'."""

    @pytest.mark.parametrize(
        "line, expected",
        [
            (
                '50 MP, f/1.8, 24mm (wide), 1/1.56", 1.0µm, dual pixel PDAF, OIS',
                {
                    "mp": 50,
                    "aperture": 1.8,
                    "focal_length_mm": 24,
                    "role": "wide",
                    "sensor_size": '1/1.56"',
                    "pixel_um": 1.0,
                    "autofocus": "dual pixel PDAF",
                    "ois": True,
                },
            ),
            (
                '10 MP, f/2.4, 67mm (telephoto), 1/3.94", 1.0µm, PDAF, OIS, 3x optical zoom',
                {
                    "mp": 10,
                    "aperture": 2.4,
                    "focal_length_mm": 67,
                    "role": "telephoto",
                    "sensor_size": '1/3.94"',
                    "pixel_um": 1.0,
                    "autofocus": "PDAF",
                    "ois": True,
                    "optical_zoom": 3,
                },
            ),
            (  # the sensor and pixel size run together: unparsed, kept as written
                '12 MP, f/2.2, 13mm, 120˚ (ultrawide), 1/2.55" 1.4µm, Super Steady video',
                {
                    "mp": 12,
                    "aperture": 2.2,
                    "focal_length_mm": 13,
                    "role": "ultrawide",
                    "field_of_view_deg": 120,
                    "other": ['1/2.55" 1.4µm', "Super Steady video"],
                },
            ),
            ("2 MP (depth)", {"mp": 2, "role": "depth"}),
            ("(wide)", {"role": "wide"}),
            ("5 MP,, ", {"mp": 5}),
            ("0.3 MP, VGA", {"mp": 0.3, "resolution_name": "VGA"}),
            (
                "5 MP, OIS (optical), under display",
                {"mp": 5, "ois": True, "ois_type": "(optical)", "under_display": True},
            ),
            (
                "50 MP, 5x optical zoom, PDAF, OIS (4-axis)",
                {
                    "mp": 50,
                    "optical_zoom": 5,
                    "autofocus": "PDAF",
                    "ois": True,
                    "ois_type": "(4-axis)",
                },
            ),
            ("5 MP, sensor-shift OIS", {"mp": 5, "ois": True, "ois_type": "sensor-shift"}),
            ("108 MP, 1.6µm, Laser AF", {"mp": 108, "pixel_um": 1.6, "autofocus": "Laser AF"}),
            (
                '3 MP, 1/5.0", 1.12 µm, 90˚',
                {"mp": 3, "sensor_size": '1/5.0"', "pixel_um": 1.12, "field_of_view_deg": 90},
            ),
            (
                "12 MP, 85mm (periscope telephoto), f/3.4",
                {"mp": 12, "role": "periscope telephoto", "focal_length_mm": 85, "aperture": 3.4},
            ),
            ('50 MP, 1.0"-type', {"mp": 50, "sensor_size": '1.0"-type'}),
            ("f/2.0, 2.0µm, 3 MP", {"aperture": 2.0, "pixel_um": 2.0, "mp": 3}),
        ],
    )
    def test_items_are_typed(self, line, expected):
        """Each comma item fills its own field; what is not understood goes to `other`."""
        assert module(line) == expected

    def test_variable_aperture_and_autofocus_range(self):
        """'f/2.0-f/2.8' gives both ends; 'AF (10cm - ∞)' keeps its range, not a scope."""
        out = C.camera_module("8 MP, f/2.0-f/2.8, 26mm, AF (10cm - ∞), VGA")
        assert out["aperture"] == 2.0 and out["aperture_max"] == 2.8
        assert out["autofocus"] == "AF" and out["autofocus_range"] == "10cm - ∞"
        assert out["resolution_name"] == "VGA"
        assert out["scope"] is None

    def test_scope(self):
        """' - scope' at the end of the line is the market or the model."""
        out = C.camera_module("12 MP, f/1.8 - Intl")
        assert (out["mp"], out["aperture"], out["scope"]) == (12, 1.8, "Intl")

    def test_aperture_range_with_spaces(self):
        """'f/1.6 - 2.4' is an aperture range, not an item with the scope '2.4'."""
        out = C.camera_module("50 MP, f/1.6 - 2.4, 24mm (wide)")
        assert (out["aperture"], out["aperture_max"], out["scope"]) == (1.6, 2.4, None)

    @pytest.mark.parametrize(
        "line, key",
        [
            ("Auxiliary lens", "description"),
            ("2 infrared night vision lights", "description"),
            ("TOF 3D, (depth)", "description"),
            ("Dual: foo (a, b), baz", "description"),
        ],
    )
    def test_description_when_no_mp(self, line, key):
        """The first item of a line with no MP figure is its description."""
        out = C.camera_module(line)
        assert key in out and "mp" not in out

    def test_description_and_remaining_items(self):
        """Items after the description are kept in `other`; parentheses stay together."""
        out = C.camera_module("Dual: foo (a, b), baz")
        assert out["description"] == "Dual: foo (a, b)"
        assert out["other"] == ["baz"]

    def test_repeated_values_are_kept_as_written(self):
        """A second MP, aperture or focal length is not lost: it goes to `other`."""
        out = C.camera_module("13 MP, 5 MP, f/2.0, f/2.2, 26mm, 24mm")
        assert (out["mp"], out["aperture"], out["focal_length_mm"]) == (13, 2.0, 26)
        assert out["other"] == ["5 MP", "f/2.2", "24mm"]
        out = C.camera_module("48 MP (wide), 12 MP (ultrawide)")
        assert (out["mp"], out["role"]) == (48, "wide")
        assert out["other"] == ["12 MP (ultrawide)"]
        out = C.camera_module("12 MP, PDAF, multi-directional PDAF")
        assert out["autofocus"] == "PDAF" and out["other"] == ["multi-directional PDAF"]

    def test_unknown_items_and_second_role(self):
        """An item no pattern knows is kept; only the first role is the role."""
        out = C.camera_module("8 MP, 3x optical zoom (periscope), AF, laser AF, LiDAR")
        assert out["optical_zoom"] == 3 and out["autofocus"] == "AF"
        assert out["other"] == ["(periscope)", "laser AF", "LiDAR"]
        out = C.camera_module("12 MP, f/1.8, 1.4µm (wide) (extra)")
        assert out["other"] == ["1.4µm (wide) (extra)"]


class TestCameraModules:
    """Rows 'Main Camera' / 'Selfie camera' > Single, Dual, ... (one module per line)."""

    def test_none(self):
        """'No' is the whole answer: a count and no modules."""
        assert run(C.p_camera_modules, "No") == {"count": "No"}
        assert run(C.p_camera_modules, ("No",), label="Single") == {"count": "No"}
        assert run(C.p_camera_modules, (), label="No") == {"count": "No"}

    def test_empty_row_has_the_label_as_count(self):
        """A row with no line has no modules: only the label."""
        assert run(C.p_camera_modules, (), label="") == {"count": None}
        assert run(C.p_camera_modules, (), label="Dual") == {"count": "Dual"}

    def test_modules_one_per_line(self):
        """Every line is a module; the label of the row is the count."""
        out = run(C.p_camera_modules, ("12 MP, f/2.0", "5 MP, f/2.4"), label="Dual")
        assert out["count"] == "Dual"
        assert [(m["label"], m["mp"], m["aperture"]) for m in out["modules"]] == [
            (None, 12, 2.0),
            (None, 5, 2.4),
        ]

    def test_label_line_names_the_next_module_only(self):
        """'Cover camera:' labels the line after it, not those that follow."""
        out = run(
            C.p_camera_modules,
            ("Cover camera:", "8 MP, f/2.0", "2 MP (depth)"),
            label="Dual",
        )
        assert [m["label"] for m in out["modules"]] == ["Cover camera", None]

    def test_trailing_label_has_no_module_data(self):
        """A label with nothing after it is kept as a module of its own."""
        out = run(C.p_camera_modules, ("8 MP", "Spare:"), label="Single")
        assert out["modules"][-1] == {"label": "Spare"}


class TestVideo:
    """Camera > Video."""

    @pytest.mark.parametrize(
        "text, expected",
        [
            (
                "4K@30/60fps (10-bit), 1080p@30fps, gyro-EIS",
                {
                    "video": [
                        {"resolution": "4K", "fps": [30, 60], "detail": "10-bit"},
                        {"resolution": "1080p", "fps": [30], "detail": None},
                        {"feature": "gyro-EIS"},
                    ],
                    "video_present": None,
                },
            ),
            ("Yes", {"video": [], "video_present": True}),
            ("No", {"video": [], "video_present": False}),
            (
                "Yes, 4K@30fps",
                {
                    "video": [{"resolution": "4K", "fps": [30], "detail": None}],
                    "video_present": True,
                },
            ),
            (
                "1080p, 720p@30fps",
                {
                    "video": [
                        {"resolution": "1080p", "fps": None, "detail": None},
                        {"resolution": "720p", "fps": [30], "detail": None},
                    ],
                    "video_present": None,
                },
            ),
            (  # not 4K/1080p-like: a feature as written
                "VGA@15fps",
                {"video": [{"feature": "VGA@15fps"}], "video_present": None},
            ),
            ("4K@30/60/ fps", {"video": [{"feature": "4K@30/60/ fps"}], "video_present": None}),
            ("No, foo", {"video": [{"feature": "foo"}], "video_present": False}),
        ],
    )
    def test_video(self, text, expected):
        """Resolutions with their frame rates, features, and a bare Yes / No."""
        assert run(C.p_video, text) == expected

    def test_yes_after_a_mode_is_a_feature(self):
        """A 'Yes' only counts as the answer when it comes first."""
        out = C.p_video(make_row("8K@24fps", "Yes"))
        assert out == {
            "video": [
                {"resolution": "8K", "fps": [24], "detail": None},
                {"feature": "Yes"},
            ],
            "video_present": None,
        }
