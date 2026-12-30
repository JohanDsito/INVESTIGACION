import processor


def test_package_imports():
    assert processor.__version__ == "0.7.1"


def test_fixture_paths_resolve(respuestas_pdf, oficio_pdf):
    assert respuestas_pdf.suffix == ".pdf"
    assert oficio_pdf.suffix == ".pdf"
