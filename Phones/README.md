# gsmarena

Monorepo of the project. Each part lives in its own folder, with its own README,
dependencies (`pyproject.toml`) and `.gitignore`.

| Folder | Contents |
|---|---|
| [`Datasheets/`](Datasheets/) | snapshot of GSMArena spec pages and pictures (2023–2026), parsers to validated JSON Lines, CA / EN-DC combos |
| [`Phone-Finder/`](Phone-Finder/) | web app for choosing a phone from the dataset: FastAPI backend on the parsed JSON Lines, Next.js frontend built from the Phone Finder design system, chat endpoint (scripted stub for now) |
| [`Prices/`](Prices/) | raw HTML snapshot of the idealo.it smartphone catalogue, fetched by driving a real Chrome with Playwright, parsers to validated JSON Lines, and the matching of its products to GSMArena phones |
| [`Evaluation/`](Evaluation/) | the measurements for the paper: hidden user profiles, an exact oracle, and the interfaces (catalogue filters, the assistant, bare LLMs) judged on the phone they lead to |
