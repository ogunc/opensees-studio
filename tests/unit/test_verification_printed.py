"""The readers of the verification manual see a wrong number when there is one."""

from __future__ import annotations

from opensees_studio.services.result_tables import ResultTable
from opensees_studio.services.verification import printed
from opensees_studio.services.workbook import Sheet, ods_bytes, xlsx_bytes


def test_same_numbers_counts_what_differs() -> None:
    ours = [[["Check", "Ratio"], ["Shear", "0.645"], ["Bending", "Fy = 50, 1.2e-3"]]]
    spanish = [[["Verificación", "Relación"], ["Corte", "0.645"], ["Flexión", "Fy = 50, 1.2e-3"]]]
    wrong = [[["Check", "Ratio"], ["Shear", "0.654"], ["Bending", "Fy = 50, 1.2e-3"]]]
    assert printed.same_numbers(ours, spanish) == (2, 2)
    assert printed.same_numbers(ours, wrong) == (1, 2)
    assert printed.same_numbers(ours, [ours[0][:2]]) == (1, 2)  # a row is missing
    assert printed.same_numbers(ours, []) == (0, 2)


def test_every_text_format_reads_back_the_same_table() -> None:
    rows = [["A & B", "Value"], ["x", "-1.5e-3"]]
    page = "<h2>One</h2><table><tr><th>A &amp; B</th><th>Value</th></tr>"
    page += "<tr><td>x</td><td>-1.5e-3</td></tr></table>"
    assert printed.html_table(page, "One") == rows
    assert printed.markdown_tables("| A & B | Value |\n|---|---|\n| x | -1.5e-3 |\n") == [rows]
    latex = "\\begin{longtable}{ll}\nA \\& B & Value \\\\ \\toprule\nx & -1.5e-3 \\\\\n"
    assert printed.latex_tables(latex + "\\end{longtable}") == [rows]


def test_a_workbook_reads_back_with_its_blank_cells() -> None:
    table = ResultTable("T", ["Name", "Blank", "F [kN]"], [["D", "", 1 / 3], ["L", "x", -2.0]])
    for sheets in (
        printed.xlsx_sheets(xlsx_bytes([Sheet("S", table)])),
        printed.ods_sheets(ods_bytes([Sheet("S", table)])),
    ):
        row = printed.record(sheets["S"], "Name", Name="D")
        assert row == {"Name": "D", "Blank": "", "F [kN]": repr(1 / 3)}
        assert printed.record(sheets["S"], "Name", Name="L")["Blank"] == "x"
