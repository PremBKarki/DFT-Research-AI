# DFT Research AI

A research assistant for computational materials science, focused on Density
Functional Theory (DFT), MXenes and VASP calculations.

**Status: Phase 8 of 9.** The AI Research Assistant, literature search, paper analyzer,
materials database search, VASP and Quantum ESPRESSO workspaces, structure analysis, VESTA
export, the six property pages, the seven energy pages, Material Comparison and Scientific
Writing work. 23 of 27 agents are implemented; ABINIT, GPAW, CP2K and WIEN2k follow.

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
- **AI Research Assistant:** ask about DFT theory, methods and planning. Conversations are
  saved in the local database. The assistant cannot yet read files, search papers or run
  calculations, and its answers must be checked before use.
- **Literature Search:** search OpenAlex (or Crossref if it is unavailable), save papers and
  download their BibTeX from doi.org.
- **Research Paper Analyzer:** Claude extracts methods and results from a PDF. The app then
  checks that each quotation and value really is on the stated page and marks those it
  cannot confirm. Figures, scanned pages and equations are not read reliably.
- **Materials Database:** search Materials Project, JARVIS-DFT and OQMD by formula, without
  an API key. Materials Project band gaps are not available this way.
- **VASP Workspace:** check a calculation for common problems, and prepare INCAR, KPOINTS and
  POSCAR templates (relaxation, static, DOS, band structure, elastic constants, optics). Copy calculation folders into `data/calculations`, or upload the files.
- **Quantum ESPRESSO Workspace:** check `pw.x` outputs and prepare input templates.
- **Structure Analysis:** lattice, symmetry, neighbour distances, layer thickness, vacuum, and
  primitive, conventional or supercells, from POSCAR, CONTCAR or CIF.
- **VESTA Visualization:** export structures and spin densities for the VESTA program.
- **Property pages:** put each calculation in its own folder in `data/calculations`, or upload
  its files. Plots can be saved as PNG, PDF, SVG and CSV, and results as JSON with the settings
  and a checksum of every input file.

  | Page | Needs | Gives |
  | --- | --- | --- |
  | Electronic | `vasprun.xml`, `KPOINTS` for point names | Band structure, gap, DOS, PDOS |
  | Magnetic | `OUTCAR` (with `LORBIT = 11`) | Moments, comparison of configurations |
  | Mechanical | `OUTCAR` (`IBRION = 6`, `ISIF = 3`) or a typed matrix | Moduli, stability |
  | Dynamical | `band.yaml`, `total_dos.dat` from phonopy | Phonon bands, DOS, stability |
  | Optical | `vasprun.xml` (`LOPTICS = .TRUE.`) | Dielectric function and spectra |
  | Transport | `.condtens` or `.trace` from BoltzTraP or BoltzTraP2 | σ, S, κₑ, 2D mobility |

  For layers, elastic constants are given in N/m, and absorbance and 2D polarizability do not
  depend on the vacuum. Limits: spectra of metals lack the free-electron (Drude) part; the
  relaxation time in transport is your assumption; orbital-projected bands and band structures
  split over several folders are not supported; Quantum ESPRESSO files are not read here.
- **Energy pages:** energies come from `OUTCAR` files in `data/calculations`, or can be typed.
  Runs with different ENCUT, functional, POTCAR or U values are reported, because their energies
  must not be combined.

  | Page | Needs | Gives |
  | --- | --- | --- |
  | Cohesive Energy | The material and each isolated atom | E_coh per atom and formula unit |
  | Formation Energy | Compounds and each element in its stable phase | ΔE_f, energy above competing phases |
  | Surface Energy | Slabs and the bulk with the same composition | Surface and cleavage energy |
  | Work Function | `LOCPOT` (`LVHAR = .TRUE.`), `OUTCAR` | Work function of both surfaces |
  | Charge Density | `CHGCAR`, `ACF.dat`, `ELFCAR` | Charge difference, Bader charges, ELF along bonds |
  | Convergence | Three or more runs | Converged ENCUT or k-point grid |
  | Thermodynamic | `thermal_properties.yaml` or `total_dos.dat` | F, S and C_v against temperature |

  Limits: slabs whose composition differs from the bulk need chemical potentials, which are not
  supported; Bader charges need the separate Bader program; thermodynamics is harmonic, at fixed
  volume. Quantum ESPRESSO energies can be typed after conversion to eV.
