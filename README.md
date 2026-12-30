# DFT Research AI

A research assistant for computational materials science, focused on Density
Functional Theory (DFT), MXenes and VASP calculations.

**Author:** Prem Bahadur Karki, M.Sc. Physics

**Status: all 9 phases are finished.** The 32 pages and 29 agents are implemented. Calculations
themselves run outside this app, on Linux workstations or clusters. New here? Read the
[user guide](docs/USER_GUIDE.md).

**How far can you trust it?** Formulas are tested against exact cases and published reference values,
and runs with different settings are reported. This does not replace convergence tests or your own
check: see [what was checked, and what was not](docs/LAUNCH_CHECKLIST.md). AI texts can be wrong; the
small free model often is.

## Install (Windows 10/11)

You need [Python](https://www.python.org/downloads/) (developed and tested on 3.13)
and [Git](https://git-scm.com/). In PowerShell:

```powershell
git clone https://github.com/PremBKarki/DFT-Research-AI.git
cd DFT-Research-AI
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

Or double-click `start.bat`: it does the last two steps, installs exactly the tested versions
(`constraints.txt`) and starts the app.

A virtual environment (`.venv`) keeps this project's packages separate from the rest
of your computer. The commands here call its Python directly, so you do not need to
activate it.

## Run

```powershell
.venv\Scripts\python.exe -m streamlit run app.py
```

Your browser opens <http://localhost:8501>. Press `Ctrl+C` in the terminal to stop.

## Online demo

**Home page: <https://dft-research-ai.vercel.app>**

**Try the demo: <https://dft-research-ai.streamlit.app>**

`demo/streamlit_app.py` is a separate version for Streamlit Community Cloud, open to everyone. It
contains only public example files and never uses AI. How to publish it: [docs/ONLINE_DEMO.md](docs/ONLINE_DEMO.md).

## Use

- **Dashboard:** recent projects and development progress.
- **Calculation Overview:** all VASP calculations in `data/calculations` in one table: finished and
  converged or not, energy, lattice constant, method and k-points. Limits: it needs `OUTCAR`, and "OK"
  does not mean that the settings are good enough.
- **AI Research Assistant:** ask about DFT theory, methods and planning. Conversations are
  saved in the local database. Under **Workflows**, several agents work on the same data at the
  same time and the Research Agent combines their reports: explain up to six calculation folders,
  or plan a study from database entries and papers. You see the data and the number of paid
  requests first. Limits: the chat itself cannot open files or search; the Literature Agent sees
  abstracts, not full papers; agents never start calculations; answers must be checked.
- **Literature Search:** search OpenAlex (or Crossref if it is unavailable), save papers and
  download their BibTeX from doi.org. **Deep search** asks 9 paper databases (OpenAlex, Crossref,
  Semantic Scholar, arXiv, Europe PMC, DOAJ, CORE, HAL, Zenodo) and 5 library catalogues (Open
  Library, Internet Archive, and the national libraries of Germany, France and Sweden) at once and
  joins repeated papers. It also links to about 65 search engines and libraries, such as Google,
  Baidu and WorldCat, which do not let programs read their results. Limits: at most 20 results of
  each database, abstracts instead of full papers, and some databases limit requests.
  **Check references** compares a reference list with doi.org and Crossref and shows references that were
  not found, have wrong details or were retracted. Limit: "not found" is not a proof that one is invented.
- **Research Paper Analyzer:** Claude extracts methods and results from a PDF. The app then
  checks that each quotation and value really is on the stated page and marks those it
  cannot confirm. Figures, scanned pages and equations are not read reliably.
- **Materials Database:** search Materials Project, JARVIS-DFT and OQMD by formula, without
  an API key. Materials Project band gaps are not available this way.
- **VASP Workspace:** check a calculation for common problems, and prepare INCAR, KPOINTS and
  POSCAR templates (relaxation, static, DOS, band structure, elastic constants, optics). Copy calculation folders into `data/calculations`, or upload the files.
- **Quantum ESPRESSO Workspace:** check `pw.x` outputs and prepare input templates. The tab **Solving DFT**
  explains the steps of a calculation and has a complete silicon example with known results.
- **Complete setup** (tab in both workspaces): a ZIP with all input files and one `run.sh`, with the
  structure and settings of one of your VASP calculations. Steps: convergence tests (QE), lattice scan of a layer (VASP),
  relaxation, static run, DOS, bands and optics (VASP). `run.sh` stops at the first failed step,
  repeats nothing that is finished and overwrites no output. The app does not start it.
  You need a computer with VASP and your licensed POTCAR files, or with Quantum ESPRESSO 7.1 or
  newer and pseudopotentials. Limits: PBE-like functionals with U, D3 and collinear spin; hybrid
  functionals and, for QE, spin-orbit coupling are refused. `run.sh` was tested with stand-in
  programs, not with real VASP or QE.
- **Several compounds** (tab in the VASP Workspace): relaxes up to 30 compounds with the same settings, for a fair
  comparison. Crystals, layers, wires and molecules can be mixed. `summary.sh` writes a table of the results.
- **Magnetic orders** (tab in the VASP Workspace): finds collinear orders (FM, antiferromagnetic, ferrimagnetic) from
  the symmetry of any structure, and makes a package that compares them in one cell. Limits: at most 12 magnetic
  atoms in the cell; spirals and tilted moments are not included, and the lowest order can be missing.
- **Materials Toolkit:** say or write, for example, *XRD of sodium chloride* or *surface of copper 111*. The app
  finds the crystal in three databases, opens the tool and tells you the result, aloud if you want.
  It shows crystals in 3D, calculates X-ray patterns and distances, compares your measured pattern with
  database entries, builds supercells, vacancies, substitutions, surfaces and interfaces, and prepares VASP
  inputs for up to 50 structures at once. It also finds materials by property, draws phase diagrams of
  two or three elements, searches papers and converts units. One command can have several steps, such as
  *GaN, 2x2x1 supercell, remove one Ga, then XRD*. An AI can also plan the commands; you start each one. Speech uses your browser (Chrome, Edge or Safari).
- **Structure Analysis:** lattice, symmetry, neighbour distances, layer thickness, vacuum, and
  primitive, conventional or supercells, from POSCAR, CONTCAR or CIF.
- **Lattice Scan:** equilibrium lattice constant and stiffness from five or more runs at different
  cell sizes (third-order Birch-Murnaghan fit), for crystals (GPa) and for layers with fixed c (N/m).
  If the shape was relaxed at each size (`ISIF = 4`), the energies are fitted against the volume. Limits: only
  `OUTCAR` files are read. For a crystal that is not cubic and was scanned with a fixed shape, the stiffness is only
  an upper limit of the bulk modulus.
- **VESTA Visualization:** export structures and spin densities for the VESTA program.
- **Hubbard U:** prepare and read linear-response calculations of U: supercell runs with `LDAUTYPE = 3` in
  VASP, or `pw.x` and `hp.x` in Quantum ESPRESSO. Gives U with the uncertainty of the fit, the INCAR lines and
  the `HUBBARD` card in the form of Dudarev (U − J), the energy and shift of each orbital, and a list of what
  else a DFT + U study needs. Limits: only the response of the atom itself is used in VASP, J is not
  calculated, and hybrid, meta-GGA and spin-orbit runs are refused.
- **Property pages:** put each calculation in its own folder in `data/calculations`, or upload
  its files. Plots can be saved as PNG, PDF, SVG and CSV, and results as JSON with the settings
  and a checksum of every input file.

  | Page | Needs | Gives |
  | --- | --- | --- |
  | Electronic | `vasprun.xml`, or `EIGENVAL` and `DOSCAR` with `OUTCAR` and `POSCAR`; `KPOINTS` for point names; or from Quantum ESPRESSO `data-file-schema.xml`, `*.dos` and `*.pdos_atm#*` | Band structure, gap, DOS, PDOS |
  | Magnetic | `OUTCAR` (with `LORBIT = 11`) | Moments, comparison of configurations |
  | Mechanical | `OUTCAR` (`IBRION = 6`, `ISIF = 3`) or a typed matrix | Moduli, stability |
  | Dynamical | `band.yaml`, `total_dos.dat` from phonopy | Phonon bands, DOS, stability |
  | Optical | `vasprun.xml` (`LOPTICS = .TRUE.`) | Dielectric function and spectra |
  | Transport | `.condtens` or `.trace` from BoltzTraP or BoltzTraP2 | σ, S, κₑ, 2D mobility |

  For layers, elastic constants are given in N/m, and absorbance and 2D polarizability do not
  depend on the vacuum. The DOS must come from a static run: VASP divides the DOS of a relaxation by
  `NSW`, and the app refuses it. Limits: spectra of metals lack the free-electron (Drude) part; the
  relaxation time in transport is your assumption; orbital-projected bands and band structures
  split over several folders are not supported; from Quantum ESPRESSO, only structure, moment, bands and DOS are read.
- **Energy pages:** energies come from `OUTCAR` files in `data/calculations`, or can be typed.
  Runs with different ENCUT, functional, POTCAR, U, J, charge or van der Waals settings are reported,
  because their energies must not be combined. Different smearing, `PREC` or `LASPH` gives a warning.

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
- **Research Resources:** the top 15 books for DFT with a reading order and five original papers, more
  books on electronic structure, quantum physics, general physics and mathematics (free ones are marked,
  the others open the publisher's page or a Google Books search), and links to VASP,
  VESTA, paper search and materials databases. Under **My book PDFs**, upload your own books and
  find the pages that help to understand a result you added to Material Comparison. The search
  works without AI; Claude can then explain the result and cite the pages. Limits: it finds words,
  not meanings; scanned books are not read, and equations not reliably.
- **DFT Software Center:** 20 DFT packages with documentation, access terms, properties,
  installation, file formats and what is installed. Check outputs and prepare templates of ABINIT,
  GPAW, CP2K and WIEN2k. Limits: these results cannot be used on the property and energy pages,
  which read VASP files; band structures and DOS of these programs are not plotted; the GPAW
  reader follows its source code and was not tested with a real output.
- **Settings:** choose free or paid AI, test the connection, download a backup of everything except
  the calculations, and see where your data is stored.
- **Light/dark theme:** use the menu at the top right, under Settings.

## AI: free or paid

Set up one or both under **Settings**, and switch between them there or at any place that offers
AI answers. Everything outside the AI answers works without either.

- **Free, on this computer:** install [Ollama](https://ollama.com/download), then press **Download
  model** in Settings (`qwen3:4b`, 2.5 GB). No key, and your data stays on the computer. Limits:
  the model is small, so it makes more mistakes than Claude; an answer can take minutes on a
  laptop; long papers and large data are refused. `OLLAMA_MODEL` in `.env` selects another model.
- **Paid, Claude API:** better answers and long texts, see below.

### Claude API key

Create a key in the [Claude Console](https://platform.claude.com/). API use is billed there
per token, separately from a Claude subscription. Paste the key under **Settings** and press
**Save key**. The app writes it to the file `.env` and tests the connection. Git ignores this file.
Never share it or commit it.

**Privacy with Claude:** each question is sent to Anthropic together with the earlier messages of that
conversation. The default model, Claude Opus 5.6, requires 30-day data retention. The
paper analyzer sends the full text of the paper, so check that you may share unpublished
manuscripts. Scientific Writing sends the selected results, papers' titles and extracted
content, and your notes; you can view the data first. Projects are not sent. Uploaded books stay on
your computer; if you press Ask below a book search, the pages found and chosen results are sent.
The VASP, structure and similar pages send nothing until you press Ask; you can view the data
first. Below each answer, the app lists numbers that are not in the data that were sent, or only with the opposite sign. A workflow
sends the shown data to several agents, and their reports to the Research Agent. POTCAR contents are never read beyond the potential's name, functional and cutoff. Search words go to the literature and materials services. Do not enter confidential data you may not share.

To use another Claude model, set `CLAUDE_MODEL` in `.env`.

## Test

```powershell
.venv\Scripts\python.exe -m pytest
```

The tests can also run at the same time in several windows, one file each, because every test has
its own database.

## Project layout

| Path | Purpose |
| --- | --- |
| `app.py`, `start.bat` | Starts the app |
| `docs/USER_GUIDE.md` | Typical work, backup, safety and problems |
| `demo/`, `ui/demo.py` | Online demo: example files and separate visitors |
| `website/` | Home page of the project |
| `ui/sidebar.py` | Sidebar sections and pages |
| `ui/dashboard.py`, `ui/pages/` | Working pages |
| `ui/components.py`, `ui/plots.py`, `ui/energy_inputs.py` | Parts shared by several pages, and plots |
| `core/config.py` | Settings and logging |
| `core/agent_manager.py` | Phases, the agent catalogue and loading of agents |
| `core/llm.py` | Connection to AI providers (Claude) |
| `core/ollama.py` | Free AI on this computer |
| `core/workflow_manager.py`, `core/workflows.py` | Agents working together, and what each receives |
| `agents/` | Working agents |
| `tools/` | Search, file reading, checks and calculations, without AI |
| `core/resources.py`, `core/search_engines.py`, `core/software_registry.py` | Books, websites, search engines and DFT packages |
| `database/` | SQLite storage of projects, conversations, papers, books, saved results and workflow results, and the backup |
| `data/`, `outputs/` | Your papers, calculations and results (ignored by Git) |
| `tests/` | Automated tests |

The project contains no empty modules that look functional. The workflows are plain Python:
LangGraph was considered, but independent agents followed by one summary do not need it. Tests use a simulated Claude server and cost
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
   (**done**)

Possible next steps: use results of the other programs on the property pages, and submit and
monitor jobs on a cluster, with approval for each job.

## Principles

- Numbers come from tested Python code and real data, never from the language model.
- Citations and database records are never invented. Missing data is not shown as zero.
- POTCAR files are licensed by VASP. This project never generates or shares them.
- Uploaded files are never executed.
- Calculations are never started, stopped, overwritten or deleted without approval.
- Large calculations run on Linux workstations or HPC servers, not on the laptop.

## Licence and citation

MIT, see [LICENSE](LICENSE). Citation: [CITATION.cff](CITATION.cff). Reports and changes:
[CONTRIBUTING.md](CONTRIBUTING.md). The example files keep their own licences
([sources](demo/examples/SOURCES.md)). Data from OQMD, Materials Project, JARVIS and the literature
services belong to their providers: cite them.

This is an independent project. It is not affiliated with or approved by VASP Software GmbH or the
developers of the other programs named here. VASP and its POTCAR files need your own licence.
