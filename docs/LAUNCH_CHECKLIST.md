# Launch checklist, version 1.0.0 (29 December 2026)

What was really checked before this version was published, and what was not. **Decision: go** for a free
public demo with example files and AI switched off, and for the source code under the MIT licence. This is
**not** a statement that every result is right: check your results before you publish them.

## Checked

| Area | Check | Result |
| --- | --- | --- |
| Tests | All automatic tests | 390 passed, also in a new installation on GitHub |
| Formulas | Compared with primary sources (elasticity, optics, transport, phonons, equation of state, energies) | No wrong formula or unit found |
| Reference values | Equation of state of Si, Al and Fe (Delta project), stiffness of Sc2N, Sc4N3 and Sc2C (C2DB) are given back by the analysis | Within 0.1 % (bulk) and 1 % (layers) |
| Verdicts | Synthetic files for which the right answer is known | Errors found and corrected, see below |
| Real files | 29 finished VASP runs of a research project, and the example files | Read without a crash; one error found and corrected |
| Missing data | A missing value is shown as missing, never as zero | Passed |
| Traceability | Result files hold settings, a checksum of each input file and the app version | Passed |
| Security | Known vulnerabilities in the packages of the demo (`pip-audit`) | None in the direct packages; five open reports in indirect ones (four orjson, one Pillow) without a corrected version. Charts no longer use orjson, and the app does not use the affected Pillow function. Use of orjson inside pymatgen was not fully examined |
| Security | Secrets, POTCAR files and private data in the repository and its history | None found |
| Security | Harmful XML files | Refused by the parser |
| Privacy | Notice in the demo; data of a visitor is separate and temporary | Passed |
| Licences | Licences of all packages; the one AGPL package was replaced | Compatible with MIT |
| Services | Request limits of arXiv and Crossref, credits of the data providers | Followed |
| Accessibility | Contrast of texts | At least 5.8 : 1 (passed) |
| Accessibility | Plot colours, light and dark: contrast, and every pair as red-green colour-blind readers see it | At least 3 : 1, and all pairs distinct (corrected after version 1.0.0) |
| Way back | `git revert` and a push restore the earlier demo | Documented, not rehearsed |

## Corrected in this version

- A stable crystal was called unstable if the phonon mesh contains Γ.
- A semiconductor was called a metal if VASP placed the Fermi energy at a band edge.
- The DOS of a relaxation was accepted although VASP divides it by `NSW`.
- "The same settings" was reported although J, charge, screening or van der Waals settings differ.
- A complete setup copied from a run with spin-orbit coupling lost its magnetic moments, and one from a
  vdW-DF run lost parameters of the functional.
- The gap of hybrid runs ignored the regular k-points.
- The absorbance of strongly absorbing layers was too high.
- A slab without dipole correction could pass as having a flat vacuum level.
- The stiffness of crystals that are not cubic was called bulk modulus.
- Structure Analysis stopped with an error in new installations and in the online demo.

After version 1.0.0, the preparation of Quantum ESPRESSO files was compared with the manual and the source
of `pw.x`, `dos.x` and `projwfc.x` (29 December 2026). Corrected:

- A failed relaxation was called converged, because `pw.x` also prints "End of BFGS" after a failure.
- The template for a spin-polarized material that is not a metal was refused by `pw.x`.
- The template started with zero moments, which gives no magnetism.
- DFT-D3 had three-body terms, which VASP does not have.
- A layer thicker than its vacuum, or not in the xy plane, was accepted, although the 2D cut-off is then wrong.
- Settings of the VASP run that are not copied (hybrid, charge and others) were left out without a word.

## Not checked, or known limits

- **No comparison of complete VASP or Quantum ESPRESSO runs with published results.** The reference
  tests check the analysis, not a calculation. `run.sh` was tested with stand-in programs only.
- The prepared Quantum ESPRESSO files were compared with the manual and the source, but never run with the
  real program.
- There is no accepted Hubbard U for Sc in MXenes. Papers often use 3 eV. Show results for several values.
- **AI answers can be wrong.** On six basic questions the free model `qwen3:4b` was right twice, wrong three
  times and once gave no answer. With checked facts, which the app now adds, all six main statements were
  right. The facts cover these questions, so this is not an independent test, and other questions can still
  go wrong. The goal of less than 1 % wrong statements is **not** met. AI stays off in the public demo.
- The check of numbers in AI answers compares values and signs, not their meaning. A missing minus sign is
  not reported if the sentence has a word such as "below" or "lower".
- Tests with a screen reader were not done. The rare blue-yellow colour blindness was not a condition for the
  plot colours. A plot with more than eight lines repeats colours; names and the CSV file still tell them apart.
- Nobody watches the demo around the clock. Problems are reported as
  [issues](https://github.com/PremBKarki/DFT-Research-AI/issues).

## Does not apply

Benchmarks of molecules and machine-learning models (GMTKN55, W4-11, S22, QM9, OC20, MatBench), training data
and model theft (the app trains no model), user accounts and payments (there are none), and ISO 27001
certification.
