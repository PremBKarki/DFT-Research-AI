# User guide

This guide shows typical work from start to finish. The [README](../README.md) lists what each
page needs and its limits.

## Start and stop

Double-click `start.bat` in the project folder. The first start creates `.venv` and installs the
packages. It needs the internet and can take 10 minutes or more: let it finish, and do not start it
twice. Later starts take seconds. The app
opens at <http://localhost:8501>. Close the black window to stop it.

If Windows shows a SmartScreen warning, choose **More info**, then **Run anyway**, or use the
commands in the README.

## Where to put your files

```text
data/calculations/
    Sc4N3_relax/      OUTCAR  CONTCAR  KPOINTS
    Sc4N3_bands/      vasprun.xml  KPOINTS
    Sc4N3_phonons/    band.yaml  total_dos.dat
    Sc_bulk/          OUTCAR
```

Without `vasprun.xml`, bands and DOS are read from `EIGENVAL`, `DOSCAR`, `OUTCAR`, `POSCAR` and `KPOINTS`
of the same run. Optical properties always need `vasprun.xml`.

One folder per calculation, with the original file names. Copy the files: the app reads them and
never changes them. Every page with **Folder** lists these folders after a reload. Small files can
also be uploaded.

## Prepare and run a complete calculation

1. Open **VASP Workspace** or **Quantum ESPRESSO Workspace**, tab **Complete setup**.
2. Choose a VASP calculation, or upload a POSCAR, and press **Read settings**.
3. Check every value, then press **Download package (ZIP)**.
4. Unzip it on the computer that has the program and read `README.txt`.
   - VASP: set `VASP` and `POTCAR_DIR` at the top of `run.sh`. It joins your own licensed potentials.
   - Quantum ESPRESSO: put the pseudopotentials into `pseudo` and set `ecutwfc` and `ecutrho`.
     With the step **Convergence tests**, `run.sh` first tests `ecutwfc` and the k-points one at a time. It
     stops before the other steps if your values differ by more than 1 meV per atom from the highest test.
     To see the curves, paste `00_converge/cutoff.dat` into **Convergence Analysis > Typed values**. The file
     has eV; choose *ecutwfc (Ry)* as the setting. `degauss` of a metal is not tested.
   - New to Quantum ESPRESSO? Start with the silicon package in the tab **Solving DFT** and compare your
     results with the table there.
5. Start it: `bash run.sh`, `sbatch run.sh` or `qsub run.sh`. If it stops, read the message, solve the
   problem and start it again.
6. Copy the finished folder into `data/calculations`. Leave out `POTCAR`, `CHGCAR`, `tmp` and `pseudo`.
7. Open **Electronic Properties**, **Material Comparison**, or **AI Research Assistant > Workflows >
   Explain calculations**. They read results of both programs. For the bands of a metal, type the Fermi
   energy of the static run (VASP `03_static`, QE `02_scf`).

Do not combine total energies of VASP and Quantum ESPRESSO. A U value of one program is only a starting
point for the other.

## Compare several compounds or magnetic orders

Both tabs are in the **VASP Workspace** and work for any compound.

**Several compounds**

1. Choose at least two calculations, or upload one POSCAR or CIF file for each compound.
2. Check ENCUT, the k-point spacing, the potentials and U. They are the same for all compounds.
3. Download the package, set `VASP` and `POTCAR_DIR` in the first `run.sh`, and start `bash run.sh`.
4. `bash summary.sh` writes a table with lattice constants, volume, energy, moment and pressure.

A layer needs its vacuum along c: it gets a lattice scan. With vacuum along other axes (wire, molecule), only the
atoms are relaxed.

**Magnetic orders**

1. Relax the structure first. Choose it and press **Read settings**.
2. Give each magnetic element a starting moment, and 0 to all others.
3. Choose how often the cell is repeated. A larger cell allows more orders, but costs more time.
4. Look at the list of orders. If a warning says that some were left out, raise the largest number.
5. Download the package and start `bash run.sh`. In the table, use only orders with the state `kept`.

## Calculate and use a Hubbard U

U is not a constant of the element: it depends on the material, the program and its potentials.

1. Relax the structure without U and copy the run into `data/calculations`.
2. Open **Hubbard U**, tab **Prepare the calculation**. Choose the program and press **Read settings**.
   - VASP: choose the atom, the supercell and the potentials α. The package has one run without a potential
     and two for each α. In `POTCAR` the potential of this element appears twice; `run.sh` does this.
   - Quantum ESPRESSO 7.1 or newer: choose the elements and the q-point grid. `run.sh` starts `pw.x`, then
     `hp.x`. For a magnetic insulator it makes a second `pw.x` run with fixed occupations, as `hp.x` needs.
3. Check the starting moments, download the package and start `bash run.sh` on the other computer.
4. Copy the finished folder into `data/calculations` and open the tab **Read U**. Read the warnings first.
5. Repeat with a larger supercell (VASP) or more q-points (Quantum ESPRESSO) until U stays the same.
6. Tab **Use U (Dudarev)**: type the elements and U. Copy the lines into `INCAR` or `pw.in`. Leave J at 0 for
   a U from linear response, because it is already the effective value.
