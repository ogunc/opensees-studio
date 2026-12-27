"""Where the references of the Verification Manual come from.

A :class:`Citation` says which publication, which example or equation and which
page, and how that was confirmed. What nobody has compared with the publication
stays with ``checked`` empty and the manual says so: never fill in a number or a
page from memory. Cite numbers and pages only; no text or figure of a book enters
the repository.
"""

from __future__ import annotations

from dataclasses import dataclass

#: ``Citation.checked`` when the item, the page and the values were read there.
READ = "read in the publication"
#: The item and the page were found there, but not the formula (it is a drawing).
PLACE_ONLY = "place only"


@dataclass(frozen=True)
class Citation:
    """One place in one publication."""

    work: str
    """Author, title, edition, publisher and year."""
    item: str = ""
    """Example, problem, equation, table or section."""
    page: str = ""
    checked: str = ""
    """How the citation was confirmed; empty when it was not."""

    @property
    def place(self) -> str:
        """The publication, the item and the page, in Markdown."""
        page = f"p. {self.page}" if self.page else ""
        return ", ".join(part for part in (self.work, self.item, page) if part)

    @property
    def text(self) -> str:
        """The citation as the manual prints it, with how it was confirmed."""
        place = self.place
        if not self.checked:
            return f"{place}. ⚠️ *Not compared with the publication yet.*"
        if self.checked == READ:
            return f"{place}. *Read in the publication.*"
        if self.checked == PLACE_ONLY:
            return f"{place}. *Found in the publication; the formula itself was not compared.*"
        return f"{place}. *Confirmed through: {self.checked}.*"


AWC_DA6 = (
    "American Wood Council, *Beam Design Formulas with Shear and Moment Diagrams*, "
    "Design Aid No. 6, 2007"
)
TIMOSHENKO_I = (
    "S. Timoshenko, *Strength of Materials, Part I: Elementary Theory and Problems*, "
    "3rd ed., Van Nostrand, 1955"
)
TIMOSHENKO_II = (
    "S. Timoshenko, *Strength of Materials, Part II: Advanced Theory and Problems*, "
    "3rd ed., Van Nostrand, 1956"
)
TIMOSHENKO_PLATES = (
    "S. Timoshenko and S. Woinowsky-Krieger, *Theory of Plates and Shells*, 2nd ed., "
    "McGraw-Hill, 1959"
)
CRANDALL_DAHL = (
    "S. H. Crandall and N. C. Dahl, *An Introduction to the Mechanics of Solids*, McGraw-Hill, 1959"
)
MACNEAL_HARDER = (
    "R. H. MacNeal and R. L. Harder, *A proposed standard set of problems to test finite "
    "element accuracy*, Finite Elements in Analysis and Design 1 (1985) 3-20"
)
THOMSON = "W. T. Thomson, *Vibration Theory and Applications*, 2nd printing, Prentice-Hall, 1965"
TSE = "F. S. Tse, I. E. Morse and R. T. Hinkle, *Mechanical Vibrations*, Allyn and Bacon, 1963"
BIGGS = "J. M. Biggs, *Introduction to Structural Dynamics*, McGraw-Hill, 1964"
WILSON_CQC = (
    "E. L. Wilson, A. Der Kiureghian and E. P. Bayo, *A replacement for the SRSS method in "
    "seismic analysis*, Earthquake Engineering and Structural Dynamics 9 (1981) 187-194"
)
NIGAM_JENNINGS = (
    "N. C. Nigam and P. C. Jennings, *Calculation of response spectra from strong-motion "
    "earthquake records*, Bulletin of the Seismological Society of America 59(2), 1969"
)
FIB_MC2010 = "*fib Model Code for Concrete Structures 2010*"
AISC_EXAMPLES = "AISC, *Design Examples*, v15.1 (AISC 360-16, 15th ed. Manual)"
AISC_EXAMPLES_16 = "AISC, *Design Examples*, v16.0 (AISC 360-22, 16th ed. Manual)"
AISC_360_16 = "ANSI/AISC 360-16, *Specification for Structural Steel Buildings*"
AISC_360_22 = "ANSI/AISC 360-22, *Specification for Structural Steel Buildings*"
AISC_341_22 = "ANSI/AISC 341-22, *Seismic Provisions for Structural Steel Buildings*"
ACI_318_19 = "ACI 318-19, *Building Code Requirements for Structural Concrete*"
ACI_369_1_22 = "ACI CODE-369.1-22, *Seismic Evaluation and Retrofit of Existing Concrete Buildings*"
ACI_318_25 = "ACI CODE-318-25, *Building Code for Structural Concrete*"
ACI_MNL_17_V1 = "ACI MNL-17(21), *ACI Reinforced Concrete Design Handbook*, Volume 1, 2021"
ACI_MNL_17 = "ACI MNL-17(21), *ACI Reinforced Concrete Design Handbook*, Volume 2, 2021"
AISC_DG1 = (
    "J. M. Fisher and L. A. Kloiber, AISC Design Guide 1, *Base Plate and Anchor Rod Design*, "
    "2nd ed., 2006"
)
AISC_DG4 = (
    "T. M. Murray and E. A. Sumner, AISC Design Guide 4, *Extended End-Plate Moment "
    "Connections: Seismic and Wind Applications*, 2nd ed."
)
AISC_DG11 = "AISC Design Guide 11, *Vibrations of Steel-Framed Structural Systems*, 2nd ed."
AISC_DG20 = "AISC Design Guide 20, *Steel Plate Shear Walls*"
AISC_DG24 = (
    "J. Packer, D. Sherman and M. Lecce, AISC Design Guide 24, *Hollow Structural Section "
    "Connections*, 2010"
)
AISC_DG29 = (
    "L. S. Muir and W. A. Thornton, AISC Design Guide 29, *Vertical Bracing "
    "Connections: Analysis and Design*, 2014"
)
AISI_MANUAL_2002 = "AISI, *Manual Cold-Formed Steel Design*, 2002 edition"
AISI_DSM_GUIDE = "AISI, *Direct Strength Method (DSM) Design Guide*, CF06-1, 2006"
SDI_DDM4 = "Steel Deck Institute, *Diaphragm Design Manual*, 4th ed., 2015"
SEAOC_V3 = (
    "SEAOC, *2012 IBC Structural/Seismic Design Manual*, Volume 3: Examples for Concrete Buildings"
)
STRUCTUREPOINT_FLAT_PLATE = (
    "StructurePoint, *Two-Way Flat Plate Concrete Floor System Analysis and Design "
    "(ACI 318-14)*, version of April 10, 2023"
)
STRUCTUREPOINT_SWAY = (
    "StructurePoint, *Slender Concrete Column Design in Sway Frames, Moment Magnification "
    "Method (ACI 318-19)*"
)
STRUCTUREPOINT_TORSION = (
    "StructurePoint, *Design of Reinforced Concrete Beam with Equilibrium Torsion (ACI 318-14)*"
)
STRUCTUREPOINT_PILE_CAP = (
    "StructurePoint, *Reinforced Concrete Pile Foundation (Pile Cap) Design (ACI 318-14)*"
)
TALY = "N. Taly, *Design of Reinforced Masonry Structures*, 2nd ed., McGraw-Hill"
KLINGNER = "R. E. Klingner, *Masonry Structural Design*, McGraw-Hill, 2010"
RNC_07 = "*Reglamento Nacional de la Construcción*, RNC-07, Nicaragua, 2007"
VULCRAFT = "Vulcraft, *Steel Joist and Joist Girder Systems* manual, V2020.1J"
