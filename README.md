# DFT Research AI

A research assistant for computational materials science, focused on Density
Functional Theory (DFT), MXenes and VASP calculations.

**Status: Phase 1 of 9.** The dashboard, project manager, resource links and DFT software
list work. The 27 planned agents are described in the app but not implemented yet.

## Install (Windows 10/11)

You need [Python](https://www.python.org/downloads/) (developed and tested on 3.13)
and [Git](https://git-scm.com/). In PowerShell:

```powershell
git clone https://github.com/PremBKarki/DFT-Research-AI.git
cd DFT-Research-AI
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

A virtual environment (`.venv`) keeps this project's packages separate from the rest
of your computer. The commands here call its Python directly, so you do not need to
activate it.

## Run

```powershell
.venv\Scripts\python.exe -m streamlit run app.py
```

Your browser opens <http://localhost:8501>. Press `Ctrl+C` in the terminal to stop.

## Use

- **Dashboard:** recent projects and development progress.
- **Research Project Manager:** create projects, choose a DFT code and change the status.
  Projects can be archived but not deleted.
- **Research Resources:** links to VASP, VESTA, paper search and materials databases.
- **DFT Software Center:** reference list of DFT packages, methods and access terms.
- **Settings:** see whether an API key is set and where your data is stored.
- **Other pages:** state what is planned and in which phase.
- **Light/dark theme:** use the menu at the top right, under Settings.

## API key (needed from Phase 2)

```powershell
Copy-Item .env.example .env
```

Open `.env` and add your key. Git ignores this file. Never share it or commit it.

## Test

```powershell
.venv\Scripts\python.exe -m pytest
```

## Project layout

| Path | Purpose |
| --- | --- |
| `app.py` | Starts the app |
| `ui/sidebar.py` | Sidebar sections and pages |
| `ui/dashboard.py`, `ui/pages/` | Working pages |
| `ui/components.py` | Parts shared by several pages |
| `core/config.py` | Settings and logging |
| `core/agent_manager.py` | Phases and the agent catalogue |
| `core/resources.py`, `core/software_registry.py` | Websites and DFT packages |
| `database/db.py` | SQLite project storage |
| `data/`, `outputs/` | Your papers, calculations and results (ignored by Git) |
| `tests/` | Automated tests |

`agents/` and `tools/` are added in the phases that implement them, so the project never
contains empty modules that look functional.

## Roadmap

1. Project foundation (**done**)
2. AI integration: Claude API, provider interface, Research Assistant
3. Literature and databases: PDF reader, paper search, Materials Project, JARVIS
4. Structure and DFT software: VASP, Quantum ESPRESSO, VESTA, structure analysis
5. Physical properties: electronic, magnetic, mechanical, dynamical, optical, transport
6. Energy: cohesive, formation, surface, work function, charge density, convergence,
   thermodynamics
7. Comparison of Sc-based MXenes and other materials
8. Scientific writing: LaTeX, BibTeX, reports
9. Final integration, multi-agent workflows and documentation

## Principles

- Numbers come from tested Python code and real data, never from the language model.
- Citations and database records are never invented. Missing data is not shown as zero.
- POTCAR files are licensed by VASP. This project never generates or shares them.
- Uploaded files are never executed.
- Calculations are never started, stopped, overwritten or deleted without approval.
- Large calculations run on Linux workstations or HPC servers, not on the laptop.
