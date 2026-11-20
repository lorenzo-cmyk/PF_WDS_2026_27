"""Field parsers of the Sound, Comms and Features rows (src/parsers/datasheet_fields.py)."""

import pytest

from src.parsers import datasheet_fields as F

from .datasheet_fixtures import run


class TestLoudspeaker:
    """Sound > Loudspeaker."""

    @pytest.mark.parametrize(
        "text, expected",
        [
            (
                "Yes, with stereo speakers (with Dolby Atmos)",
                {"present": True, "stereo": True, "notes": ["with Dolby Atmos"]},
            ),
            ("Yes, with stereo speaker", {"present": True, "stereo": True, "notes": None}),
            ("Yes, with dual speakers", {"present": True, "dual": True, "notes": None}),
            ("Yes", {"present": True, "notes": None}),
            ("No", {"present": False, "notes": None}),
            ("Unspecified", {"unspecified": True, "notes": None}),
            ("Yes (loud)", {"present": True, "notes": ["loud"]}),
            ("Yes (x), with stereo speakers", {"present": True, "stereo": True, "notes": ["x"]}),
            ("Yes, foo", {"present": True, "notes": ["foo"]}),
            # not a yes/no: there are speakers, and the text is kept
            ("Stereo speakers", {"present": True, "notes": ["Stereo speakers"]}),
        ],
    )
    def test_loudspeaker(self, text, expected):
        """Presence, stereo / dual flags and the remarks."""
        assert run(F.p_loudspeaker, text) == expected

    def test_loudspeaker_with_no_text_is_not_parsed(self):
        """A cell with a link and no text gives None (a 'not parsed' warning), not a crash."""
        assert run(F.p_loudspeaker, "") is None


class TestJack:
    """Sound > 3.5mm jack."""

    @pytest.mark.parametrize(
        "text, expected",
        [
            ("Yes", {"jack_3_5mm": "yes", "jack_notes": []}),
            ("No", {"jack_3_5mm": "no", "jack_notes": []}),
            ("Unspecified", {"jack_3_5mm": "unspecified", "jack_notes": []}),
            (
                "Yes, with 24-bit/192kHz audio",
                {"jack_3_5mm": "yes", "jack_notes": ["with 24-bit/192kHz audio"]},
            ),
            ("unspecified, x", {"jack_3_5mm": "unspecified", "jack_notes": ["x"]}),
            ("Foo", {"jack_3_5mm": None, "jack_notes": ["Foo"]}),  # no answer: all of it is a note
        ],
    )
    def test_jack(self, text, expected):
        """Yes / No / Unspecified, and what follows the first comma."""
        assert run(F.p_jack, text) == expected


class TestWlan:
    """Comms > WLAN."""

    @pytest.mark.parametrize(
        "lines, expected",
        [
            (
                "Wi-Fi 802.11 a/b/g/n/ac/6e, tri-band, Wi-Fi Direct",
                {
                    "present": True,
                    "standards": ["a", "b", "g", "n", "ac", "6e"],
                    "bands": "tri-band",
                    "features": [{"name": "Wi-Fi Direct"}],
                    "notes": [],
                },
            ),
            ("No", {"present": False, "features": [], "notes": []}),
            ("Yes", {"present": True, "features": [], "notes": []}),
            ("802.11 b/g", {"present": True, "standards": ["b", "g"], "features": [], "notes": []}),
            (
                "Wi-Fi 802.11 b/g, dual-band or tri-band",
                {
                    "present": True,
                    "standards": ["b", "g"],
                    "bands": "dual-band or tri-band",
                    "features": [],
                    "notes": [],
                },
            ),
            ("Yes, hotspot", {"present": True, "features": [{"name": "hotspot"}], "notes": []}),
            (  # the later lines are market variants: notes
                ("Wi-Fi 802.11 ax", "Wi-Fi 6 - India"),
                {
                    "present": True,
                    "standards": ["ax"],
                    "features": [],
                    "notes": ["Wi-Fi 6 - India"],
                },
            ),
            (
                "Wi-Fi, DLNA",
                {"present": True, "features": [{"name": "Wi-Fi"}, {"name": "DLNA"}], "notes": []},
            ),
        ],
    )
    def test_wlan(self, lines, expected):
        """Standards after '802.11', band count, features; present unless 'No'."""
        assert run(F.p_wlan, lines) == expected


class TestBluetooth:
    """Comms > Bluetooth."""

    @pytest.mark.parametrize(
        "text, expected",
        [
            (
                "5.3, A2DP, LE, aptX HD",
                {
                    "present": True,
                    "version": "5.3",
                    "features": [{"name": "A2DP"}, {"name": "LE"}, {"name": "aptX HD"}],
                },
            ),
            ("No", {"present": False, "features": []}),
            ("Yes", {"present": True, "features": []}),
            ("Yes, A2DP", {"present": True, "features": [{"name": "A2DP"}]}),
            ("5.0/4.2, LE", {"present": True, "version": "5.0/4.2", "features": [{"name": "LE"}]}),
            (
                "4.0 or 4.1, A2DP",
                {"present": True, "version": "4.0 or 4.1", "features": [{"name": "A2DP"}]},
            ),
            # only the first version is the version
            (
                "2.1, A2DP, 5.3",
                {
                    "present": True,
                    "version": "2.1",
                    "features": [{"name": "A2DP"}, {"name": "5.3"}],
                },
            ),
        ],
    )
    def test_bluetooth(self, text, expected):
        """Version, features; present unless 'No'."""
        assert run(F.p_bluetooth, text) == expected


