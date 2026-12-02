"""Coarse classes for the processor and the graphics, and the use cases, worked out from names and specs.

Our data has no benchmark scores (Notebookcheck's pages name the processor and the graphics and link their own
benchmark pages, which are not downloaded), so performance is a **class** from 1 to 4 read off the model name. It
is deliberately coarse: it orders a Core Ultra 9 above a Core Ultra 5 and an RTX 5070 above an RTX 5050, and says
nothing within a class. Every rule is a regular expression below; a name no rule knows has no class.
"""

from __future__ import annotations

import re

CPU_CLASSES = {1: "Basic", 2: "Mainstream", 3: "Performance", 4: "Top"}
GPU_CLASSES = {1: "Integrated", 2: "Entry dedicated", 3: "Mid dedicated", 4: "High-end dedicated"}

USE_CASES = {
    "gaming": "Gaming",
    "creator": "Creator",
    "ultraportable": "Ultraportable",
    "office": "Office",
    "2in1": "2-in-1",
    "chromebook": "Chromebook",
}

_TIER = {"3": 1, "5": 2, "7": 3, "9": 4}


def cpu_vendor(name: str) -> str | None:
    """Intel, AMD, Apple, Qualcomm, MediaTek or NVIDIA, from the start of the name."""
    for vendor in ("Intel", "AMD", "Apple", "Qualcomm", "MediaTek", "NVIDIA"):
        if name.lower().startswith(vendor.lower()):
            return vendor
    return None


def cpu_class(name: str) -> int | None:
    """1 Basic, 2 Mainstream, 3 Performance, 4 Top: Core Ultra 5 / Core i5 / Ryzen 5 are 2, 7 are 3, 9 and the
    HX parts of a 7 or 9 are 4 (the HX parts of a 5 are 3, and so are the low-power 9s: Core Ultra 9 V, Ryzen AI 9
    without HX); Apple M is 2, Pro 3, Max 4, and the A chips (a phone's, in the MacBook Neo) 1; Snapdragon X
    is 1, X Plus 2, X Elite 3, Extreme 4."""
    n = name.lower()
    if n.startswith("apple"):
        if re.search(r"\b(max|ultra)\b", n):
            return 4
        if re.search(r"\bm\d+ pro\b", n):
            return 3
        if re.search(r"\ba\d", n):  # A18 Pro: a phone's chip, below the M ones
            return 1
        return 2 if re.search(r"\bm\d", n) else None
    if n.startswith("qualcomm"):
        if "extreme" in n:
            return 4
        if "elite" in n:
            return 3
        return 2 if "plus" in n else 1
    if re.search(
        r"celeron|pentium|processor n|processor u|athlon|\bamd \d{4}[a-z]?\b|kompanio|\bn\d{3}\b"
        r"|\bamd a\d|\bsilver|\bgold",
        n,
    ):
        return 1
    if "xeon" in n or "ai max" in n:
        return 4
    if "rtx spark" in n:
        return 3
    m = re.search(r"core ultra (?:x)?(\d)|core i(\d)|core (\d) \d|ryzen (?:ai )?(\d)", n)
    if not m:
        return None
    tier = _TIER.get(next(g for g in m.groups() if g))
    if tier is None:
        return None
    if re.search(r"\d(hx|hx3d)\b|\bhx\b", n):  # the desktop-class parts: a 5 is then Performance, a 7 or 9 Top
        return 3 if tier == 2 else 4 if tier >= 3 else tier
    if tier == 4 and re.search(r"core ultra 9 \d{3}v\b|ryzen ai 9 (?!hx)\d{3}\b", n):
        return 3  # a 9 in name only: 8 to 10 cores at 28 to 30 W (Lunar Lake, Strix Point), as a 7 performs
    return tier


_DEDICATED = re.compile(
    r"geforce|\brtx\b|\bgtx\b|quadro|nvidia t\d{3,4}\b|radeon rx \d{4}[ms]?\b|radeon pro|arc a\d{3}m|arc pro"
    r"|arc b[5-9]\d0\b",
    re.I,
)
_DGPU_NUMBER = re.compile(r"\b(?:rtx|gtx|rx|mx)\s*(?:pro\s*|a)?(\d{3,4})", re.I)


def gpu_kind(name: str) -> str | None:
    """ "dedicated" or "integrated"; None for an empty name. The integrated ones are the processors' own graphics
    (Intel, Radeon 780M, Adreno, Apple)."""
    if not name:
        return None
    return (
        "dedicated" if _DEDICATED.search(name) and not re.search(r"vega|radeon graphics", name, re.I) else "integrated"
    )


