"""Books and websites shown on the Research Resources page (reviewed December 2026)."""

from urllib.parse import urlencode

# Section -> (name, address, purpose)
WEBSITES = {
    "VASP and structure tools": [
        ("VASP", "https://www.vasp.at/", "Official website and licensing"),
        ("VASP Wiki", "https://vasp.at/wiki/", "Manual, INCAR tags and tutorials"),
        ("VESTA", "https://jp-minerals.org/vesta/en/", "View crystal structures and charge densities"),
        ("VASPKIT", "https://vaspkit.com/", "Prepare VASP inputs and process outputs"),
        ("pymatgen", "https://pymatgen.org/", "Python library for materials analysis"),
        ("ASE", "https://ase-lib.org/", "Python library for atomistic simulations"),
        ("Phonopy", "https://phonopy.github.io/phonopy/", "Phonon calculations"),
        ("Wannier90", "https://wannier.org/", "Wannier functions"),
        ("Bilbao Crystallographic Server", "https://cryst.ehu.es/", "Space groups and symmetry"),
    ],
    "Finding papers": [
        ("Consensus", "https://consensus.app/", "AI search over research papers"),
        ("Google Scholar", "https://scholar.google.com/", "Broad literature and citation search"),
        ("Semantic Scholar", "https://www.semanticscholar.org/", "Paper search with related work"),
        ("OpenAlex", "https://openalex.org/", "Open catalogue of research papers"),
        ("arXiv: Materials Science", "https://arxiv.org/list/cond-mat.mtrl-sci/recent", "Latest preprints"),
    ],
    "Materials databases": [
        ("Materials Project", "https://materialsproject.org/", "Calculated structures and properties"),
        ("AFLOW", "https://aflow.org/", "Calculated materials properties"),
        ("C2DB", "https://c2db.fysik.dtu.dk/", "Calculated properties of 2D materials"),
        ("JARVIS", "https://jarvis.nist.gov/", "NIST materials data and tools"),
        ("OQMD", "https://oqmd.org/", "Calculated formation energies and stability"),
        ("NOMAD", "https://nomad-lab.eu/", "Shared calculation data"),
        ("Crystallography Open Database", "https://www.crystallography.net/cod/", "Experimental crystal structures (CIF)"),
    ],
}

# Subject -> (title, author, purpose, address). The address leads to a copy that the author or
# publisher offers free of charge. Without one, the page links to a Google Books search.
BOOKS = {
    "Density functional theory": [
        ("The ABC of DFT", "K. Burke and friends", "Theory of DFT, unfinished draft for personal use",
         "https://dft.uci.edu/learnDFT.php"),
        ("Density Functional Theory: A Practical Introduction", "D. Sholl, J. Steckel",
         "First book for people who run calculations", ""),
        ("Materials Modelling using Density Functional Theory", "F. Giustino",
         "From theory to material properties", ""),
        ("A Chemist's Guide to Density Functional Theory", "W. Koch, M. Holthausen",
         "Functionals and their accuracy", ""),
        ("Density-Functional Theory of Atoms and Molecules", "R. Parr, W. Yang",
         "Classic book on the formal theory", ""),
        ("Density Functional Theory: An Advanced Course", "E. Engel, R. Dreizler",
         "Advanced theory and functionals", ""),
    ],
    "Electronic structure and solids": [
        ("Solid State Physics", "D. Tong", "Lecture notes: bands, Fermi surfaces, phonons",
         "https://davidtong.org/teaching/solid-state-physics/"),
        ("Autumn School on Correlated Electrons", "Forschungszentrum Jülich",
         "Lecture books: DFT+U, DMFT, magnetism", "https://www.cond-mat.de/events/correl.html"),
        ("Electronic Structure: Basic Theory and Practical Methods", "R. Martin",
         "Standard reference for methods", ""),
        ("Interacting Electrons", "R. Martin, L. Reining, D. Ceperley",
         "Beyond DFT: GW, DMFT, quantum Monte Carlo", ""),
        ("Electronic Structure Calculations for Solids and Molecules", "J. Kohanoff",
         "Theory and computational methods", ""),
        ("Solid State Physics", "N. Ashcroft, N. Mermin", "Classic textbook", ""),
        ("Introduction to Solid State Physics", "C. Kittel", "Introductory textbook", ""),
    ],
    "Quantum physics": [
        ("Quantum Mechanics", "D. Tong", "Lecture notes, first course",
         "https://davidtong.org/teaching/quantum-mechanics/"),
        ("Topics in Quantum Mechanics", "D. Tong", "Lecture notes, second course",
         "https://davidtong.org/teaching/topics-in-quantum-mechanics/"),
        ("Quantum Physics I", "MIT OpenCourseWare", "Course with notes, problems and videos",
         "https://ocw.mit.edu/courses/8-04-quantum-physics-i-spring-2016/"),
        ("Quantum Mechanics", "R. Fitzpatrick", "Graduate course notes",
         "https://farside.ph.utexas.edu/teaching/qm/qm.html"),
        ("Introduction to Quantum Mechanics", "D. Griffiths, D. Schroeter",
         "Common first textbook", ""),
        ("Modern Quantum Mechanics", "J. J. Sakurai, J. Napolitano", "Graduate textbook", ""),
        ("Principles of Quantum Mechanics", "R. Shankar",
         "Detailed, with the mathematics it needs", ""),
    ],
    "Principles of physics": [
        ("University Physics, Volume 1", "OpenStax", "Mechanics, waves and sound",
         "https://openstax.org/details/books/university-physics-volume-1"),
        ("University Physics, Volume 2", "OpenStax", "Thermodynamics, electricity and magnetism",
         "https://openstax.org/details/books/university-physics-volume-2"),
        ("University Physics, Volume 3", "OpenStax", "Optics and modern physics",
         "https://openstax.org/details/books/university-physics-volume-3"),
        ("The Feynman Lectures on Physics", "R. Feynman, R. Leighton, M. Sands",
         "All three volumes, to read online", "https://www.feynmanlectures.caltech.edu/"),
        ("Statistical Physics", "D. Tong", "Lecture notes: ensembles, Fermi and Bose gases",
         "https://davidtong.org/teaching/statistical-physics/"),
        ("Principles of Physics", "D. Halliday, R. Resnick, J. Walker",
         "General physics with many problems", ""),
    ],
    "Mathematics": [
        ("Calculus, Volume 1", "OpenStax", "Derivatives and integrals",
         "https://openstax.org/details/books/calculus-volume-1"),
        ("Calculus, Volume 3", "OpenStax", "Several variables and vector calculus",
         "https://openstax.org/details/books/calculus-volume-3"),
        ("Linear Algebra", "J. Hefferon", "Matrices, vector spaces and eigenvalues",
         "https://hefferon.net/linearalgebra/"),
        ("Notes on Diffy Qs", "J. Lebl", "Differential equations and Fourier series",
         "https://www.jirka.org/diffyqs/"),
        ("Vector Calculus", "D. Tong", "Lecture notes: grad, div, curl and tensors",
         "https://davidtong.org/teaching/vector-calculus/"),
        ("Mathematical Methods in the Physical Sciences", "M. Boas",
         "Mathematics for physics students", ""),
        ("Mathematical Methods for Physicists", "G. Arfken, H. Weber, F. Harris",
         "Graduate reference", ""),
    ],
}


def google_books(words: str) -> str:
    """Return the address of a Google Books search."""
    return "https://www.google.com/search?" + urlencode({"tbm": "bks", "q": words})
