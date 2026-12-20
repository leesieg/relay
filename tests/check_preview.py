"""Opt-in integration with macOS Preview, no model and no network access."""
import argparse
import tempfile
from pathlib import Path

from desktop_fixtures import sample_pdf,close_new,running
from relay import preview


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--open-test-pdf",action="store_true",required=True)
    p.parse_args()
    with tempfile.TemporaryDirectory(prefix="Relay-verify-") as temp:
        file=Path(temp).resolve()/"Relay-sample.pdf"
        sample_pdf(file)
        scope=preview.select(str(file))
        initial=running("Preview")
        try:
            result=preview.find(scope,"BUDGET","请在选定 PDF 定位 BUDGET 页",lambda:None)
            assert "2/2" in result and "450 CNY" in result
            assert preview.select(str(file))==scope
            print("Preview · page 2/2 · 450 CNY · PDF unchanged")
        finally:
            close_new(initial,"Preview",file)
        print("Test window closed")


if __name__=="__main__":
    main()
