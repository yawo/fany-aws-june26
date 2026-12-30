from fany_ingestion.extractor import (
    ExtractionResult,
    Table,
    TextBlock,
    build_markdown,
    payload_markdown,
    table_to_markdown,
)


def test_table_to_markdown_escapes_and_pads():
    md = table_to_markdown([["Label", "2024"], ["CA | net", "45 600"], ["EBITDA"]], "P&L")
    assert "**P&L**" in md
    assert "| Label | 2024 |" in md
    assert "| CA \\| net | 45 600 |" in md
    assert "| EBITDA |  |" in md


def test_build_markdown_interleaves_by_page_without_cohere_duplication():
    blocks = [TextBlock(text="# Report\n\n| A | B |\n| --- | --- |\n| 1 | 2 |", page=1)]
    tables = [Table(rows=[["A", "B"], ["1", "2"]], page=1)]
    md = build_markdown(blocks, tables)
    assert md.count("| A | B |") == 1


def test_to_dict_synthesises_markdown_and_legacy_payload_too():
    result = ExtractionResult(
        text_blocks=[TextBlock(text="Comptes annuels", page=1)],
        tables=[Table(rows=[["", "2024"], ["CA", "45 600"]], page=1, caption="P&L")],
        pages=1,
    )
    payload = result.to_dict()
    assert "Comptes annuels" in payload["markdown"]
    assert "| CA | 45 600 |" in payload["markdown"]
    legacy = {"text_blocks": payload["text_blocks"], "tables": payload["tables"]}
    assert payload_markdown(legacy) == payload["markdown"]


def test_workbook_reconciliation_markdown():
    md = build_markdown(
        [],
        [],
        {
            "records": [
                {"account": "701000", "label": "Ventes", "period": "2024", "amount": "45600"}
            ]
        },
    )
    assert "| 701000 | Ventes | 2024 | 45600 |" in md


def test_legacy_flat_nordwind_payload_renders_statement_tables():
    # Exact live shape: Docling flattened the borderless Nordwind
    # statement into one paragraph block, tables=[], and PR #47 stored
    # that flat text as markdown. It must render as a table now.
    flat = (
        "COMPTE DE RESULTAT (en milliers d'euros, kEUR) 2022 2023 2024 "
        "Chiffre d'affaires net 38 400 42 100 45 600 "
        "Production stockee 210 340 890 "
        "EBITDA reporte 4 280 4 980 6 815 "
        "Resultat net 1 720 2 140 3 310 "
        "Notes annexes: EBITDA inclut une indemnite d'assurance."
    )
    legacy = {
        "markdown": flat,
        "text_blocks": [{"text": flat, "page": 1}],
        "tables": [],
    }
    md = payload_markdown(legacy)
    assert "|  | 2022 | 2023 | 2024 |" in md
    assert "| Chiffre d'affaires net | 38 400 | 42 100 | 45 600 |" in md
    assert "| EBITDA reporte | 4 280 | 4 980 | 6 815 |" in md


def test_aligned_text_statement_renders_table():
    aligned = (
        "COMPTE DE RESULTAT\n"
        "                               2022      2023      2024\n"
        "Chiffre d'affaires net       38 400    42 100    45 600\n"
        "EBITDA reporte                4 280     4 980     6 815\n"
    )
    md = payload_markdown({"text_blocks": [{"text": aligned, "page": 1}], "tables": []})
    assert "| EBITDA reporte | 4 280 | 4 980 | 6 815 |" in md
