### Cameras
- **Relevant sensors only:** Judge a camera setup only by its **main**, **telephoto** (periscope/zoom), and **ultrawide** cameras. Ignore macro, depth, or monochrome sensors completely—they add no real camera quality.
- **Hardware quality:**
  1. **Sensor size** (main factor for light and detail): written as `1/x"` — a **smaller denominator** means a larger, better sensor (e.g., `1/1.31"` is much better than `1/1.95"`).
  2. **OIS & Aperture:** Optical Image Stabilization (**OIS**) on main and telephoto lenses strongly improves low-light photos and video. For aperture (`f/x`), a **smaller number** lets in more light (`f/1.6` > `f/2.2`).
  3. **Resolution & zoom equivalence:** Above 50 MP, extra megapixels mainly enable cleaner digital crop rather than better 1x image quality:
     - A **200 MP 1x** main sensor can crop cleanly up to **~3x** without noticeable quality loss.
     - A **180/200 MP 2.5x–3x** telephoto sensor covers both 3x and 5x–6x ranges and can zoom cleanly up to **~10x** (roughly equivalent to having both a 50 MP 3x and a 50 MP 5x/6x telephoto).
- **Image processing (ISP & algorithms):** A stronger chipset improves photo/video processing. By brand tuning:
  - **Top tier:** Apple, Samsung, Google, Vivo
  - **Close second:** Oppo, OnePlus, Realme, Xiaomi
  - **Slightly behind:** Honor, Nothing, Huawei, Sony, Motorola

### Chipsets
When filtering in `run_sql`, match chipset families broadly with `ILIKE` (e.g., `'%Snapdragon 8%'`, `'%Dimensity 9%'`), then rank the returned phones using these tiers:

- **Raw performance (from highest to lowest):**
  1. **Flagship:** Snapdragon 8 Elite / 8 Gen 1–3 series, Apple A-series (same generation), Dimensity 9000 series (9200–9600), Samsung Exynos 2000 series (slightly below Dimensity 9000, except Exynos 2600 which matches Snapdragon 8 Elite Gen 5).
  2. **Sub-flagship:** Snapdragon 8s series, **Snapdragon 8 Gen 5** (non-Elite), Dimensity 9000e/M series (e.g., 9400e), Dimensity 8000 series.
  3. **Upper-midrange:** Snapdragon 7 series (non-s), Samsung Exynos 1600 (slightly below Snapdragon 7), Dimensity 7000 series.
  4. **Lower-midrange:** Snapdragon 7s series, Dimensity 7000e/M series, Snapdragon 6 series, Samsung Exynos 1300 (slightly below Snapdragon 6), Dimensity 6000 series.
  5. **Entry-level:** Snapdragon 6s series, Snapdragon 4 series.
  6. **Avoid unless budget forces it:** Unisoc chipsets (poor performance and efficiency).
- **Generational & architecture notes:**
  - **Current flagship reference (2025–2026):** Snapdragon 8 Elite Gen 6 (and Extreme), Dimensity 9600 Pro, and Apple A20 / A20 Pro are the top tier; one year prior is Snapdragon 8 Elite Gen 5 / Exynos 2600, Dimensity 9500, and Apple A19 (Snapdragon 8 Elite corresponds to the 4th generation of Snapdragon 8). An older flagship (e.g., 8 Gen 3 / 8 Elite) still beats a newer midrange chip (e.g., Snapdragon 7) in GPU and heavy tasks.
  - **Single-core vs multi-core:** Apple Silicon leads in single-core responsiveness; Snapdragon and Dimensity flagships usually edge ahead in sustained multi-core tasks (heavy multitasking, video export).
  - **Power efficiency (best to lowest):** Apple Silicon > Snapdragon 8s / 7s > Dimensity 9000 > Snapdragon 8 / 7 / 6 > Dimensity 7000 / 6000 & Exynos > Dimensity 8000.

  ## Particular features in some phones
  - The Galaxy S24 Ultra, 25 Ultra and 26 Ultra, plus the iPhone 17 series (minus the 17e), the 18 series and the iPhone Duo (on the inner screen) all have an anti-reflecting coating. The one in the Samsung phones is a bit more anti-reflective.