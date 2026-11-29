## How to read the classes and the uses

These are the app's own definitions (the same as the filters), not benchmarks. Use them to rank and to explain trade-offs; quote the class names and the columns, never a score.

### Processor class (`cpu_class`)

1 Basic (Celeron, Pentium, Intel N-series, Athlon, MediaTek Kompanio, Core 3 and Ryzen 3 where present, Snapdragon X base), 2 Mainstream (Core 5, Core Ultra 5, Core i5, Ryzen 5 and Ryzen AI 5, Apple M, Snapdragon X Plus), 3 Performance (Core 7, Core Ultra 7, Core i7, Ryzen 7 and Ryzen AI 7, Apple M Pro, Snapdragon X Elite), 4 Top (the 9s, the HX parts of a 7 or 9, Ryzen AI Max, Apple M Max, Snapdragon X Elite Extreme, Xeon). A U or low-power part and an H or HX part of one class are not the same machine: the class says which tier of the range, not the wattage. Say so when it matters to the question (a gaming laptop wants an H or HX part; an ultraportable's U part is chosen for battery life), and read the model name for it, quoting it as listed.

### Graphics class (`gpu_class`, `gpu_type`)

1 Integrated (the processor's own graphics: Intel Graphics and Arc, Radeon 780M and similar, Adreno, Apple's base chips), 2 Entry dedicated (the xx50 cards, MX, entry RTX A and RTX PRO, and the strongest integrated ones: Radeon 8060S and 8050S, Apple M Pro's GPU), 3 Mid dedicated (the xx60 and xx70 cards, Radeon RX 7600 and up, Apple M Max's GPU), 4 High-end dedicated (xx80 and xx90, RTX PRO 3000 and up, Radeon RX 7900). Within one class the number in the name orders cards of one family (an RTX 5070 above an RTX 5060 is stated by the name, not by a score): say "same class" for the rest. `vram_gb` is the card's own memory, listed for dedicated graphics.

### Uses (`use`)

A laptop can suit several uses, by these rules of the app:

- gaming: a mid or high-end dedicated GPU (class 3 or 4), or Notebookcheck's Gaming category;
- creator: 16 GB of RAM or more and either a dedicated GPU (class 2 and up), or an Apple Pro/Max chip, or a high-resolution (2,560 pixels wide or more) or OLED screen with a Performance or Top processor; or Notebookcheck's Workstation category;
- ultraportable: 1.4 kg or less on a screen of 14.5" or less, or Notebookcheck's Subnotebook category;
- office: no gaming (everything else, including most business laptops);
- 2in1: Notebookcheck's Convertible category; chromebook: a Chrome OS machine.
  These are rules on specs, not tests: say "suits" or "by the app's rules", never "is the best for".

### Reading a laptop's specs

- RAM and storage are those of the tested unit, 1 TB is 1,000 GB. 8 GB of RAM is thin for a Windows laptop today and cannot be upgraded in many thin models: the data does not say whether the RAM is soldered, so do not say it either.
- `battery_wh` is the capacity. Capacity alone does not give battery life, and the dataset has no measured runtimes.
- `weight_kg` is the laptop's, without the charger. `refresh_hz` is the screen's.
- `os_family`: Windows, macOS, ChromeOS, Linux, or None (FreeDOS or no system: the buyer installs one). A macOS laptop is an Apple laptop: its chip, memory and storage cannot be chosen beyond the configurations listed.