class TestPositioning:
    """Comms > Positioning."""

    @pytest.mark.parametrize(
        "text, expected",
        [
            (
                "GPS (L1+L5), GLONASS, BDS (B1I+B1c+B2a)",
                {
                    "present": True,
                    "systems": [
                        {"system": "GPS", "scope": None, "bands": ["L1", "L5"]},
                        {"system": "GLONASS", "scope": None},
                        {"system": "BDS", "scope": None, "bands": ["B1I", "B1c", "B2a"]},
                    ],
                },
            ),
            ("Yes", {"present": True}),
            ("No", {"present": False}),
            ("Unspecified", {"unspecified": True}),
            ("GPS - India", {"present": True, "systems": [{"system": "GPS", "scope": "India"}]}),
            (  # a parenthesis that is not a band list is the scope
                "GPS (assisted), Galileo (E1) - EU",
                {
                    "present": True,
                    "systems": [
                        {"system": "GPS", "scope": "assisted"},
                        {"system": "Galileo", "scope": "EU", "bands": ["E1"]},
                    ],
                },
            ),
            (
                "GPS (assisted) - EU",  # both the parenthesis and the market are kept
                {"present": True, "systems": [{"system": "GPS", "scope": "assisted; EU"}]},
            ),
        ],
    )
    def test_positioning(self, text, expected):
        """Systems with their bands and scopes; Yes / No / Unspecified alone."""
        assert run(F.p_positioning, text) == expected


class TestPresenceAndUsb:
    """NFC / infrared / radio and USB."""

    @pytest.mark.parametrize(
        "lines, expected",
        [
            (
                "Yes (market/region dependent)",
                {"present": True, "detail": "market/region dependent", "features": []},
            ),
            ("No", {"present": False, "detail": None, "features": []}),
            ("Yes", {"present": True, "detail": None, "features": []}),
            ("Unspecified", {"unspecified": True, "features": []}),
            ("Unspecified; FM", {"unspecified": True, "features": [{"name": "FM"}]}),
            (
                "FM radio, recording",
                {"present": True, "features": [{"name": "FM radio"}, {"name": "recording"}]},
            ),
            (
                "Yes; FM; foo",
                {"present": True, "detail": None, "features": [{"name": "FM"}, {"name": "foo"}]},
            ),
            ((), {"features": []}),
        ],
    )
    def test_presence(self, lines, expected):
        """The yes / no / unspecified word, then the extra features after ';'."""
        assert run(F.p_presence, lines) == expected

    @pytest.mark.parametrize(
        "text, expected",
        [
            (
                "USB Type-C 3.2 Gen 2, DisplayPort 1.2, OTG",
                {
                    "connector": "USB Type-C",
                    "version": "3.2 Gen 2",
                    "features": [{"name": "DisplayPort 1.2"}, {"name": "OTG"}],
                },
            ),
            ("microUSB 2.0", {"connector": "microUSB", "version": "2.0", "features": []}),
            ("Lightning", {"connector": "Lightning", "version": None, "features": []}),
            ("USB Type-C", {"connector": "USB Type-C", "version": None, "features": []}),
            ("Yes", {"features": [{"name": "Yes"}]}),  # not a connector: an ordinary feature
            ("", {"features": []}),
        ],
    )
    def test_usb(self, text, expected):
        """Connector and version first, then the features."""
        assert run(F.p_usb, text) == expected


class TestSensors:
    """Features > Sensors."""

    @pytest.mark.parametrize(
        "lines, expected",
        [
            (
                "Fingerprint (under display, optical), accelerometer, gyro; unspecified sensors",
                {
                    "sensors": [
                        {"name": "Fingerprint", "detail": "under display, optical"},
                        {"name": "accelerometer"},
                        {"name": "gyro"},
                    ],
                    "sensors_unspecified": True,
                },
            ),
            ("No", {"no_sensors": True}),
            ("Unspecified", {"sensors": [], "sensors_unspecified": True}),
            (
                "accel; Unspecified sensors",
                {"sensors": [{"name": "accel"}], "sensors_unspecified": True},
            ),
            (("a", "b"), {"sensors": [{"name": "a"}, {"name": "b"}], "sensors_unspecified": False}),
        ],
    )
    def test_sensors(self, lines, expected):
        """Sensors split on ';' and ',', the 'unspecified' marker is a flag, 'No' alone is none."""
        assert run(F.p_sensors, lines) == expected
