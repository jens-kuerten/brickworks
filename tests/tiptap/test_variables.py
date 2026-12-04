from brickworks.tiptap.variables import has_text_content, substitute_variables


def _doc(*inline: dict) -> dict:
    return {"type": "doc", "content": [{"type": "paragraph", "content": list(inline)}]}


def _var(name: str) -> dict:
    return {"type": "variable", "attrs": {"name": name}}


def test_substitute_variables_replaces_a_variable_with_a_text_node() -> None:
    doc = _doc({"type": "text", "text": "Reference: "}, _var("payment.reference"))

    result = substitute_variables(doc, {"payment.reference": "123456-2026-0001"})

    assert result["content"][0]["content"] == [
        {"type": "text", "text": "Reference: "},
        {"type": "text", "text": "123456-2026-0001"},
    ]


def test_substitute_variables_does_not_mutate_its_input() -> None:
    doc = _doc(_var("payment.reference"))

    substitute_variables(doc, {"payment.reference": "x"})

    assert doc["content"][0]["content"] == [_var("payment.reference")]


def test_substitute_variables_drops_unknown_or_empty_variables() -> None:
    doc = _doc({"type": "text", "text": "A"}, _var("unknown"), _var("payment.product"))

    result = substitute_variables(doc, {"payment.product": ""})

    assert result["content"][0]["content"] == [{"type": "text", "text": "A"}]


def test_substitute_variables_reaches_nested_nodes() -> None:
    doc = {
        "type": "doc",
        "content": [
            {
                "type": "bulletList",
                "content": [
                    {"type": "listItem", "content": [{"type": "paragraph", "content": [_var("payment.amount")]}]}
                ],
            }
        ],
    }

    result = substitute_variables(doc, {"payment.amount": "30.00 EUR"})

    paragraph = result["content"][0]["content"][0]["content"][0]
    assert paragraph["content"] == [{"type": "text", "text": "30.00 EUR"}]


def test_has_text_content() -> None:
    assert not has_text_content({"type": "doc", "content": []})
    assert not has_text_content({"type": "doc", "content": [{"type": "paragraph"}]})
    assert not has_text_content(_doc({"type": "text", "text": "   "}))
    assert has_text_content(_doc({"type": "text", "text": "IBAN DE00"}))
    assert has_text_content(_doc(_var("payment.reference")))
