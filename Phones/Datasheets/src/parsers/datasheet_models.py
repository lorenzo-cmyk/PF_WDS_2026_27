"""
Pydantic models of the datasheet documents (one per saved spec page, data/phones/*.html),
and the source of schema/datasheet.schema.json (written by schemas.py).

Same rules as base_models.py: absent means "the page does not give it", so optional fields
are omitted, never null; flags appear only when true. Units are in the field names
(_mm, _g, _hz, _nits, ...); numbers are kept as written (PosNumber).

Only the datasheet is parsed: what changes with the capture date (popularity, offers,
related devices, news, reviews, user opinions) is ignored, and so are the summary
boxes above the table, a shortened copy of the table.

Lossless without raw text: every cell is decomposed into typed fields; a fragment that
is not understood is kept, verbatim, in the nearest `notes`, and a row whose label is
unknown goes into `unrecognized_rows`. Fields that differ by market or model are lists
of variants, each with an optional `scope` ('A3409', 'International', 'China only',
'128GB model only').
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import ConfigDict, Field

from .base_models import (
    GsmarenaUrl,
    Model,
    PosInt,
    PosNumber,
    Sha256,
    Slug,
    Text,
    Timestamp,
)

Duration = Annotated[str, Field(pattern=r"^\d{1,3}:[0-5]\d$", description="hours:minutes")]
Notes = Annotated[list[Text], Field(min_length=1)]
Scope = Annotated[str, Field(min_length=1, description="market / model the value applies to")]
PagePath = Annotated[str, Field(pattern=r"^[^\s/]+\.php[0-9]?(\?[^\s]*)?(#\S*)?$")]
EuClass = Literal["A", "B", "C", "D", "E", "F", "G"]


def items(model, description=None):
    """A non-empty list field, omitted when the page has nothing."""
    return Annotated[
        Annotated[list[model], Field(min_length=1)] | None,
        Field(default=None, description=description),
    ]


# --------------------------------------------------------------------------
# Shared pieces
# --------------------------------------------------------------------------


class PartialDate(Model):
    """'2025, February 19' / '2025, February' / '2025, Q1' / '2025'."""

    year: Annotated[int, Field(ge=1990, le=2100)]
    quarter: Annotated[int, Field(ge=1, le=4)] | None = None
    month: Annotated[int, Field(ge=1, le=12)] | None = None
    day: Annotated[int, Field(ge=1, le=31)] | None = None


class Item(Model):
    """One item of a comma-separated list: 'Fingerprint (under display, optical)'."""

    name: Text
    detail: Text | None = Field(None, description="the parenthesis, without brackets")
    scope: Scope | None = None


class Money(Model):
    """'$ 374.58', '€ 815.00', '₹ 24,999', 'About 150 EUR'."""

    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$", description="ISO 4217")]
    amount: PosNumber
    approximate: Literal[True] | None = Field(None, description="'About ...'")


class PageLink(Model):
    """A link to another gsmarena page (review, test chapter, price page...)."""

    path: PagePath = Field(description="relative to https://www.gsmarena.com/")
    text: Text | None = None


# --------------------------------------------------------------------------
# Header and page furniture
# --------------------------------------------------------------------------


class Version(Model):
    """'A3090 (International)' in the 'Versions:' note."""

    model: Text
    scope: Scope | None = None


class Comment(Model):
    """The note above the table: 'Versions: ...', 'Previously rumored as ...', other lines."""

    versions: items(Version)
    previously_rumored_as: items(Text)
    notes: Notes | None = None


# --------------------------------------------------------------------------
# Network
# --------------------------------------------------------------------------


class BandSet(Model):
    """'HSDPA 850 / 900 / 2100 - India' / '1, 3, 5, 77, 78 SA/NSA/Sub6 - A3409'."""

    standard: Text | None = Field(None, description="GSM, HSDPA, CDMA, CDMA2000 1x, LTE...")
    bands: items(Text, "band numbers or MHz as written: '1', '1700(AWS)', 'n78'")
    modes: items(Text, "5G: SA, NSA, Sub6, mmWave")
    scope: Scope | None = None
    notes: Notes | None = None


class Network(Model):
    """Network section."""

    technologies: items(Text, "'GSM / HSPA / LTE / 5G' split on '/'")
    bands_2g: items(BandSet)
    bands_3g: items(BandSet)
    bands_4g: items(BandSet)
    bands_5g: items(BandSet)
    speed: items(Item, "'HSPA 42.2/11.5 Mbps', 'LTE (2CA)', '5G'")
    gprs: Text | None = Field(None, description="old phones: Yes / No / class")
    edge: Text | None = None


# --------------------------------------------------------------------------
# Launch
# --------------------------------------------------------------------------


class Announcement(Model):
    """Launch > Announced: '2025, February 19'."""

    date: PartialDate | None = Field(None, description="absent: 'Not announced yet' and the like")
    notes: Notes | None = Field(None, description="'Exp. announcement ...', second dates")


class Status(Model):
    """'Available. Released 2025, February 28' / 'Coming soon. Exp. release 2026, Q1'."""

    state: Literal["available", "coming_soon", "discontinued", "cancelled", "rumored"] | None = (
        Field(None, description="absent when the first words are none of these (see notes)")
    )
    released: PartialDate | None = None
    expected_release: PartialDate | None = None
    notes: Notes | None = None


class Launch(Model):
    """Launch section."""

    announced: Announcement
    status: Status


# --------------------------------------------------------------------------
# Body
# --------------------------------------------------------------------------


class Dimensions(Model):
    """'163.6 x 75.6 x 8.4 mm (6.44 x 2.98 x 0.33 in)'; foldables give one per state.
    The inch figures are a conversion and are not kept (the parser checks them)."""

    state: Text | None = Field(None, description="'unfolded', 'folded', 'folded camera'")
    height_mm: PosNumber | None = None
    width_mm: PosNumber | None = None
    thickness_mm: items(
        PosNumber, "'8.4 or 8.6 mm', '8.7 / 8.9 mm', '3.6-4.8 mm' -> every value, in order"
    )
    notes: Notes | None = None


class Weight(Model):
    """'199 g (7.02 oz)' / '218 g or 225 g' / '190 g (glass), 186 g (leather)'."""

    grams: PosNumber | None = None
    scope: Scope | None = None
    notes: Notes | None = None


class BuildPart(Model):
    """'Glass front (Gorilla Glass 5)', 'aluminum frame (7000 series)', 'eco leather back'."""

    part: Text | None = Field(None, description="front, back, frame, hinge, ...")
    material: Text | None = Field(None, description="'glass', 'eco leather or plastic'")
    detail: Text | None = None


class SimOption(Model):
    """'Nano-SIM + Nano-SIM + eSIM (max 2 at a time; International)'."""

    slots: Annotated[list[Text], Field(min_length=1)] = Field(description="Nano-SIM, eSIM, ...")
    max_active: PosInt | None = None
    scope: Scope | None = None
    notes: Notes | None = None


class IngressRating(Model):
    """'IP68/IP69 dust tight and water resistant (immersible up to 1.5m for 30 min)'."""

    ratings: Annotated[
        list[Annotated[str, Field(pattern=r"^IP[\dX][\dX]K?$")]], Field(min_length=1)
    ]
    description: Text | None = None
    scope: Scope | None = None


class Body(Model):
    """Body section; the untitled row (data-spec bodyother) gives ingress, drop, MIL-STD, other."""

    dimensions: items(Dimensions)
    weight: items(Weight)
    build: items(BuildPart)
    sim: items(SimOption)
    ingress: items(IngressRating)
    drop_resistance_m: PosNumber | None = Field(None, description="'Drop resistant up to 1.5m'")
    military_standard: items(Text, "'MIL-STD-810H'")
    other: items(Item, "remaining lines of the untitled Body row")


# --------------------------------------------------------------------------
# Display
# --------------------------------------------------------------------------


class Brightness(Model):
    """'1600 nits (HBM)'."""

    nits: PosNumber
    mode: Text | None = Field(None, description="typ, HBM, peak, ...")
    footnote: Literal[True] | None = Field(None, description="'10000 nits (peak)*'")


class DisplayType(Model):
    """'LTPO OLED, 1B colors, 120Hz, 4320Hz PWM, Dolby Vision, HDR10+, 1600 nits (HBM)'."""

    technology: Text | None = Field(None, description="IPS LCD, AMOLED, LTPO OLED, ...")
    colors: Text | None = Field(None, description="'1B', '16M', '68B'")
    refresh_hz: items(PosNumber, "'120Hz' -> [120]; '1-120Hz' -> [1, 120]")
    pwm_hz: PosNumber | None = None
    pwm: Literal[True] | None = Field(None, description="'PWM' with no frequency")
    hdr: items(Text, "HDR10, HDR10+, Dolby Vision, HDR Vivid, ...")
    brightness: items(Brightness)
    other: items(Item)


class SecondaryDisplay(Model):
    """'Cover display:' and the lines after it in the untitled Display row."""

    label: Text = Field(description="'Cover display', 'Secondary display on the back'")
    technology: Text | None = None
    colors: Text | None = None
    inches: PosNumber | None = None
    width_px: PosInt | None = None
    height_px: PosInt | None = None
    aspect_ratio: Annotated[str, Field(pattern=r"^\d+(\.\d+)?:\d+(\.\d+)?$")] | None = None
    ppi: PosNumber | None = None
    refresh_hz: items(PosNumber)
    pwm_hz: PosNumber | None = None
    pwm: Literal[True] | None = None
    hdr: items(Text)
    brightness: items(Brightness)
    protection: items(Text)
    other: items(Item)


class DisplaySize(Model):
    """'6.7 inches, 110.2 cm2 (~88.6% screen-to-body ratio)'."""

    inches: PosNumber
    area_cm2: PosNumber | None = None
    screen_to_body_percent: PosNumber | None = Field(
        None, description="as written: a few pages give more than 100"
    )


class Resolution(Model):
    """'1080 x 2400 pixels, 20:9 ratio (~395 ppi density)'."""

    width_px: PosInt
    height_px: PosInt
    aspect_ratio: Annotated[str, Field(pattern=r"^\d+(\.\d+)?:\d+(\.\d+)?$")] | None = None
    ppi: PosNumber | None = None
    footnote: Literal[True] | None = Field(None, description="'pixels*'")


class Display(Model):
    """Display section."""

    type: DisplayType
    size: DisplaySize | None = None
    resolution: Resolution | None = None
    protection: items(Item, "'Corning Gorilla Glass 7i or Crystal Shield Glass'")
    secondary: items(SecondaryDisplay)
    other: items(Text, "untitled Display rows, except secondary displays: coatings, footnotes")


# --------------------------------------------------------------------------
# Platform
# --------------------------------------------------------------------------


class Chipset(Model):
    """'Qualcomm SM8650-AB Snapdragon 8 Gen 3 (4 nm) - International'."""

    vendor: Text | None = Field(None, description="first word: Qualcomm, Mediatek, Apple, ...")
    name: Text | None = Field(None, description="'SM8650-AB Snapdragon 8 Gen 3'")
    process_nm: PosNumber | None = None
    scope: Scope | None = None
    notes: Notes | None = Field(None, description="'* the chipset is not officially confirmed'")


class CpuCluster(Model):
    """'2x2.2 GHz Cortex-A76'."""

    cores: PosInt
    ghz: PosNumber | None = None
    core: Text | None = Field(None, description="Cortex-A76, Taishan Big, ...")


class Cpu(Model):
    """'Octa-core (2x2.2 GHz Cortex-A76 & 6x2.0 GHz Cortex-A55)'."""

    cores: PosInt | None = Field(None, description="Octa-core -> 8")
    clusters: items(CpuCluster)
    scope: Scope | None = None
    notes: Notes | None = None


class Gpu(Model):
    """'Adreno 750 (1 GHz) - USA/Canada/China'."""

    name: Text
    detail: Text | None = None
    scope: Scope | None = None


class OperatingSystem(Model):
    """'Android 14, up to 4 major Android upgrades, One UI 6.1'."""

    name: Text = Field(description="Android, iOS, HarmonyOS, KaiOS, ...")
    version: Text | None = None
    detail: Text | None = Field(None, description="'Go edition', 'International'")
    upgradable_to: Text | None = Field(None, description="'upgradable to Android 16'")
    planned_upgrade_to: Text | None = Field(None, description="'planned upgrade to Android 15'")
    major_upgrades: PosInt | None = Field(None, description="'up to 4 major Android upgrades'")
    skin: Text | None = Field(None, description="'One UI 6.1', 'HyperOS'")
    notes: Notes | None = None


class Platform(Model):
    """Platform section."""

    os: OperatingSystem | None = None
    chipset: items(Chipset)
    cpu: items(Cpu)
    gpu: items(Gpu)


# --------------------------------------------------------------------------
# Memory
# --------------------------------------------------------------------------


class Size(Model):
    """'256GB', '8GB'."""

    amount: PosNumber
    unit: Literal["KB", "MB", "GB", "TB"]


class MemoryOption(Model):
    """'256GB 8GB RAM'."""

    storage: Size
    ram: Size | None = None


class CardSlot(Model):
    """'microSDXC (uses shared SIM slot) - USA only' / 'No'."""

    present: bool | None = Field(None, description="absent when 'Unspecified'")
    unspecified: Literal[True] | None = None
    type: Text | None = Field(None, description="microSDXC, Nano Memory, ...")
    shared_with_sim: Literal[True] | None = None
    dedicated: Literal[True] | None = None
    scope: Scope | None = None
    notes: Notes | None = None


class StorageType(Model):
    """'UFS 4.0', 'UFS 3.1 - 128GB only'."""

    name: Text
    scope: Scope | None = None


class Memory(Model):
    """Memory section."""

    card_slot: items(CardSlot)
    internal: items(MemoryOption)
    internal_unspecified: Literal[True] | None = Field(None, description="Internal: 'Unspecified'")
    storage_type: items(StorageType)
    phonebook: Text | None = Field(None, description="old phones")
    call_records: Text | None = None
    notes: Notes | None = None


# --------------------------------------------------------------------------
# Cameras
# --------------------------------------------------------------------------


class CameraModule(Model):
    """'50 MP, f/1.8, 24mm (wide), 1/1.56", 1.0µm, PDAF, OIS'."""

    label: Text | None = Field(None, description="'Cover camera' (from a 'Cover camera:' line)")
    description: Text | None = Field(
        None, description="a module with no MP figure: 'Auxiliary lens', 'Thermal camera'"
    )
    mp: PosNumber | None = Field(None, description="absent: 'Auxiliary lens', 'QVGA'")
    resolution_name: Text | None = Field(None, description="VGA, QVGA, ...")
    aperture: PosNumber | None = Field(None, description="f/1.8 -> 1.8")
    aperture_max: PosNumber | None = Field(None, description="variable aperture: f/1.4-4.0 -> 4.0")
    focal_length_mm: PosNumber | None = None
    field_of_view_deg: PosNumber | None = None
    role: Text | None = Field(None, description="wide, ultrawide, telephoto, macro, depth, ...")
    sensor_size: Text | None = Field(None, description='1/1.56"')
    pixel_um: PosNumber | None = None
    autofocus: Text | None = Field(None, description="AF, PDAF, dual pixel PDAF, Laser AF")
    autofocus_range: Text | None = Field(None, description="'10cm - ∞'")
    ois: Literal[True] | None = None
    ois_type: Text | None = Field(None, description="'sensor-shift', 'gimbal', '(gen2)'")
    under_display: Literal[True] | None = None
    optical_zoom: PosNumber | None = None
    other: items(Text, "remaining comma items: 'Auxiliary lens', '4 infrared lights'")
    scope: Scope | None = None


class VideoMode(Model):
    """'4K@30/60fps (10-bit)' / 'gyro-EIS'."""

    resolution: Text | None = Field(None, description="8K, 4K, 1080p, ...")
    fps: items(PosNumber)
    detail: Text | None = None
    feature: Text | None = Field(None, description="items without a resolution: HDR, gyro-EIS")


class Camera(Model):
    """Main or selfie camera."""

    count: Literal["No", "Single", "Dual", "Triple", "Quad", "Penta"] | None = Field(
        None, description="the row label"
    )
    modules: items(CameraModule)
    features: items(Item)
    video: items(VideoMode)
    video_present: bool | None = Field(None, description="Video: just 'Yes' / 'No'")


# --------------------------------------------------------------------------
# Sound, comms, features
# --------------------------------------------------------------------------


class Loudspeaker(Model):
    """'Yes, with stereo speakers (with Dolby Atmos)'."""

    present: bool | None = Field(None, description="absent when 'Unspecified'")
    unspecified: Literal[True] | None = None
    stereo: Literal[True] | None = None
    dual: Literal[True] | None = None
    notes: Notes | None = None


class Sound(Model):
    """Sound section."""

    loudspeaker: Loudspeaker | None = None
    jack_3_5mm: Literal["yes", "no", "unspecified"] | None = None
    jack_notes: Notes | None = Field(None, description="'dual jacks'")
    other: items(Text, "'24-bit/192kHz Hi-Res audio', 'Tuned by JBL'")


class Wlan(Model):
    """'Wi-Fi 802.11 a/b/g/n/ac/6e, tri-band, Wi-Fi Direct'."""

    present: bool
    standards: items(Text, "a, b, g, n, ac, 6, 6e, 7")
    bands: Text | None = Field(None, description="dual-band, tri-band")
    features: items(Item)
    notes: Notes | None = Field(None, description="other lines: market variants")


class Bluetooth(Model):
    """'5.3, A2DP, LE, aptX HD'."""

    present: bool
    version: Text | None = None
    features: items(Item)


class Gnss(Model):
    """'GPS (L1+L5)'."""

    system: Text
    bands: items(Text)
    scope: Scope | None = None


class Positioning(Model):
    """'GPS (L1+L5), GLONASS, ...' / 'No' / 'Unspecified'."""

    present: bool | None = Field(None, description="absent when 'Unspecified'")
    unspecified: Literal[True] | None = None
    systems: items(Gnss)


class Usb(Model):
    """'USB Type-C 3.2 Gen 2, DisplayPort 1.2, OTG'."""

    connector: Text | None = Field(None, description="USB Type-C, microUSB, Lightning")
    version: Text | None = None
    features: items(Item)


class Presence(Model):
    """NFC, radio, infrared: 'Yes (market/region dependent)' / 'FM radio, recording'."""

    present: bool | None = Field(None, description="absent when 'Unspecified'")
    unspecified: Literal[True] | None = None
    detail: Text | None = Field(None, description="'Yes (market/region dependent)'")
    features: items(Item)


class Comms(Model):
    """Comms section."""

    wlan: Wlan | None = None
    bluetooth: Bluetooth | None = None
    positioning: Positioning | None = None
    nfc: Presence | None = None
    infrared: Presence | None = None
    radio: Presence | None = None
    usb: Usb | None = None


class Features(Model):
    """Features section."""

    sensors: items(Item)
    sensors_unspecified: Literal[True] | None = Field(None, description="'unspecified sensors'")
    no_sensors: Literal[True] | None = Field(None, description="Sensors: 'No'")
    other: items(Text, "untitled Features row: satellite, UWB, MP3 player...")
    messaging: items(Text, "old phones")
    games: Text | None = None
    java: Text | None = None


# --------------------------------------------------------------------------
# Battery
# --------------------------------------------------------------------------


class BatteryType(Model):
    """'Si/C Li-Po 5000 mAh, removable' / '7500 mAh (Europe)'."""

    chemistry: Text | None = Field(None, description="Li-Po, Li-Ion, Si/C Li-Po")
    mah: Annotated[int, Field(gt=0)] | None = None
    removable: Literal[True] | None = None
    scope: Scope | None = None
    notes: Notes | None = None


class Charging(Model):
    """One line: '80W wired, PD3.0, 50% in 26 min' / '10W reverse wired'."""

    method: Literal[
        "wired", "wireless", "reverse wired", "reverse wireless", "reverse unspecified", "other"
    ]
    watts: PosNumber | None = None
    standards: items(Text, "PD3.0, QC4, Qi2, MagSafe, ...")
    times: items(Text, "'50% in 26 min', '100% in 55 min'")
    other: items(Text, "'or 10W' (alternative power), unrecognized items")
    scope: Scope | None = None


class Battery(Model):
    """Battery section."""

    type: items(BatteryType)
    charging: items(Charging)
    bypass_charging: Literal[True] | None = None
    notes: Notes | None = Field(None, description="'Bypass Charging 2.0', footnotes, remarks")


# --------------------------------------------------------------------------
# Misc
# --------------------------------------------------------------------------


class Sar(Model):
    """'1.19 W/kg (head) 1.20 W/kg (body)'."""

    head_w_kg: PosNumber | None = None
    body_w_kg: PosNumber | None = None


class Price(Model):
    """'About 150 EUR' / '$ 374.58 / £ 383.00 / € 475.70' (linked to the price page)."""

    amounts: Annotated[list[Money], Field(min_length=1)]
    page: PagePath | None = None


class Misc(Model):
    """Misc section."""

    colors: items(Text)
    models: items(Text)
    sar_us: Sar | None = None
    sar_eu: Sar | None = None
    price: Price | None = None


# --------------------------------------------------------------------------
# Tests and EU label
# --------------------------------------------------------------------------


class Benchmark(Model):
    """'AnTuTu: 1401105 (v10)' / 'GFXBench: 17fps (ES 3.1 onscreen)'."""

    name: Text
    score: PosNumber
    unit: Text | None = Field(None, description="fps")
    version: Text | None = Field(None, description="v10, Wild Life Extreme, ES 3.1 onscreen")


class BatteryTest(Model):
    """'Active use score 11:53h' (the 'v2' test) / 'Endurance rating 117h' (the old one).
    The v2 popup values (data-battery2) are, in order, as in gsmarena's batterytest2.js:
    calls, web, video, game; the score is 1 / (0.2/calls + 0.3/web + 0.3/video + 0.2/game)."""

    score: Text = Field(description="'11:53h', '117h'")
    calls: Duration | None = None
    web: Duration | None = None
    video: Duration | None = None
    game: Duration | None = None
    tested_mah: PosInt | None = Field(
        None, description="5th popup value: capacity of the version tested (not shown by gsmarena)"
    )
    review: PageLink | None = None


class Tests(Model):
    """'Our Tests' section (gsmarena's own measurements)."""

    performance: items(Benchmark)
    display_nits: PosNumber | None = None
    loudspeaker_lufs: float | None = None
    loudspeaker_rating: Text | None = Field(None, description="Good, Very good, Excellent")
    battery: BatteryTest | None = None
    battery_old: BatteryTest | None = None
    camera_samples: PageLink | None = None
    links: items(PageLink, "review chapters linked from the cells")


class EuLabel(Model):
    """'Class B' / '41:00h endurance, 1000 cycles' / 'Class C (90 falls)'."""

    energy_class: EuClass | None = None
    battery_endurance: Duration | None = None
    battery_cycles: PosInt | None = None
    free_fall_class: EuClass | None = None
    free_fall_falls: PosInt | None = None
    repairability_class: EuClass | None = None


# --------------------------------------------------------------------------
# Document
# --------------------------------------------------------------------------


class Source(Model):
    """Provenance, copied from data/phones/<slug>.json."""

    file: Annotated[str, Field(pattern=r"^phones/.+\.html$")]
    origin: Literal["wayback", "live"]
    snapshot: Timestamp | None = Field(None, description="Wayback capture time")
    snapshot_url: Annotated[str, Field(pattern=r"^https://web\.archive\.org/")] | None = None
    accepted_because: Text | None = None
    downloaded_at: Timestamp
    sha256: Sha256


class Picture(Model):
    """Main picture of the spec page."""

    url: Annotated[str, Field(pattern=r"^https?://")]
    file: Annotated[str, Field(pattern=r"^images/.+")] | None = Field(
        None, description="absent when the picture is not saved"
    )
    pictures_page: PagePath | None = None


class UnrecognizedRow(Model):
    """A table row with a label the parser does not know, kept line by line."""

    section: Text
    label: Text | None = None
    spec: Text | None = Field(None, description="data-spec attribute")
    lines: Annotated[list[Text], Field(min_length=1)]


class Datasheet(Model):
    """One device's GSMArena spec page."""

    model_config = ConfigDict(title="gsmarena.datasheet/1")
    schema_: Literal["gsmarena.datasheet/1"] = Field(alias="_schema")
    slug: Slug
    gsmarena_id: PosInt
    url: GsmarenaUrl
    brand: Text = Field(description="the brand name of the device in parsed/devices.jsonl")
    name: Text = Field(description="h1 'modelname', with the brand")
    source: Source
    picture: Picture | None = None
    comment: Comment | None = None
    network: Network | None = None
    launch: Launch
    body: Body | None = None
    display: Display | None = None
    platform: Platform | None = None
    memory: Memory | None = None
    main_camera: Camera | None = None
    selfie_camera: Camera | None = None
    sound: Sound | None = None
    comms: Comms | None = None
    features: Features | None = None
    battery: Battery | None = None
    misc: Misc | None = None
    tests: Tests | None = None
    eu_label: EuLabel | None = None
    unrecognized_rows: items(UnrecognizedRow)
    warnings: items(Text, "parser doubts: inconsistent conversions, unexpected markup")
