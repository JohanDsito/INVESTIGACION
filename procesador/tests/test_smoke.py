import processor


def test_package_imports():
    assert processor.__version__ == "0.1.0"


def test_fixture_paths_resolve(respuestas_pdf, oficio_pdf):
    assert respuestas_pdf.suffix == ".pdf"
    assert oficio_pdf.suffix == ".pdf"
