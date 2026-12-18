"""HTML implied end tags must not leave a hidden element open (ANALYTICAL-Q-043)."""

from deploy_workflow.html_text import convert_html


def _text(markup: str) -> str:
    return convert_html(markup.encode()).text


def test_unclosed_hidden_paragraph_ends_at_next_paragraph() -> None:
    out = _text(
        '<html><body><p style="display:none">hid<p>visible one</p><p>visible two</p></body></html>'
    )
    assert out == "visible one\nvisible two\n"


def test_unclosed_hidden_cell_ends_at_next_cell_and_row() -> None:
    out = _text(
        '<table><tr><td style="display:none">h<td>Revenue<td>100</tr>'
        "<tr><td>Cost<td>50</tr></table>"
    )
    assert "h" not in out.replace("Revenue", "").replace("Cost", "").split()
    assert "Revenue" in out and "100" in out and "Cost" in out and "50" in out


def test_unclosed_hidden_list_item_ends_at_next_item() -> None:
    out = _text('<ul><li style="display:none">gone<li>kept one<li>kept two</ul>')
    assert "gone" not in out
    assert "kept one" in out and "kept two" in out


def test_unclosed_hidden_row_ends_at_next_row() -> None:
    out = _text('<table><tr style="display:none"><td>gone<tr><td>kept</table>')
    assert "gone" not in out
    assert "kept" in out


def test_hidden_text_is_still_dropped_inside_closed_hidden_element() -> None:
    assert "secret" not in _text('<p>a</p><div style="display:none"><p>secret<p>more</div><p>b</p>')
    assert "b" in _text('<p>a</p><div style="display:none"><p>secret<p>more</div><p>b</p>')


_HID = 'style="display:none"'


def test_implied_end_never_pops_through_hidden_container() -> None:
    tags = ("section", "article", "nav", "aside", "footer", "main", "form", "h1", "pre", "details")
    for tag in tags:
        out = _text(f"<p>a<{tag} {_HID}>s<p>SECRET</{tag}>after")
        assert "SECRET" not in out, tag
        assert out == "a\nafter\n", (tag, out)


def test_hidden_definition_list_does_not_leak_through_paragraph() -> None:
    assert "SECRET" not in _text(f"<p>a<dl {_HID}><dd>s<p>SECRET</dl>after")


def test_hidden_container_does_not_leak_through_list_item() -> None:
    out = _text(f"<ul><li>a<section {_HID}>s<li>SECRET</section></ul>")
    assert "SECRET" not in out and "a" in out


def test_hidden_container_does_not_leak_through_cell() -> None:
    out = _text(f"<table><tr><td>a<section {_HID}>s<td>SECRET</section></table>")
    assert "SECRET" not in out and "a" in out