7. Relax the structure again with this U. Use the same U in all runs whose energies you compare.

The tab **What else is needed** lists the other steps for both programs. The app does not start VASP or
Quantum ESPRESSO.

## From calculations to a manuscript

1. **Calculation Overview:** see which runs did not finish or converge. **VASP Workspace:** check
   each important run. Repeat runs with a red message before you go on.
2. **Lattice Scan:** find the equilibrium lattice constant from runs at several sizes.
3. **Convergence Analysis:** confirm ENCUT and the k-point grid.
4. **Property and energy pages:** analyze the runs. Press **Add to Material Comparison** for each
   result that you want to keep.
5. **Material Comparison:** add database and literature values, read the warnings, and export
   tables and plots.
6. **Literature Search:** save the papers you want to cite.
7. **Scientific Writing:** choose materials and papers, write or draft the sections, read every
   sentence, and export.

## Materials Toolkit

Press **Speak** and say what you need, or write it and press **Go**. You can also choose a tool and fill in
its fields by hand. Turn on **Read answers aloud** to hear the result.

| Example | Result |
| --- | --- |
| `Sc2C` | Values of three databases |
| `2x2x1 supercell of silicon` | 3D view of a cell of any size; POSCAR and CIF |
| `XRD of sodium chloride` | Powder pattern and list of peaks |
| `match my XRD of TiO2` | Compares your measured pattern with all entries of the formula |
| `distances in Si` | Radial distribution g(r) and number of neighbours |
| `oxygen vacancy in TiO2`, `replace O with N in TiO2` | One supercell for each kind of site |
| `surface of copper 111` | One slab for each termination |
| `interface of GaN (001) and AlN (001)` | Film on a substrate in the smallest common cell, with the strain |
| `VASP inputs for ScN` | INCAR, KPOINTS and POSCAR; add more files for many materials at once |
| `stiffest material with Si and O`, `materials with Ga and N and band gap above 1` | Table from JARVIS-DFT |
| `materials with band gap above 9` | All of OQMD; without elements, this works for band gap, formation energy and hull distance |
| `compare band gaps of BN, AlN, GaN and InN` | One value for each material, all from JARVIS-DFT |
| `XRD of JVASP-1002` | Any tool with exactly this entry of JARVIS-DFT |
| `highest bulk modulus with Si without O` | Leaves out elements |
| `highest MBJ band gap with Ga and N` | The same with band gaps of the functional MBJ, usually closer to experiment |
| `phase diagram of nickel and aluminum`, `phase diagram of Ti, Al and N` | Stable compounds of two or three elements (Materials Project) |
| `GaN, 2x2x1 supercell, remove one Ga, then XRD` | Several steps: each one uses the result of the step before |
| `papers about ScN monolayers` | Papers with links |
| `convert 5 eV to kJ/mol` | Energy, length, pressure, surface energy and force |

- The app looks for fixed words, names and formulas. It is not an AI and needs no key.
- Speech needs Chrome, Edge or Safari and permission for the microphone. The app receives only the text. The
  browser can send the sound to a service of Google, Microsoft or Apple. Writing avoids this.
- Your words are shown above the answer. Check them, because a formula can be misheard. You can spell it
  ("S C 2 C") or say the name of a common compound. A name with several meanings, such as iron oxide, is refused.
- Every answer about a crystal starts with its formula and entry. If you do not name the atom to replace, the
  app starts with the one most like the new atom in electronegativity and tells you.
- Planes have one digit for each index. For hexagonal crystals, four indices such as (10-10) also work; the
  third is dropped, so the answer says 1 0 0. An unclear plane is refused.
- Several steps: supercell, remove or replace one atom, surface, XRD, distances and VASP inputs, at most 8. A step
  that the app does not understand is refused, never left out. If you write no "then", the app puts the supercell
  before the defect and shows the order. If a step fails, the next ones are not done.
- **Find materials** with elements needs the official JARVIS file (48 MB from figshare). Press the button there once.
  Without the file, as in the online demo, only compounds with exactly the named elements are found: for Si, not SiC.
  The hull distances in the file are wrong, so the app asks the online service for those of the ten best results.
- The databases have no hardness. The app says so and suggests a command with bulk modulus, which is not the same.
- Not every entry has an MBJ band gap. A missing value stays missing.
- **Let the AI plan it** turns a goal in your own words into commands. The AI starts nothing and calculates nothing:
  the app checks each command, marks what the AI chose itself, and you press **Run**. If a part of your goal,
  such as VASP inputs, is missing in the plan, the app asks the AI once more and then tells you. If the AI
  forgets the oxygen of an "oxide", or takes ordinary band gaps although you asked for a good functional, the app
  corrects the command and says so. It uses bulk modulus for hardness, which the databases do not have. In our tests with the
  free AI, about 1 of 6 plans was still wrong or incomplete, so compare the plan with your goal. Not in the online demo.
- Check which database entry is chosen. A formula can have several phases.
- XRD intensities have no heat vibration or preferred orientation. Compare the angles first.
- The match of a measured pattern is a first look, not a Rietveld refinement. The file needs two columns, 2θ
  and intensity.
