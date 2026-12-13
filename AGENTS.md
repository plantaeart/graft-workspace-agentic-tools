# workspace-agentic-tools

What this repo does: it lets an agent read, create, edit and check office documents for the user, in two families: Microsoft Office (PowerPoint `.pptx`, Word `.docx`, Excel `.xlsx`) and OpenDocument (Impress `.odp`, Writer `.odt`, Calc `.ods`, written natively as ODF XML). It can:

- build a document from scratch, or from a template (`.potx`, `.dotx`, `.xltx`, `.otp`, `.ott`, `.ots`) or an existing file, keeping its layout, styles and formatting;
- edit an existing document (text, tables, charts, formulas, images) and update one from another, for example a Word report from a workbook;
- design well: clear slides, readable documents, reliable workbooks, and graphical slides in the deck's own palette;
- check its own work by rendering the result and looking at it before delivering;
- interview the user to settle a plan first (`grill-me`, `grilling`).

The skills in `.agents/skills/` hold the how-to (`pptx`, `docx`, `xlsx` and `odp`, `odt`, `ods` for the workflow; `python-pptx`, `python-docx`, `openpyxl`, `xlsxwriter` for the Office libraries; `slide-design`, `slide-visual-design`, `document-design`, `spreadsheet-design` for quality, valid for both families). `afe-commit` and `afe-ci-check` cover shipping and verifying a change. Load the one that matches the request; they work alone and the order is up to you.

- **Format choice**: when the user asks for a new deck, document or workbook without naming a format or giving a file, ask first with the question tool: Microsoft Office (`pptx`/`docx`/`xlsx`, recommended) or OpenDocument (`odp`/`odt`/`ods`). When the user gives a file or names a format, use its format and do not ask. Never convert between families unless asked.

- Start with `just context`: repo snapshot (environment, skills, recipes, existing jobs and documents).
- Use `just` recipes (`just` lists them) instead of running scripts by hand when a recipe exists.
- When you ask the user to choose between options, use the question tool: one call per round, recommended option first. Never invent data, credentials or file contents the user has to provide.
- Third-party skills (skills.sh) are managed with `just skills-install`, `just skills-update` and `just skills-add`; never edit them by hand.
