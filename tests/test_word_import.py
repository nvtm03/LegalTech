from io import BytesIO
import unittest
from zipfile import ZipFile

from app import _extract_docx_bytes


class WordTests(unittest.TestCase):
    def test_inherited_list_note_table_and_revisions(self):
        data = BytesIO()
        with ZipFile(data, "w") as archive:
            def part(name, body):
                archive.writestr(f"word/{name}.xml", f'<w:{name} xmlns:w="urn:test">{body}</w:{name}>')
            part("numbering", """<w:abstractNum w:abstractNumId="2">
              <w:lvl w:ilvl="0"><w:numFmt w:val="russianLower"/><w:lvlText w:val="%1)"/></w:lvl>
              </w:abstractNum><w:num w:numId="4"><w:abstractNumId w:val="2"/>
              <w:lvlOverride w:ilvl="0"><w:startOverride w:val="2"/></w:lvlOverride></w:num>""")
            part("styles", """<w:style w:styleId="s"><w:pPr><w:numPr><w:numId w:val="4"/></w:numPr></w:pPr></w:style>""")
            part("footnotes", '<w:footnote w:id="1"><w:p><w:r><w:t>НДС</w:t></w:r></w:p></w:footnote>')
            part("document", """<w:body><w:p><w:pPr><w:pStyle w:val="s"/></w:pPr>
                <w:ins><w:r><w:t>Цена</w:t><w:footnoteReference w:id="1"/></w:r></w:ins></w:p>
                <w:tbl><w:tr><w:tc><w:p><w:r><w:t>Дата</w:t></w:r></w:p></w:tc>
                <w:tc><w:p><w:r><w:t>Срок</w:t></w:r></w:p></w:tc></w:tr></w:tbl></w:body>""")
        warnings = []
        text = _extract_docx_bytes(data.getvalue(), warnings)
        self.assertIn("б) Цена [НДС]", text)
        self.assertIn("Дата | Срок", text)
        self.assertTrue(warnings)

    def test_subclauses_restart_under_parent(self):
        data = BytesIO()
        with ZipFile(data, "w") as archive:
            archive.writestr("word/numbering.xml", """<numbering><abstractNum abstractNumId="0">
                <lvl ilvl="0"><lvlText val="%1."/></lvl><lvl ilvl="1"><lvlText val="%1.%2."/></lvl>
                </abstractNum><num numId="1"><abstractNumId val="0"/></num></numbering>""")
            paras = "".join(f'<p><pPr><numPr><ilvl val="{i}"/><numId val="1"/></numPr></pPr><r><t>т</t></r></p>'
                            for i in [0, 1, 0, 1, 1, 1])
            archive.writestr("word/document.xml", f"<document>{paras}</document>")
        self.assertEqual(_extract_docx_bytes(data.getvalue()).split()[::2],
                         ["1.", "1.1.", "2.", "2.1.", "2.2.", "2.3."])