- **Material Comparison:** collect results from your calculation folders, the three databases,
  analyzed papers or typing, and compare them in tables and plots (CSV, LaTeX, PNG, PDF, SVG).
  Every value is marked as calculated by you, database, published theory or experiment, with its
  method and reference. Warnings appear when methods differ or bulk and layer values are mixed.
  Lattice parameters are converted to the standard conventional cell first, and results with
  different space groups are not subtracted from each other. Wrong entries can be
  hidden but not deleted. Limits: phases of one formula share a column, so use the reference and
  note to tell them apart; transport values and work functions must be typed.
- **Scientific Writing:** build a manuscript from saved results and papers. Texts contain codes
  such as `[[R12]]` (a result) and `[[P3]]` (a citation), and the program inserts the values, so
  numbers and references always match your data. Claude can draft or revise each section with the
  same codes; you accept or reject every draft. Numbers without a code, unknown citations and
  unsafe LaTeX are reported. Export as LaTeX, BibTeX and figures (ZIP), or as PDF if
  [MiKTeX](https://miktex.org/) or TeX Live is installed. A data report without AI is also
  available. Limits: a program cannot check statements in words, so read every sentence; results
  from the literature are named in the table notes, not cited automatically; the layout is a
  plain article, not a journal template.
- **Research Project Manager:** create projects, choose a DFT code and change the status.
  Projects can be archived but not deleted.
- **Research Resources:** links to VASP, VESTA, paper search and materials databases.
- **DFT Software Center:** DFT packages, access terms, file formats and what is installed.
- **Settings:** set up and test the Claude connection, and see where your data is stored.
- **Other pages:** state what is planned and in which phase.
- **Light/dark theme:** use the menu at the top right, under Settings.

## API key (for the AI Research Assistant)

Create a key in the [Claude Console](https://platform.claude.com/). API use is billed there
per token, separately from a Claude subscription. Then run:

```powershell
Copy-Item .env.example .env
```

Open `.env`, add your key and use **Settings > Test connection**. Git ignores this file.
Never share it or commit it.

**Privacy:** each question is sent to Anthropic together with the earlier messages of that
conversation. The default model, Claude Opus 5.6, requires 30-day data retention. The
paper analyzer sends the full text of the paper, so check that you may share unpublished
manuscripts. Scientific Writing sends the selected results, papers' titles and extracted
content, and your notes; you can view the data first. Projects are not sent.
The VASP, structure and similar pages send nothing until you press Ask; you can view the data
first. POTCAR contents are never read beyond the potential's name, functional and cutoff. Search words go to the literature and materials services. Do not enter confidential data you may not share.

To use another Claude model, set `CLAUDE_MODEL` in `.env`.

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
| `ui/components.py`, `ui/plots.py`, `ui/energy_inputs.py` | Parts shared by several pages, and plots |
| `core/config.py` | Settings and logging |
| `core/agent_manager.py` | Phases, the agent catalogue and loading of agents |
| `core/llm.py` | Connection to AI providers (Claude for now) |
| `agents/` | Working agents |
| `tools/` | Search, file reading, checks and calculations, without AI |
| `core/resources.py`, `core/software_registry.py` | Websites and DFT packages |
| `database/` | SQLite storage of projects, conversations, papers and saved results |
| `data/`, `outputs/` | Your papers, calculations and results (ignored by Git) |
| `tests/` | Automated tests |

Agents and tools are added in the phases that implement them, so the project never
contains empty modules that look functional. Tests use a simulated Claude server and cost
nothing.

## Roadmap

1. Project foundation (**done**)
2. AI integration: Claude API, provider interface, Research Assistant (**done**)
3. Literature and databases: PDF reader, paper search, Materials Project, JARVIS (**done**)
4. Structure and DFT software: VASP, Quantum ESPRESSO, VESTA, structure analysis (**done**)
5. Physical properties: electronic, magnetic, mechanical, dynamical, optical, transport
   (**done**)
6. Energy: cohesive, formation, surface, work function, charge density, convergence,
   thermodynamics (**done**)
7. Comparison of Sc-based MXenes and other materials (**done**)
8. Scientific writing: LaTeX, BibTeX, reports (**done**)
9. Final integration, ABINIT, GPAW, CP2K and WIEN2k, multi-agent workflows, documentation

## Principles

- Numbers come from tested Python code and real data, never from the language model.
- Citations and database records are never invented. Missing data is not shown as zero.
- POTCAR files are licensed by VASP. This project never generates or shares them.
- Uploaded files are never executed.
- Calculations are never started, stopped, overwritten or deleted without approval.
- Large calculations run on Linux workstations or HPC servers, not on the laptop.
