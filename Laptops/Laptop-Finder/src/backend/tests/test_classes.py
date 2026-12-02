# pylint: disable=use-dict-literal  # keyword form reads better for the defaults
"""The coarse classes and the uses, read off names and specs."""

import pytest

from laptopfinder import classes as c


@pytest.mark.parametrize(
    "name,vendor",
    [("Intel Core i7", "Intel"), ("AMD Ryzen 5", "AMD"), ("Apple M4", "Apple"), ("Qualcomm Snapdragon X", "Qualcomm"),
     ("MediaTek Kompanio 520", "MediaTek"), ("NVIDIA RTX Spark N1", "NVIDIA"), ("Zhaoxin KX", None)],
)  # fmt: skip
def test_cpu_vendor(name, vendor):
    assert c.cpu_vendor(name) == vendor


@pytest.mark.parametrize(
    "name,cls",
    [
        ("Intel Core Ultra 9 275HX", 4), ("Intel Core Ultra 7 155H", 3), ("Intel Core Ultra 5 225U", 2),
        ("Intel Core Ultra X7 358H", 3), ("Intel Core i7-13620H", 3), ("Intel Core i9-14900HX", 4),
        ("Intel Core i5-1235U", 2), ("Intel Core i3-1115G4", 1), ("Intel Core 5 120U", 2), ("Intel Core 7 250H", 3),
        ("AMD Ryzen 7 7840HS", 3), ("AMD Ryzen 7 7745HX", 4), ("AMD Ryzen AI 9 HX 370", 4), ("AMD Ryzen 5 7530U", 2),
        ("AMD Ryzen AI Max+ 395", 4), ("AMD Ryzen 3 7320U", 1), ("AMD Athlon Silver 3050U", 1), ("AMD A6-9220", 1),
        ("AMD 3020e", 1),
        ("Apple M5", 2), ("Apple M4 Pro", 3), ("Apple M3 Max", 4), ("Apple A18 Pro", 1),
        ("Qualcomm Snapdragon X X1-26-100", 1), ("Qualcomm Snapdragon X Plus X1P-42-100", 2),
        ("Qualcomm Snapdragon X Elite X1E-78-100", 3), ("Qualcomm Snapdragon X2 Elite Extreme X2E-96-100", 4),
        ("Intel Celeron N4500", 1), ("Intel Pentium Silver N5030", 1), ("Intel Processor N150", 1),
        ("MediaTek Kompanio 520", 1), ("Intel Xeon W-11955M", 4), ("NVIDIA RTX Spark N1 6", 3),
        ("Intel Core Ultra 3 205", 1),
        ("Intel Core i5-13450HX", 3), ("Intel Core Ultra 9 288V", 3), ("AMD Ryzen AI 9 365", 3),
        ("AMD Ryzen AI 9 HX 370", 4), ("Intel Core Ultra 9 285H", 4), ("AMD Ryzen 9 7940HS", 4),
        ("Apple Whatever", None), ("Zhaoxin KX-7000", None),
    ],
)  # fmt: skip
def test_cpu_class(name, cls):
    assert c.cpu_class(name) == cls


@pytest.mark.parametrize(
    "name,kind",
    [
        ("", None), ("NVIDIA GeForce RTX 5070", "dedicated"), ("NVIDIA GeForce MX450", "dedicated"),
        ("NVIDIA RTX PRO 3000", "dedicated"), ("AMD Radeon RX 7600M XT", "dedicated"), ("Intel Arc B570", "dedicated"),
        ("Intel Arc Graphics", "integrated"), ("AMD Radeon 780M", "integrated"), ("AMD Radeon Graphics", "integrated"),
        ("AMD Radeon RX Vega 8", "integrated"), ("Qualcomm Adreno X1-85", "integrated"),
        ("Apple M4 Pro Graphics", "integrated"), ("Intel UHD Graphics", "integrated"),
    ],
)  # fmt: skip
def test_gpu_kind(name, kind):
    assert c.gpu_kind(name) == kind


