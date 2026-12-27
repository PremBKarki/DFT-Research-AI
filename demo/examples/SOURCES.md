# Where the example files come from

These are public test files of other programs, unchanged except for file names and compression.
They show how the app works. **They are not research results or reference values**: some use very
low settings, for example a cutoff of 100 eV.

| Folder | Original file | Licence |
| --- | --- | --- |
| `Si_static` | pymatgen-core, `test-files/io/vasp/fixtures/static_silicon` | MIT |
| `Si_bands` | pymatgen-core, `outputs/vasprun_Si_bands.xml.gz`, `inputs/KPOINTS_Si_bands` | MIT |
| `Fe_static` | pymatgen-core, `test-files/io/vasp/fixtures/fe_monomer` | MIT |
| `Al_static` | pymatgen-core, `outputs/OUTCAR.Al` | MIT |
| `Li6Bi2O7_optics` | pymatgen-core, `outputs/vasprun.dielectric_6.0.8.xml.gz` | MIT |
| `Al_phonons` | phonopy, `example/Al-ABACUS/abacus-pw/band.yaml` | BSD 3-Clause |
| `Cu_thermal` | phonopy, `example/Cu-QHA/thermal_properties.yaml-05` | BSD 3-Clause |

Sources: <https://github.com/materialsproject/pymatgen-core> and
<https://github.com/phonopy/phonopy>. The licence texts are in the folder `licenses`. No POTCAR
file is included.