- Slabs, interfaces and defects are unrelaxed starting structures. Test the size of the cell, and for
  interfaces several distances and sideways positions.
- The property search reads at most 200 entries and tells you if there are more.
- Bulk modulus and most other properties need at least one element, because no database here can search them in all
  its materials. For band gaps without elements, only entries up to 0.1 eV/atom above the hull are searched.
- A comparison shows the bulk entry closest to the hull for each formula, with its space group. This can be another
  phase than the usual one: in JARVIS-DFT, rock salt is not the lowest phase of MgO. To choose another phase, use its JARVIS ID.
- Band structures, optimisation and predictions are refused with a message; the app does not calculate them.
- The app has no machine-learning predictions and no analysis of microscope images.

## Check references

Open **Literature Search**, tab **Check references**, and paste a reference list or BibTeX, for example from a text
that an AI wrote. The app compares each reference with doi.org and Crossref, without an AI. At most 30 at once;
each takes about 10 seconds or more.

| Result | Meaning |
| --- | --- |
| Found | The publication exists and the details fit. Retracted papers are marked |
| Differences | The publication exists, but the title, first author, year, volume or page differs, or the DOI is wrong |
| Not found | No record fits. Look by hand: Crossref misses many books, theses and older papers |
| Not checked | A service did not answer. Try again later |

"Found" does not mean that the paper supports your statement. Open it and read it.

## Work with several agents

Open **AI Research Assistant** and choose **Workflows**.

- **Explain calculations** reads up to six folders. The app suggests an agent for each kind of
  result it finds, for example VASP, Structure, Electronic and Phonon. You can remove some.
- **Plan a study** searches three databases and the literature for a material. The Material
  Comparison, Literature and DFT Software agents report, and the Research Agent writes a plan.
- **Earlier results** shows everything that was saved.

In **Scientific Writing**, one button drafts all empty sections at the same time. Drafts wait until
you accept or discard them.

Before anything is sent, the page shows the data, the agents and the number of paid requests.
Finished reports are saved even if you leave the page early.

### How far to trust the answers

| The app checks | The app cannot check |
| --- | --- |
| Numbers that are not in the data (listed below the answer) | Whether a number is used for the right thing |
| Numbers that the data have only with the opposite sign | Whether "higher" or "lower" is the right word |
| Citations that are not in the list of papers | Whether a paper really supports the sentence |
| Quotations and values from PDFs against the page | Explanations and conclusions in words |

A number without a warning only means that the data contain such a number.

## ABINIT, GPAW, CP2K and WIEN2k

In **DFT Software Center**, use **Check an output** and **Prepare input**. The app does not run
these programs. They need Linux (or WSL), and WIEN2k needs a licence.

| Program | File to check | Template |
| --- | --- | --- |
| ABINIT | Main output, `.abo` or `.out` | `.abi` file |
| CP2K | Output, `.out` | `.inp` file |
| GPAW | Text file given by `txt=` | Python script, which the app never runs |
| WIEN2k | `case.scf` | List of commands, and a CIF file for `cif2struct` |

- Total energies of different programs cannot be compared.
- GPAW energies are relative to isolated atoms.
- WIEN2k's `case.scf` does not state convergence. The app compares the last three iterations;
  `case.dayfile` decides.
- The GPAW reader follows GPAW's source code and was not tested with an output of a real run.
  Compare the first results with your file.

## Back up and move

Git does **not** save your data. Back it up regularly, for example every week:

1. **Settings > Backup > Download backup (ZIP)** saves projects, conversations, results, manuscripts,
   papers, books and prepared jobs. Move the file to another disk.
2. Copy the folder `data/calculations` yourself. It is not in the ZIP because it can be very large.
3. The ZIP does not contain `.env` with your API keys. On a new computer, enter the key again.

To restore, or to move to a new computer: install the app, but do not start it (or stop it). Unzip
the backup into the `data` folder and copy `calculations` back there. This **replaces** the database
that is in the folder, so rename an existing `dft_research.db` first. Then start `start.bat`.

## Update

```powershell
git pull
```

Then use `start.bat`. It installs packages again if the list has changed.

## Safety

- The app has no login. It accepts connections only from your own computer. Do not change
  `address` in `.streamlit/config.toml` to share it in a network: everyone there could read your
  data and spend your API credit.
  To show the app to others, use the [online demo](ONLINE_DEMO.md).
- Keep the key only in `.env`. If it was ever shown to someone, delete it in the Claude Console and
  create a new one.
- Set a monthly spending limit in the Claude Console.

## If something goes wrong

| Problem | What to do |
| --- | --- |
| Python was not found | Install Python 3.13 from python.org, then use `start.bat` again |
| Installation failed | Check the internet connection. If it continues, delete `.venv` and start again |
| Port 8501 is in use | The app is already open, or starts at 8502: read the address in the window |
| A folder is not listed | It needs one of the named files. Reload the page |
| "Too many requests" | Wait a minute, or choose fewer agents |
| "Credit balance is too low" | Add credit in the Claude Console |
| Any other error | Read the last lines of `logs/app.log` |