@pytest.mark.parametrize(
    "name,cpu,cls",
    [
        ("", None, None), ("Intel Arc Graphics", None, 1), ("AMD Radeon 780M", None, 1),
        ("AMD Radeon 8060S", None, 3), ("AMD Radeon 8050S", None, 2), ("Intel Arc B390", None, 2),
        ("Intel Arc B390 12 Xe3 Panther Lake iGPU", None, 2), ("Intel Graphics 4 Xe3 (Panther Lake)", None, 1),
        ("Intel Arc Graphics 140V", None, 1), ("AMD Radeon RX 9060 XT", None, 3), ("AMD Radeon RX 9070", None, 4),
        ("AMD Radeon RX 6800M", None, 3), ("Intel Arc A770M", None, 3), ("Intel Arc A370M", None, 2),
        ("Apple M5 Graphics", "Apple M5", 1), ("Apple M4 Pro Graphics", "Apple M4 Pro", 2),
        ("Apple M3 Max Graphics", "Apple M3 Max", 3), ("Adreno X1-85", "Apple M5", 1),
        ("NVIDIA GeForce RTX 5050", None, 2),
        ("NVIDIA GeForce RTX 4060", None, 3),
        ("NVIDIA GeForce RTX 5070 Ti", None, 3),
        ("NVIDIA GeForce RTX 4080", None, 4), ("NVIDIA GeForce RTX 5090", None, 4), ("NVIDIA GeForce MX450", None, 2),
        ("NVIDIA GeForce GTX 1650", None, 2), ("NVIDIA RTX A1000", None, 2), ("NVIDIA RTX A3000", None, 4),
        ("NVIDIA RTX PRO 500", None, 2), ("NVIDIA RTX PRO 2000", None, 3), ("NVIDIA RTX PRO 3000", None, 4),
        ("AMD Radeon RX 7600M XT", None, 3), ("AMD Radeon RX 6500M", None, 2), ("AMD Radeon RX 7900M", None, 4),
        ("Intel Arc B570", None, 2), ("NVIDIA Quadro T1000", None, 2), ("NVIDIA Quadro P2000", None, 2),
        ("NVIDIA Quadro RTX 3000 (Laptop)", None, 3), ("NVIDIA Quadro RTX 5000 Max-Q", None, 4),
    ],
)  # fmt: skip
def test_gpu_class(name, cpu, cls):
    assert c.gpu_class(name, cpu) == cls


@pytest.mark.parametrize(
    "name,family",
    [(None, None), ("", None), ("Windows 11 Home", "Windows"), ("Microsoft Windows 11 Pro", "Windows"),
     ("macOS Tahoe", "macOS"), ("Mac OS X", "macOS"), ("Chrome OS", "ChromeOS"), ("Googlebook OS", "ChromeOS"),
     ("Linux", "Linux"), ("Ubuntu 22.04", "Linux"), ("Free DOS", "None"), ("senza", "None")],
)  # fmt: skip
def test_os_family(name, family):
    assert c.os_family(name) == family


BASE = dict(category="Multimedia", system="Windows", cpu=2, gpu=1, ram_gb=8, weight_kg=2.0, inches=15.6, width_px=None,
            oled=False, apple=False)  # fmt: skip


def uses(**kw):
    return c.use_cases(**{**BASE, **kw})


def test_use_cases():
    assert uses() == ["office"]
    assert uses(gpu=3) == ["gaming"]
    assert uses(category="Gaming", gpu=None) == ["gaming"]  # Notebookcheck's category alone
    assert uses(weight_kg=1.4, inches=14.5) == ["ultraportable", "office"]
    assert "ultraportable" not in uses(weight_kg=1.5) and "ultraportable" not in uses(weight_kg=1.2, inches=15.6)
    assert "ultraportable" not in uses(weight_kg=None) and "ultraportable" not in uses(weight_kg=1.0, inches=None)
    assert uses(category="Convertible") == ["2in1", "office"]
    assert uses(system="ChromeOS") == ["chromebook", "office"]
    assert uses(category="Subnotebook") == ["ultraportable", "office"]  # whatever its weight
    assert uses(category=None) == ["office"] and uses(category="Notebook gaming") == ["office"]  # not idealo's names


def test_workstation_is_creator():
    assert uses(category="Workstation") == ["creator", "office"]


def test_creator_rules():
    assert "creator" in uses(ram_gb=16, gpu=2)
    assert "creator" not in uses(ram_gb=8, gpu=2) and "creator" not in uses(ram_gb=None, gpu=2)
    assert "creator" in uses(ram_gb=16, apple=True, cpu=3)
    assert "creator" not in uses(ram_gb=16, apple=True, cpu=2)
    assert "creator" in uses(ram_gb=32, width_px=2560, cpu=3) and "creator" in uses(ram_gb=32, oled=True, cpu=4)
    assert "creator" not in uses(ram_gb=32, width_px=2560, cpu=2) and "creator" not in uses(ram_gb=32, cpu=3)
    assert uses(ram_gb=32, gpu=3) == ["gaming", "creator"]


def test_workstation_cards_are_classed_by_number_and_are_not_gaming_cards():
    assert c.gpu_class("NVIDIA RTX 5000 Ada Generation", None) == 4
    assert c.gpu_class("NVIDIA RTX 3000 Ada Generation", None) == 3
    assert c.gpu_class("NVIDIA RTX 1000 Ada Generation", None) == 2
    assert c.gpu_kind("NVIDIA T1200") == "dedicated" and c.gpu_class("NVIDIA T1200", None) == 2
    assert c.workstation_gpu("NVIDIA RTX PRO 2000 Blackwell Generation") and c.workstation_gpu("RTX A2000")
    assert not c.workstation_gpu("NVIDIA GeForce RTX 5070") and not c.workstation_gpu(None)
    base = {"category": None, "system": "Windows", "cpu": 3, "gpu": 4, "ram_gb": 32, "weight_kg": 2, "inches": 16}
    base |= {"width_px": 1920, "oled": False, "apple": False}
    assert "gaming" in c.use_cases(**base)
    assert "gaming" not in c.use_cases(**base, gpu_workstation=True)  # a workstation card
    assert "gaming" not in c.use_cases(**base, gpu_dedicated=False)  # Apple's integrated Max GPU
