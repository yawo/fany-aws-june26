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