def gpu_class(name: str, cpu_name: str | None = None) -> int | None:
    """1 Integrated; 2 Entry dedicated (xx50, MX, entry Radeon and RTX A/PRO); 3 Mid (xx60, xx70); 4 High-end
    (xx80, xx90, RTX PRO 3000 and up; Quadro RTX by its number: 3000 Mid, 4000 and up High-end). Apple's graphics
    follow the chip (M 1, Pro 2, Max 3); Ryzen AI Max's are the strongest integrated ones: the Radeon 8050S is 2, the
    8060S (about an RTX 4060 to 4070) 3."""
    kind = gpu_kind(name)
    if kind is None:
        return None
    n = name.lower()
    if kind == "integrated":
        if n.startswith("apple") or (cpu_name or "").lower().startswith("apple"):
            cc = cpu_class(cpu_name or name)
            return {2: 1, 3: 2, 4: 3}.get(cc or 0, 1)
        if "radeon 8060s" in n:
            return 3
        # Panther Lake's 12-core Xe3 graphics (B390) are about as strong as the Radeon 8050S; the 4-core ones are not
        return 2 if re.search(r"radeon 8050s|arc b3[89]0", n) else 1
    m = _DGPU_NUMBER.search(name)
    num = int(m.group(1)) if m else 0
    if "quadro rtx" in n:  # Turing workstation cards: the 3000 is about an RTX 2070, the 4000 and 5000 an RTX 2080
        return 4 if num >= 4000 else 3 if num >= 3000 else 2
    if "mx" in n or "geforce gtx" in n or "quadro" in n or re.search(r"nvidia t\d{3,4}\b", n):
        return 2
    if "rtx" in n and re.search(r"\b(ada|blackwell)\b", n) and "pro" not in n:  # RTX 2000 Ada ... RTX 5000 Ada
        return 4 if num >= 4000 else 3 if num >= 2000 else 2
    if re.search(r"rtx\s*(pro\s*)?a\d", n) or re.search(r"rtx a\d", n):
        return 4 if num >= 3000 else 2
    if "pro" in n and "rtx" in n:
        return 4 if num >= 3000 else 3 if num >= 2000 else 2
    if "radeon rx" in n:
        if num >= 9000:  # RX 9060 is about an RTX 5060, the 9070 an RTX 5070 Ti
            return 4 if num >= 9070 else 3
        if num >= 7000:
            return 4 if num >= 7900 else 3 if num >= 7600 else 2
        return 3 if num >= 6700 else 2  # RX 6700S and up are about an RTX 3060
    if m := re.search(r"arc a(\d+)", n):  # Arc A3 and A5 are entry, the A7 about an RTX 3060
        return 3 if int(m.group(1)) >= 700 else 2
    tier = num % 100
    return 4 if tier >= 80 else 3 if tier >= 60 else 2


def os_family(name: str | None) -> str | None:
    """Windows, macOS, ChromeOS, Linux, or "None" (FreeDOS and no system)."""
    if not name:
        return None
    n = name.lower()
    if "windows" in n:
        return "Windows"
    if "mac" in n:
        return "macOS"
    if "chrome" in n or "googlebook" in n:
        return "ChromeOS"
    if "linux" in n or "ubuntu" in n:
        return "Linux"
    return "None"


def workstation_gpu(name: str | None) -> bool:
    """A card made for CAD and 3D (RTX PRO, RTX A, Ada, Quadro, Radeon Pro, Arc Pro, NVIDIA T): not a gaming card."""
    return bool(
        name
        and re.search(
            r"rtx pro|rtx a\d|\b(ada|blackwell) generation|quadro|radeon pro|arc pro|nvidia t\d{3,4}\b", name, re.I
        )
    )


def use_cases(
    *,
    category: str | None,
    system: str | None,
    cpu: int | None,
    gpu: int | None,
    ram_gb: float | None,
    weight_kg: float | None,
    inches: float | None,
    width_px: int | None,
    oled: bool,
    apple: bool,
    gpu_dedicated: bool = True,
    gpu_workstation: bool = False,
) -> list[str]:
    """The uses a laptop suits, by rules on its datasheet (a laptop can suit several). `category` is Notebookcheck's own
    (Gaming, Office, Multimedia, Subnotebook, Convertible, Workstation), `system` the system family:

    - gaming: a mid or high-end dedicated GPU that is not a workstation card, or Notebookcheck's Gaming category;
    - creator: 16 GB of RAM or more and either a dedicated GPU (entry or above) or Apple's Pro/Max chips or a
      high-resolution (2.5K and up) or OLED screen with a Performance or Top processor; or the Workstation category;
    - ultraportable: 1.4 kg or less on a screen of 14.5" or less, or the Subnotebook category;
    - 2in1: the Convertible category; chromebook: a Chrome OS machine;
    - office: not gaming.
    """
    out = []
    gaming = ((gpu or 0) >= 3 and gpu_dedicated and not gpu_workstation) or category == "Gaming"
    if gaming:
        out.append("gaming")
    strong_cpu = (cpu or 0) >= 3
    hungry_screen = (width_px or 0) >= 2560 or oled
    capable = (gpu or 0) >= 2 or (strong_cpu and (apple or hungry_screen))
    if category == "Workstation" or ((ram_gb or 0) >= 16 and capable):
        out.append("creator")
    light = weight_kg is not None and weight_kg <= 1.4 and (inches or 99) <= 14.5
    if category == "Subnotebook" or light:
        out.append("ultraportable")
    if category == "Convertible":
        out.append("2in1")
    if system == "ChromeOS":
        out.append("chromebook")
    if not gaming:
        out.append("office")
    return out
