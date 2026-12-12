from scout.text import html_to_text


def test_html_to_text_escaped():
    assert html_to_text("&lt;p&gt;Python &amp;amp; SQL&lt;/p&gt;") == "Python & SQL"


def test_html_to_text_plain_html():
    assert html_to_text("<p>Hello</p><p>world</p>") == "Hello world"


def test_html_to_text_empty():
    assert html_to_text(None) == "" and html_to_text("") == ""
